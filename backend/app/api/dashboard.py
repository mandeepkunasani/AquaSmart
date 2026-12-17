from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import scope
from app.core.common import to_dict, utcnow
from app.core.database import get_db
from app.core.security import get_current_user
from app.ml import engine as ml
from app.models import Aerator, Alert, Camera, Device, Farm, Prediction, Tank, User
from app.api.readings import live_payload

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    farms = db.scalars(scope(select(Farm), Farm.id, db, user)).all()
    tanks = db.scalars(scope(select(Tank).where(Tank.status == "active").order_by(Tank.code), Tank.farm_id, db, user)).all()
    live = [live_payload(db, t) for t in tanks]
    counts = {"Normal": 0, "Warning": 0, "High_Risk": 0, "Critical": 0}
    for l in live:
        counts[l["risk_level"]] = counts.get(l["risk_level"], 0) + 1
    devs = db.scalars(scope(select(Device).where(Device.is_active.is_(True)), Device.farm_id, db, user)).all()
    aers = db.scalars(scope(select(Aerator), Aerator.farm_id, db, user)).all()
    cams = db.scalars(scope(select(Camera), Camera.farm_id, db, user)).all()
    alerts = db.scalars(scope(select(Alert).where(Alert.status != "resolved").order_by(Alert.updated_at.desc()), Alert.farm_id, db, user).limit(8)).all()
    preds = []
    for t in tanks:
        p = db.scalar(select(Prediction).where(Prediction.tank_id == t.id).order_by(Prediction.created_at.desc()).limit(1))
        if p and utcnow() - p.created_at < timedelta(minutes=30):
            preds.append({"tank_code": t.code, "tank_id": t.id, **to_dict(p)})
    return {
        "totals": {"farms": len(farms), "acreage": round(sum(f.acreage for f in farms), 2), "tanks": len(tanks),
                   "healthy_tanks": counts["Normal"], "warning_tanks": counts["Warning"],
                   "high_risk_tanks": counts["High_Risk"], "critical_tanks": counts["Critical"],
                   "devices_online": sum(d.status == "online" for d in devs), "devices_offline": sum(d.status != "online" for d in devs),
                   "aerators_active": sum(a.state == "on" for a in aers), "aerators_total": len(aers),
                   "cameras_online": sum(c.status == "online" for c in cams), "cameras_total": len(cams),
                   "open_alerts": len(alerts)},
        "tanks": live,
        "alerts": [to_dict(a) for a in alerts],
        "predictions": preds,
        "model_status": ml.model_status(db),
        "any_simulated": any((l["data_source"] == "simulated") for l in live),
    }
