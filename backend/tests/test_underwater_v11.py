"""v1.1 completion tests: in-place migration, camera fields, calibration/size/biomass, feeding analysis, ROV registry,
alerts, rate limiter, assistant. Synthetic videos only; nothing here measures accuracy on real footage."""
import os
import sqlite3
import tempfile

_tmp = tempfile.mkdtemp()
os.environ.update(AQUASMART_DATABASE_URL=f"sqlite:///{_tmp}/v.db", AQUASMART_STORAGE_DIR=f"{_tmp}/storage",
                  AQUASMART_JWT_SECRET="test-secret-0123456789-0123456789-abcdef", AQUASMART_BACKGROUND_WORKERS="false",
                  AQUASMART_DEMO_MODE="false")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app import seed  # noqa: E402
from app.core.migrate import ensure_columns  # noqa: E402
from app.core.ratelimit import SlidingWindow  # noqa: E402
from app.main import app  # noqa: E402
from app.workers import uw_worker  # noqa: E402


def feeding_video(path, fps=10):
    """Calm first 10 s, then a burst of swimmers after 'feeding' at 10 s."""
    w, h = 320, 240
    rng = np.random.default_rng(3)
    base = cv2.GaussianBlur(rng.integers(70, 150, (h, w, 3)).astype(np.uint8), (0, 0), 1.2)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for i in range(20 * fps):
        f = base.copy()
        n = 1 if i < 10 * fps else 4
        for k in range(n):
            x = int(30 + (i * (2 if i < 10 * fps else 6) + k * 70) % 260)
            cv2.ellipse(f, (x, 40 + k * 45), (22, 11), 0, 0, 360, (240, 250, 255), -1)
        vw.write(f)
    vw.release()
    return path


@pytest.fixture(scope="module")
def c():
    seed.run(train_models=False, history_days=1)
    with TestClient(app) as client:
        yield client


