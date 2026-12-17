"""Password hashing, JWT, current-user and role dependencies.

The role and active flag are re-read from the database on every request, so a
suspension or role change takes effect immediately (a stale token is not enough)."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models import AuditLog, Role, User

PBKDF2_ITER = 260_000
bearer = HTTPBearer(auto_error=False)


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, PBKDF2_ITER)
    return f"pbkdf2_sha256${PBKDF2_ITER}${salt.hex()}${dk.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, it, salt, digest = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(it))
        return algo == "pbkdf2_sha256" and hmac.compare_digest(dk.hex(), digest)
    except Exception:
        return False


def validate_password_strength(pw: str) -> None:
    if len(pw) < 8 or pw.isdigit() or pw.isalpha():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Password must be at least 8 characters and contain letters and numbers")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_access_token(user_id: str, minutes: int | None = None) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=minutes or settings.ACCESS_TOKEN_MINUTES)
    return jwt.encode({"sub": user_id, "exp": exp, "iat": datetime.now(timezone.utc)}, settings.JWT_SECRET,
                      algorithm=settings.JWT_ALGORITHM)


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    if creds is None:
        raise unauthorized
    try:
        payload = jwt.decode(creds.credentials, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        raise unauthorized
    user = db.get(User, payload.get("sub"))
    if user is None:
        raise unauthorized
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account suspended or deactivated")
    return user


def require_roles(*allowed: Role):
    def checker(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        if user.role not in allowed:
            db.add(AuditLog(actor_id=user.id, actor_role=user.role.value, action="ACCESS_DENIED", entity_type="route",
                            detail={"path": request.url.path, "method": request.method},
                            ip_address=request.client.host if request.client else None))
            db.commit()
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to access this resource")
        return user
    return checker


require_admin = require_roles(Role.SUPER_ADMIN)
require_farmer = require_roles(Role.FARMER)
require_technician = require_roles(Role.TECHNICIAN)
require_farmer_or_admin = require_roles(Role.FARMER, Role.SUPER_ADMIN)
