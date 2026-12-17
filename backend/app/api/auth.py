import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.common import audit, save_image, to_dict, utcnow
from app.core.config import settings
from app.core.database import get_db
from app.core.security import (create_access_token, get_current_user, hash_password, hash_token,
                               validate_password_strength, verify_password)
from app.models import Farm, PasswordResetToken, Role, Tank, User
from app.services.notify import _send_email

router = APIRouter(prefix="/api/auth", tags=["auth"])
profile = APIRouter(prefix="/api/profile", tags=["profile"])


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    mobile: str = Field(pattern=r"^\+?[0-9]{10,15}$")
    password: str = Field(min_length=8, max_length=128)
    state: str = Field(min_length=2, max_length=100)
    district: str = Field(min_length=2, max_length=100)
    village: str = Field(min_length=1, max_length=100)
    farm_name: str = Field(min_length=2, max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class ChangePwIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class ProfileIn(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=200)
    mobile: str | None = Field(None, pattern=r"^\+?[0-9]{10,15}$")
    state: str | None = None
    district: str | None = None
    village: str | None = None
    share_location_with_services: bool | None = None
    notify_email: bool | None = None
    notify_sms: bool | None = None


def user_out(u: User) -> dict:
    return to_dict(u)


def _next_farm_code(db: Session) -> str:
    n = (db.scalar(select(func.count()).select_from(Farm)) or 0) + 1
    while db.scalar(select(Farm).where(Farm.code == f"FARM-{n:05d}")):
        n += 1
    return f"FARM-{n:05d}"


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    """Public sign-up creates FARMER accounts only. Technicians/admins are created by a super admin."""
    validate_password_strength(body.password)
    if db.scalar(select(User).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    u = User(full_name=body.full_name, email=body.email.lower(), mobile=body.mobile, password_hash=hash_password(body.password),
             role=Role.FARMER, state=body.state, district=body.district, village=body.village)
    db.add(u)
    db.flush()
    db.add(Farm(code=_next_farm_code(db), owner_id=u.id, name=body.farm_name, state=body.state, district=body.district,
                village=body.village))
    audit(db, u, "USER_REGISTERED", "user", u.id, request)
    db.commit()
    return {"access_token": create_access_token(u.id), "token_type": "bearer", "user": user_out(u)}


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if u is None or not verify_password(body.password, u.password_hash):
        audit(db, None, "LOGIN_FAILED", "user", None, request, email=body.email.lower())
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    if not u.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account suspended or deactivated. Contact the administrator.")
    u.last_login_at = utcnow()
    audit(db, u, "LOGIN", "user", u.id, request)
    db.commit()
    return {"access_token": create_access_token(u.id), "token_type": "bearer", "user": user_out(u)}


@router.post("/logout")
def logout(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    audit(db, user, "LOGOUT", "user", user.id, request)
    db.commit()
    return {"ok": True}


@router.post("/forgot-password")
def forgot(body: ForgotIn, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if u and u.is_active:
        token = secrets.token_urlsafe(32)
        db.add(PasswordResetToken(user_id=u.id, token_hash=hash_token(token), expires_at=utcnow() + timedelta(minutes=30)))
        db.commit()
        _send_email(u.email, "AquaSmart password reset",
                    f"Reset your password (valid 30 minutes): {settings.FRONTEND_URL}/reset-password?token={token}")
    # Same response whether or not the email exists (no account enumeration).
    return {"message": "If the email is registered, a reset link has been sent."}


@router.post("/reset-password")
def reset(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    validate_password_strength(body.new_password)
    t = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(body.token)))
    if t is None or t.used or t.expires_at < utcnow():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reset link is invalid or has expired")
    u = db.get(User, t.user_id)
    u.password_hash, t.used = hash_password(body.new_password), True
    audit(db, u, "PASSWORD_RESET", "user", u.id, request)
    db.commit()
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return user_out(user)


@profile.patch("")
def update_profile(body: ProfileIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(user, k, v)
    audit(db, user, "PROFILE_UPDATED", "user", user.id, request, fields=list(body.model_dump(exclude_none=True)))
    db.commit()
    return user_out(user)


@profile.post("/password")
def change_password(body: ChangePwIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    validate_password_strength(body.new_password)
    user.password_hash = hash_password(body.new_password)
    audit(db, user, "PASSWORD_CHANGED", "user", user.id, request)
    db.commit()
    return {"ok": True}


@profile.post("/avatar")
async def avatar(file: UploadFile = File(...), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.avatar_path = await save_image(file, f"avatars/{user.id}")
    db.commit()
    return user_out(user)


@profile.get("/stats")
def my_stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farms = db.scalars(select(Farm).where(Farm.owner_id == user.id)).all()
    ids = [f.id for f in farms] or ["-"]
    tanks = db.scalars(select(Tank).where(Tank.farm_id.in_(ids))).all()
    return {"farms": len(farms), "acreage": round(sum(f.acreage for f in farms), 2), "tanks": len(tanks),
            "fish_tanks": sum(1 for t in tanks if t.profile.group == "Fish"),
            "shrimp_tanks": sum(1 for t in tanks if t.profile.group == "Shrimp"),
            "member_since": user.created_at.isoformat()}
