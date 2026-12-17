"""Hardware-free device simulator: sends telemetry + heartbeats to the REST device API exactly like the firmware.
    python simulate_device.py --uid ESP32-TEST-01 --key aqs_... --server http://localhost:8000 --do 4.2
Register the device first (IoT Device Management) to obtain the key. Data is stored as source='hardware' —
use it only for integration testing, never for real records."""
import argparse, random, time
from datetime import datetime, timezone
import httpx

ap = argparse.ArgumentParser()
ap.add_argument("--uid", required=True); ap.add_argument("--key", required=True)
ap.add_argument("--server", default="http://localhost:8000"); ap.add_argument("--do", type=float, default=6.0)
ap.add_argument("--interval", type=float, default=10)
a = ap.parse_args()
h = {"X-Device-Key": a.key}
do = a.do
while True:
    do += random.gauss(0, 0.05)
    body = {"ts": datetime.now(timezone.utc).isoformat(), "values": {"dissolved_oxygen": round(do, 2), "temperature": round(29 + random.gauss(0, .1), 2),
            "ph": round(7.4 + random.gauss(0, .02), 2)}}
    r = httpx.post(f"{a.server}/api/device/{a.uid}/telemetry", json=body, headers=h, timeout=10)
    httpx.post(f"{a.server}/api/device/{a.uid}/heartbeat", json={"fw": "sim-1.0"}, headers=h, timeout=10)
    print(r.status_code, r.json())
    time.sleep(a.interval)
