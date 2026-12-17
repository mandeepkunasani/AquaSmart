from datetime import datetime, timedelta

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.access import get_tank, scope
from app.core.common import audit, to_dict, utcnow
from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, require_farmer_or_admin
from app.ml import engine as ml
from app.models import Aerator, Device, Prediction, SensorReading, Tank, User
from app.services.ingest import ingest
from app.services.thresholds import LABELS, PARAMS, UNITS, effective_control, effective_thresholds, evaluate, recommendations

router = APIRouter(prefix="/api", tags=["water quality & DO"])
RANGES = {"1h": timedelta(hours=1), "6h": timedelta(hours=6), "24h": timedelta(hours=24), "7d": timedelta(days=7),
          "30d": timedelta(days=30)}
BUCKET = {"1h": None, "6h": "5min", "24h": "15min", "7d": "1h", "30d": "6h"}


def freshness(r: SensorReading | None) -> dict:
    if r is None:
        return {"state": "no_data", "age_seconds": None, "message": "No readings received yet"}
    age = (utcnow() - r.received_at).total_seconds()
    if age > settings.STALE_AFTER_SECONDS:
        return {"state": "stale", "age_seconds": int(age),
                "message": f"STALE — last reading {int(age // 60)} min ago. Values below are NOT live."}
    return {"state": "live", "age_seconds": int(age), "message": "Live"}


def reading_dict(r: SensorReading) -> dict:
    return {"ts": r.ts.isoformat(), **{p: getattr(r, p) for p in PARAMS}, "sensor_status": r.sensor_status,
            "source": r.source, "risk_level": r.risk_level}


def series(db: Session, tank: Tank, rng: str, end: datetime | None = None) -> list[dict]:
    if rng not in RANGES:
        raise HTTPException(422, f"range must be one of {list(RANGES)}")
    end = end or utcnow()
    rows = db.scalars(select(SensorReading).where(SensorReading.tank_id == tank.id, SensorReading.ts >= end - RANGES[rng],
                                                  SensorReading.ts <= end).order_by(SensorReading.ts)).all()
    if not rows:
        return []
    bucket = BUCKET[rng]
    if bucket is None:
        return [reading_dict(r) for r in rows]
    df = pd.DataFrame([{"ts": r.ts, **{p: getattr(r, p) for p in PARAMS}, "simulated": r.source == "simulated",
                        "fault": r.sensor_status != "Normal"} for r in rows])
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    agg = df.set_index("ts").resample(bucket).agg({**{p: "mean" for p in PARAMS}, "simulated": "max", "fault": "max"}).dropna(how="all", subset=PARAMS)
    out = []
    for ts, row in agg.iterrows():
        d = {"ts": ts.isoformat(), **{p: (None if pd.isna(row[p]) else round(float(row[p]), 3)) for p in PARAMS}}
        d["source"] = "simulated" if row["simulated"] else "hardware"
        d["sensor_status"] = "Contains_Fault" if row["fault"] else "Normal"
        out.append(d)
    return out


def latest(db: Session, tank_id: str) -> SensorReading | None:
    return db.scalar(select(SensorReading).where(SensorReading.tank_id == tank_id).order_by(SensorReading.ts.desc()).limit(1))


