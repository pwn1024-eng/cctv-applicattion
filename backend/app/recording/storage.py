"""Storage backends for finished recordings: local folder, S3-compatible, Azure Blob, Google Cloud Storage.

Backends are synchronous (the cloud SDKs are); callers run them in a thread. A backend only ever sees a
credential-free `config` and an in-memory `Secret`. Cloud SDKs are imported when a backend is built, so a
server that uses none of them does not need them loaded.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Iterator
from urllib.parse import urlsplit

from app.adapters.base import Secret
from app.core.config import get_settings

KINDS = ("local", "s3", "azure", "gcs")
CHUNK = 1024 * 1024

_SEGMENTS = re.compile(r"^[A-Za-z0-9._-]{1,64}(/[A-Za-z0-9._-]{1,64}){0,6}$")
_BUCKET = re.compile(r"^[a-z0-9][a-z0-9._-]{1,61}[a-z0-9]$")
_ACCOUNT = re.compile(r"^[a-z0-9]{3,24}$")


class StorageError(Exception):
    """A storage problem described without any secret or SDK message. `reason_code` is safe to show."""

    def __init__(self, reason_code: str, message: str):
        super().__init__(message)
        self.reason_code = reason_code
        self.message = message


def _bad(message: str) -> StorageError:
    return StorageError("INVALID_CONFIG", message)


# ---- configuration (what the admin typed) ----

def _prefix(value) -> str:
    text = str(value or "").strip().strip("/")
    if text and not _SEGMENTS.match(text) or ".." in text.split("/"):
        raise _bad("The folder prefix may only contain letters, digits, '.', '_', '-' and '/'.")
    return text


def _endpoint(value) -> str:
    text = str(value or "").strip().rstrip("/")
    if not text:
        return ""
    u = urlsplit(text)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.path or u.query:
        raise _bad("The endpoint must look like https://host[:port] (no path, no credentials).")
    return text


def endpoint_host(config: dict) -> str | None:
    """Host of a custom cloud endpoint, for the address check. None when the provider's own address is used."""
    return urlsplit(config["endpoint"]).hostname if config.get("endpoint") else None


def quota_bytes(config: dict | None) -> int:
    """Size limit of a storage in bytes; 0 = no limit."""
    return int(float((config or {}).get("quota_gb") or 0) * 1e9)


def _quota(value) -> dict:
    """{"quota_gb": n} for a size limit, {} for none. Past the limit the oldest recordings are removed."""
    if value in (None, ""):
        return {}
    try:
        gb = round(float(value), 2)
    except (TypeError, ValueError):
        raise _bad("The size limit must be a number of GB.") from None
    if not 0 <= gb <= 1_000_000:
        raise _bad("The size limit must be between 0 and 1,000,000 GB.")
    return {"quota_gb": gb} if gb > 0 else {}


def normalize_config(kind: str, config: dict) -> dict:
    """Validated, canonical configuration for a profile of this kind. Unknown keys are dropped."""
    if kind not in KINDS:
        raise _bad("Unknown storage type.")
    return {**_location(kind, config or {}), **_quota((config or {}).get("quota_gb"))}


_SYSTEM_DIRS = ("/bin", "/boot", "/dev", "/etc", "/lib", "/proc", "/root", "/sbin", "/sys", "/usr",
                "c:/windows", "c:/program files", "c:/program files (x86)", "c:/programdata")


def _absolute_folder(raw: str) -> dict:
    """A full folder path on the server's own computer (e.g. D:\\CCTV\\Recordings or /mnt/cctv). Drive roots and
    operating-system folders are refused."""
    text = raw.strip()
    if not text or not os.path.isabs(text) or "\x00" in text:
        raise _bad("Enter a full folder path such as D:\\CCTV\\Recordings (Windows) or /mnt/cctv (Linux).")
    norm = os.path.normpath(text).replace("\\", "/")
    p = Path(norm)
    low = norm.lower().rstrip("/")
    if p.parent == p or any(low == d or low.startswith(d + "/") for d in _SYSTEM_DIRS):
        raise _bad("Choose a folder of its own, not a drive root or an operating-system folder.")
    return {"path": norm, "absolute": True}


def _location(kind: str, c: dict) -> dict:
    if kind == "local":
        if c.get("absolute"):
            return _absolute_folder(str(c.get("path") or ""))
        path = str(c.get("path") or "").strip().strip("/\\").replace("\\", "/")
        if not _SEGMENTS.match(path) or ".." in path.split("/"):
            raise _bad("Enter a folder name such as 'recordings' or 'site-a/cameras' (letters, digits, '.', '_', '-', '/').")
        return {"path": path}
    if kind == "s3":
        bucket = str(c.get("bucket") or "").strip()
        if not _BUCKET.match(bucket):
            raise _bad("Enter the bucket name (3-63 lowercase letters, digits, '.', '-').")
        return {"bucket": bucket, "region": str(c.get("region") or "").strip()[:32], "endpoint": _endpoint(c.get("endpoint")),
                "prefix": _prefix(c.get("prefix")), "path_style": bool(c.get("path_style"))}
    if kind == "azure":
        account, container = str(c.get("account_name") or "").strip(), str(c.get("container") or "").strip()
        if not _ACCOUNT.match(account):
            raise _bad("Enter the storage account name (3-24 lowercase letters and digits).")
        if not _BUCKET.match(container):
            raise _bad("Enter the container name (3-63 lowercase letters, digits, '-').")
        return {"account_name": account, "container": container, "endpoint": _endpoint(c.get("endpoint")),
                "prefix": _prefix(c.get("prefix"))}
    bucket = str(c.get("bucket") or "").strip()
    if not _BUCKET.match(bucket):
        raise _bad("Enter the bucket name (3-63 lowercase letters, digits, '.', '_', '-').")
    return {"bucket": bucket, "prefix": _prefix(c.get("prefix"))}


