from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.access import get_aerator, get_farm, get_tank, scope
from app.core.common import audit, to_dict, utcnow
from app.core.database import get_db
from app.core.security import get_current_user, require_farmer_or_admin
from app.models import Aerator, AeratorCommand, AeratorLog, Device, SensorReading, Tank, User
from app.services import aerator_control

router = APIRouter(prefix="/api/aerators", tags=["aerators"])


class AeratorIn(BaseModel):
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(min_length=2, max_length=200)
    farm_id: str
    tank_id: str
    aerator_type: str = "Paddlewheel"
    manufacturer: str = ""
    power_w: float = Field(746, gt=0, le=100000)
    voltage: float = Field(230, gt=0, le=1000)
    installed_on: date | None = None
    controller_device_id: str | None = None
    predictive_enabled: bool = True
    schedule: list[dict] = []
    min_runtime_min: int = Field(60, ge=5, le=600)
    max_runtime_min: int = Field(480, ge=30, le=1440)
    min_off_min: int = Field(30, ge=0, le=600)


class ModeIn(BaseModel):
    mode: str = Field(pattern="^(auto|manual|scheduled)$")


class CommandIn(BaseModel):
    action: str = Field(pattern="^(on|off)$")
    reason: str = Field("", max_length=200)


def out(db: Session, a: Aerator) -> dict:
    tank = db.get(Tank, a.tank_id)
    last = db.scalar(select(SensorReading).where(SensorReading.tank_id == a.tank_id).order_by(SensorReading.ts.desc()).limit(1))
    running = (utcnow() - a.session_started_at).total_seconds() / 60 if a.state == "on" and a.session_started_at else 0
    return to_dict(a, extra={"tank_code": tank.code, "tank_name": tank.name, "species_group": tank.profile.group,
                             "current_session_min": round(running, 1),
                             "total_runtime_min_live": round(a.total_runtime_min + running, 1),
                             "energy_wh_live": round(a.energy_wh + (a.power_w * running / 60 if not a.fault else 0), 1),
                             "tank_do": last.dissolved_oxygen if last else None,
                             "tank_do_at": last.received_at.isoformat() if last else None,
                             "tank_do_source": last.source if last else None})


