# Universal Multi-Vendor CCTV Monitoring

Vendor-neutral web application for watching many IP cameras and DVR/NVR channels from one dashboard.
The browser never receives a camera address or credential: the backend pulls streams through
MediaMTX and hands the browser short-lived, per-stream playback tokens.

Stack: FastAPI (async) · SQLAlchemy 2 · PostgreSQL (SQLite for local dev) · MediaMTX (WebRTC + HLS) ·
FFmpeg on demand · React + Vite + TypeScript · Caddy · Docker Compose.

## Layout

```
backend/app/
  core/         config, database, logging (credential redaction)
  security/     crypto.py (envelope AES-256-GCM), ssrf.py, ratelimit.py, tokens.py
  auth/         login, refresh rotation, sessions, RBAC, user management
  devices/      sites, recorders, cameras, onboarding endpoints
  connections/  adapter registry, protocol detection, source resolver
  media/        MediaMTX client, path lifecycle, playback sessions, auth hook
  audit/        hash-chained audit log
  recording/    storage profiles (local / S3 / Azure Blob / Google Cloud), recording plan, shipping, retention
  workers/      health monitor, recording worker
  adapters/     base.py (contract), onvif/, rtsp_generic/, vendor_http/ (YAML URL patterns),
                vendors/ (http_api.py: Hikvision ISAPI / Dahua / Axis; accuvision/: Accuvision recorders)
                and cloud/ (hik_partner.py) - drop-in plugins
backend/tests/  83 tests, incl. a fake digest-auth RTSP recorder and the recording pipeline (S3 through moto)
frontend/src/   api/, player/ (WHEP -> HLS fallback), features/{dashboard,devices,onboarding,admin}
mediamtx/       gateway configuration        proxy/      Caddyfile
simulator/      FFmpeg test-pattern "DVR"    scripts/    secret generation
docs/           ADAPTER_GUIDE.md
```

## Run with Docker (full system)

For a production Ubuntu server, follow [docs/DEPLOY_UBUNTU.md](docs/DEPLOY_UBUNTU.md) for DNS/TLS, firewall, secrets, launch, and backup steps.

```
scripts/gen-secrets.ps1          # or scripts/gen-secrets.sh  -> ./secrets/*
copy .env.example backend/.env   # set BOOTSTRAP_ADMIN_PASSWORD (required), COOKIE_SECURE, CORS_ORIGINS
copy .env.example .env           # Compose substitutions: HTTP_PORT, SITE_ADDRESS, PUBLIC_HOST
docker compose up --build        # http://localhost:81 (HTTP_PORT in .env; HTTPS is an optional override)
```

Set the project-root `.env` and `backend/.env` separately: Compose reads the root file for `${...}` substitutions, while the backend and worker load `backend/.env`. With the simulated 4-channel recorder (no hardware needed):

```
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
```

1. Sign in with the admin account from `backend/.env` (`BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD`). With
   `SINGLE_USER_MODE=true` it is the only account: its email and password follow `backend/.env` on every start,
   every other account is disabled and users cannot be added.
2. Admin > Companies: create a company (site) and enter the device networks the server may reach
   (simulator: inspect the Docker `*_devices` network subnet; real cameras: e.g. `192.168.1.0/24`). Nothing is reachable until you do.
3. Add device > Add DVR / NVR: host `sim`, port `8554`, user `viewer`, password `viewer123`,
   vendor hint `simulator`. Test, select channels, save.
4. Companies: one card per company with a colour-coded dot per camera. Open a company for its camera wall
   (layouts, patrol, favourites, snapshots), open a camera for the main stream with zoom. Ctrl+K jumps to
   any company or camera.

For real HTTPS set `SITE_ADDRESS=your.domain` and `COOKIE_SECURE=true`, add `docker-compose.https.yml` to the Compose command, and set `PUBLIC_HOST`
to the address browsers use (WebRTC media goes to UDP 8189 on that host).

## Run locally without Docker (API + UI only)

```
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m uvicorn app.main:app --port 9000      # SQLite; dev secrets are generated
cd ..\frontend
npm install
npm run dev                                                    # http://localhost:5173
```