def live_payload(db: Session, tank: Tank) -> dict:
    r = latest(db, tank.id)
    fr = freshness(r)
    th = effective_thresholds(tank)
    values = {p: getattr(r, p) for p in PARAMS} if r else {}
    ev = evaluate(tank, {k: v for k, v in values.items() if v is not None}, r.sensor_status if r else "Disconnected")
    if fr["state"] != "live":
        ev["risk_level"] = "Warning" if ev["risk_level"] == "Normal" else ev["risk_level"]
    params = [{"parameter": p, "label": LABELS[p], "unit": UNITS[p], "value": values.get(p),
               "status": ev["per_parameter"].get(p), "thresholds": th.get(p)} for p in PARAMS if p in th or values.get(p) is not None]
    pred = db.scalar(select(Prediction).where(Prediction.tank_id == tank.id).order_by(Prediction.created_at.desc()).limit(1))
    aer = [{"id": a.id, "code": a.code, "name": a.name, "state": a.state, "mode": a.mode, "trigger": a.trigger, "fault": a.fault}
           for a in db.scalars(select(Aerator).where(Aerator.tank_id == tank.id))]
    devs = [{"id": d.id, "device_uid": d.device_uid, "status": d.status, "type": d.device_type,
             "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None}
            for d in db.scalars(select(Device).where(Device.tank_id == tank.id))]
    return {"tank": {"id": tank.id, "code": tank.code, "name": tank.name, "species": tank.species_name, "group": tank.profile.group,
                     "farm_code": tank.farm.code},
            "freshness": fr, "reading": reading_dict(r) if r else None, "data_source": r.source if r else None,
            "risk_level": ev["risk_level"], "contributing": ev["contributing"], "parameters": params,
            "recommendations": recommendations(ev["contributing"], ev["do_visible"] and fr["state"] == "live"),
            "control": effective_control(tank), "aerators": aer, "devices": devs,
            "prediction": to_dict(pred) if pred and (utcnow() - pred.created_at) < timedelta(minutes=30) else None}


@router.get("/tanks/{tank_id}/live")
def tank_live(tank_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return live_payload(db, get_tank(db, user, tank_id))


@router.get("/tanks/{tank_id}/readings")
def tank_readings(tank_id: str, range: str = "24h", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = get_tank(db, user, tank_id)
    return {"tank_id": t.id, "range": range, "points": series(db, t, range)}


@router.get("/tanks/{tank_id}/do")
def do_dashboard(tank_id: str, range: str = "24h", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = get_tank(db, user, tank_id)
    pts = series(db, t, range)
    dos = [p["dissolved_oxygen"] for p in pts if p["dissolved_oxygen"] is not None]
    r = latest(db, t.id)
    recent = db.scalars(select(SensorReading).where(SensorReading.tank_id == t.id, SensorReading.dissolved_oxygen.isnot(None),
                                                    SensorReading.sensor_status == "Normal")
                        .order_by(SensorReading.ts.desc()).limit(200)).all()
    rate = None
    if recent:
        ref = next((x for x in recent if (recent[0].ts - x.ts) >= timedelta(minutes=14)), None)
        if ref:
            rate = round((recent[0].dissolved_oxygen - ref.dissolved_oxygen) / ((recent[0].ts - ref.ts).total_seconds() / 3600), 3)
    preds = db.scalars(select(Prediction).where(Prediction.tank_id == t.id, Prediction.created_at >= utcnow() - RANGES.get(range, timedelta(hours=24)))
                       .order_by(Prediction.created_at)).all()
    th = effective_thresholds(t)["dissolved_oxygen"]
    return {"tank_id": t.id, "freshness": freshness(r), "current": r.dissolved_oxygen if r else None,
            "sensor_status": r.sensor_status if r else None, "data_source": r.source if r else None,
            "last_updated": r.received_at.isoformat() if r else None,
            "min": min(dos) if dos else None, "max": max(dos) if dos else None,
            "change_rate_mg_l_per_h": rate, "thresholds": th, "control": effective_control(t),
            "profile": {"name": t.profile.name, "group": t.profile.group},
            "series": [{"ts": p["ts"], "do": p["dissolved_oxygen"], "source": p["source"], "sensor_status": p["sensor_status"]} for p in pts],
            "predictions": [{"ts": p.created_at.isoformat(), "do_15": p.do_15, "do_30": p.do_30, "do_60": p.do_60,
                             "risk_level": p.risk_level, "risk_confidence": p.risk_confidence} for p in preds],
            "model_status": ml.model_status(db)}


@router.get("/water-quality/overview")
def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tanks = db.scalars(scope(select(Tank).where(Tank.status == "active").order_by(Tank.code), Tank.farm_id, db, user)).all()
    return [live_payload(db, t) for t in tanks]


@router.get("/water-quality/compare")
def compare(tank_ids: str, parameter: str = "dissolved_oxygen", range: str = "24h",
            user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if parameter not in PARAMS:
        raise HTTPException(422, "Unknown parameter")
    out = []
    for tid in tank_ids.split(",")[:8]:
        t = get_tank(db, user, tid)
        pts = series(db, t, range)
        vals = [p[parameter] for p in pts if p[parameter] is not None]
        out.append({"tank_id": t.id, "code": t.code, "name": t.name, "farm_code": t.farm.code,
                    "points": [{"ts": p["ts"], "value": p[parameter]} for p in pts],
                    "stats": {"min": min(vals) if vals else None, "max": max(vals) if vals else None,
                              "mean": round(sum(vals) / len(vals), 3) if vals else None}})
    return {"parameter": parameter, "unit": UNITS[parameter], "range": range, "tanks": out}


@router.get("/water-quality/anomalies")
def anomalies(range: str = "7d", tank_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = scope(select(SensorReading, Tank).join(Tank, Tank.id == SensorReading.tank_id), Tank.farm_id, db, user) \
        .where(SensorReading.ts >= utcnow() - RANGES.get(range, timedelta(days=7))) \
        .where((SensorReading.risk_level.in_(("High_Risk", "Critical"))) | (SensorReading.sensor_status != "Normal"))
    if tank_id:
        stmt = stmt.where(SensorReading.tank_id == tank_id)
    rows = db.execute(stmt.order_by(SensorReading.ts.desc()).limit(500)).all()
    return [{"tank_code": t.code, "tank_id": t.id, **reading_dict(r)} for r, t in rows]


class ManualReading(BaseModel):
    ts: datetime | None = None
    values: dict[str, float | None]
    note: str = Field("", max_length=300)


@router.post("/tanks/{tank_id}/readings/manual", status_code=201)
def manual(tank_id: str, body: ManualReading, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    """Handheld meter / test-kit reading entered by the farmer (source='manual')."""
    t = get_tank(db, user, tank_id, write=True)
    res = ingest(db, t, body.values, body.ts or utcnow(), None, source="manual")
    audit(db, user, "MANUAL_READING", "tank", t.id, request, note=body.note)
    db.commit()
    return res


@router.get("/tanks/{tank_id}/predictions")
def predictions(tank_id: str, limit: int = Query(100, le=1000), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = get_tank(db, user, tank_id)
    return [to_dict(p) for p in db.scalars(select(Prediction).where(Prediction.tank_id == t.id).order_by(Prediction.created_at.desc()).limit(limit))]


@router.get("/ml/status")
def ml_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Which AI models are actually deployed. Unavailable models are reported as unavailable."""
    st = ml.model_status(db)
    for task, s in st.items():
        if s["available"]:
            from app.models import MLModelVersion
            mv = db.get(MLModelVersion, s["version_id"])
            m = mv.metrics or {}
            s["metrics_summary"] = ({f"MAE {h} min": m.get(f"h{h}", {}).get("mae") for h in (15, 30, 60)} if task == "do_forecast"
                                    else {"macro_F1": m.get("macro_f1")})
    return st
