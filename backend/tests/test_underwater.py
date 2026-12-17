"""Underwater Intelligence tests: upload validation, isolation, background processing, tracking, review.

Test videos are synthetic (generated here). They exercise the pipeline logic only. They say nothing about
detection accuracy on real underwater footage, which has not been evaluated.
"""
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ.update(AQUASMART_DATABASE_URL=f"sqlite:///{_tmp}/u.db", AQUASMART_STORAGE_DIR=f"{_tmp}/storage",
                  AQUASMART_JWT_SECRET="test-secret-0123456789-0123456789-abcdef", AQUASMART_BACKGROUND_WORKERS="false",
                  AQUASMART_DEMO_MODE="false")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.cv.tracker import ByteTracker  # noqa: E402
from app.main import app  # noqa: E402
from app.workers import uw_worker  # noqa: E402


def make_video(path, n_blobs=2, seconds=8, fps=10, dark=False, noise=True):
    w, h = 320, 240
    rng = np.random.default_rng(1)
    base = (rng.integers(70, 150, (h, w, 3)) if noise else np.full((h, w, 3), 128)).astype(np.uint8)
    base = cv2.GaussianBlur(base, (0, 0), 1.2)
    if dark:
        base = (base * 0.05).astype(np.uint8)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for i in range(seconds * fps):
        f = base.copy()
        if not dark:
            for k in range(n_blobs):
                x = int(30 + (i * 3 + k * 120) % 260)
                y = 60 + k * 90
                cv2.ellipse(f, (x, y), (22, 11), 0, 0, 360, (240, 250, 255), -1)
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
            "admin": login(c, "admin@aquasmart.example", "Admin@12345"), "tech": login(c, "technician@aquasmart.example", "Tech@12345")}


@pytest.fixture(scope="module")
def tank(c, H):
    return next(t for t in c.get("/api/tanks", headers=H["farmer"]).json() if t["code"] == "FISH_TANK_01")


def up(c, H, tank, path, who="farmer", **form):
    data = {"tank_id": tank["id"], "species_group": "fish", **form}
    with open(path, "rb") as fh:
        return c.post("/api/underwater/videos", headers=H[who], data=data, files={"file": (os.path.basename(path), fh, "video/mp4")})


@pytest.fixture(scope="module")
def vid(c, H, tank):
    p = make_video(f"{_tmp}/ok.mp4")
    r = up(c, H, tank, p, detector="motion_candidates", frame_interval_s="0.5")
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "queued"
    assert uw_worker.process_one() == r.json()["id"]          # the background worker claims and processes it
    return r.json()["id"]


# --------------------------------------------------------------------------------------------- upload validation
def test_capabilities_are_honest(c, H):
    j = c.get("/api/underwater/capabilities", headers=H["farmer"]).json()
    assert j["trained_model_serving_available"] is False
    assert not any(j["trained_detection_model_deployed"].values())
    assert ".mp4" in j["video_formats"]


def test_rejects_non_video_and_bad_extension(c, H, tank):
    fake = f"{_tmp}/fake.mp4"
    open(fake, "wb").write(b"this is not a video" * 100)
    assert up(c, H, tank, fake).status_code == 422                       # right extension, not a video
    exe = f"{_tmp}/x.exe"
    open(exe, "wb").write(b"MZ" + b"0" * 100)
    assert up(c, H, tank, exe).status_code == 422                        # wrong extension
    from app.core.config import settings
    leftovers = [f for _, _, fs in os.walk(settings.STORAGE_DIR) for f in fs if f.endswith(".exe")]
    assert not leftovers                                                  # rejected uploads are not kept on disk


def test_rejects_wrong_species_tank_and_bad_options(c, H, tank):
    p = make_video(f"{_tmp}/tiny.mp4", seconds=2)
    assert up(c, H, tank, p, species_group="shrimp").status_code == 422   # fish tank, shrimp group
    assert up(c, H, tank, p, detector="magic").status_code == 422
    assert up(c, H, tank, p, frame_interval_s="0.01").status_code == 422


def test_technician_cannot_upload(c, H, tank):
    assert up(c, H, tank, f"{_tmp}/tiny.mp4", who="tech").status_code in (403, 404)