@router.get("")
def list_aerators(tank_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = scope(select(Aerator).order_by(Aerator.code), Aerator.farm_id, db, user)
    if tank_id:
        stmt = stmt.where(Aerator.tank_id == tank_id)
    return [out(db, a) for a in db.scalars(stmt)]


def _validate(db, user, body: AeratorIn):
    get_farm(db, user, body.farm_id, write=True)
    t = get_tank(db, user, body.tank_id, write=True)
    if t.farm_id != body.farm_id:
        raise HTTPException(422, "Tank does not belong to this farm")
    if body.controller_device_id:
        d = db.get(Device, body.controller_device_id)
        if d is None or d.farm_id != body.farm_id:
            raise HTTPException(422, "Controller device must belong to the same farm")
    for w in body.schedule:
        if not (isinstance(w.get("start"), str) and isinstance(w.get("end"), str)):
            raise HTTPException(422, "schedule items need 'start' and 'end' as HH:MM")


@router.post("", status_code=201)
def create(body: AeratorIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    _validate(db, user, body)
    if db.scalar(select(Aerator).where(Aerator.code == body.code)):
        raise HTTPException(409, "Aerator ID already exists")
    a = Aerator(**body.model_dump())
    db.add(a)
    db.flush()
    audit(db, user, "AERATOR_REGISTERED", "aerator", a.id, request, code=a.code)
    db.commit()
    return out(db, a)


@router.patch("/{aerator_id}")
def update(aerator_id: str, body: AeratorIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    a = get_aerator(db, user, aerator_id, write=True)
    _validate(db, user, body)
    for k, v in body.model_dump(exclude={"code"}).items():
        setattr(a, k, v)
    audit(db, user, "AERATOR_UPDATED", "aerator", a.id, request)
    db.commit()
    return out(db, a)


@router.post("/{aerator_id}/mode")
def set_mode(aerator_id: str, body: ModeIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    a = get_aerator(db, user, aerator_id, write=True)
    old, a.mode = a.mode, body.mode
    db.add(AeratorLog(aerator_id=a.id, event="MODE", trigger=f"{old}->{body.mode}", actor_id=user.id, detail="Mode changed by user"))
    audit(db, user, "AERATOR_MODE", "aerator", a.id, request, old=old, new=body.mode)
    if body.mode != "manual":
        aerator_control.run_for_tank(db, db.get(Tank, a.tank_id))
    db.commit()
    return out(db, a)


@router.post("/{aerator_id}/command")
def command(aerator_id: str, body: CommandIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    """Manual override: switches the aerator to MANUAL mode and sends the command.
    Automatic control resumes only when the user sets the mode back to auto."""
    a = get_aerator(db, user, aerator_id, write=True)
    if a.mode != "manual":
        db.add(AeratorLog(aerator_id=a.id, event="MODE", trigger=f"{a.mode}->manual", actor_id=user.id, detail="Manual override"))
        a.mode = "manual"
    last = db.scalar(select(SensorReading).where(SensorReading.tank_id == a.tank_id).order_by(SensorReading.ts.desc()).limit(1))
    cmd = aerator_control.send_command(db, a, body.action, "manual", user.id, last.dissolved_oxygen if last else None)
    audit(db, user, "AERATOR_COMMAND", "aerator", a.id, request, command=body.action, reason=body.reason)
    db.commit()
    return {"aerator": out(db, a), "command": to_dict(cmd)}


@router.post("/{aerator_id}/emergency")
def emergency(aerator_id: str, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    """Emergency activation: ON immediately, held ON until the user releases it (mode -> auto)."""
    a = get_aerator(db, user, aerator_id, write=True)
    a.mode = "manual"
    cmd = aerator_control.send_command(db, a, "on", "manual_emergency", user.id)
    a.trigger = "manual_emergency"
    audit(db, user, "AERATOR_EMERGENCY_ON", "aerator", a.id, request)
    db.commit()
    return {"aerator": out(db, a), "command": to_dict(cmd)}


@router.get("/{aerator_id}/logs")
def logs(aerator_id: str, days: int = Query(7, le=90), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = get_aerator(db, user, aerator_id)
    rows = db.scalars(select(AeratorLog).where(AeratorLog.aerator_id == a.id, AeratorLog.ts >= utcnow() - timedelta(days=days))
                      .order_by(AeratorLog.ts.desc()).limit(1000))
    return [to_dict(r) for r in rows]


@router.get("/{aerator_id}/commands")
def commands(aerator_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = get_aerator(db, user, aerator_id)
    return [to_dict(c) for c in db.scalars(select(AeratorCommand).where(AeratorCommand.aerator_id == a.id)
                                           .order_by(AeratorCommand.issued_at.desc()).limit(100))]


@router.get("/{aerator_id}/energy")
def energy(aerator_id: str, days: int = Query(7, le=90), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Daily runtime + energy from OFF events (completed sessions)."""
    a = get_aerator(db, user, aerator_id)
    rows = db.scalars(select(AeratorLog).where(AeratorLog.aerator_id == a.id, AeratorLog.event == "OFF",
                                               AeratorLog.ts >= utcnow() - timedelta(days=days)))
    daily: dict[str, dict] = {}
    for r in rows:
        k = r.ts.date().isoformat()
        d = daily.setdefault(k, {"date": k, "runtime_min": 0.0, "energy_wh": 0.0, "sessions": 0})
        d["runtime_min"] += r.runtime_min or 0
        d["energy_wh"] += r.energy_wh or 0
        d["sessions"] += 1
    return sorted(daily.values(), key=lambda x: x["date"])


@router.delete("/{aerator_id}")
def delete(aerator_id: str, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    a = get_aerator(db, user, aerator_id, write=True)
    audit(db, user, "AERATOR_DELETED", "aerator", a.id, request, code=a.code)
    db.delete(a)
    db.commit()
    return {"ok": True}