Test cameras without Docker or hardware: with the backend running, `scripts\dev-demo.ps1` downloads
MediaMTX and FFmpeg into `./tools` (first run), starts the simulated recorder and a local media gateway,
and registers two demo companies with six test-pattern cameras through the normal API
(`scripts\dev-demo.ps1 -Stop` stops them). The streams are generated on your own PC; do not add
third-party cameras you are not authorised to view. For real street video, `scripts\dev-demo.ps1 -PublicCams`
also adds twelve California DOT traffic cameras, each as its own company named after the place (Dublin,
Los Gatos, Emeryville, Foster City, San Francisco, Oakland, Fremont, Sausalito, San Jose, Sunnyvale,
Livermore, Alameda), for testing only, which Caltrans publishes free of charge (https://cwwp2.dot.ca.gov, conditions: https://dot.ca.gov/conditions-of-use).

The first start prints a one-time admin password to the console unless `BOOTSTRAP_ADMIN_PASSWORD` is set.
Everything works in this mode except video, which needs a MediaMTX instance on `localhost:9997/8888/8889`
configured like `mediamtx/mediamtx.yml` (with `authHTTPAddress` pointing at `http://localhost:9000/...`).

## Tests

```
cd backend && .venv\Scripts\python -m pytest
cd frontend && npm run build       # type-check + production build
```

## How it works

**Adding a device.** `POST /cameras/test` or `/recorders/test` runs: SSRF policy check -> reachability of
the allow-listed ports on that one host -> adapters in priority order (ONVIF, RTSP URL, vendor URL
patterns, plugins) -> channel discovery. The answer is a Connection Report: every method tried, a reason
code (`OK`, `NETWORK_UNREACHABLE`, `AUTH_FAILED`, `TIMEOUT`, `PROTOCOL_UNSUPPORTED`, ...) and what to do
about it. Saving re-runs the detection server-side; the browser cannot supply stream URLs.

**Watching.** `POST /media/sessions` checks role and site access, checks the recorder's stream budget,
decrypts the credential in memory, registers the MediaMTX path and returns tokenised WHEP/HLS
URLs. MediaMTX asks `/internal/media/auth` before serving; the token is bound to one path, expires in
2 minutes and is rejected as soon as the user is disabled or the session revoked. The stream each wall tile plays is
kept connected in the gateway by the worker (`LIVE_PREWARM`, default on), so tiles open on a picture that is already
flowing; main streams and `pb_` playback paths still start when watched. H.265/MJPEG streams
are transcoded by FFmpeg only while someone watches.

**Recorded playback.** Unless a device group records (see *Automatic recording* below), nothing is recorded by this
application: the camera view's Playback tab plays from the recorder's own storage. `POST /media/playback` builds the brand's playback URL (`playback` in
`adapters/vendor_http/profiles/*.yaml`) for the chosen time, registers it as a per-session gateway path and
returns the same tokenised URLs as live; `DELETE /media/playback/{camera}` releases it. The time is sent as the
wall-clock time picked in the browser, i.e. the recorder's clock. Hik-Partner Pro cloud cameras play their
recording through `hpnet-worker playback` (the SDK's playback call) instead of a URL. The simulator keeps the last hour of its sub
streams (`tools/recordings`, about 0.7 GB) so this can be tried without hardware.

**Automatic recording (NVR / DVR channels).** Recording is set per *device group* (Devices > Device Groups > edit a
group > *Record the NVR / DVR cameras of this group automatically*, administrators only) and writes to a *storage*
created under Settings > Recording storage: a local folder, an S3-compatible bucket (AWS S3, MinIO, Wasabi, Cloudflare R2,
Backblaze B2 ...), Azure Blob Storage or Google Cloud Storage. A group chooses its storage, the stream (main / sub) and how
many days to keep (0 = until deleted by hand). Only recorder channels are recorded; standalone cameras and push cameras in
the group are skipped (the editor says how many). A camera that sits in several recording groups is recorded by the first.
How it works:
- Device groups have no server table (they are saved in the signed-in user's dashboard layout), so a group's recording
  settings reference the group by id and owner, and its cameras are read from that layout on every pass. Adding or removing
  a camera in the Device Groups page takes effect within `RECORDING_RECONCILE_SECONDS` (30); deleting the group stops it.
- The recording worker (inside the API when `RUN_WORKER_IN_API`, else `python -m app.workers.main`) creates one always-on
  gateway path `rec_<camera>` per recorded camera. MediaMTX records it as fMP4 pieces of `RECORDING_SEGMENT_MINUTES`
  (10) into a staging folder, as the device sends it (H.265 is not transcoded). This is its own connection to the
  recorder, so count one extra stream per recorded channel against the recorder's own limit. Paths are re-created after
  a gateway restart and removed when a camera stops being recorded.
- A finished piece (a newer one exists, or `RECORDING_IDLE_SECONDS` without writes) is moved to the group's storage as
  `<camera>/<YYYY>/<MM>/<DD>/<start epoch>.mp4` (UTC) and listed in `recording_segments`. A failing storage keeps the
  pieces in staging and is retried; the storage's last error is shown in Settings. Staging therefore grows while a
  cloud storage is unreachable: size its disk for the outage you want to survive.
- Retention is applied by the worker from each piece's own expiry (set when it is stored, so changing a group's days
  affects new pieces only), by deleting from the storage and the list.
- `GET /recording/segments` lists pieces (site access applies), `GET /recording/segments/{id}/download` returns one as
  MP4 (also from cloud storage, through the server; audited). `GET /recording/status` tells per camera whether it is
  recording. Storage keys are encrypted like device credentials and never returned. A custom S3 / Azure endpoint may not
  be loopback, link-local or a platform service.
- Without Docker give `RECORDINGS_DIR` / `RECORDINGS_LOCAL_ROOT` as absolute paths that the media gateway can also reach
  (`RECORDINGS_GATEWAY_DIR` if it sees the folder under another path). In Docker both folders are volumes shared by the
  worker and the gateway (`recordings-init` hands them to the unprivileged user).

**Sound and camera movement (PTZ).** The camera view has a speaker button when the camera sends sound; it starts
muted. AAC sound cannot travel over WebRTC, so the main stream of such a camera goes through FFmpeg, which copies
the picture and converts the sound to Opus (`TRANSCODE_AUDIO_CODECS`, empty = off). Listening only: nothing is sent
to the camera's speaker. Operators and admins get arrows and zoom buttons on cameras that can be moved:
`GET /cameras/{id}/ptz` asks the device once over ONVIF (also for cameras added by RTSP or a brand pattern, and for
channels of an ONVIF recorder) and keeps the answer with the camera; `POST /cameras/{id}/ptz` with `pan`, `tilt`,
`zoom` speeds (-1..1) moves while the button is held and all zeros stops. A move ends by itself after 5 seconds, so a
lost stop cannot leave the camera turning. Movements are rate-limited and audited (`camera.ptz`). An adapter that
controls PTZ through the vendor's own API (Accuvision) is used instead of ONVIF for its cameras. Such adapters can
also take a picture on the device: `GET /cameras/{id}/snapshot` returns it as JPEG (409 for every other device).

**Accuvision recorders (AHB series, ZView platform).** Add them with the *Accuvision DVR / NVR* method: web port
(80), RTSP port (554) and the recorder's user. The server signs in to the recorder's web API (HTTP Basic) for the
model, firmware, channel count and channel names (`/System/DeviceInfo`, `/Network/Port`, `/Pictures/{ch}/OSD`), and
pulls the video over the platform's RTSP paths `rtsp://host:554/live/{ch-1}/main|sub`, each verified with a DESCRIBE
before it is stored; ONVIF on the web port is used when RTSP is off but ONVIF is on. PTZ (`PUT /PTZ/{ch}/TurnUp…`)
and snapshots (`/Snapshot/{ch}/1/RemoteImageCaptureV2`) go through the same API. The recorder's own private protocol
(ports 6060 / 6066, the web client's ActiveX control) is not implemented: it needs the vendor SDK. **RTSP must be
switched on in the recorder's network settings**; with RTSP and ONVIF off the connection test says so and nothing
can be streamed. Recorded playback is not available for this platform (no documented playback URL). For a recorder
on another network, reach it over a VPN (allow the VPN subnet in the company's device networks) or a DDNS name /
port-forward (allow its address as a /32 and forward only the web and RTSP ports, never 23 / 6060 / 6066); the
server resolves the name once per use and pins the connection to that address. Disable the recorder's telnet
service (port 23) if it is on.

**Security defaults.**
- Device credentials: AES-256-GCM per credential, data key wrapped by the master key. No API response
  or log line contains them (tests assert this).
- SSRF: default deny. Only CIDRs allowed per site / `ALLOWED_CIDRS`; loopback, link-local (cloud
  metadata), multicast and the platform's own services are always blocked; DNS is resolved once and the
  connection pinned to that IP; probe ports are allow-listed; no subnet scanning exists.
- Device lockout protection: one authenticated attempt per URL, detection stops on rejected
  credentials, and a device is not contacted again after 3 failed tests in 10 minutes.
- Auth: Argon2id, account lockout, 15-minute access JWT in memory, rotating HttpOnly refresh cookie
  with reuse detection, roles `super_admin / admin / operator / viewer / auditor`, per-site access.
- Audit log with SHA-256 hash chain; `GET /audit/verify` detects edits.

## Not implemented yet (from the plan)

Edge Connector · vendor SDK / cloud adapters (the plugin points exist, none shipped) · MFA (TOTP) ·
playing the application's own recordings in the browser (they can be listed and downloaded), motion / schedule recording,
PTZ presets, two-way audio, server-side snapshots for ONVIF / RTSP devices (only adapters with a vendor API offer them), ONVIF events · recorded playback for brands without a `playback` pattern, a timeline of
what the recorder holds, playback speed · SSE status stream (the UI polls `/status`) ·
drag-and-drop layouts, tours, PiP · Alembic migrations (tables are created at start-up) · KEK rotation
endpoint (`crypto.rewrap` exists) · Prometheus metrics · bulk import · multi-node MediaMTX sharding ·
TURN server · `rescan-channels` · E2E/load tests.

Known limits: an already-established WebRTC connection is not cut when a user is disabled (new
connections, HLS segment requests and token renewals are refused immediately); the audit chain lock and
rate limiters are per-process, so run one API replica until they are moved to the database/Redis; for
PostgreSQL also revoke `UPDATE, DELETE` on `audit_log` from the application role.
