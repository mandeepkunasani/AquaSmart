"""Shared helpers: serialisation, audit logging, safe file storage."""
import hashlib
import io
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import HTTPException, Request, UploadFile, status
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AuditLog, User

HIDDEN = {"password_hash", "api_key_hash", "token_hash", "stored_path", "artifact_path"}
IMAGE_MAGIC = {b"\x89PNG": ".png", b"\xff\xd8\xff": ".jpg", b"RIFF": ".webp"}


def to_dict(obj, exclude: set[str] = frozenset(), extra: dict | None = None) -> dict:
    out = {}
    for c in inspect(obj).mapper.column_attrs:
        k = c.key
        if k in HIDDEN or k in exclude:
            continue
        v = getattr(obj, k)
        if isinstance(v, (datetime, date)):
            v = v.isoformat()
        elif hasattr(v, "value"):
            v = v.value
        out[k] = v
    if extra:
        out.update(extra)
    return out


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def audit(db: Session, user: User | None, action: str, entity_type: str, entity_id: str | None = None,
          request: Request | None = None, **detail):
    db.add(AuditLog(actor_id=user.id if user else None, actor_role=user.role.value if user else "system", action=action,
                    entity_type=entity_type, entity_id=entity_id, detail=detail,
                    ip_address=request.client.host if request and request.client else None))


async def read_limited(file: UploadFile, max_mb: int) -> bytes:
    buf = io.BytesIO()
    while chunk := await file.read(1024 * 1024):
        buf.write(chunk)
        if buf.tell() > max_mb * 1024 * 1024:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"File exceeds {max_mb} MB")
    return buf.getvalue()


def image_ext(raw: bytes) -> str:
    for magic, ext in IMAGE_MAGIC.items():
        if raw.startswith(magic):
            if ext == ".webp" and raw[8:12] != b"WEBP":
                break
            return ext
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Only JPEG, PNG or WEBP images are accepted")


def save_bytes(raw: bytes, folder: str, ext: str) -> str:
    """Server-generated names only; returns path relative to STORAGE_DIR."""
    rel = Path(folder) / f"{uuid.uuid4().hex}{ext}"
    dest = settings.STORAGE_DIR / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(raw)
    return str(rel).replace("\\", "/")


async def save_image(file: UploadFile, folder: str) -> str:
    raw = await read_limited(file, settings.MAX_IMAGE_MB)
    return save_bytes(raw, folder, image_ext(raw))


def storage_path(rel: str) -> Path:
    p = (settings.STORAGE_DIR / rel).resolve()
    if settings.STORAGE_DIR.resolve() not in p.parents:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid path")
    return p


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()