def check_secret(kind: str, secret: Secret) -> None:
    """The credential a profile of this kind needs (S3 may also use the server's own IAM role)."""
    if kind == "azure" and not (secret.password or secret.token):
        raise _bad("Enter the storage account key or a SAS token.")
    if kind == "s3" and bool(secret.username) != bool(secret.password):
        raise _bad("Enter both the access key ID and the secret access key, or neither to use the server's own role.")
    if kind == "gcs":
        try:
            info = json.loads(secret.token or "")
            ok = isinstance(info, dict) and info.get("client_email") and info.get("private_key")
        except ValueError:
            ok = False
        if not ok:
            raise _bad("Paste the service account key (the JSON file with client_email and private_key).")


# ---- keys ----

def segment_key(camera_id: str, start_epoch: int, ext: str = "mp4", speed: int = 1) -> str:
    """Path of a segment inside any storage: <camera>/<YYYY>/<MM>/<DD>/<epoch>.<ext> (UTC day);
    a time-lapse file is named <epoch>-x<speed>.<ext>."""
    from datetime import datetime, timezone

    day = datetime.fromtimestamp(start_epoch, timezone.utc)
    name = f"{start_epoch}-x{speed}" if speed > 1 else str(start_epoch)
    return f"{camera_id}/{day:%Y}/{day:%m}/{day:%d}/{name}.{ext}"


MEDIA_TYPES = {"mp4": "video/mp4", "ts": "video/mp2t"}


def key_ext(key: str) -> str:
    return "ts" if key.endswith(".ts") else "mp4"


# ---- backends ----

class Backend:
    kind = ""

    def put_file(self, key: str, path: Path) -> None:
        raise NotImplementedError

    def delete(self, key: str) -> None:
        raise NotImplementedError

    def read_chunks(self, key: str) -> Iterator[bytes]:
        raise NotImplementedError

    def probe(self) -> None:
        """Writes, reads back and deletes a small object. Raises when any step fails."""
        key = f"_probe/{uuid.uuid4().hex}.txt"
        tmp = Path(tempfile.gettempdir()) / f"cctv-probe-{uuid.uuid4().hex}"
        try:
            tmp.write_bytes(b"cctv storage check")
            self.put_file(key, tmp)
            if b"".join(self.read_chunks(key)) != b"cctv storage check":
                raise StorageError("READ_FAILED", "The test file was written but could not be read back.")
        finally:
            tmp.unlink(missing_ok=True)
            try:
                self.delete(key)
            except Exception:  # noqa: BLE001 - cleanup of the probe object must not hide the real result
                pass


