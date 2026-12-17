"""End-to-end API tests: auth, roles, data isolation, IoT ingestion, alerts, aerator safety logic,
admin-only datasets/ML, nearby services and the assistant's no-invention behaviour.

    cd backend && pytest -q
"""
import os
import tempfile
from datetime import timedelta

_tmp = tempfile.mkdtemp()
os.environ.update(AQUASMART_DATABASE_URL=os.getenv("TEST_DATABASE_URL", f"sqlite:///{_tmp}/t.db"), AQUASMART_STORAGE_DIR=f"{_tmp}/storage",
                  AQUASMART_JWT_SECRET="test-secret-0123456789-0123456789-abcdef", AQUASMART_BACKGROUND_WORKERS="false",
                  AQUASMART_DEMO_MODE="false")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.core.common import utcnow  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Aerator, SensorReading, Tank  # noqa: E402


@pytest.fixture(scope="module")
def c():
    seed.run(train_models=True, history_days=1)
    with TestClient(app) as client:
        yield client


def login(c, email, pw):
    r = c.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def H(c):
    return {"farmer": login(c, "farmer@aquasmart.example", "Farmer@12345"), "farmer2": login(c, "farmer2@aquasmart.example", "Farmer@12345"),
            "admin": login(c, "admin@aquasmart.example", "Admin@12345"), "tech": login(c, "technician@aquasmart.example", "Tech@12345")}


def tank(c, H, code="FISH_TANK_01"):
    return next(t for t in c.get("/api/tanks", headers=H["farmer"]).json() if t["code"] == code)


# ----------------------------------------------------------------------------- auth
def test_register_creates_farmer_with_farm(c):
    r = c.post("/api/auth/register", json={"full_name": "New Farmer", "email": "new@aquasmart.example", "mobile": "9876543210",
                                           "password": "Secure123", "state": "Odisha", "district": "Puri", "village": "Konark",
                                           "farm_name": "New Farm"})
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "farmer" and "password_hash" not in r.json()["user"]
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert [f["name"] for f in c.get("/api/farms", headers=h).json()] == ["New Farm"]
    assert c.post("/api/auth/register", json={"full_name": "x y", "email": "new@aquasmart.example", "mobile": "9876543210",
                                              "password": "Secure123", "state": "Od", "district": "Pu", "village": "K", "farm_name": "F2"}).status_code == 409


def test_weak_password_and_bad_login(c):
    assert c.post("/api/auth/register", json={"full_name": "W", "email": "w@aquasmart.example", "mobile": "9876543210", "password": "12345678",
                                              "state": "AP", "district": "WG", "village": "V", "farm_name": "F"}).status_code == 422
    assert c.post("/api/auth/login", json={"email": "farmer@aquasmart.example", "password": "wrong"}).status_code == 401


def test_forgot_password_does_not_enumerate(c):
    a = c.post("/api/auth/forgot-password", json={"email": "farmer@aquasmart.example"}).json()
    b = c.post("/api/auth/forgot-password", json={"email": "nobody@aquasmart.example"}).json()
    assert a == b


# ----------------------------------------------------------------------------- isolation & roles
def test_farmer_isolation(c, H):
    t = tank(c, H)
    for path in (f"/api/tanks/{t['id']}/live", f"/api/tanks/{t['id']}/do", f"/api/farms/{t['farm_id']}", f"/api/tanks/{t['id']}/readings"):
        assert c.get(path, headers=H["farmer2"]).status_code == 404, path
    assert c.get("/api/tanks", headers=H["farmer2"]).json() == []
    assert c.get("/api/aerators", headers=H["farmer2"]).json() == []
    assert c.get("/api/devices", headers=H["farmer2"]).json() == []
    assert c.post("/api/aerators/x/command", headers=H["farmer2"], json={"action": "on"}).status_code == 404


def test_admin_only_routes_block_farmer_and_technician(c, H):
    paths = [p for p in app.openapi()["paths"] if p.startswith("/api/admin")]
    assert len(paths) > 20
    for p in paths:
        url = p.replace("{did}", "x").replace("{n}", "1").replace("{uid}", "x").replace("{pid}", "x").replace("{mid}", "x") \
               .replace("{vid}", "x").replace("{key}", "x")
        for who in ("farmer", "tech"):
            for m in app.openapi()["paths"][p]:
                r = c.request(m.upper(), url, headers=H[who])
                assert r.status_code == 403, (who, m, url, r.status_code)


