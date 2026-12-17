from datetime import date, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import get_farm, get_tank, scope
from app.core.common import audit, save_image, to_dict, utcnow
from app.core.database import get_db
from app.core.security import get_current_user, require_farmer_or_admin
from app.models import Aerator, Camera, Device, Farm, Role, SensorReading, SpeciesProfile, Tank, User

router = APIRouter(prefix="/api", tags=["farms & tanks"])


class FarmIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    address: str = ""
    state: str = ""
    district: str = ""
    village: str = ""
    acreage: float = Field(0, ge=0, le=100000)
    num_ponds: int = Field(0, ge=0, le=10000)
    species_cultivated: str = ""
    owner_id: str | None = None          # admin only


class LocationIn(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(None, ge=0, le=100000)
    captured_at: datetime | None = None
    method: str = Field("gps", pattern="^(gps|map|manual)$")


class TankIn(BaseModel):
    farm_id: str
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(min_length=2, max_length=200)
    species_profile_id: str
    species_name: str | None = None
    length_m: float = Field(gt=0, le=10000)
    width_m: float = Field(gt=0, le=10000)
    depth_m: float = Field(gt=0, le=20)
    stocking_date: date | None = None
    stocking_quantity: int = Field(0, ge=0)
    current_population: int | None = Field(None, ge=0)
    avg_weight_g: float | None = Field(None, ge=0)
    status: str = Field("active", pattern="^(active|fallow|harvested)$")
    threshold_overrides: dict = {}


def farm_out(db: Session, f: Farm, user: User, include_location: bool = True) -> dict:
    d = to_dict(f, extra={"owner_name": f.owner.full_name, "tank_count": len(f.tanks)})
    if not include_location:
        for k in ("latitude", "longitude", "gps_accuracy_m", "address"):
            d[k] = None
    return d


def tank_out(db: Session, t: Tank) -> dict:
    last = db.scalar(select(SensorReading).where(SensorReading.tank_id == t.id).order_by(SensorReading.ts.desc()).limit(1))
    age = (date.today() - t.stocking_date).days if t.stocking_date else None
    return to_dict(t, extra={
        "farm_code": t.farm.code, "farm_name": t.farm.name, "species_group": t.profile.group, "profile_name": t.profile.name,
        "area_m2": round(t.length_m * t.width_m, 2), "volume_m3": round(t.length_m * t.width_m * t.depth_m, 2),
        "culture_age_days": age, "risk_level": last.risk_level if last else None,
        "last_reading_at": last.received_at.isoformat() if last else None,
        "sensor_count": db.scalar(select(func.count()).select_from(Device).where(Device.tank_id == t.id)),
        "aerator_count": db.scalar(select(func.count()).select_from(Aerator).where(Aerator.tank_id == t.id)),
        "camera_count": db.scalar(select(func.count()).select_from(Camera).where(Camera.tank_id == t.id)),
    })


# ------------------------------------------------------------------------------- farms
@router.get("/farms")
def list_farms(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farms = db.scalars(scope(select(Farm).order_by(Farm.created_at), Farm.id, db, user)).all()
    # Technicians see the location only when the farmer chose to share it on a request (handled in service requests).
    return [farm_out(db, f, user, include_location=user.role != Role.TECHNICIAN) for f in farms]


@router.post("/farms", status_code=201)
def create_farm(body: FarmIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    owner_id = user.id
    if user.role == Role.SUPER_ADMIN:
        if not body.owner_id or not (o := db.get(User, body.owner_id)) or o.role != Role.FARMER:
            raise HTTPException(422, "Admin must provide owner_id of a farmer account")
        owner_id = o.id
    n = (db.scalar(select(func.count()).select_from(Farm)) or 0) + 1
    while db.scalar(select(Farm).where(Farm.code == f"FARM-{n:05d}")):
        n += 1
    f = Farm(code=f"FARM-{n:05d}", owner_id=owner_id, **body.model_dump(exclude={"owner_id"}))
    db.add(f)
    db.flush()
    audit(db, user, "FARM_CREATED", "farm", f.id, request, code=f.code)
    db.commit()
    return farm_out(db, f, user)


@router.get("/farms/{farm_id}")
def get_one(farm_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    f = get_farm(db, user, farm_id)
    return farm_out(db, f, user, include_location=user.role != Role.TECHNICIAN)


@router.patch("/farms/{farm_id}")
def update_farm(farm_id: str, body: FarmIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    f = get_farm(db, user, farm_id, write=True)
    for k, v in body.model_dump(exclude={"owner_id"}).items():
        setattr(f, k, v)
    audit(db, user, "FARM_UPDATED", "farm", f.id, request)
    db.commit()
    return farm_out(db, f, user)


@router.put("/farms/{farm_id}/location")
def set_location(farm_id: str, body: LocationIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    """Location comes from the browser Geolocation API (with permission) or from a map click."""
    f = get_farm(db, user, farm_id, write=True)
    f.latitude, f.longitude, f.gps_accuracy_m = body.latitude, body.longitude, body.accuracy_m
    f.location_captured_at, f.location_method = body.captured_at or utcnow(), body.method
    audit(db, user, "FARM_LOCATION_SET", "farm", f.id, request, method=body.method, accuracy_m=body.accuracy_m)
    db.commit()
    return farm_out(db, f, user)


@router.delete("/farms/{farm_id}/location")
def clear_location(farm_id: str, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    f = get_farm(db, user, farm_id, write=True)
    f.latitude = f.longitude = f.gps_accuracy_m = f.location_captured_at = f.location_method = None
    db.commit()
    return {"ok": True}


@router.post("/farms/{farm_id}/photos")
async def add_photo(farm_id: str, file: UploadFile = File(...), user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    f = get_farm(db, user, farm_id, write=True)
    if len(f.photos or []) >= 20:
        raise HTTPException(422, "Maximum 20 photos per farm")
    f.photos = [*(f.photos or []), await save_image(file, f"farm/{f.id}/photos")]
    db.commit()
    return farm_out(db, f, user)


@router.delete("/farms/{farm_id}")
def delete_farm(farm_id: str, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    f = get_farm(db, user, farm_id, write=True)
    audit(db, user, "FARM_DELETED", "farm", f.id, request, code=f.code)
    db.delete(f)
    db.commit()
    return {"ok": True}


@router.get("/farms/{farm_id}/dashboard")
def farm_dashboard(farm_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    f = get_farm(db, user, farm_id)
    return {"farm": farm_out(db, f, user, include_location=user.role != Role.TECHNICIAN), "tanks": [tank_out(db, t) for t in f.tanks]}


# ------------------------------------------------------------------------------- species profiles (read for everyone)
@router.get("/species-profiles")
def profiles(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [to_dict(p) for p in db.scalars(select(SpeciesProfile).order_by(SpeciesProfile.group, SpeciesProfile.name))]


# ------------------------------------------------------------------------------- tanks
@router.get("/tanks")
def list_tanks(farm_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = scope(select(Tank).order_by(Tank.created_at), Tank.farm_id, db, user)
    if farm_id:
        stmt = stmt.where(Tank.farm_id == farm_id)
    return [tank_out(db, t) for t in db.scalars(stmt)]


def _apply_tank(db, t: Tank, body: TankIn):
    p = db.get(SpeciesProfile, body.species_profile_id)
    if p is None:
        raise HTTPException(422, "Unknown species profile")
    data = body.model_dump(exclude={"farm_id"})
    data["species_name"] = body.species_name or p.name
    if body.current_population is None:
        data["current_population"] = body.stocking_quantity if not t.id else t.current_population
    for k, v in data.items():
        setattr(t, k, v)


@router.post("/tanks", status_code=201)
def create_tank(body: TankIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    farm = get_farm(db, user, body.farm_id, write=True)
    if db.scalar(select(Tank).where(Tank.farm_id == farm.id, Tank.code == body.code)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Tank code already used in this farm")
    t = Tank(farm_id=farm.id)
    _apply_tank(db, t, body)
    db.add(t)
    db.flush()
    audit(db, user, "TANK_CREATED", "tank", t.id, request, code=t.code)
    db.commit()
    return tank_out(db, t)


@router.get("/tanks/{tank_id}")
def get_tank_one(tank_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return tank_out(db, get_tank(db, user, tank_id))


@router.patch("/tanks/{tank_id}")
def update_tank(tank_id: str, body: TankIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    t = get_tank(db, user, tank_id, write=True)
    if body.farm_id != t.farm_id:
        raise HTTPException(422, "Moving a tank between farms is not supported")
    _apply_tank(db, t, body)
    audit(db, user, "TANK_UPDATED", "tank", t.id, request)
    db.commit()
    return tank_out(db, t)


@router.delete("/tanks/{tank_id}")
def delete_tank(tank_id: str, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    t = get_tank(db, user, tank_id, write=True)
    audit(db, user, "TANK_DELETED", "tank", t.id, request, code=t.code)
    db.delete(t)
    db.commit()
    return {"ok": True}