class LocalBackend(Backend):
    kind = "local"

    def __init__(self, config: dict):
        base = Path(config["path"]) if config.get("absolute") else Path(get_settings().recordings_local_root) / config["path"]
        self.root = base.resolve()

    def _file(self, key: str) -> Path:
        target = (self.root / key).resolve()
        if self.root != target and self.root not in target.parents:
            raise StorageError("INVALID_CONFIG", "The storage path leaves its folder.")
        return target

    def put_file(self, key: str, path: Path) -> None:
        target = self._file(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        shutil.copyfile(path, part)
        os.replace(part, target)   # a half-copied file is never visible under its final name

    def delete(self, key: str) -> None:
        target = self._file(key)
        target.unlink(missing_ok=True)
        for folder in list(target.parents)[:3]:   # empty day / month / year folders are tidied up, never the root
            if folder == self.root or self.root not in folder.parents:
                break
            try:
                folder.rmdir()
            except OSError:
                break

    def read_chunks(self, key: str) -> Iterator[bytes]:
        with self._file(key).open("rb") as f:
            while chunk := f.read(CHUNK):
                yield chunk


class S3Backend(Backend):
    kind = "s3"

    def __init__(self, config: dict, secret: Secret):
        try:
            import boto3
            from botocore.config import Config
        except ImportError:
            raise StorageError("SDK_MISSING", "boto3 is not installed on this server.") from None
        self.bucket, self.prefix = config["bucket"], config.get("prefix", "")
        cfg = Config(signature_version="s3v4", retries={"max_attempts": 3, "mode": "standard"},
                     connect_timeout=10, read_timeout=60,
                     s3={"addressing_style": "path" if config.get("path_style") else "auto"})
        self.client = boto3.client("s3", region_name=config.get("region") or None, endpoint_url=config.get("endpoint") or None,
                                   aws_access_key_id=secret.username or None, aws_secret_access_key=secret.password or None,
                                   config=cfg)

    def _key(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def put_file(self, key: str, path: Path) -> None:
        self.client.upload_file(str(path), self.bucket, self._key(key))   # multipart for big segments

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=self._key(key))

    def read_chunks(self, key: str) -> Iterator[bytes]:
        body = self.client.get_object(Bucket=self.bucket, Key=self._key(key))["Body"]
        try:
            yield from body.iter_chunks(CHUNK)
        finally:
            body.close()


class AzureBackend(Backend):
    kind = "azure"

    def __init__(self, config: dict, secret: Secret):
        try:
            from azure.storage.blob import BlobServiceClient
        except ImportError:
            raise StorageError("SDK_MISSING", "azure-storage-blob is not installed on this server.") from None
        self.prefix = config.get("prefix", "")
        url = config.get("endpoint") or f"https://{config['account_name']}.blob.core.windows.net"
        credential = secret.password or (secret.token or "").lstrip("?")
        self.container = BlobServiceClient(account_url=url, credential=credential).get_container_client(config["container"])

    def _key(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def put_file(self, key: str, path: Path) -> None:
        with path.open("rb") as f:
            self.container.upload_blob(self._key(key), f, overwrite=True, max_concurrency=2)

    def delete(self, key: str) -> None:
        self.container.delete_blob(self._key(key))

    def read_chunks(self, key: str) -> Iterator[bytes]:
        yield from self.container.download_blob(self._key(key)).chunks()


class GcsBackend(Backend):
    kind = "gcs"

    def __init__(self, config: dict, secret: Secret):
        try:
            from google.cloud import storage
        except ImportError:
            raise StorageError("SDK_MISSING", "google-cloud-storage is not installed on this server.") from None
        info = json.loads(secret.token or "{}")
        self.prefix = config.get("prefix", "")
        self.bucket = storage.Client.from_service_account_info(info, project=info.get("project_id")).bucket(config["bucket"])

    def _key(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def put_file(self, key: str, path: Path) -> None:
        self.bucket.blob(self._key(key)).upload_from_filename(str(path), timeout=300)

    def delete(self, key: str) -> None:
        self.bucket.blob(self._key(key)).delete()

    def read_chunks(self, key: str) -> Iterator[bytes]:
        with self.bucket.blob(self._key(key)).open("rb") as f:
            while chunk := f.read(CHUNK):
                yield chunk


def build_backend(kind: str, config: dict, secret: Secret) -> Backend:
    if kind == "local":
        return LocalBackend(config)
    check_secret(kind, secret)
    return {"s3": S3Backend, "azure": AzureBackend, "gcs": GcsBackend}[kind](config, secret)


def describe_error(exc: Exception) -> StorageError:
    """Maps an SDK / OS exception to a code and a message that carry no key, URL or SDK text."""
    if isinstance(exc, StorageError):
        return exc
    if isinstance(exc, PermissionError):
        return StorageError("PERMISSION_DENIED", "The server is not allowed to write to this folder.")
    if isinstance(exc, FileNotFoundError):
        return StorageError("NOT_FOUND", "The file or folder does not exist.")
    if isinstance(exc, (ConnectionError, TimeoutError)) or type(exc).__name__ == "gaierror":
        return StorageError("NETWORK_UNREACHABLE", "The storage service could not be reached.")
    if isinstance(exc, OSError) and not hasattr(exc, "response"):
        return StorageError("IO_ERROR", "The storage could not be written (disk full, read-only or missing).")
    name = type(exc).__name__
    low = name.lower()
    status = None
    cause = exc.__cause__ or exc.__context__
    if not hasattr(exc, "response") and hasattr(cause, "response"):
        exc = cause   # e.g. boto3's S3UploadFailedError wraps the ClientError that says what happened
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        code = str(response.get("Error", {}).get("Code", ""))
    else:
        status = getattr(exc, "status_code", None) or getattr(exc, "code", None) or getattr(response, "status_code", None)
        code = str(getattr(exc, "error_code", "") or "")
    status = status if isinstance(status, int) else None
    if status in (401, 403) or "auth" in low or "credential" in low or "AccessDenied" in code or "Signature" in code:
        return StorageError("AUTH_FAILED", "The storage rejected the credentials, or they may not use this bucket / container.")
    if status == 404 or "NoSuchBucket" in code or "notfound" in low or "ContainerNotFound" in code:
        return StorageError("NOT_FOUND", "The bucket / container was not found.")
    if "endpoint" in low or "connect" in low or "timeout" in low or "resolve" in low or "transporterror" in low:
        return StorageError("NETWORK_UNREACHABLE", "The storage service could not be reached.")
    return StorageError("STORAGE_ERROR", f"The storage answered with an error ({name}{f' {status}' if status else ''}).")
