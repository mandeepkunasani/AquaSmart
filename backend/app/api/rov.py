"""AquaSmart Underwater ROV: registry and manual-session log ONLY.

There is deliberately no motor/thruster command endpoint and no live telemetry: no ROV hardware is integrated, and
this module never simulates a connection. Status is always 'not_connected'. Footage from a manually operated ROV is
attached by importing the recorded video through Underwater Intelligence.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.access import get_farm, get_owned, get_tank, scope
from app.core.common import audit, to_dict, utcnow
from app.core.database import get_db
from app.core.security import get_current_user, require_farmer_or_admin
from app.models import RovDevice, RovSession, User, UwVideo

router = APIRouter(prefix="/api/rov", tags=["underwater ROV (registry only)"])
PLANNED_COMPONENTS = ["Underwater camera", "Waterproof enclosure", "LED lighting", "Thrusters", "Tether", "Power management",
                      "Surface control station", "Depth sensor", "Temperature sensor", "Optional water-quality sensors"]


@router.get("/capabilities")
def capabilities(user: User = Depends(get_current_user)):
    return {"hardware_connected": False, "live_telemetry": False, "manual_control_available": False,
            "planned_components": PLANNED_COMPONENTS,
            "notes": ["No ROV hardware is integrated. Registering an ROV records a design/asset entry only.",
                      "Motor commands, live video and an emergency-stop link will be added only with real, tested hardware.",
                      "Initial operation is manual and tethered. Autonomous navigation is a later phase requiring obstacle detection, "
                      "depth safety, tether management and recovery."]}


class RovIn(BaseModel):
    farm_id: str
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(min_length=2, max_length=200)
    max_depth_m: float | None = Field(None, gt=0, le=100)
    tether_length_m: float | None = Field(None, gt=0, le=500)
    design_notes: dict[str, str] = Field(default_factory=dict)


@router.get("/devices")
def list_devices(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [to_dict(r, extra={"connection": "not connected (no hardware integrated)"}) for r in
            db.scalars(scope(select(RovDevice).order_by(RovDevice.code), RovDevice.farm_id, db, user))]


@router.post("/devices", status_code=201)
def create_device(body: RovIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    get_farm(db, user, body.farm_id, write=True)
    if db.scalar(select(RovDevice).where(RovDevice.code == body.code)):
        raise HTTPException(409, "ROV code already exists")
    r = RovDevice(**body.model_dump())
    db.add(r)
    db.flush()
    audit(db, user, "ROV_REGISTERED", "rov", r.id, request, code=r.code)
    db.commit()
    return to_dict(r)


@router.delete("/devices/{rov_id}")
def delete_device(rov_id: str, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    r = get_owned(db, user, RovDevice, rov_id, write=True)
    audit(db, user, "ROV_DELETED", "rov", r.id, request)
    db.delete(r)
    db.commit()
    return {"ok": True}


class SessionIn(BaseModel):
    rov_id: str
    tank_id: str | None = None
    started_at: datetime | None = None
    max_depth_m: float | None = Field(None, ge=0, le=100)
    notes: str = Field("", max_length=1000)


@router.get("/sessions")
def list_sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [to_dict(s) for s in db.scalars(scope(select(RovSession).order_by(RovSession.started_at.desc()).limit(200), RovSession.farm_id, db, user))]


@router.post("/sessions", status_code=201)
def create_session(body: SessionIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    r = get_owned(db, user, RovDevice, body.rov_id, write=True)
    if body.tank_id and get_tank(db, user, body.tank_id, write=True).farm_id != r.farm_id:
        raise HTTPException(422, "Tank does not belong to the ROV's farm")
    s = RovSession(rov_id=r.id, farm_id=r.farm_id, tank_id=body.tank_id, operator_id=user.id, started_at=body.started_at or utcnow(),
                   max_depth_m=body.max_depth_m, notes=body.notes)
    db.add(s)
    db.flush()
    audit(db, user, "ROV_SESSION_LOGGED", "rov_session", s.id, request)
    db.commit()
    return to_dict(s)


class SessionEnd(BaseModel):
    video_id: str | None = None
    notes: str | None = Field(None, max_length=1000)


@router.post("/sessions/{sid}/end")
def end_session(sid: str, body: SessionEnd, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    s = get_owned(db, user, RovSession, sid, write=True)
    if body.video_id:
        v = db.get(UwVideo, body.video_id)
        if v is None or v.farm_id != s.farm_id:
            raise HTTPException(404, "Video not found for this farm")
        s.video_id = v.id
    if body.notes is not None:
        s.notes = body.notes
    s.ended_at = utcnow()
    audit(db, user, "ROV_SESSION_ENDED", "rov_session", s.id, request)
    db.commit()
    return to_dict(s)
