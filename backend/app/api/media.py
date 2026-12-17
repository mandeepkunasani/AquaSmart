"""Authenticated media delivery. Paths are checked against ownership:
  farm/<farm_id>/...    -> anyone allowed to read that farm
  avatars/<user_id>/... -> that user or an admin"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.access import get_farm
from app.core.common import storage_path
from app.core.database import get_db
from app.core.security import get_current_user
from app.models import Role, User

router = APIRouter(prefix="/api/media", tags=["media"])


@router.get("/{rel_path:path}")
def media(rel_path: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    parts = rel_path.split("/")
    if len(parts) < 3 or ".." in parts:
        raise HTTPException(404, "Not found")
    if parts[0] == "farm":
        get_farm(db, user, parts[1])
    elif parts[0] == "avatars":
        if parts[1] != user.id and user.role != Role.SUPER_ADMIN:
            raise HTTPException(404, "Not found")
    else:
        raise HTTPException(404, "Not found")
    p = storage_path(rel_path)
    if not p.exists():
        raise HTTPException(404, "Not found")
    return FileResponse(p, headers={"Cache-Control": "private, max-age=300"})