def test_technician_sees_only_assigned_farm_readonly(c, H):
    farms = c.get("/api/farms", headers=H["tech"]).json()
    assert [f["code"] for f in farms] == ["FARM-DEMO-01"]
    assert farms[0]["latitude"] is None            # location only via request share
    t = tank(c, H)
    assert c.get(f"/api/tanks/{t['id']}/live", headers=H["tech"]).status_code == 200
    assert c.post("/api/aerators", headers=H["tech"], json={}).status_code in (403, 422)
    reqs = c.get("/api/service-requests", headers=H["tech"]).json()
    assert reqs and reqs[0]["location"] is not None   # farmer chose to share location on this request


# ----------------------------------------------------------------------------- devices & ingestion
@pytest.fixture(scope="module")
def device(c, H):
    t = tank(c, H)
    r = c.post("/api/devices", headers=H["farmer"], json={"device_uid": "ESP32-TEST-01", "name": "Test node", "device_type": "esp32_controller",
                                                          "farm_id": t["farm_id"], "tank_id": t["id"], "comm_method": "rest"})
    assert r.status_code == 201 and r.json()["api_key"].startswith("aqs_")
    return r.json()


def test_device_auth_required(c, device):
    assert c.post("/api/device/ESP32-TEST-01/telemetry", headers={"X-Device-Key": "wrong"}, json={"values": {"dissolved_oxygen": 6}}).status_code == 401