# --------------------------------------------------------------------------------------------- processing
def test_processing_results_and_honest_summary(c, H, vid):
    v = c.get(f"/api/underwater/videos/{vid}", headers=H["farmer"]).json()
    assert v["status"] == "requires_review"                                # motion candidates always need a human
    assert v["width"] == 320 and v["height"] == 240 and 7 < v["duration_s"] < 9
    q, s = v["quality"], v["summary"]
    assert q["frames_extracted"] >= 14 and q["frames_usable"] > 0
    assert s["unique_tracks_observed"] >= 1
    assert s["estimated_population"] is None and s["validated_count"] is None
    assert s["size"]["calibrated"] is False and s["size"]["unit"] == "pixels"
    assert s["observation_kind"] == "motion candidates" and "not the pond population" in s["limitations"][0]
    assert all(t["mean_speed_px_s"] is None or t["mean_speed_px_s"] > 0 for t in v["tracks"])


def test_two_moving_objects_give_few_tracks_not_one_per_frame(c, H, vid):
    v = c.get(f"/api/underwater/videos/{vid}", headers=H["farmer"]).json()
    fr = c.get(f"/api/underwater/videos/{vid}/frames", headers=H["farmer"]).json()
    total_dets = sum(f["n_detections"] for f in fr)
    assert total_dets > 8 and v["summary"]["unique_tracks_observed"] < total_dets / 3      # tracking de-duplicates repeats


def test_annotated_frame_served_with_farm_permission(c, H, vid):
    f = next(f for f in c.get(f"/api/underwater/videos/{vid}/frames?only_detections=true", headers=H["farmer"]).json())
    assert f["annotated_path"]
    assert c.get(f"/api/media/{f['annotated_path']}", headers=H["farmer"]).status_code == 200
    assert c.get(f"/api/media/{f['annotated_path']}", headers=H["farmer2"]).status_code == 404
    assert c.get(f"/api/media/{f['annotated_path']}").status_code == 401


def test_frames_only_mode_produces_no_detections(c, H, tank):
    r = up(c, H, tank, f"{_tmp}/ok.mp4", detector="none", frame_interval_s="1.0")
    assert r.status_code == 201 and r.json()["duplicate_of"]               # same file uploaded again is flagged
    uw_worker.process_one()
    v = c.get(f"/api/underwater/videos/{r.json()['id']}", headers=H["farmer"]).json()
    assert v["status"] == "completed" and v["tracks"] == [] and v["summary"]["unique_tracks_observed"] == 0


def test_dark_video_flagged_low_quality_and_needs_review(c, H, tank):
    p = make_video(f"{_tmp}/dark.mp4", dark=True, seconds=4)
    r = up(c, H, tank, p, detector="none", frame_interval_s="1.0")
    uw_worker.process_one()
    v = c.get(f"/api/underwater/videos/{r.json()['id']}", headers=H["farmer"]).json()
    assert v["status"] == "requires_review"
    assert v["quality"]["frames_usable"] == 0 and v["quality"]["reject_reasons"].get("too_dark", 0) > 0


def test_corrupt_video_marked_failed_not_hidden(c, H, tank, monkeypatch):
    from app.cv import pipeline
    p = make_video(f"{_tmp}/corrupt.mp4", seconds=3)
    r = up(c, H, tank, p, detector="none")
    monkeypatch.setattr(pipeline, "probe", lambda path: (_ for _ in ()).throw(pipeline.VideoError("File is not a readable video")))
    uw_worker.process_one()
    v = c.get(f"/api/underwater/videos/{r.json()['id']}", headers=H["farmer"]).json()
    assert v["status"] == "failed" and "readable" in v["error"]


