"""Underwater video pipeline: validate -> extract frames -> quality -> detect -> track -> summarise.

Detectors
  none               frames + quality only (no detections are produced)
  motion_candidates  classical background subtraction. Finds *moving blobs*. It is NOT a fish detector, is not
                     species-specific, and its output must always be reviewed by a person.
  (trained model)    the model-serving runtime for YOLO-class models is not implemented in this build. A deployed
                     fish/shrimp detection model is registered metadata-only, exactly like the image-screening models.
"""
from __future__ import annotations

import json
import logging
import math
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.common import storage_path
from app.core.config import settings
from app.cv.tracker import ByteTracker
from app.models import Camera, UwDetection, UwFrame, UwTrack, UwVideo
from app.services.notify import raise_alert

log = logging.getLogger("aquasmart.uw")
ALLOWED_EXT = {".mp4", ".m4v", ".mov", ".avi", ".mkv", ".webm"}
DETECTORS = {"none": "Frames and quality only", "motion_candidates": "Motion candidates (not AI, not species-specific)"}
MIN_SHARPNESS, MIN_BRIGHT, MAX_BRIGHT = 15.0, 25.0, 235.0
LIMITATIONS = [
    "Counts describe what the camera could see; they are not the pond population.",
    "Track IDs are temporary within this one video; the same animal can receive several IDs.",
    "Measurements are in image pixels. No camera calibration is applied, so no centimetres or weights are reported.",
]


class VideoError(ValueError):
    """Raised for user-facing validation failures."""


