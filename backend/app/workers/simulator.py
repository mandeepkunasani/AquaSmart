"""DEMO MODE simulator for tanks flagged is_demo. Every reading it writes has source='simulated'
and the UI labels it SIMULATED. It closes the loop with the (simulated) aerators in the database,
so the automation engine is exercised end to end. It never touches non-demo tanks."""
from __future__ import annotations

import math
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.common import utcnow
from app.core.config import settings
from app.models import Aerator, Device, SensorReading, Tank
from app.services.ingest import ingest

IST = timezone(timedelta(hours=5, minutes=30))
SPEED = float(__import__("os").getenv("AQUASMART_SIM_SPEED", "10"))   # simulated minutes per real minute (demo only)
_state: dict[str, dict] = {}
_scenarios: dict[str, dict] = {}  # tank_id -> {"kind":..., "until": datetime}

SCENARIOS = {
    "do_crash": "Sudden oxygen demand (e.g. plankton die-off) — DO falls quickly",
    "sensor_disconnect": "DO probe / controller stops reporting for ~3 minutes",
    "aerator_fault": "Aerator motor trips: commanded ON but adds no oxygen",
    "high_ammonia": "Ammonia rises (overfeeding)",
    "reset": "Clear scenarios",
}


def set_scenario(tank_id: str, kind: str, minutes: int = 6):
    if kind == "reset":
        _scenarios.pop(tank_id, None)
        _state.pop(tank_id, None)
        return
    _scenarios[tank_id] = {"kind": kind, "until": utcnow() + timedelta(minutes=minutes)}


def active_scenario(tank_id: str) -> dict | None:
    s = _scenarios.get(tank_id)
    if s and s["until"] > utcnow():
        return {"kind": s["kind"], "until": s["until"].isoformat()}
    return None


def _do_sat(t, s):
    return (14.652 - 0.41022 * t + 0.007991 * t * t - 0.000077774 * t ** 3) * (1 - 0.0057 * s)


def _init(db: Session, tank: Tank) -> dict:
    last = db.scalar(select(SensorReading).where(SensorReading.tank_id == tank.id, SensorReading.dissolved_oxygen.isnot(None))
                     .order_by(SensorReading.ts.desc()).limit(1))
    shrimp = tank.profile.group == "Shrimp"
    return {"do": (last.dissolved_oxygen if last else 6.5), "temp": (last.temperature if last and last.temperature else 29.0),
            "sal": (last.salinity if last and last.salinity is not None else (18.0 if shrimp else 0.3)),
            "tan": (last.ammonia if last and last.ammonia is not None else 0.3), "no2": (last.nitrite if last and last.nitrite else 0.15),
            "level": (last.water_level if last and last.water_level else tank.depth_m * 95), "plankton": 1.0, "shrimp": shrimp}


def tick(db: Session, now: datetime | None = None):
    now = now or utcnow()
    dt_h = settings.SIM_TICK_SECONDS * SPEED / 3600
    for tank in db.scalars(select(Tank).where(Tank.is_demo.is_(True), Tank.status == "active")):
        st = _state.get(tank.id) or _init(db, tank)
        _state[tank.id] = st
        sc = active_scenario(tank.id)
        kind = sc["kind"] if sc else None
        local = now.astimezone(IST)
        hour = local.hour + local.minute / 60
        light = max(0.0, math.sin(math.pi * (hour - 6) / 12)) if 6 <= hour <= 18 else 0.0
        air = 29.5 + 4.0 * math.sin(math.pi * (hour - 8) / 12) if 8 <= hour <= 20 else 27.0
        st["temp"] += 0.08 * (air - st["temp"]) * dt_h * 4 + random.gauss(0, 0.02)
        sat = _do_sat(st["temp"], st["sal"])
        q10 = 1.07 ** (st["temp"] - 28)
        aerators = list(db.scalars(select(Aerator).where(Aerator.tank_id == tank.id)))
        on = [a for a in aerators if a.state == "on"]
        working = [a for a in on if kind != "aerator_fault"]
        if kind == "aerator_fault":
            for a in on:
                a.fault = "motor_trip (simulated scenario)"
        else:
            for a in aerators:
                if a.fault and a.fault.endswith("(simulated scenario)"):
                    a.fault = None
        vol_m3 = tank.length_m * tank.width_m * (st["level"] / 100)
        transfer = sum((2200 if st["shrimp"] else 1300) / vol_m3 * max(sat - st["do"], 0) / sat * 0.85 for _ in working)
        demand = 0.9 * q10 + (0.25 if st["shrimp"] else 0.0)
        demand += 9.0 if kind == "do_crash" else (3.0 if kind == "aerator_fault" else 0.0)
        photo = 2.2 * light * st["plankton"]
        reaer = 0.04 * (sat - st["do"])
        st["do"] = max(0.3, min(1.8 * sat, st["do"] + dt_h * (photo - demand + reaer + transfer) + random.gauss(0, 0.02)))
        st["tan"] = max(0.02, st["tan"] + dt_h * ((0.9 if kind == "high_ammonia" else 0.05) - 0.12 * st["tan"]) + random.gauss(0, 0.003))
        st["no2"] = max(0.01, st["no2"] + dt_h * (0.03 * st["tan"] - 0.05 * st["no2"]))
        st["level"] = max(10, st["level"] - dt_h * 0.02)
        ph = (7.95 if st["shrimp"] else 7.35) + 0.13 * (st["do"] - 0.85 * sat) + random.gauss(0, 0.01)
        turb = 22 + 6 * light + (4 if on else 0) + random.gauss(0, 0.6)
        values = {"dissolved_oxygen": round(st["do"] + random.gauss(0, 0.03), 2), "temperature": round(st["temp"], 2),
                  "ph": round(ph, 2), "turbidity": round(turb, 1), "salinity": round(st["sal"] + random.gauss(0, 0.03), 2),
                  "ammonia": round(st["tan"], 3), "nitrite": round(st["no2"], 3), "water_level": round(st["level"], 1)}
        dev = db.scalar(select(Device).where(Device.tank_id == tank.id, Device.is_simulated.is_(True),
                                             Device.device_type == "esp32_controller"))
        if kind == "sensor_disconnect":
            if dev:
                dev.status = "offline"      # no reading, no heartbeat: staleness logic will kick in
            from app.services import aerator_control
            aerator_control.run_for_tank(db, tank, None, now)
            continue
        ingest(db, tank, values, now, dev, source="simulated")
        for d in db.scalars(select(Device).where(Device.tank_id == tank.id, Device.is_simulated.is_(True), Device.is_active.is_(True))):
            if d.device_type != "esp32_cam":
                d.last_seen_at, d.status = now, "online"
