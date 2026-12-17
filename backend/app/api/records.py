from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.access import get_tank, scope
from app.core.common import audit, to_dict, utcnow
from app.core.database import get_db
from app.core.security import get_current_user, require_farmer_or_admin
from app.models import FeedingRecord, MortalityRecord, Tank, User

router = APIRouter(prefix="/api", tags=["feeding & mortality"])


class FeedingIn(BaseModel):
    tank_id: str
    fed_at: datetime
    feed_type: str = Field("", max_length=100)
    brand: str = Field("", max_length=100)
    quantity_g: float = Field(gt=0, le=1e7)
    response: str = Field("good", pattern="^(good|moderate|poor)$")
    wastage_g: float = Field(0, ge=0)
    notes: str = Field("", max_length=1000)


class MortalityIn(BaseModel):
    tank_id: str
    recorded_at: datetime
    count: int = Field(gt=0, le=10_000_000)
    suspected_cause: str = Field("", max_length=200)
    notes: str = Field("", max_length=1000)


def _list(db, user, model, ts_col, tank_id, days):
    stmt = scope(select(model, Tank).join(Tank, Tank.id == model.tank_id), Tank.farm_id, db, user) \
        .where(ts_col >= utcnow() - timedelta(days=days)).order_by(ts_col.desc())
    if tank_id:
        stmt = stmt.where(model.tank_id == tank_id)
    return [to_dict(r, extra={"tank_code": t.code, "tank_name": t.name}) for r, t in db.execute(stmt.limit(2000)).all()]


@router.get("/feeding")
def feeding(tank_id: str | None = None, days: int = Query(30, le=365), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _list(db, user, FeedingRecord, FeedingRecord.fed_at, tank_id, days)


@router.post("/feeding", status_code=201)
def add_feeding(body: FeedingIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    t = get_tank(db, user, body.tank_id, write=True)
    if body.wastage_g > body.quantity_g:
        raise HTTPException(422, "Wastage cannot exceed quantity")
    r = FeedingRecord(**body.model_dump(), recorded_by=user.id)
    db.add(r)
    audit(db, user, "FEEDING_RECORDED", "tank", t.id, request, quantity_g=body.quantity_g)
    db.commit()
    return to_dict(r)


@router.delete("/feeding/{rid}")
def del_feeding(rid: str, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    r = db.get(FeedingRecord, rid)
    if r is None:
        raise HTTPException(404, "Not found")
    get_tank(db, user, r.tank_id, write=True)
    db.delete(r)
    db.commit()
    return {"ok": True}


@router.get("/feeding/summary")
def feeding_summary(tank_id: str, days: int = Query(14, le=365), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = get_tank(db, user, tank_id)
    rows = db.scalars(select(FeedingRecord).where(FeedingRecord.tank_id == t.id, FeedingRecord.fed_at >= utcnow() - timedelta(days=days)))
    daily: dict = {}
    for r in rows:
        k = r.fed_at.date().isoformat()
        d = daily.setdefault(k, {"date": k, "quantity_g": 0.0, "wastage_g": 0.0, "feedings": 0})
        d["quantity_g"] += r.quantity_g
        d["wastage_g"] += r.wastage_g
        d["feedings"] += 1
    for d in daily.values():
        d["estimated_consumption_g"] = round(d["quantity_g"] - d["wastage_g"], 1)
    return sorted(daily.values(), key=lambda x: x["date"])


@router.get("/mortality")
def mortality(tank_id: str | None = None, days: int = Query(30, le=365), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _list(db, user, MortalityRecord, MortalityRecord.recorded_at, tank_id, days)


@router.post("/mortality", status_code=201)
def add_mortality(body: MortalityIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    t = get_tank(db, user, body.tank_id, write=True)
    if body.count > t.current_population:
        raise HTTPException(422, f"Count exceeds current population estimate ({t.current_population})")
    r = MortalityRecord(**body.model_dump(), recorded_by=user.id)
    t.current_population -= body.count
    db.add(r)
    audit(db, user, "MORTALITY_RECORDED", "tank", t.id, request, count=body.count)
    db.commit()
    return to_dict(r)


@router.delete("/mortality/{rid}")
def del_mortality(rid: str, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    r = db.get(MortalityRecord, rid)
    if r is None:
        raise HTTPException(404, "Not found")
    t = get_tank(db, user, r.tank_id, write=True)
    t.current_population += r.count
    db.delete(r)
    db.commit()
    return {"ok": True}