def login(c, e, p):
    return {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": e, "password": p}).json()["access_token"]}


@pytest.fixture(scope="module")
def H(c):
    return {"farmer": login(c, "farmer@aquasmart.example", "Farmer@12345"), "farmer2": login(c, "farmer2@aquasmart.example", "Farmer@12345"),
            "admin": login(c, "admin@aquasmart.example", "Admin@12345")}


@pytest.fixture(scope="module")
def tank(c, H):
    return next(t for t in c.get("/api/tanks", headers=H["farmer"]).json() if t["code"] == "FISH_TANK_01")


@pytest.fixture(scope="module")
def vid(c, H, tank):
    p = feeding_video(f"{_tmp}/feed.mp4")
    with open(p, "rb") as fh:
        r = c.post("/api/underwater/videos", headers=H["farmer"], data={"tank_id": tank["id"], "species_group": "fish",
                   "detector": "motion_candidates", "frame_interval_s": "0.5"}, files={"file": ("feed.mp4", fh, "video/mp4")})
    assert r.status_code == 201, r.text
    uw_worker.process_one()
    return r.json()["id"]


# ------------------------------------------------------------------------------------------------ migration
def test_migration_adds_columns_without_losing_rows():
    p = f"{_tmp}/old.db"
    con = sqlite3.connect(p)
    con.executescript("""CREATE TABLE cameras (id VARCHAR(36) PRIMARY KEY, code VARCHAR(40), name VARCHAR(200));
                         INSERT INTO cameras VALUES ('1','CAM1','Old camera');""")
    con.commit(); con.close()
    from app.core.database import Base
    eng = create_engine(f"sqlite:///{p}")
    added = ensure_columns(eng, Base.metadata)
    assert "cameras.mounting_depth_m" in added and "cameras.calibration_status" in added and "cameras.maintenance_log" in added
    with eng.connect() as conn:
        row = conn.execute(text("SELECT code, name, calibration_status, maintenance_log FROM cameras")).one()
    assert row[0] == "CAM1" and row[1] == "Old camera" and row[2] == "uncalibrated" and row[3] == "[]"
    assert ensure_columns(eng, Base.metadata) == []                          # idempotent


# ------------------------------------------------------------------------------------------------ cameras
def test_camera_extended_fields_and_maintenance(c, H, tank):
    body = {"code": "UWCAM1", "name": "Action cam", "camera_type": "action_camera", "farm_id": tank["farm_id"], "tank_id": tank["id"],
            "connection_method": "usb", "mounting_depth_m": 1.2, "resolution": "1920x1080", "frame_rate": 30, "storage_info": "128GB microSD"}
    r = c.post("/api/cameras", headers=H["farmer"], json=body)
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["mounting_depth_m"] == 1.2 and j["calibration_status"] == "uncalibrated" and j["resolution"] == "1920x1080"
    m = c.post(f"/api/cameras/{j['id']}/maintenance", headers=H["farmer"], json={"note": "Cleaned lens, replaced O-ring"})
    assert m.status_code == 201 and m.json()[0]["note"].startswith("Cleaned")
    assert c.post(f"/api/cameras/{j['id']}/maintenance", headers=H["farmer2"], json={"note": "hacked entry"}).status_code == 404


# ------------------------------------------------------------------------------------------------ calibration, size, biomass
def test_size_is_pixels_until_calibrated_then_cm_with_warning(c, H, vid):
    tracks = c.get(f"/api/underwater/videos/{vid}", headers=H["farmer"]).json()["tracks"]
    assert tracks
    t0 = tracks[0]["track_no"]
    s0 = c.get(f"/api/underwater/videos/{vid}/size", headers=H["farmer"]).json()
    assert s0["tracks"] == [] and any("confirmed" in w for w in s0["warnings"])           # nothing confirmed yet
    c.post(f"/api/underwater/videos/{vid}/tracks/{t0}/review", headers=H["farmer"], json={"status": "confirmed"})
    s1 = c.get(f"/api/underwater/videos/{vid}/size", headers=H["farmer"]).json()
    assert s1["calibrated"] is False and s1["tracks"][0]["basis"] == "pixels_only" and s1["tracks"][0]["length_cm"] is None
    assert any("pixels" in w for w in s1["warnings"])
    bad = c.put(f"/api/underwater/videos/{vid}/calibration", headers=H["farmer"], json={"reference_length_cm": 10, "reference_pixels": 1})
    assert bad.status_code == 422                                                      # implausible scale rejected
    ok = c.put(f"/api/underwater/videos/{vid}/calibration", headers=H["farmer"], json={"reference_length_cm": 10, "reference_pixels": 50, "reference_note": "ruler at fish distance"})
    assert ok.status_code == 200 and ok.json()["pixels_per_cm"] == 5.0
    s2 = c.get(f"/api/underwater/videos/{vid}/size", headers=H["farmer"]).json()
    row = s2["tracks"][0]
    assert s2["calibrated"] and row["basis"] == "calibrated_bounding_box"
    assert row["length_cm"] == pytest.approx(row["box_long_side_px"] / 5.0, abs=0.1)
    assert any("NOT a verified body length" in w for w in s2["warnings"])
    # expert length overrides the box estimate
    c.put(f"/api/underwater/videos/{vid}/tracks/{t0}/length", headers=H["farmer"], json={"length_cm": 18.5})
    s3 = c.get(f"/api/underwater/videos/{vid}/size", headers=H["farmer"]).json()
    assert s3["tracks"][0]["basis"] == "manual_expert" and s3["tracks"][0]["length_cm"] == 18.5
    assert c.get(f"/api/underwater/videos/{vid}/size", headers=H["farmer2"]).status_code == 404


def test_biomass_needs_registered_species_parameters(c, H, vid):
    b0 = c.get(f"/api/underwater/videos/{vid}/biomass", headers=H["farmer"]).json()
    assert b0["available"] is False and "length-weight" in b0["reason"]                  # no invented universal formula
    key = b0["species_key"]
    assert c.post("/api/underwater/length-weight", headers=H["farmer"], json={"species_key": key, "a": 0.01, "b": 3.0, "source": "farmer guess"}).status_code == 403
    assert c.post("/api/underwater/length-weight", headers=H["admin"], json={"species_key": key, "a": 0.01, "b": 9.0, "source": "bad exponent"}).status_code == 422
    ok = c.post("/api/underwater/length-weight", headers=H["admin"], json={"species_key": key, "a": 0.01, "b": 3.0, "source": "Test fixture, not a real parameter", "validated": False})
    assert ok.status_code == 201
    b1 = c.get(f"/api/underwater/videos/{vid}/biomass", headers=H["farmer"]).json()
    assert b1["available"] and b1["avg_weight_g"] == pytest.approx(0.01 * 18.5 ** 3, rel=0.01)       # 18.5 cm from the expert entry
    assert b1["parameters"]["validated"] is False and "NOT validated" in b1["warnings"][0]


# ------------------------------------------------------------------------------------------------ feeding
def test_feeding_analysis_reports_activity_change_not_consumption(c, H, vid):
    r = c.post(f"/api/underwater/videos/{vid}/feeding-analysis", headers=H["farmer"], json={"feed_start_s": 10, "window_s": 8})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["result"] == "activity_increased" and j["motion_ratio"] >= 1.5
    assert "not feed consumption" in j["note"] and "not available" in j["uneaten_feed_detection"]
    early = c.post(f"/api/underwater/videos/{vid}/feeding-analysis", headers=H["farmer"], json={"feed_start_s": 0.5, "window_s": 5}).json()
    assert early["result"] == "insufficient_data"
    c.post(f"/api/underwater/videos/{vid}/feeding-analysis", headers=H["farmer"], json={"feed_start_s": 10, "window_s": 8})
    rep = c.get("/api/underwater/feeding-report", headers=H["farmer"]).json()
    assert rep["rows"] and rep["rows"][0]["result"] == "activity_increased"
    assert c.post(f"/api/underwater/videos/{vid}/feeding-analysis", headers=H["farmer2"], json={"feed_start_s": 10}).status_code == 404
    assert c.get("/api/underwater/feeding-report", headers=H["farmer2"]).json()["rows"] == []


# ------------------------------------------------------------------------------------------------ alerts, assistant
def test_inspection_completed_alert_and_assistant(c, H, vid):
    al = c.get("/api/alerts?status=open", headers=H["farmer"]).json()
    items = al if isinstance(al, list) else al.get("items", [])
    assert any(a["category"] == "underwater_inspection" for a in items)
    a = c.post("/api/assistant", headers=H["farmer"], json={"message": "Show my latest underwater inspection"}).json()
    assert "feed.mp4" in a["answer"] and "motion candidates" in a["answer"] and "not the pond population" in a["answer"]
    a2 = c.post("/api/assistant", headers=H["farmer2"], json={"message": "Show my latest underwater inspection"}).json()
    assert a2["kind"] == "no_data" and "feed.mp4" not in a2["answer"]


# ------------------------------------------------------------------------------------------------ ROV
def test_rov_registry_never_pretends_to_be_connected(c, H, tank):
    cap = c.get("/api/rov/capabilities", headers=H["farmer"]).json()
    assert cap["hardware_connected"] is False and cap["manual_control_available"] is False
    r = c.post("/api/rov/devices", headers=H["farmer"], json={"farm_id": tank["farm_id"], "code": "ROV1", "name": "Prototype ROV", "max_depth_m": 3,
                                                               "design_notes": {"camera": "action camera in housing"}})
    assert r.status_code == 201 and r.json()["status"] == "not_connected"
    assert c.post("/api/rov/devices", headers=H["farmer"], json={"farm_id": tank["farm_id"], "code": "ROV1", "name": "dup"}).status_code == 409
    listed = c.get("/api/rov/devices", headers=H["farmer"]).json()
    assert listed[0]["connection"].startswith("not connected")
    s = c.post("/api/rov/sessions", headers=H["farmer"], json={"rov_id": r.json()["id"], "tank_id": tank["id"], "notes": "manual run"}).json()
    done = c.post(f"/api/rov/sessions/{s['id']}/end", headers=H["farmer"], json={}).json()
    assert done["ended_at"]
    assert c.get("/api/rov/devices", headers=H["farmer2"]).json() == []
    assert c.post("/api/rov/sessions", headers=H["farmer2"], json={"rov_id": r.json()["id"]}).status_code == 404
    for path in ("/api/rov/command", "/api/rov/devices/x/move", "/api/rov/control"):       # no motor-command surface exists
        assert c.post(path, headers=H["farmer"], json={}).status_code in (404, 405)


# ------------------------------------------------------------------------------------------------ misc
def test_rate_limiter():
    w = SlidingWindow(3, 60)
    assert [w.allow("ip", now=t) for t in (0, 1, 2, 3)] == [True, True, True, False]
    assert w.allow("ip", now=61) is True and w.allow("other", now=3) is True


def test_probe_falls_back_to_opencv_without_ffprobe(monkeypatch):
    from pathlib import Path
    from app.cv import pipeline
    monkeypatch.setattr(pipeline.shutil, "which", lambda name: None)
    p = Path(f"{_tmp}/feed.mp4")
    m = pipeline.probe(p)
    assert m["width"] == 320 and 19 < m["duration_s"] < 21
