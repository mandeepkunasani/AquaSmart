import secrets
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.access import get_device, get_farm, get_tank, scope
from app.core.common import audit, to_dict
from app.core.database import get_db
from app.core.security import get_current_user, hash_token, require_farmer_or_admin
from app.models import Device, DeviceLog, User

router = APIRouter(prefix="/api/devices", tags=["devices"])
DEVICE_TYPES = ["esp32_controller", "esp32_cam", "water_quality_sensor", "do_sensor", "ph_sensor", "temperature_sensor",
                "turbidity_sensor", "salinity_sensor", "aerator_controller", "other"]


class DeviceIn(BaseModel):
    device_uid: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9_\-\.]+$")
    name: str = Field(min_length=2, max_length=200)
    device_type: str
    manufacturer: str = ""
    farm_id: str
    tank_id: str | None = None
    installed_on: date | None = None
    firmware_version: str = ""
    comm_method: str = Field("mqtt", pattern="^(mqtt|rest)$")
    config: dict = {}


def out(d: Device) -> dict:
    return to_dict(d, extra={"has_api_key": d.api_key_hash is not None})


@router.get("")
def list_devices(farm_id: str | None = None, tank_id: str | None = None, device_type: str | None = None,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = scope(select(Device).order_by(Device.created_at), Device.farm_id, db, user)
    if farm_id:
        stmt = stmt.where(Device.farm_id == farm_id)
    if tank_id:
        stmt = stmt.where(Device.tank_id == tank_id)
    if device_type:
        stmt = stmt.where(Device.device_type == device_type)
    return [out(d) for d in db.scalars(stmt)]


def _check(db, user, body: DeviceIn):
    if body.device_type not in DEVICE_TYPES:
        raise HTTPException(422, f"device_type must be one of {DEVICE_TYPES}")
    get_farm(db, user, body.farm_id, write=True)
    if body.tank_id:
        t = get_tank(db, user, body.tank_id, write=True)
        if t.farm_id != body.farm_id:
            raise HTTPException(422, "Tank does not belong to this farm")


@router.post("", status_code=201)
def register_device(body: DeviceIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    _check(db, user, body)
    if db.scalar(select(Device).where(Device.device_uid == body.device_uid)):
        raise HTTPException(409, "Device ID already registered")
    key = "aqs_" + secrets.token_urlsafe(32)
    d = Device(**body.model_dump(), api_key_hash=hash_token(key))
    db.add(d)
    db.flush()
    audit(db, user, "DEVICE_REGISTERED", "device", d.id, request, device_uid=d.device_uid)
    db.commit()
    # The plain key is shown ONCE. Only its hash is stored.
    return {**out(d), "api_key": key, "api_key_notice": "Store this key in the device firmware now. It will not be shown again."}


@router.patch("/{device_id}")
def update_device(device_id: str, body: DeviceIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    d = get_device(db, user, device_id, write=True)
    _check(db, user, body)
    for k, v in body.model_dump(exclude={"device_uid"}).items():
        setattr(d, k, v)
    audit(db, user, "DEVICE_UPDATED", "device", d.id, request)
    db.commit()
    return out(d)


@router.post("/{device_id}/rotate-key")
def rotate_key(device_id: str, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    d = get_device(db, user, device_id, write=True)
    key = "aqs_" + secrets.token_urlsafe(32)
    d.api_key_hash = hash_token(key)
    audit(db, user, "DEVICE_KEY_ROTATED", "device", d.id, request)
    db.commit()
    return {"api_key": key, "api_key_notice": "Old key is now invalid. Update the firmware."}


@router.post("/{device_id}/deactivate")
def deactivate(device_id: str, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    d = get_device(db, user, device_id, write=True)
    d.is_active, d.status = False, "deactivated"
    audit(db, user, "DEVICE_DEACTIVATED", "device", d.id, request)
    db.commit()
    return out(d)


@router.post("/{device_id}/activate")
def activate(device_id: str, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    d = get_device(db, user, device_id, write=True)
    d.is_active, d.status = True, "never_seen" if d.last_seen_at is None else "offline"
    audit(db, user, "DEVICE_ACTIVATED", "device", d.id, request)
    db.commit()
    return out(d)


@router.get("/{device_id}/logs")
def logs(device_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    d = get_device(db, user, device_id)
    return [to_dict(x) for x in db.scalars(select(DeviceLog).where(DeviceLog.device_id == d.id).order_by(DeviceLog.ts.desc()).limit(200))]


@router.delete("/{device_id}")
def delete_device(device_id: str, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    d = get_device(db, user, device_id, write=True)
    audit(db, user, "DEVICE_DELETED", "device", d.id, request, device_uid=d.device_uid)
    db.delete(d)
    db.commit()
    return {"ok": True}
