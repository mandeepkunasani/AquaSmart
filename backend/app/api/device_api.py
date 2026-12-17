"""Device-facing API (ESP32 firmware). Authenticated with the per-device API key (header X-Device-Key),
never with a user token. Same handlers are used by the MQTT bridge."""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.common import image_ext, read_limited, save_bytes, utcnow
from app.core.config import settings
from app.core.database import get_db
from app.core.security import hash_token
from app.models import Aerator, AeratorCommand, AeratorLog, Camera, CameraImage, Device, DeviceLog, Tank
from app.services import aerator_control
from app.services.ingest import ingest

router = APIRouter(prefix="/api/device", tags=["device API (firmware)"])
MAX_BUFFERED_AGE = timedelta(days=7)


class Telemetry(BaseModel):
    ts: datetime | None = None
    tank: str | None = None                       # tank code, defaults to the device's assigned tank
    values: dict[str, float | None]
    sensor_status: str = Field("Normal", pattern="^(Normal|Disconnected|Stuck_Value|Drift|Outlier|Missing_Data)$")
    buffered: bool = False                        # true when replaying the offline buffer
    battery: float | None = None
    rssi: float | None = None


class Heartbeat(BaseModel):
    battery: float | None = None
    rssi: float | None = None
    fw: str | None = None
    aerators: dict[str, str] | None = None        # {"AER_FISH_01": "on"} — controller's actual relay states


class Ack(BaseModel):
    command_id: str
    state: str = Field(pattern="^(on|off)$")


def authenticate(db: Session, device_uid: str, key: str) -> Device:
    d = db.scalar(select(Device).where(Device.device_uid == device_uid))
    if d is None or not d.api_key_hash or hash_token(key or "") != d.api_key_hash:
        raise HTTPException(401, "Invalid device credentials")
    if not d.is_active:
        raise HTTPException(403, "Device deactivated")
    return d


def _resolve_tank(db: Session, d: Device, code: str | None) -> Tank:
    if code:
        t = db.scalar(select(Tank).where(Tank.farm_id == d.farm_id, Tank.code == code))
    else:
        t = db.get(Tank, d.tank_id) if d.tank_id else None
    if t is None:
        raise HTTPException(422, "Device is not assigned to a tank (or unknown tank code for this farm)")
    return t


def handle_telemetry(db: Session, d: Device, body: dict) -> dict:
    t = Telemetry(**{k: v for k, v in body.items() if k != "key"})
    tank = _resolve_tank(db, d, t.tank)
    now = utcnow()
    ts = t.ts or now
    if ts.tzinfo is None:
        raise HTTPException(422, "ts must include a timezone (e.g. 2026-11-17T10:00:00+05:30)")
    if ts > now + timedelta(minutes=5) or now - ts > MAX_BUFFERED_AGE:
        raise HTTPException(422, "Timestamp outside the accepted window")
    d.battery_pct, d.rssi_dbm = t.battery, t.rssi
    # Buffered (old) readings are stored but do not drive live automation.
    res = ingest(db, tank, t.values, ts, d, source="hardware", sensor_status=t.sensor_status,
                 run_automation=not t.buffered and now - ts < timedelta(minutes=5))
    if t.buffered:
        db.add(DeviceLog(device_id=d.id, message=f"Buffered reading replayed for {ts.isoformat()}"))
    return res


def handle_heartbeat(db: Session, d: Device, body: dict) -> dict:
    h = Heartbeat(**{k: v for k, v in body.items() if k != "key"})
    now = utcnow()
    was = d.status
    d.last_seen_at, d.status = now, "online"
    d.battery_pct, d.rssi_dbm = h.battery, h.rssi
    if h.fw:
        d.firmware_version = h.fw
    if was != "online":
        db.add(DeviceLog(device_id=d.id, message="Device online (heartbeat)"))
    for code, state in (h.aerators or {}).items():
        a = db.scalar(select(Aerator).where(Aerator.code == code, Aerator.controller_device_id == d.id))
        if a is None:
            continue
        a.last_comm_at, a.connection_status = now, "online"
        if state in ("on", "off") and state != a.state:
            # The controller's LOCAL safety logic changed the relay (e.g. while offline): reconcile + log.
            if state == "off":
                aerator_control._accumulate(a, now)
            a.state = state
            a.session_started_at = now if state == "on" else None
            a.last_off_at = now if state == "off" else a.last_off_at
            db.add(AeratorLog(aerator_id=a.id, event=state.upper(), trigger="local_controller",
                              detail="State changed by the controller's local safety logic"))
    return {"ok": True, "server_time": now.isoformat()}


