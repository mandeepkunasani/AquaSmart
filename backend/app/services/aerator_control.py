"""Server-side aerator automation.

SAFETY ARCHITECTURE
- The ESP32 controller firmware (firmware/aquasmart_node) runs the SAME rule set locally,
  so essential aeration continues when Wi-Fi, MQTT or this server is down.
- This server engine adds coordination, ML-predictive starts, schedules, notifications and logging.
- The ML forecast can only ADD a predictive start. It can never switch an aerator OFF or
  veto a rule-based start. ML is never the only safety mechanism.

Decision order (first match wins), evaluated for aerators in auto/scheduled mode:
  1. DO data stale / missing / faulty      -> ON  (sensor_fallback, fail-safe)
  2. DO < critical                          -> ON  (emergency)
  3. DO < ON threshold                      -> ON  (auto_do)
  4. DO < predictive threshold & falling    -> ON  (predictive_trend)
  5. ML forecast (30 min) < ON threshold    -> ON  (predictive_ml)        [only if model deployed]
  6. inside a schedule window               -> ON  (scheduled)
  otherwise OFF, subject to: minimum runtime, minimum off-time, OFF only when DO >= OFF threshold,
  maximum runtime protection (rest only if DO is safely above critical).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.common import utcnow
from app.core.config import settings
from app.models import Aerator, AeratorCommand, AeratorLog, Device, SensorReading, Tank
from app.services.notify import notify, raise_alert, resolve_alerts
from app.services.thresholds import effective_control

log = logging.getLogger("aquasmart.aerator")
IST = timezone(timedelta(hours=5, minutes=30))
ON_TRIGGERS = ("sensor_fallback", "emergency", "auto_do", "predictive_trend", "predictive_ml", "scheduled")
mqtt_publish = None          # set by workers.mqtt_bridge when MQTT is enabled


def in_schedule(a: Aerator, at: datetime) -> bool:
    t = at.astimezone(IST).strftime("%H:%M")
    for w in a.schedule or []:
        s, e = w.get("start", ""), w.get("end", "")
        if s and e and ((s <= t < e) if s <= e else (t >= s or t < e)):
            return True
    return False


def _minutes(since: datetime | None, at: datetime) -> float:
    return (at - since).total_seconds() / 60 if since else 1e9


def _accumulate(a: Aerator, at: datetime):
    """Add runtime/energy of the running session up to `at`; rolls the session start forward."""
    if a.state == "on" and a.session_started_at and not a.fault:
        mins = max(0.0, (at - a.session_started_at).total_seconds() / 60)
        a.total_runtime_min += mins
        a.energy_wh += a.power_w * mins / 60
        return mins
    return 0.0


def send_command(db: Session, a: Aerator, command: str, trigger: str, actor_id: str | None = None,
                 do_value: float | None = None, at: datetime | None = None) -> AeratorCommand:
    at = at or utcnow()
    cmd = AeratorCommand(aerator_id=a.id, command=command, trigger=trigger, issued_by=actor_id, issued_at=at)
    db.add(cmd)
    db.flush()
    a.last_command, a.last_command_at = command, at
    dev = db.get(Device, a.controller_device_id) if a.controller_device_id else None
    if a.is_simulated or dev is None or dev.is_simulated:
        # Simulated / unattached aerator: acknowledged immediately, clearly labelled as simulated in the log.
        apply_ack(db, a, cmd, at, do_value, simulated=True)
    elif mqtt_publish is not None:
        mqtt_publish(f"aquasmart/{dev.device_uid}/cmd",
                     json.dumps({"command_id": cmd.id, "aerator": a.code, "action": command, "trigger": trigger}))
    else:
        log.info("REST-polled command queued for %s: %s", dev.device_uid, command)   # device fetches via /api/device/commands
    return cmd


def apply_ack(db: Session, a: Aerator, cmd: AeratorCommand, at: datetime, do_value: float | None = None,
              simulated: bool = False, reported_state: str | None = None):
    cmd.status, cmd.acked_at = "acked", at
    a.last_ack_at = a.last_comm_at = at
    a.connection_status = "simulated" if simulated else "online"
    new_state = reported_state or cmd.command
    if new_state == "on" and a.state != "on":
        a.state, a.session_started_at, a.trigger = "on", at, cmd.trigger
        db.add(AeratorLog(aerator_id=a.id, ts=at, event="ON", trigger=cmd.trigger, do_value=do_value, actor_id=cmd.issued_by,
                          detail="simulated acknowledgement" if simulated else "acknowledged by controller"))
    elif new_state == "off" and a.state != "off":
        mins = _accumulate(a, at)
        db.add(AeratorLog(aerator_id=a.id, ts=at, event="OFF", trigger=cmd.trigger, do_value=do_value, runtime_min=round(mins, 1),
                          energy_wh=round(a.power_w * mins / 60, 1), actor_id=cmd.issued_by,
                          detail="simulated acknowledgement" if simulated else "acknowledged by controller"))
        a.state, a.session_started_at, a.last_off_at, a.trigger = "off", None, at, None


def _latest(db: Session, tank: Tank, n: int = 12) -> list[SensorReading]:
    return list(db.scalars(select(SensorReading).where(SensorReading.tank_id == tank.id)
                           .order_by(SensorReading.ts.desc()).limit(n)))


def _value_at(readings: list[SensorReading], target: datetime, tol_min: float = 8) -> float | None:
    best = None
    for r in readings:
        d = abs((r.ts - target).total_seconds()) / 60
        if d <= tol_min and r.dissolved_oxygen is not None and r.sensor_status == "Normal" and (best is None or d < best[0]):
            best = (d, r.dissolved_oxygen)
    return best[1] if best else None


def decide(tank: Tank, a: Aerator, readings: list[SensorReading], ml_do30: float | None, at: datetime) -> tuple[bool, str, float | None]:
    c = effective_control(tank)
    latest = readings[0] if readings else None
    stale = latest is None or (at - latest.received_at).total_seconds() > settings.STALE_AFTER_SECONDS
    do = None if (stale or latest.sensor_status != "Normal") else latest.dissolved_oxygen
    if do is None:
        return True, "sensor_fallback", None
    if do < c["critical"]:
        return True, "emergency", do
    if do < c["on"]:
        return True, "auto_do", do
    do15 = _value_at(readings, latest.ts - timedelta(minutes=15))
    do30 = _value_at(readings, latest.ts - timedelta(minutes=30))
    if a.predictive_enabled and do < c["predictive_on"] and do15 is not None and do30 is not None \
            and (do - do15) <= -0.12 and (do - do30) <= -0.3:
        return True, "predictive_trend", do
    if a.predictive_enabled and ml_do30 is not None and ml_do30 < c["on"]:
        return True, "predictive_ml", do
    if in_schedule(a, at):
        return True, "scheduled", do
    # Not wanted: but only release when DO is back above the OFF threshold.
    return (do < c["off"] and a.state == "on"), ("holding_until_recovered" if a.state == "on" else "none"), do


def run_for_tank(db: Session, tank: Tank, ml_do30: float | None = None, at: datetime | None = None) -> list[dict]:
    at = at or utcnow()
    readings = _latest(db, tank)
    actions = []
    for a in db.scalars(select(Aerator).where(Aerator.tank_id == tank.id)):
        if a.mode == "manual":
            continue
        want, trigger, do = decide(tank, a, readings, ml_do30, at)
        c = effective_control(tank)
        if a.state == "on":
            run_min = _minutes(a.session_started_at, at)
            if a.trigger == "manual_emergency":
                continue
            if run_min >= a.max_runtime_min and do is not None and do >= c["critical"] + 0.5:
                send_command(db, a, "off", "max_runtime_protection", do_value=do, at=at)
                actions.append({"aerator": a.code, "action": "off", "trigger": "max_runtime_protection"})
            elif not want and run_min >= a.min_runtime_min:
                send_command(db, a, "off", "do_recovered" if trigger == "none" else trigger, do_value=do, at=at)
                db.add(AeratorLog(aerator_id=a.id, ts=at, event="RECOVERY", trigger="do_recovered", do_value=do,
                                  detail=f"DO {do} mg/L ≥ OFF threshold {c['off']} after {run_min:.0f} min"))
                resolve_alerts(db, f"aerator_reason:{a.id}")
                actions.append({"aerator": a.code, "action": "off", "trigger": "do_recovered"})
            elif want and trigger in ("emergency", "sensor_fallback") and a.trigger != trigger:
                a.trigger = trigger            # escalate the recorded reason while running
        else:
            off_min = _minutes(a.last_off_at, at)
            urgent = trigger in ("emergency", "auto_do", "sensor_fallback")
            if want and trigger in ON_TRIGGERS and (urgent or off_min >= a.min_off_min):
                if a.mode == "scheduled" and trigger not in ("scheduled", "emergency", "sensor_fallback", "auto_do"):
                    continue
                send_command(db, a, "on", trigger, do_value=do, at=at)
                actions.append({"aerator": a.code, "action": "on", "trigger": trigger})
                farm = tank.farm
                txt = {"sensor_fallback": "DO data unavailable — aerator switched ON as a fail-safe",
                       "emergency": f"Critical DO {do} mg/L — emergency aeration",
                       "auto_do": f"DO {do} mg/L below ON threshold {c['on']}",
                       "predictive_trend": f"DO {do} mg/L falling fast — predictive aeration",
                       "predictive_ml": f"Forecast DO in 30 min {ml_do30} mg/L < {c['on']} — predictive aeration",
                       "scheduled": "Scheduled aeration window"}[trigger]
                if trigger != "scheduled":
                    raise_alert(db, farm.id, tank.id, "aerator_activation", "info" if trigger.startswith("predictive") else "warning",
                                f"{a.name} turned ON ({tank.code})", txt, f"aerator_reason:{a.id}", f"/aerators")
        # Possible aerator fault: running ≥ 45 min, DO still below critical and not improving.
        if a.state == "on" and do is not None and _minutes(a.session_started_at, at) >= 45 and do < c["critical"]:
            raise_alert(db, tank.farm_id, tank.id, "aerator_fault", "critical", f"Possible aerator fault: {a.name}",
                        f"Aerator has run {_minutes(a.session_started_at, at):.0f} min but DO is still {do} mg/L. Inspect the aerator and motor.",
                        f"aerator_fault:{a.id}", "/aerators")
    return actions


def check_command_timeouts(db: Session, timeout_s: int = 60):
    cutoff = utcnow() - timedelta(seconds=timeout_s)
    for cmd in db.scalars(select(AeratorCommand).where(AeratorCommand.status == "pending", AeratorCommand.issued_at < cutoff)):
        cmd.status = "timeout"
        a = db.get(Aerator, cmd.aerator_id)
        a.fault, a.connection_status = "no_ack", "offline"
        db.add(AeratorLog(aerator_id=a.id, event="FAULT", trigger=cmd.trigger, detail=f"No acknowledgement for '{cmd.command}' command"))
        tank = db.get(Tank, a.tank_id)
        raise_alert(db, a.farm_id, a.tank_id, "aerator_fault", "high", f"Aerator not responding: {a.name}",
                    f"Command '{cmd.command}' was not acknowledged within {timeout_s}s. The local controller continues its own safety logic.",
                    f"aerator_noack:{a.id}", "/aerators")
        if tank and tank.farm and tank.farm.owner:
            pass