# --------------------------------------------------------------------------------------------- review & permissions
def test_track_review_and_manual_count(c, H, vid):
    v = c.get(f"/api/underwater/videos/{vid}", headers=H["farmer"]).json()
    n0 = v["summary"]["unique_tracks_observed"]
    t0 = v["tracks"][0]["track_no"]
    r = c.post(f"/api/underwater/videos/{vid}/tracks/{t0}/review", headers=H["farmer"], json={"status": "rejected"}).json()
    assert r["summary"]["unique_tracks_observed"] == n0 - 1 and r["summary"]["tracks_rejected_by_reviewer"] == 1
    m = c.post(f"/api/underwater/videos/{vid}/manual-count", headers=H["farmer"], json={"count": 4, "note": "counted by eye"}).json()
    assert m["validated_count"] == 4 and m["validated_count_by"]
    assert c.post(f"/api/underwater/videos/{vid}/tracks/{t0}/review", headers=H["farmer"], json={"status": "bogus"}).status_code == 422


def test_farm_isolation(c, H, vid):
    for path in (f"/api/underwater/videos/{vid}", f"/api/underwater/videos/{vid}/frames", f"/api/underwater/videos/{vid}/detections"):
        assert c.get(path, headers=H["farmer2"]).status_code == 404
    assert c.post(f"/api/underwater/videos/{vid}/manual-count", headers=H["farmer2"], json={"count": 1}).status_code == 404
    assert c.delete(f"/api/underwater/videos/{vid}", headers=H["farmer2"]).status_code == 404
    assert c.get("/api/underwater/videos", headers=H["farmer2"]).json() == []
    assert c.get("/api/underwater/videos", headers=H["admin"]).json()                     # admin sees all
    # the seeded technician has an active job on this farm: read-only access under the existing policy, never write
    assert c.get(f"/api/underwater/videos/{vid}", headers=H["tech"]).status_code == 200
    assert c.post(f"/api/underwater/videos/{vid}/manual-count", headers=H["tech"], json={"count": 1}).status_code in (403, 404)
    assert c.delete(f"/api/underwater/videos/{vid}", headers=H["tech"]).status_code in (403, 404)


def test_reprocess_and_delete(c, H, vid):
    r = c.post(f"/api/underwater/videos/{vid}/reprocess", headers=H["farmer"], json={"frame_interval_s": 1.0})
    assert r.json()["status"] == "queued"
    uw_worker.process_one()
    v = c.get(f"/api/underwater/videos/{vid}", headers=H["farmer"]).json()
    assert v["status"] == "requires_review" and v["frame_interval_s"] == 1.0
    assert c.delete(f"/api/underwater/videos/{vid}", headers=H["farmer"]).status_code == 200
    assert c.get(f"/api/underwater/videos/{vid}", headers=H["farmer"]).status_code == 404


def test_overview_counts_come_from_database(c, H):
    j = c.get("/api/underwater/overview", headers=H["farmer"]).json()
    assert j["total"] == sum(j["by_status"].values()) and j["total"] >= 3


# --------------------------------------------------------------------------------------------- tracker unit tests
def test_tracker_keeps_ids_for_two_crossing_objects_and_ignores_low_conf_births():
    tr = ByteTracker(high=0.5, low=0.1, min_iou=0.15, max_missed=2, min_hits=3)
    ids = []
    for i in range(10):
        a = [0.05 + 0.02 * i, 0.2, 0.15 + 0.02 * i, 0.3]
        b = [0.8 - 0.02 * i, 0.6, 0.9 - 0.02 * i, 0.7]
        ids.append(tr.update(np.array([a, b]), np.array([0.9, 0.8]), float(i)))
    assert {x[0] for x in ids} == {1} and {x[1] for x in ids} == {2}
    assert len(tr.all_tracks()) == 2
    # a low-confidence-only detection never starts a track
    t2 = ByteTracker()
    assert t2.update(np.array([[0.1, 0.1, 0.2, 0.2]]), np.array([0.3]), 0.0) == [None] and not t2.all_tracks()


def test_tracker_recovers_object_with_low_confidence_frame():
    tr = ByteTracker(high=0.5, low=0.1, min_iou=0.15, max_missed=2, min_hits=3)
    seq = [0.9, 0.9, 0.3, 0.9, 0.9]
    ids = [tr.update(np.array([[0.1 + 0.01 * i, 0.1, 0.2 + 0.01 * i, 0.2]]), np.array([cf]), float(i))[0] for i, cf in enumerate(seq)]
    assert set(ids) == {1}
