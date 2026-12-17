"""Super Administrator control centre. Every route: router-level require_admin."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.common import audit, to_dict, utcnow
from app.core.database import get_db
from app.core.security import hash_password, require_admin, validate_password_strength
from app.models import (Aerator, Alert, AuditLog, Camera, Dataset, Device, Farm, MLModelVersion, Prediction, Role, SensorReading,
                        ServiceProvider, ServiceRequest, SpeciesProfile, SystemSetting, Tank, User)
from app.workers import simulator

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


# ------------------------------------------------------------------------------- analytics
@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    c = lambda stmt: db.scalar(stmt) or 0
    tanks = db.scalars(select(Tank)).all()
    since = utcnow() - timedelta(days=14)
    daily = db.execute(select(func.date(SensorReading.ts), func.count()).where(SensorReading.ts >= since)
                       .group_by(func.date(SensorReading.ts)).order_by(func.date(SensorReading.ts))).all()
    return {
        "total_users": c(select(func.count()).select_from(User)),
        "farmers": c(select(func.count()).select_from(User).where(User.role == Role.FARMER)),
        "technicians": c(select(func.count()).select_from(User).where(User.role == Role.TECHNICIAN)),
        "total_farms": c(select(func.count()).select_from(Farm)),
        "total_acreage": round(c(select(func.coalesce(func.sum(Farm.acreage), 0))), 2),
        "total_tanks": len(tanks),
        "fish_tanks": sum(t.profile.group == "Fish" for t in tanks),
        "shrimp_tanks": sum(t.profile.group == "Shrimp" for t in tanks),
        "devices_online": c(select(func.count()).select_from(Device).where(Device.status == "online")),
        "devices_offline": c(select(func.count()).select_from(Device).where(Device.status.in_(("offline", "never_seen")))),
        "aerators_active": c(select(func.count()).select_from(Aerator).where(Aerator.state == "on")),
        "aerators_total": c(select(func.count()).select_from(Aerator)),
        "cameras_active": c(select(func.count()).select_from(Camera).where(Camera.status == "online")),
        "cameras_total": c(select(func.count()).select_from(Camera)),
        "datasets": c(select(func.count()).select_from(Dataset)),
        "datasets_approved": c(select(func.count()).select_from(Dataset).where(Dataset.status == "approved")),
        "active_models": c(select(func.count()).select_from(MLModelVersion).where(MLModelVersion.status == "deployed")),
        "critical_alerts": c(select(func.count()).select_from(Alert).where(Alert.severity == "critical", Alert.status != "resolved")),
        "open_alerts": c(select(func.count()).select_from(Alert).where(Alert.status != "resolved")),
        "pending_service_requests": c(select(func.count()).select_from(ServiceRequest).where(ServiceRequest.status.in_(("open", "assigned", "accepted", "in_progress")))),
        "readings_total": c(select(func.count()).select_from(SensorReading)),
        "readings_24h": c(select(func.count()).select_from(SensorReading).where(SensorReading.ts >= utcnow() - timedelta(hours=24))),
        "predictions_24h": c(select(func.count()).select_from(Prediction).where(Prediction.created_at >= utcnow() - timedelta(hours=24))),
        "readings_per_day": [{"date": str(d), "count": n} for d, n in daily],
        "species_distribution": {g: sum(t.profile.group == g for t in tanks) for g in ("Fish", "Shrimp")},
        "farms_by_state": dict(db.execute(select(Farm.state, func.count()).group_by(Farm.state)).all()),
        "alerts_by_category": dict(db.execute(select(Alert.category, func.count()).where(Alert.created_at >= since).group_by(Alert.category)).all()),
        "generated_at": utcnow().isoformat(),
    }


@router.get("/farms-map")
def farms_map(db: Session = Depends(get_db)):
    """Admin-only geographic distribution of farms that have a saved location."""
    out = []
    for f in db.scalars(select(Farm).where(Farm.latitude.isnot(None))):
        out.append({"id": f.id, "code": f.code, "name": f.name, "owner": f.owner.full_name, "lat": f.latitude, "lon": f.longitude,
                    "acreage": f.acreage, "tanks": len(f.tanks), "district": f.district, "state": f.state,
                    "accuracy_m": f.gps_accuracy_m, "method": f.location_method})
    return out


# ------------------------------------------------------------------------------- users
class UserCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    mobile: str = ""
    role: Role
    password: str = Field(min_length=8)
    state: str = ""
    district: str = ""
    village: str = ""


class UserUpdate(BaseModel):
    full_name: str | None = None
    mobile: str | None = None
    role: Role | None = None
    state: str | None = None
    district: str | None = None
    village: str | None = None
    is_active: bool | None = None


@router.get("/users")
def users(role: str | None = None, q: str | None = None, db: Session = Depends(get_db)):
    stmt = select(User).order_by(User.created_at.desc())
    if role:
        stmt = stmt.where(User.role == role)
    if q:
        stmt = stmt.where(User.full_name.ilike(f"%{q}%") | User.email.ilike(f"%{q}%"))
    return [to_dict(u, extra={"farm_count": len(u.farms)}) for u in db.scalars(stmt.limit(1000))]


@router.post("/users", status_code=201)
def create_user(body: UserCreate, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    validate_password_strength(body.password)
    if db.scalar(select(User).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "Email already registered")
    u = User(**body.model_dump(exclude={"password", "email"}), email=body.email.lower(), password_hash=hash_password(body.password))
    db.add(u)
    db.flush()
    audit(db, admin, "USER_CREATED", "user", u.id, request, role=u.role.value)
    db.commit()
    return to_dict(u)


@router.get("/users/{uid}")
def user_detail(uid: str, db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if u is None:
        raise HTTPException(404, "Not found")
    return {**to_dict(u), "farms": [to_dict(f, extra={"tank_count": len(f.tanks)}) for f in u.farms]}


@router.patch("/users/{uid}")
def update_user(uid: str, body: UserUpdate, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if u is None:
        raise HTTPException(404, "Not found")
    if u.id == admin.id and (body.is_active is False or (body.role and body.role != Role.SUPER_ADMIN)):
        raise HTTPException(409, "You cannot deactivate or demote your own account")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(u, k, v)
    audit(db, admin, "USER_UPDATED", "user", u.id, request, changes={k: str(v) for k, v in changes.items()})
    db.commit()
    return to_dict(u)


# ------------------------------------------------------------------------------- species profiles & settings
class ProfileIn(BaseModel):
    thresholds: dict
    control: dict
    notes: str = ""


@router.put("/species-profiles/{pid}")
def update_profile(pid: str, body: ProfileIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    p = db.get(SpeciesProfile, pid)
    if p is None:
        raise HTTPException(404, "Not found")
    for k in ("on", "predictive_on", "off", "critical"):
        if not isinstance(body.control.get(k), (int, float)):
            raise HTTPException(422, f"control.{k} must be a number")
    c = body.control
    if not (c["critical"] < c["on"] <= c["predictive_on"] and c["on"] < c["off"]):
        raise HTTPException(422, "Require critical < on ≤ predictive_on and on < off")
    for prm, band in body.thresholds.items():
        for side in ("low", "high"):
            if side in band and (len(band[side]) != 3 or not all(isinstance(x, (int, float)) for x in band[side])):
                raise HTTPException(422, f"{prm}.{side} must be [normal, warning, high_risk]")
    p.thresholds, p.control, p.notes = body.thresholds, body.control, body.notes
    audit(db, admin, "SPECIES_PROFILE_UPDATED", "species_profile", p.id, request, key=p.key)
    db.commit()
    return to_dict(p)


@router.get("/settings")
def get_settings(db: Session = Depends(get_db)):
    return {s.key: s.value for s in db.scalars(select(SystemSetting))}


@router.put("/settings/{key}")
def put_setting(key: str, value: dict, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = db.get(SystemSetting, key) or SystemSetting(key=key, value={})
    s.value = value
    db.merge(s)
    audit(db, admin, "SETTING_UPDATED", "setting", key, request)
    db.commit()
    return {key: value}


@router.get("/audit-logs")
def audit_logs(action: str | None = None, actor_id: str | None = None, limit: int = Query(300, le=2000), db: Session = Depends(get_db)):
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"%{action}%"))
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    names = {u.id: u.full_name for u in db.scalars(select(User))}
    return [to_dict(a, extra={"actor_name": names.get(a.actor_id, "system")}) for a in db.scalars(stmt.limit(limit))]


# ------------------------------------------------------------------------------- service providers
class ProviderIn(BaseModel):
    category: str = Field(pattern="^(feed_shop|technician|laboratory|input_shop|expert)$")
    name: str = Field(min_length=2, max_length=200)
    contact_person: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    state: str = ""
    district: str = ""
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    operating_hours: str = ""
    details: dict = {}
    verified: bool = False
    verification_note: str = ""
    listing_source: str = Field("admin_entry", pattern="^(admin_entry|provider_submitted|demo_sample)$")
    user_id: str | None = None
    is_active: bool = True


@router.get("/providers")
def providers(category: str | None = None, db: Session = Depends(get_db)):
    stmt = select(ServiceProvider).order_by(ServiceProvider.category, ServiceProvider.name)
    if category:
        stmt = stmt.where(ServiceProvider.category == category)
    return [to_dict(p) for p in db.scalars(stmt)]


@router.post("/providers", status_code=201)
def create_provider(body: ProviderIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    p = ServiceProvider(**body.model_dump())
    db.add(p)
    db.flush()
    audit(db, admin, "PROVIDER_CREATED", "provider", p.id, request, verified=p.verified)
    db.commit()
    return to_dict(p)


@router.put("/providers/{pid}")
def update_provider(pid: str, body: ProviderIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    p = db.get(ServiceProvider, pid)
    if p is None:
        raise HTTPException(404, "Not found")
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    audit(db, admin, "PROVIDER_UPDATED", "provider", p.id, request, verified=p.verified)
    db.commit()
    return to_dict(p)


@router.delete("/providers/{pid}")
def delete_provider(pid: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    p = db.get(ServiceProvider, pid)
    if p is None:
        raise HTTPException(404, "Not found")
    audit(db, admin, "PROVIDER_DELETED", "provider", p.id, request, name=p.name)
    db.delete(p)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------------------- demo scenarios (demo tanks only)
class ScenarioIn(BaseModel):
    tank_id: str
    scenario: str
    minutes: int = Field(6, ge=1, le=60)


@router.get("/demo/scenarios")
def scenarios(db: Session = Depends(get_db)):
    return {"available": simulator.SCENARIOS,
            "demo_tanks": [{"id": t.id, "code": t.code, "active": simulator.active_scenario(t.id)}
                           for t in db.scalars(select(Tank).where(Tank.is_demo.is_(True)))]}


@router.post("/demo/scenarios")
def run_scenario(body: ScenarioIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    t = db.get(Tank, body.tank_id)
    if t is None or not t.is_demo:
        raise HTTPException(422, "Scenarios can only be applied to DEMO (simulated) tanks")
    if body.scenario not in simulator.SCENARIOS:
        raise HTTPException(422, "Unknown scenario")
    simulator.set_scenario(t.id, body.scenario, body.minutes)
    audit(db, admin, "DEMO_SCENARIO", "tank", t.id, request, scenario=body.scenario)
    db.commit()
    return {"ok": True, "tank": t.code, "scenario": body.scenario, "active": simulator.active_scenario(t.id)}
