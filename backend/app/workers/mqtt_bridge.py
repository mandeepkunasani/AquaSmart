"""MQTT bridge (paho-mqtt). Topics:
  aquasmart/<device_uid>/telemetry   {"key": "...", "ts": ISO8601?, "tank": "TANK_CODE"?, "values": {...}, "sensor_status": "Normal",
                                      "buffered": bool, "battery": %, "rssi": dBm}
  aquasmart/<device_uid>/heartbeat   {"key": "...", "battery":..., "rssi":..., "fw": "1.0.0"}
  aquasmart/<device_uid>/ack         {"key": "...", "command_id": "...", "state": "on|off"}
  aquasmart/<device_uid>/cmd         (published by server)
Each message carries the device API key; it is verified against the stored SHA-256 hash.
Use TLS + broker ACLs in production (see docs/DEPLOYMENT.md)."""
import json
import logging
import threading

from app.core.config import settings
from app.core.database import SessionLocal

log = logging.getLogger("aquasmart.mqtt")
_client = None


def start():
    global _client
    if not settings.MQTT_ENABLED:
        return
    import paho.mqtt.client as mqtt
    from app.api import device_api
    from app.services import aerator_control

    def on_connect(c, *_):
        c.subscribe("aquasmart/+/telemetry")
        c.subscribe("aquasmart/+/heartbeat")
        c.subscribe("aquasmart/+/ack")
        log.info("MQTT connected")

    def on_message(c, userdata, msg):
        try:
            _, uid, kind = msg.topic.split("/")
            body = json.loads(msg.payload.decode())
            db = SessionLocal()
            try:
                dev = device_api.authenticate(db, uid, body.get("key", ""))
                if kind == "telemetry":
                    device_api.handle_telemetry(db, dev, body)
                elif kind == "heartbeat":
                    device_api.handle_heartbeat(db, dev, body)
                elif kind == "ack":
                    device_api.handle_ack(db, dev, body)
                db.commit()
            finally:
                db.close()
        except Exception as e:
            log.warning("bad MQTT message on %s: %s", msg.topic, e)

    _client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="aquasmart-server")
    if settings.MQTT_USERNAME:
        _client.username_pw_set(settings.MQTT_USERNAME, settings.MQTT_PASSWORD)
    _client.on_connect, _client.on_message = on_connect, on_message
    _client.reconnect_delay_set(1, 60)
    _client.connect_async(settings.MQTT_HOST, settings.MQTT_PORT, keepalive=30)
    _client.loop_start()
    aerator_control.mqtt_publish = lambda topic, payload: _client.publish(topic, payload, qos=1)
    threading.Thread(target=lambda: None, daemon=True).start()


def stop():
    if _client:
        _client.loop_stop()
        _client.disconnect()
