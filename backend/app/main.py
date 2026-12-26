from __future__ import annotations

import asyncio
import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select, text

from app.audit.routes import router as audit_router
from app.auth.models import User
from app.auth.routes import router as auth_router
from app.audit.service import write_audit
from app.auth.service import hash_password, revoke_user_sessions, verify_password
from app.connections.registry import registry
from app.core.config import get_master_key, get_settings
from app.core.db import SessionLocal, init_db
from app.core.logging import setup_logging
from app.devices.routes import router as devices_router
from app.media.auth_hook import router as media_hook_router
from app.media.playback import router as media_router
from app.recording.routes import router as recording_router
from app.workers import recorder
from app.workers.health_monitor import run_forever

log = logging.getLogger("app")


async def bootstrap_admin() -> None:
    """Create the first super_admin when the user table is empty."""
    s = get_settings()
    async with SessionLocal() as db:
        if (await db.execute(select(func.count()).select_from(User))).scalar():
            return
        password = s.bootstrap_admin_password
        generated = not password
        if generated and s.env != "dev":
            raise RuntimeError("BOOTSTRAP_ADMIN_PASSWORD must be set for the first start when ENV is not 'dev'")
        if generated:
            password = secrets.token_urlsafe(14)
        db.add(User(email=s.bootstrap_admin_email.lower(), password_hash=hash_password(password), role="super_admin"))
        await db.commit()
    if generated:
        # Printed once, to stdout only (the log filter would redact it). Change it after first login.
        print(f"\n*** First-run admin created: {s.bootstrap_admin_email}  one-time secret: {password} ***\n", flush=True)
    else:
        log.info("First-run admin created: %s", s.bootstrap_admin_email)


async def enforce_single_user() -> None:
    """Single-user mode: the configured admin is the only account that can sign in.

    Other accounts are disabled (not deleted) and signed out, so the change is reversible.
    """
    s = get_settings()
    email = s.bootstrap_admin_email.strip().lower()
    password = s.bootstrap_admin_password
    disabled: list[str] = []
    async with SessionLocal() as db:
        admin = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if not admin:
            if not password:
                raise RuntimeError("SINGLE_USER_MODE needs BOOTSTRAP_ADMIN_PASSWORD to create the admin account")
            admin = User(email=email, password_hash=hash_password(password), role="super_admin")
            db.add(admin)
            await db.flush()
        elif password and not verify_password(admin.password_hash, password):
            admin.password_hash = hash_password(password)
            await revoke_user_sessions(db, admin.id)
        admin.role, admin.is_active, admin.failed_logins, admin.locked_until = "super_admin", True, 0, None
        for other in (await db.execute(select(User).where(User.id != admin.id, User.is_active))).scalars().all():
            other.is_active = False
            await revoke_user_sessions(db, other.id)
            disabled.append(other.id)
        await db.commit()
    for user_id in disabled:
        await write_audit(action="user.disabled", target_type="user", target_id=user_id,
                          detail={"reason": "single_user_mode"})


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    get_master_key()  # fail fast if secrets are missing or malformed
    await init_db()
    await bootstrap_admin()
    if get_settings().single_user_mode:
        await enforce_single_user()
    registry.autoload()
    worker = asyncio.create_task(run_forever()) if get_settings().run_worker_in_api else None
    recording = asyncio.create_task(recorder.run_forever()) if get_settings().run_worker_in_api else None
    yield
    for task in (worker, recording):
        if task:
            task.cancel()


def create_app() -> FastAPI:
    s = get_settings()
    dev = s.env == "dev"
    app = FastAPI(title="Universal CCTV Monitoring", version="0.1.0", lifespan=lifespan,
                  docs_url="/api/docs" if dev else None, redoc_url=None,
                  openapi_url="/api/openapi.json" if dev else None)
    app.add_middleware(CORSMiddleware, allow_origins=s.csv(s.cors_origins), allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    for router in (auth_router, devices_router, media_router, audit_router, recording_router):
        app.include_router(router, prefix="/api/v1")
    app.include_router(media_hook_router)  # /internal/..., never exposed by the reverse proxy

    @app.get("/api/v1/health", tags=["ops"])
    async def health():
        return {"status": "ok"}

    @app.get("/api/v1/ready", tags=["ops"])
    async def ready():
        async with SessionLocal() as db:
            await db.execute(text("SELECT 1"))
        return {"status": "ready", "adapters": [a.id for a in registry.ordered()]}

    return app


app = create_app()
