"""Sensor-reading ingestion pipeline (REST, MQTT and the demo simulator all go through here).

validate -> store -> risk evaluation -> alerts -> ML prediction (throttled) -> aerator automation
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.common import utcnow
from app.ml import engine as ml
from app.models import Aerator, Device, Prediction, SensorReading, Tank
from app.services import aerator_control
from app.services.notify import raise_alert, resolve_alerts
from app.services.thresholds import LABELS, PHYSICAL, PARAMS, RISK, UNITS, evaluate, recommendations

SEV_TO_ALERT = {"Warning": "warning", "High_Risk": "high", "Critical": "critical"}
CATEGORY = {"dissolved_oxygen": "low_do", "ph": "ph", "temperature": "temperature", "ammonia": "ammonia",
            "nitrite": "nitrite", "turbidity": "turbidity", "salinity": "salinity", "water_level": "water_level"}
PREDICT_EVERY = timedelta(minutes=5)


def ingest(db: Session, tank: Tank, values: dict, ts: datetime | None = None, device: Device | None = None,
           source: str = "hardware", sensor_status: str = "Normal", run_automation: bool = True) -> dict:
    now = utcnow()
    ts = ts or now
    clean, flagged = {}, []
    for p in PARAMS:
        v = values.get(p)
        if v is None:
            continue
        v = float(v)
        lo, hi = PHYSICAL[p]
        if not (lo <= v <= hi):
            flagged.append(p)          # physically impossible => sensor fault, never treated as water quality
            continue
        clean[p] = v
    if flagged and sensor_status == "Normal":
        sensor_status = "Outlier"
    if "dissolved_oxygen" not in clean and sensor_status == "Normal" and values:
        sensor_status = "Missing_Data"

    ev = evaluate(tank, clean, sensor_status)
    r = SensorReading(tank_id=tank.id, device_id=device.id if device else None, ts=ts, received_at=now,
                      sensor_status=sensor_status, source=source, risk_level=ev["risk_level"], **clean)
    db.add(r)
    db.flush()
    if device:
        device.last_seen_at, device.status = now, "online"
        device.fault = None if sensor_status == "Normal" else f"Sensor status: {sensor_status}"

    farm = tank.farm
    link = f"/tanks/{tank.id}"
    # --- parameter alerts (de-duplicated; auto-resolve when back to normal)
    for p, sev in ev["per_parameter"].items():
        key = f"wq:{tank.id}:{p}"
        if sev in ("High_Risk", "Critical") or (p == "dissolved_oxygen" and sev == "Warning"):
            cat = "critical_do" if (p == "dissolved_oxygen" and sev == "Critical") else CATEGORY.get(p, p)
            raise_alert(db, farm.id, tank.id, cat, SEV_TO_ALERT[sev], f"{LABELS[p]} {sev.replace('_', ' ')} — {tank.name}",
                        f"{LABELS[p]} is {clean[p]} {UNITS[p]} in {tank.code} ({source} data).", key, link)
        elif sev == "Normal":
            resolve_alerts(db, key)
    if sensor_status != "Normal":
        raise_alert(db, farm.id, tank.id, "sensor_fault", "high", f"Sensor problem in {tank.name}",
                    f"Sensor status '{sensor_status}'" + (f" (impossible values: {', '.join(flagged)})" if flagged else "")
                    + ". Readings are excluded from risk evaluation.", f"sensor:{tank.id}", link)
    else:
        resolve_alerts(db, f"sensor:{tank.id}")

    # --- ML prediction (throttled; only if models are deployed)
    readings = list(db.scalars(select(SensorReading).where(SensorReading.tank_id == tank.id, SensorReading.ts >= ts - timedelta(hours=2, minutes=15))
                               .order_by(SensorReading.ts.desc()).limit(500)))
    aer_on = any(a.state == "on" for a in db.scalars(select(Aerator).where(Aerator.tank_id == tank.id)))
    last_pred = db.scalar(select(Prediction).where(Prediction.tank_id == tank.id).order_by(Prediction.created_at.desc()).limit(1))
    pred = None
    if sensor_status == "Normal" and (last_pred is None or now - last_pred.created_at >= PREDICT_EVERY):
        pred = ml.predict_for_tank(db, tank, readings, aer_on)
        ml.store_prediction(db, tank, r, pred, ev["contributing"], recommendations(ev["contributing"], ev["do_visible"]))
        if pred.get("risk") and RISK.index(pred["risk"]["level"]) >= 2 and RISK.index(ev["risk_level"]) < 2:
            raise_alert(db, farm.id, tank.id, "predicted_risk", "warning", f"Predicted risk: {pred['risk']['level']} — {tank.name}",
                        f"The pond-risk model estimates {pred['risk']['level']} (confidence {pred['risk']['confidence']:.0%}). "
                        "Inspect the pond; this is a model estimate, not a measurement.", f"pred:{tank.id}", link)
    ml_do30 = ((pred or {}).get("do_forecast") or {}).get(30)
    if ml_do30 is None and last_pred is not None and now - last_pred.created_at < PREDICT_EVERY * 2:
        ml_do30 = last_pred.do_30

    actions = aerator_control.run_for_tank(db, tank, ml_do30, now) if run_automation else []
    return {"reading_id": r.id, "risk_level": ev["risk_level"], "sensor_status": sensor_status,
            "flagged": flagged, "aerator_actions": actions}