def test_ingest_low_do_triggers_alert_and_aerator(c, H, device):
    k = {"X-Device-Key": device["api_key"]}
    db = SessionLocal()
    t = db.get(Tank, device["tank_id"])
    a = db.query(Aerator).filter_by(tank_id=t.id).one()
    a.state, a.last_off_at, a.is_simulated = "off", utcnow() - timedelta(hours=1), True
    db.commit()
    db.close()
    r = c.post("/api/device/ESP32-TEST-01/telemetry", headers=k,
               json={"values": {"dissolved_oxygen": 3.6, "temperature": 29, "ph": 7.4}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["risk_level"] == "High_Risk"
    assert {"aerator": "AER_FISH_01", "action": "on", "trigger": "auto_do"} in body["aerator_actions"]
    alerts = c.get("/api/alerts?status=open", headers=H["farmer"]).json()
    assert any(al["category"] == "low_do" and al["severity"] == "high" for al in alerts)
    logs = c.get(f"/api/aerators/{c.get('/api/aerators', headers=H['farmer']).json()[0]['id']}/logs", headers=H["farmer"]).json()
    assert logs[0]["event"] == "ON"


def test_impossible_values_flagged_as_sensor_fault(c, device):
    r = c.post("/api/device/ESP32-TEST-01/telemetry", headers={"X-Device-Key": device["api_key"]},
               json={"values": {"dissolved_oxygen": 6.2, "ph": 19.0}})
    assert r.json()["sensor_status"] == "Outlier" and r.json()["flagged"] == ["ph"]


def test_stale_data_shown_as_stale_and_failsafe(c, H):
    t = tank(c, H, "SHRIMP_TANK_01")
    db = SessionLocal()
    for r in db.query(SensorReading).filter_by(tank_id=t["id"]):
        r.received_at = utcnow() - timedelta(hours=1)
    a = db.query(Aerator).filter_by(tank_id=t["id"]).one()
    a.state, a.mode, a.last_off_at = "off", "auto", utcnow() - timedelta(hours=1)
    db.commit()
    from app.services import aerator_control
    acts = aerator_control.run_for_tank(db, db.get(Tank, t["id"]))
    db.commit()
    db.close()
    assert acts and acts[0]["trigger"] == "sensor_fallback"     # fail-safe ON when DO is unavailable
    live = c.get(f"/api/tanks/{t['id']}/live", headers=H["farmer"]).json()
    assert live["freshness"]["state"] == "stale" and "NOT live" in live["freshness"]["message"]
    assert live["risk_level"] != "Normal"


def test_manual_override_and_mode(c, H):
    a = c.get("/api/aerators", headers=H["farmer"]).json()[0]
    r = c.post(f"/api/aerators/{a['id']}/command", headers=H["farmer"], json={"action": "off"}).json()
    assert r["aerator"]["mode"] == "manual" and r["aerator"]["state"] == "off" and r["command"]["status"] == "acked"
    assert c.post(f"/api/aerators/{a['id']}/mode", headers=H["farmer"], json={"mode": "auto"}).json()["mode"] == "auto"


def test_heartbeat_reconciles_local_controller_state(c, H, device):
    t = tank(c, H)
    a = c.get("/api/aerators", headers=H["farmer"]).json()[0]
    db = SessionLocal()
    aer = db.get(Aerator, a["id"])
    aer.controller_device_id = device["id"]
    aer.state = "off"
    db.commit()
    db.close()
    c.post("/api/device/ESP32-TEST-01/heartbeat", headers={"X-Device-Key": device["api_key"]}, json={"aerators": {"AER_FISH_01": "on"}})
    logs = c.get(f"/api/aerators/{a['id']}/logs", headers=H["farmer"]).json()
    assert logs[0]["trigger"] == "local_controller"


# ----------------------------------------------------------------------------- ML, datasets
def test_models_deployed_and_predicting(c, H):
    st = c.get("/api/ml/status", headers=H["farmer"]).json()
    assert st["do_forecast"]["available"] and st["risk_classification"]["available"]
    assert not st["fish_image"]["available"] and "No validated model" in st["fish_image"]["caveat"]
    assert "SYNTHETIC" in st["do_forecast"]["caveat"]


def test_screening_never_claims_diagnosis(c, H):
    t = tank(c, H)
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    r = c.post("/api/screening/fish", headers=H["farmer"], data={"tank_id": t["id"]}, files={"file": ("f.png", png, "image/png")})
    assert r.status_code == 201
    assert r.json()["model_status"] == "no_model_deployed" and r.json()["predicted_class"] is None
    assert "never a confirmed diagnosis" in r.json()["message"]


def test_admin_dataset_and_training(c, H):
    ds = c.get("/api/admin/datasets", headers=H["admin"]).json()
    approved = [d for d in ds if d["status"] == "approved"]
    assert approved
    m = c.post("/api/admin/ml/models", headers=H["admin"], json={"name": "DO GB test", "task": "do_forecast"}).json()
    bad = c.post(f"/api/admin/ml/models/{m['id']}/train", headers=H["admin"], json={"algorithm": "lstm", "dataset_version_id": "x"})
    assert bad.status_code == 422 and "not available" in bad.text
    unapproved = next(d for d in ds if d["status"] != "approved")
    assert c.post(f"/api/admin/ml/models/{m['id']}/train", headers=H["admin"],
                  json={"algorithm": "random_forest", "dataset_version_id": unapproved["latest_version"]["id"]}).status_code == 422


# ----------------------------------------------------------------------------- services & assistant
def test_nearby_returns_only_directory_records(c, H):
    t = tank(c, H)
    r = c.get(f"/api/services/nearby?category=laboratory&farm_id={t['farm_id']}", headers=H["farmer"]).json()
    assert r["count"] == 1 and r["results"][0]["verified"] is False and r["results"][0]["listing_source"] == "demo_sample"
    assert r["results"][0]["distance_km"] > 0


def test_assistant_grounded(c, H):
    a = c.post("/api/assistant", headers=H["farmer2"], json={"message": "What is the current DO level?"}).json()
    assert a["kind"] == "no_data"          # farmer2 has no tanks with data — no invented values
    b = c.post("/api/assistant", headers=H["farmer"], json={"message": "Find nearby expert consultant"}).json()
    assert "SAMPLE" in str(b["table"])


def test_reports(c, H):
    assert c.get("/api/reports/water_quality.csv?days=2", headers=H["farmer"]).text.startswith("tank,timestamp_utc")
    pdf = c.get("/api/reports/do.pdf?days=2", headers=H["farmer"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert c.get("/api/reports/water_quality.csv", headers=H["farmer2"]).text.strip() == \
        "tank,timestamp_utc,dissolved_oxygen,ph,temperature,turbidity,salinity,ammonia,nitrite,water_level,orp,sensor_status,risk_level,data_source"