def _probe_opencv(path: Path) -> dict:
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise VideoError("File is not a readable video")
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
        n = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        return {"duration_s": (n / fps) if fps > 0 else 0.0, "fps": round(fps, 3), "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0),
                "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0), "codec": None}
    finally:
        cap.release()


def probe(path: Path) -> dict:
    if shutil.which("ffprobe") is None:          # e.g. a Windows PC without FFmpeg installed: fall back to OpenCV
        return _probe_opencv(path)
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                             capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise VideoError(f"Video inspection failed: {e}") from e
    if out.returncode != 0:
        raise VideoError("File is not a readable video")
    info = json.loads(out.stdout or "{}")
    vs = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if vs is None:
        raise VideoError("No video stream found")
    num, _, den = (vs.get("avg_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    dur = float(vs.get("duration") or info.get("format", {}).get("duration") or 0)
    return {"duration_s": dur, "fps": round(fps, 3), "width": int(vs.get("width") or 0), "height": int(vs.get("height") or 0),
            "codec": vs.get("codec_name")}


def validate_probe(meta: dict):
    if meta["width"] < 64 or meta["height"] < 64:
        raise VideoError("Video resolution is too small to analyse")
    if meta["duration_s"] <= 0:
        raise VideoError("Video has no measurable duration")
    if meta["duration_s"] > settings.MAX_VIDEO_SECONDS:
        raise VideoError(f"Video is longer than the {settings.MAX_VIDEO_SECONDS // 60}-minute limit; split it first")


def frame_quality(img: np.ndarray) -> dict:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return {"sharpness": float(cv2.Laplacian(g, cv2.CV_64F).var()), "brightness": float(g.mean()), "contrast": float(g.std())}


def judge(q: dict) -> tuple[bool, str]:
    if q["brightness"] < MIN_BRIGHT:
        return False, "too_dark"
    if q["brightness"] > MAX_BRIGHT:
        return False, "overexposed"
    if q["sharpness"] < MIN_SHARPNESS:
        return False, "blurred_or_low_visibility"
    return True, ""


class MotionDetector:
    name = "motion_candidates"
    last_motion = 0.0

    def __init__(self):
        self.bg = cv2.createBackgroundSubtractorMOG2(history=30, varThreshold=32, detectShadows=False)
        self.k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))

    def detect(self, img: np.ndarray):
        small = cv2.resize(img, (640, int(640 * img.shape[0] / img.shape[1])))
        m = self.bg.apply(small)
        m = cv2.morphologyEx(cv2.threshold(m, 200, 255, cv2.THRESH_BINARY)[1], cv2.MORPH_OPEN, self.k)
        m = cv2.dilate(m, self.k, iterations=2)
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        h, w = small.shape[:2]
        self.last_motion = float((m > 0).mean())
        out = []
        for c in cnts:
            x, y, bw, bh = cv2.boundingRect(c)
            if bw * bh < 0.0008 * w * h or bw * bh > 0.5 * w * h:        # ignore specks and whole-frame changes
                continue
            out.append(((x / w, y / h, (x + bw) / w, (y + bh) / h), 0.6))
        return out


def run_video(db: Session, video_id: str) -> UwVideo:
    """Process one video end to end. Exceptions are recorded on the video; nothing is swallowed silently."""
    v = db.get(UwVideo, video_id)
    if v is None:
        raise VideoError("Video not found")
    v.status, v.started_at, v.progress, v.error = "processing", datetime.now(timezone.utc), 0.0, ""
    db.commit()
    try:
        _process(db, v)
    except VideoError as e:
        db.rollback(); v = db.get(UwVideo, video_id)
        v.status, v.error, v.finished_at = "failed", str(e)[:500], datetime.now(timezone.utc)
        db.commit()
    except Exception as e:  # noqa: BLE001  (recorded, logged and surfaced; never hidden)
        log.exception("video %s failed", video_id)
        db.rollback(); v = db.get(UwVideo, video_id)
        v.status, v.error, v.finished_at = "failed", f"Processing error: {type(e).__name__}: {e}"[:500], datetime.now(timezone.utc)
        db.commit()
    return db.get(UwVideo, video_id)


def _process(db: Session, v: UwVideo):
    src = storage_path(v.stored_path)
    meta = probe(src)
    validate_probe(meta)
    v.duration_s, v.fps, v.width, v.height, v.codec = meta["duration_s"], meta["fps"], meta["width"], meta["height"], meta["codec"]
    folder = f"farm/{v.farm_id}/uw/{v.id}"
    out_dir = storage_path(folder)
    for sub in ("frames", "annotated"):
        if (out_dir / sub).exists():
            shutil.rmtree(out_dir / sub)
    (out_dir / "frames").mkdir(parents=True, exist_ok=True)
    (out_dir / "annotated").mkdir(parents=True, exist_ok=True)
    db.execute(delete(UwDetection).where(UwDetection.video_id == v.id))
    db.execute(delete(UwTrack).where(UwTrack.video_id == v.id))
    db.execute(delete(UwFrame).where(UwFrame.video_id == v.id))
    db.commit()

    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise VideoError("Video could not be opened for decoding")
    fps = meta["fps"] or 25.0
    step = max(1, int(round(v.frame_interval_s * fps)))
    detector = MotionDetector() if v.detector == "motion_candidates" else None
    tracker = ByteTracker(high=0.5, low=0.1, min_iou=0.15, max_missed=3, min_hits=3)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or int(meta["duration_s"] * fps)
    est_frames = max(1, total // step)
    if est_frames > settings.MAX_FRAMES_PER_VIDEO:
        raise VideoError(f"Settings would extract about {est_frames} frames (limit {settings.MAX_FRAMES_PER_VIDEO}); increase the interval")
    idx = fidx = corrupted = 0
    allframes: list[UwFrame] = []
    while True:
        ok = cap.grab()
        if not ok:
            break
        if idx % step == 0:
            ok, img = cap.retrieve()
            t = idx / fps
            if not ok or img is None or img.size == 0:
                corrupted += 1
            else:
                if img.shape[1] > 1280:
                    img = cv2.resize(img, (1280, int(img.shape[0] * 1280 / img.shape[1])))
                q = frame_quality(img)
                usable, why = judge(q)
                rel = f"{folder}/frames/f{fidx:05d}.jpg"
                cv2.imwrite(str(storage_path(rel)), img, [cv2.IMWRITE_JPEG_QUALITY, 85])
                fr = UwFrame(video_id=v.id, idx=fidx, t_sec=round(t, 3), path=rel, usable=usable, reject_reason=why, **q)
                db.add(fr)
                db.flush()
                dets = detector.detect(img) if (detector and usable) else []
                if detector and usable:
                    fr.motion_score = round(detector.last_motion, 5)
                if detector and not usable:
                    detector.detect(img)        # keep the background model current; results discarded
                if dets:
                    _track_and_annotate(db, v, tracker, fr, dets, img, folder)
                allframes.append(fr)
                fidx += 1
        idx += 1
        if fidx and fidx % 25 == 0:
            v.progress = min(0.9, idx / max(total, 1))
            db.commit()
    cap.release()
    if fidx == 0:
        raise VideoError("No frames could be decoded from this video")

    W = v.width or 1
    for tr in tracker.all_tracks():
        if tr.hits < tracker.min_hits:
            continue
        pts = tr.centres
        path = sum(math.hypot((pts[i][1] - pts[i - 1][1]) * W, (pts[i][2] - pts[i - 1][2]) * (v.height or 1)) for i in range(1, len(pts)))
        dt = pts[-1][0] - pts[0][0]
        ang = math.degrees(math.atan2(pts[-1][2] - pts[0][2], pts[-1][1] - pts[0][1])) if len(pts) > 1 else None
        db.add(UwTrack(video_id=v.id, track_no=tr.no, first_t=tr.t_first, last_t=tr.t_last, n_obs=tr.hits,
                       mean_conf=float(np.mean(tr.confs)), mean_speed_px_s=(path / dt if dt > 0 else None), direction_deg=ang))
    db.flush()

    usable_n = sum(1 for fr in allframes if fr.usable)
    reasons: dict[str, int] = {}
    for fr in allframes:
        if not fr.usable:
            reasons[fr.reject_reason] = reasons.get(fr.reject_reason, 0) + 1
    allf = allframes
    v.quality = {"frames_extracted": fidx, "frames_usable": usable_n, "frames_rejected": fidx - usable_n, "frames_corrupted": corrupted,
                 "reject_reasons": reasons, "mean_sharpness": round(float(np.mean([f.sharpness for f in allf])), 1),
                 "mean_brightness": round(float(np.mean([f.brightness for f in allf])), 1),
                 "mean_contrast": round(float(np.mean([f.contrast for f in allf])), 1),
                 "visibility_note": ("Low sharpness/contrast suggests poor underwater visibility. This is an image-quality indicator, "
                                     "not a turbidity measurement.")}
    db.flush()
    v.summary = build_summary(db, v)
    v.progress, v.finished_at = 1.0, datetime.now(timezone.utc)
    poor = usable_n < max(1, fidx // 2)
    if v.detector == "motion_candidates" or poor:
        v.status = "requires_review"
    else:
        v.status = "completed"
    if v.camera_id:
        cam = db.get(Camera, v.camera_id)
        if cam is not None:
            cam.last_capture_at = v.finished_at
    _alerts(db, v, poor)
    db.commit()


def _alerts(db: Session, v: UwVideo, poor: bool):
    link = f"/underwater/{v.id}"
    raise_alert(db, v.farm_id, v.tank_id, "underwater_inspection", "info", "Underwater inspection processed",
                f"{v.original_name}: {v.quality.get('frames_usable', 0)} usable frames, status {v.status.replace('_', ' ')}.",
                f"uw_done:{v.id}", link)
    if poor:
        raise_alert(db, v.farm_id, v.tank_id, "camera_image_quality", "warning", "Underwater video quality problem",
                    f"{v.original_name}: most frames were unusable ({v.quality.get('reject_reasons', {})}). Check lighting, lens and visibility.",
                    f"uw_quality:{v.id}", link)


def _track_and_annotate(db, v, tracker, fr, dets, img, folder):
    b = np.array([d[0] for d in dets], dtype=float)
    c = np.array([d[1] for d in dets], dtype=float)
    nos = tracker.update(b, c, fr.t_sec)
    fr.n_detections = len(dets)
    ann = img.copy()
    h, w = ann.shape[:2]
    for (box, conf), no in zip(dets, nos):
        db.add(UwDetection(video_id=v.id, frame_id=fr.id, track_no=no, x1=box[0], y1=box[1], x2=box[2], y2=box[3], conf=conf,
                           label="motion_candidate", source="motion_candidate"))
        p1, p2 = (int(box[0] * w), int(box[1] * h)), (int(box[2] * w), int(box[3] * h))
        cv2.rectangle(ann, p1, p2, (80, 211, 47), 2)
        cv2.putText(ann, f"cand {no}" if no else "cand", (p1[0], max(12, p1[1] - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (80, 211, 47), 1, cv2.LINE_AA)
    rel = f"{folder}/annotated/f{fr.idx:05d}.jpg"
    cv2.imwrite(str(storage_path(rel)), ann, [cv2.IMWRITE_JPEG_QUALITY, 80])
    fr.annotated_path = rel


def build_summary(db: Session, v: UwVideo) -> dict:
    frames = db.scalars(select(UwFrame).where(UwFrame.video_id == v.id).order_by(UwFrame.idx)).all()
    tracks = db.scalars(select(UwTrack).where(UwTrack.video_id == v.id)).all()
    live = [t for t in tracks if t.review_status != "rejected"]
    vis = [f.n_detections for f in frames if f.usable]
    prev = (v.summary or {})
    summary = {
        "detector": v.detector, "detector_label": DETECTORS.get(v.detector, v.detector),
        "species_group": v.species_group,
        "observation_kind": "motion candidates" if v.detector == "motion_candidates" else ("none" if v.detector == "none" else "detections"),
        "max_visible_in_a_frame": max(vis) if vis else 0,
        "mean_visible_per_usable_frame": round(float(np.mean(vis)), 2) if vis else 0.0,
        "unique_tracks_observed": len(live),
        "tracks_confirmed_by_reviewer": sum(1 for t in tracks if t.review_status == "confirmed"),
        "tracks_rejected_by_reviewer": sum(1 for t in tracks if t.review_status == "rejected"),
        "estimated_population": None,
        "estimated_population_note": "Not estimated. A limited camera field of view cannot give a pond population; this needs a validated sampling method.",
        "validated_count": prev.get("validated_count"),
        "validated_count_by": prev.get("validated_count_by"),
        "size": {"calibrated": False, "unit": "pixels", "note": "Camera not calibrated; sizes are not converted to centimetres or weight."},
        "model": "No trained detection model is deployed" if v.detector != "model" else "model",
        "limitations": LIMITATIONS,
    }
    for k in ("feeding_analysis", "validated_count_note", "validated_count_at"):
        if k in prev:
            summary[k] = prev[k]
    if v.detector == "motion_candidates":
        summary["limitations"] = LIMITATIONS + ["Motion candidates include any moving object (fish, shrimp, debris, bubbles, camera shake) and miss still animals."]
    return summary
