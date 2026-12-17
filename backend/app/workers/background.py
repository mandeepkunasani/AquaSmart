"""Background loops: demo simulator, device heartbeat monitor, stale-data and command-timeout checks."""
import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select

from app.core.common import utcnow
from app.core.config import settings
from app.core.database import SessionLocal
from app.models import Camera, Device, DeviceLog, SensorReading, Tank
from app.services import aerator_control
from app.services.notify import raise_alert, resolve_alerts
from app.workers import simulator, uw_worker

log = logging.getLogger("aquasmart.workers")


def monitor_once():
    db = SessionLocal()
    try:
        now = utcnow()
        cutoff = now - timedelta(seconds=settings.DEVICE_OFFLINE_AFTER_SECONDS)
        for d in db.scalars(select(Device).where(Device.is_active.is_(True), Device.status == "online", Device.last_seen_at < cutoff)):
            d.status = "offline"
            db.add(DeviceLog(device_id=d.id, level="warning", message="Heartbeat lost — device marked offline"))
            raise_alert(db, d.farm_id, d.tank_id, "device_offline", "high", f"Device offline: {d.name}",
                        f"No heartbeat from {d.device_uid} for over {settings.DEVICE_OFFLINE_AFTER_SECONDS // 60} min.",
                        f"device:{d.id}", "/devices")
        for d in db.scalars(select(Device).where(Device.status == "online")):
            resolve_alerts(db, f"device:{d.id}")
        for c in db.scalars(select(Camera).where(Camera.status == "online", Camera.last_seen_at < cutoff)):
            c.status = "offline"
            raise_alert(db, c.farm_id, c.tank_id, "camera_disconnected", "warning", f"Camera offline: {c.name}",
                        f"Camera {c.code} has not reported recently.", f"camera:{c.id}", "/cctv")
        # stale tank data -> explicit alert (UI also shows STALE instead of an old value as live)
        stale_cut = now - timedelta(seconds=settings.STALE_AFTER_SECONDS)
        for t in db.scalars(select(Tank).where(Tank.status == "active")):
            last = db.scalar(select(SensorReading.received_at).where(SensorReading.tank_id == t.id).order_by(SensorReading.ts.desc()).limit(1))
            if last is None:
                continue
            if last < stale_cut:
                raise_alert(db, t.farm_id, t.id, "sensor_disconnection", "high", f"No live data from {t.name}",
                            f"Last reading received {int((now - last).total_seconds() // 60)} min ago. Check the controller and Wi-Fi.",
                            f"stale:{t.id}", f"/tanks/{t.id}")
                aerator_control.run_for_tank(db, t, None, now)       # sensor-fallback logic
            else:
                resolve_alerts(db, f"stale:{t.id}")
        aerator_control.check_command_timeouts(db)
        db.commit()
    except Exception:
        log.exception("monitor loop failed")
        db.rollback()
    finally:
        db.close()


def sim_once():
    db = SessionLocal()
    try:
        simulator.tick(db)
        db.commit()
    except Exception:
        log.exception("simulator tick failed")
        db.rollback()
    finally:
        db.close()


async def run_loops(stop: asyncio.Event):
    last_mon = 0.0
    loop = asyncio.get_running_loop()
    while not stop.is_set():
        if settings.DEMO_MODE:
            await asyncio.to_thread(sim_once)
        if loop.time() - last_mon > 30:
            await asyncio.to_thread(monitor_once)
            last_mon = loop.time()
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.SIM_TICK_SECONDS)
        except asyncio.TimeoutError:
            pass


async def run_uw(stop: asyncio.Event):
    """Separate loop so long video jobs never delay the simulator or the device monitor."""
    while not stop.is_set():
        done = await asyncio.to_thread(uw_worker.process_one)
        if done is None:
            try:
                await asyncio.wait_for(stop.wait(), timeout=3)
            except asyncio.TimeoutError:
                pass