def handle_ack(db: Session, d: Device, body: dict) -> dict:
    a_ = Ack(**{k: v for k, v in body.items() if k != "key"})
    cmd = db.get(AeratorCommand, a_.command_id)
    if cmd is None:
        raise HTTPException(404, "Unknown command")
    a = db.get(Aerator, cmd.aerator_id)
    if a.controller_device_id != d.id:
        raise HTTPException(403, "Command does not belong to this device")
    aerator_control.apply_ack(db, a, cmd, utcnow(), reported_state=a_.state)
    a.fault = None
    return {"ok": True}


def key_dep(x_device_key: str = Header(...)):
    return x_device_key


@router.post("/{device_uid}/telemetry")
def telemetry(device_uid: str, body: Telemetry, key: str = Depends(key_dep), db: Session = Depends(get_db)):
    d = authenticate(db, device_uid, key)
    res = handle_telemetry(db, d, body.model_dump())
    db.commit()
    return res


@router.post("/{device_uid}/telemetry/batch")
def telemetry_batch(device_uid: str, body: list[Telemetry], key: str = Depends(key_dep), db: Session = Depends(get_db)):
    """Offline buffer replay: up to 500 readings per call."""
    if len(body) > 500:
        raise HTTPException(413, "Max 500 readings per batch")
    d = authenticate(db, device_uid, key)
    ok = 0
    for item in sorted(body, key=lambda x: x.ts or utcnow()):
        payload = item.model_dump()
        payload["buffered"] = True
        handle_telemetry(db, d, payload)
        ok += 1
    db.commit()
    return {"stored": ok}


@router.post("/{device_uid}/heartbeat")
def heartbeat(device_uid: str, body: Heartbeat, key: str = Depends(key_dep), db: Session = Depends(get_db)):
    d = authenticate(db, device_uid, key)
    res = handle_heartbeat(db, d, body.model_dump())
    db.commit()
    return res


@router.get("/{device_uid}/commands")
def pending_commands(device_uid: str, key: str = Depends(key_dep), db: Session = Depends(get_db)):
    """For REST-only controllers that poll instead of using MQTT."""
    d = authenticate(db, device_uid, key)
    aer = {a.id: a.code for a in db.scalars(select(Aerator).where(Aerator.controller_device_id == d.id))}
    cmds = db.scalars(select(AeratorCommand).where(AeratorCommand.aerator_id.in_(list(aer) or ["-"]), AeratorCommand.status == "pending")
                      .order_by(AeratorCommand.issued_at))
    d.last_seen_at, d.status = utcnow(), "online"
    db.commit()
    return [{"command_id": c.id, "aerator": aer[c.aerator_id], "action": c.command, "trigger": c.trigger} for c in cmds]


@router.post("/{device_uid}/ack")
def ack(device_uid: str, body: Ack, key: str = Depends(key_dep), db: Session = Depends(get_db)):
    d = authenticate(db, device_uid, key)
    res = handle_ack(db, d, body.model_dump())
    db.commit()
    return res


@router.post("/{device_uid}/snapshot")
async def snapshot(device_uid: str, camera: str | None = None, file: UploadFile = File(...), key: str = Depends(key_dep),
                   db: Session = Depends(get_db)):
    """ESP32-CAM uploads a JPEG snapshot (multipart)."""
    d = authenticate(db, device_uid, key)
    cam = db.scalar(select(Camera).where(Camera.device_id == d.id)) if not camera else \
        db.scalar(select(Camera).where(Camera.code == camera, Camera.farm_id == d.farm_id))
    if cam is None:
        raise HTTPException(422, "No camera is linked to this device")
    raw = await read_limited(file, settings.MAX_IMAGE_MB)
    rel = save_bytes(raw, f"farm/{cam.farm_id}/cameras/{cam.id}", image_ext(raw))
    now = utcnow()
    cam.status, cam.last_seen_at = "online", now
    d.status, d.last_seen_at = "online", now
    db.add(CameraImage(camera_id=cam.id, farm_id=cam.farm_id, tank_id=cam.tank_id, path=rel, source="camera", captured_at=now))
    db.commit()
    return {"ok": True}
