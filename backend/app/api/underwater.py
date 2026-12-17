"""AquaSmart Underwater Intelligence: video import, background processing, review.

All data is farm-scoped through core.access (404 for foreign resources). Files live under farm/<farm_id>/uw/... so the
existing /api/media endpoint applies the same farm-level permission to them.
"""
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import get_camera, get_farm, get_owned, get_tank, scope
from app.core.common import audit, sha256 as _sha, storage_path, to_dict, utcnow
from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, require_farmer_or_admin
from app.cv import pipeline
from app.ml import engine as ml
import statistics

from app.models import (Camera, FeedingRecord, LengthWeightParam, Role, Tank, User, UwCalibration, UwDetection, UwFrame, UwTrack, UwVideo)

router = APIRouter(prefix="/api/underwater", tags=["underwater intelligence"])
FRAME_INTERVALS = (0.5, 1.0, 2.0, 5.0)


def _vid(db: Session, user: User, vid: str, write: bool = False) -> UwVideo:
    return get_owned(db, user, UwVideo, vid, write)


def _out(v: UwVideo) -> dict:
    return to_dict(v, exclude={"stored_path"}, extra={"detector_label": pipeline.DETECTORS.get(v.detector, v.detector)})


@router.get("/capabilities")
def capabilities(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    deployed = {t: ml.deployed_version(db, t) is not None for t in ("fish_detection", "shrimp_detection")}
    return {
        "video_formats": sorted(pipeline.ALLOWED_EXT), "max_video_mb": settings.MAX_VIDEO_MB, "max_video_minutes": settings.MAX_VIDEO_SECONDS // 60,
        "frame_intervals_s": list(FRAME_INTERVALS), "detectors": pipeline.DETECTORS,
        "trained_detection_model_deployed": deployed,
        "trained_model_serving_available": False,
        "notes": ["No trained fish or shrimp detection model is deployed or servable in this build. Detection requires a model trained and "
                  "evaluated on real underwater footage.",
                  "Action cameras that record to a microSD card are supported by importing the video file; a live network stream is not required."],
    }


async def _save_video(file: UploadFile, folder: str) -> tuple[str, int, str]:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in pipeline.ALLOWED_EXT:
        raise HTTPException(422, f"Unsupported video type. Allowed: {', '.join(sorted(pipeline.ALLOWED_EXT))}")
    rel = f"{folder}/{uuid.uuid4().hex}{ext}"
    dest = storage_path(rel)
    dest.parent.mkdir(parents=True, exist_ok=True)
    limit, size = settings.MAX_VIDEO_MB * 1024 * 1024, 0
    import hashlib
    h = hashlib.sha256()
    try:
        with dest.open("wb") as fh:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"Video exceeds {settings.MAX_VIDEO_MB} MB")
                h.update(chunk)
                fh.write(chunk)
        if size == 0:
            raise HTTPException(422, "Empty file")
        meta = pipeline.probe(dest)
        pipeline.validate_probe(meta)
    except pipeline.VideoError as e:
        dest.unlink(missing_ok=True)
        raise HTTPException(422, str(e)) from e
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    return rel, size, h.hexdigest()


@router.post("/videos", status_code=201)
async def upload_video(request: Request, tank_id: str = Form(...), species_group: str = Form("fish"), camera_id: str = Form(""),
                       frame_interval_s: float = Form(1.0), detector: str = Form("motion_candidates"), notes: str = Form("", max_length=1000),
                       file: UploadFile = File(...), user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    t = get_tank(db, user, tank_id, write=True)
    if species_group not in ("fish", "shrimp"):
        raise HTTPException(422, "species_group must be fish or shrimp")
    if t.profile.group.lower() != species_group:
        raise HTTPException(422, f"Selected tank is a {t.profile.group} tank")
    if detector not in pipeline.DETECTORS:
        raise HTTPException(422, f"detector must be one of {list(pipeline.DETECTORS)}")
    if frame_interval_s not in FRAME_INTERVALS:
        raise HTTPException(422, f"frame_interval_s must be one of {list(FRAME_INTERVALS)}")
    cam = None
    if camera_id:
        cam = get_camera(db, user, camera_id, write=True)
        if cam.farm_id != t.farm_id:
            raise HTTPException(422, "Camera does not belong to this farm")
    rel, size, digest = await _save_video(file, f"farm/{t.farm_id}/uw/uploads")
    dup = db.scalar(select(UwVideo).where(UwVideo.farm_id == t.farm_id, UwVideo.sha256 == digest))
    v = UwVideo(farm_id=t.farm_id, tank_id=t.id, camera_id=cam.id if cam else None, species_group=species_group,
                original_name=(file.filename or "video")[:200], stored_path=rel, sha256=digest, size_bytes=size,
                frame_interval_s=frame_interval_s, detector=detector, notes=notes, uploaded_by=user.id, status="queued")
    db.add(v)
    db.flush()
    audit(db, user, "UW_VIDEO_UPLOADED", "uw_video", v.id, request, size=size, detector=detector)
    db.commit()
    return {**_out(v), "duplicate_of": dup.id if dup else None}


@router.get("/videos")
def list_videos(tank_id: str | None = None, status: str | None = None, limit: int = 100,
                user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = scope(select(UwVideo).order_by(UwVideo.created_at.desc()), UwVideo.farm_id, db, user)
    if tank_id:
        stmt = stmt.where(UwVideo.tank_id == tank_id)
    if status:
        stmt = stmt.where(UwVideo.status == status)
    return [_out(v) for v in db.scalars(stmt.limit(min(limit, 300)))]


@router.get("/videos/{video_id}")
def video_detail(video_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    v = _vid(db, user, video_id)
    tracks = db.scalars(select(UwTrack).where(UwTrack.video_id == v.id).order_by(UwTrack.track_no)).all()
    cal = db.scalar(select(UwCalibration).where(UwCalibration.video_id == v.id))
    return {**_out(v), "video_path": v.stored_path, "tracks": [to_dict(t) for t in tracks], "calibration": to_dict(cal) if cal else None}


@router.get("/videos/{video_id}/frames")
def frames(video_id: str, only_detections: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    v = _vid(db, user, video_id)
    stmt = select(UwFrame).where(UwFrame.video_id == v.id).order_by(UwFrame.idx)
    if only_detections:
        stmt = stmt.where(UwFrame.n_detections > 0)
    return [to_dict(f) for f in db.scalars(stmt.limit(2000))]


@router.get("/videos/{video_id}/detections")
def detections(video_id: str, frame_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    v = _vid(db, user, video_id)
    stmt = select(UwDetection).where(UwDetection.video_id == v.id)
    if frame_id:
        stmt = stmt.where(UwDetection.frame_id == frame_id)
    return [to_dict(d) for d in db.scalars(stmt.limit(5000))]


class Reprocess(BaseModel):
    frame_interval_s: float | None = None
    detector: str | None = None


@router.post("/videos/{video_id}/reprocess")
def reprocess(video_id: str, body: Reprocess, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    v = _vid(db, user, video_id, write=True)
    if v.status == "processing":
        raise HTTPException(409, "Video is currently being processed")
    if body.frame_interval_s is not None:
        if body.frame_interval_s not in FRAME_INTERVALS:
            raise HTTPException(422, f"frame_interval_s must be one of {list(FRAME_INTERVALS)}")
        v.frame_interval_s = body.frame_interval_s
    if body.detector is not None:
        if body.detector not in pipeline.DETECTORS:
            raise HTTPException(422, f"detector must be one of {list(pipeline.DETECTORS)}")
        v.detector = body.detector
    v.status, v.error, v.progress, v.summary = "queued", "", 0.0, {}
    audit(db, user, "UW_VIDEO_REQUEUED", "uw_video", v.id, request)
    db.commit()
    return _out(v)


class TrackReview(BaseModel):
    status: str = Field(pattern="^(confirmed|rejected|auto)$")


@router.post("/videos/{video_id}/tracks/{track_no}/review")
def review_track(video_id: str, track_no: int, body: TrackReview, request: Request,
                 user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    v = _vid(db, user, video_id, write=True)
    t = db.scalar(select(UwTrack).where(UwTrack.video_id == v.id, UwTrack.track_no == track_no))
    if t is None:
        raise HTTPException(404, "Track not found")
    t.review_status, t.reviewed_by = body.status, user.id
    db.flush()
    v.summary = pipeline.build_summary(db, v)
    audit(db, user, "UW_TRACK_REVIEWED", "uw_video", v.id, request, track=track_no, status=body.status)
    db.commit()
    return {"track": to_dict(t), "summary": v.summary}


class ManualCount(BaseModel):
    count: int = Field(ge=0, le=100000)
    note: str = Field("", max_length=500)


@router.post("/videos/{video_id}/manual-count")
def manual_count(video_id: str, body: ManualCount, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    """A person's own count of animals in this footage. Stored as 'validated count' with who recorded it."""
    v = _vid(db, user, video_id, write=True)
    s = dict(v.summary or {})
    s.update(validated_count=body.count, validated_count_by=user.full_name if hasattr(user, "full_name") else user.id,
             validated_count_note=body.note, validated_count_at=utcnow().isoformat())
    v.summary = s
    audit(db, user, "UW_MANUAL_COUNT", "uw_video", v.id, request, count=body.count)
    db.commit()
    return v.summary


@router.delete("/videos/{video_id}")
def delete_video(video_id: str, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    import shutil
    v = _vid(db, user, video_id, write=True)
    if v.status == "processing":
        raise HTTPException(409, "Video is currently being processed")
    shutil.rmtree(storage_path(f"farm/{v.farm_id}/uw/{v.id}"), ignore_errors=True)
    storage_path(v.stored_path).unlink(missing_ok=True)
    audit(db, user, "UW_VIDEO_DELETED", "uw_video", v.id, request)
    db.delete(v)
    db.commit()
    return {"ok": True}


@router.get("/overview")
def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    base = scope(select(UwVideo.status, func.count()).group_by(UwVideo.status), UwVideo.farm_id, db, user)
    by_status = {s: n for s, n in db.execute(base)}
    recent = scope(select(UwVideo).order_by(UwVideo.created_at.desc()).limit(5), UwVideo.farm_id, db, user)
    return {"by_status": by_status, "total": sum(by_status.values()), "queue": by_status.get("queued", 0) + by_status.get("processing", 0),
            "recent": [_out(v) for v in db.scalars(recent)]}


# ------------------------------------------------------------------------------------------ calibration, size, biomass
class CalibrationIn(BaseModel):
    reference_length_cm: float = Field(gt=0, le=1000)
    reference_pixels: float = Field(gt=0, le=20000)
    reference_note: str = Field("", max_length=300)


@router.put("/videos/{video_id}/calibration")
def set_calibration(video_id: str, body: CalibrationIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    """Reference-object calibration: an object of known length, at the same distance as the animals, measured in pixels."""
    v = _vid(db, user, video_id, write=True)
    ppc = body.reference_pixels / body.reference_length_cm
    if not 0.2 <= ppc <= 5000:
        raise HTTPException(422, f"Implausible scale ({ppc:.2f} px/cm). Re-measure the reference object in the video frame.")
    cal = db.scalar(select(UwCalibration).where(UwCalibration.video_id == v.id))
    if cal is None:
        cal = UwCalibration(video_id=v.id, reference_length_cm=0, reference_pixels=0, pixels_per_cm=0)
        db.add(cal)
    cal.camera_id, cal.reference_length_cm, cal.reference_pixels = v.camera_id, body.reference_length_cm, body.reference_pixels
    cal.pixels_per_cm, cal.reference_note, cal.created_by = ppc, body.reference_note, user.id
    if v.camera_id:
        cam = db.get(Camera, v.camera_id)
        if cam:
            cam.calibration_status = "reference_object"
    audit(db, user, "UW_CALIBRATED", "uw_video", v.id, request, pixels_per_cm=round(ppc, 3))
    db.commit()
    return to_dict(cal)


@router.delete("/videos/{video_id}/calibration")
def clear_calibration(video_id: str, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    v = _vid(db, user, video_id, write=True)
    cal = db.scalar(select(UwCalibration).where(UwCalibration.video_id == v.id))
    if cal:
        db.delete(cal)
        db.commit()
    return {"ok": True}


class TrackLength(BaseModel):
    length_cm: float | None = Field(None, gt=0, le=300)


@router.put("/videos/{video_id}/tracks/{track_no}/length")
def set_track_length(video_id: str, track_no: int, body: TrackLength, request: Request,
                     user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    """Expert-entered body length for one track (overrides any bounding-box estimate)."""
    v = _vid(db, user, video_id, write=True)
    t = db.scalar(select(UwTrack).where(UwTrack.video_id == v.id, UwTrack.track_no == track_no))
    if t is None:
        raise HTTPException(404, "Track not found")
    t.manual_length_cm, t.reviewed_by = body.length_cm, user.id
    audit(db, user, "UW_TRACK_LENGTH", "uw_video", v.id, request, track=track_no, length_cm=body.length_cm)
    db.commit()
    return to_dict(t)


def _track_lengths(db: Session, v: UwVideo, cal: UwCalibration | None, confirmed_only: bool) -> list[dict]:
    tracks = db.scalars(select(UwTrack).where(UwTrack.video_id == v.id, UwTrack.review_status != "rejected")).all()
    if confirmed_only:
        tracks = [t for t in tracks if t.review_status == "confirmed"]
    W, H = v.width or 1, v.height or 1
    out = []
    for t in tracks:
        ds = db.scalars(select(UwDetection).where(UwDetection.video_id == v.id, UwDetection.track_no == t.track_no)).all()
        px = statistics.median([max((d.x2 - d.x1) * W, (d.y2 - d.y1) * H) for d in ds]) if ds else None
        row = {"track_no": t.track_no, "box_long_side_px": round(px, 1) if px else None, "length_cm": None, "basis": "pixels_only"}
        if t.manual_length_cm:
            row.update(length_cm=t.manual_length_cm, basis="manual_expert")
        elif cal and px:
            row.update(length_cm=round(px / cal.pixels_per_cm, 1), basis="calibrated_bounding_box")
        out.append(row)
    return out


@router.get("/videos/{video_id}/size")
def size_estimate(video_id: str, confirmed_only: bool = True, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    v = _vid(db, user, video_id)
    cal = db.scalar(select(UwCalibration).where(UwCalibration.video_id == v.id))
    rows = _track_lengths(db, v, cal, confirmed_only)
    cm = [r["length_cm"] for r in rows if r["length_cm"]]
    hist = None
    if len(cm) >= 2 and max(cm) > min(cm):
        lo, hi, n = min(cm), max(cm), 5
        step = (hi - lo) / n
        hist = [{"from": round(lo + i * step, 1), "to": round(lo + (i + 1) * step, 1),
                 "count": sum(1 for x in cm if lo + i * step <= x < lo + (i + 1) * step or (i == n - 1 and x == hi))} for i in range(n)]
    warnings = []
    if cal is None and not any(r["basis"] == "manual_expert" for r in rows):
        warnings.append("Not calibrated: values are bounding-box sizes in pixels, not centimetres.")
    if any(r["basis"] == "calibrated_bounding_box" for r in rows):
        warnings.append("Calibrated bounding-box size is NOT a verified body length. It is only valid for animals at the same distance "
                        "as the reference object, and a box includes tail, posture and motion blur. Treat it as an estimate; prefer expert lengths.")
    if confirmed_only and not rows:
        warnings.append("No tracks have been confirmed by a reviewer yet.")
    return {"calibrated": cal is not None, "pixels_per_cm": cal.pixels_per_cm if cal else None, "confirmed_only": confirmed_only,
            "tracks": rows, "n_with_length_cm": len(cm), "mean_length_cm": round(statistics.mean(cm), 1) if cm else None,
            "min_length_cm": min(cm) if cm else None, "max_length_cm": max(cm) if cm else None, "distribution": hist, "warnings": warnings}


class LWIn(BaseModel):
    species_key: str = Field(min_length=2, max_length=60)
    a: float = Field(gt=0, lt=100)
    b: float = Field(gt=1.5, lt=4.5)
    source: str = Field(min_length=5, max_length=300)
    validated: bool = False


@router.get("/length-weight")
def list_lw(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [to_dict(p) for p in db.scalars(select(LengthWeightParam).order_by(LengthWeightParam.species_key, LengthWeightParam.created_at.desc()))]


@router.post("/length-weight", status_code=201)
def add_lw(body: LWIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != Role.SUPER_ADMIN:
        raise HTTPException(403, "Only administrators can register length-weight parameters")
    p = LengthWeightParam(**body.model_dump(), created_by=user.id)
    db.add(p)
    db.flush()
    audit(db, user, "LW_PARAM_ADDED", "length_weight", p.id, request, species=body.species_key)
    db.commit()
    return to_dict(p)


@router.delete("/length-weight/{pid}")
def del_lw(pid: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != Role.SUPER_ADMIN:
        raise HTTPException(403, "Only administrators can remove length-weight parameters")
    p = db.get(LengthWeightParam, pid)
    if p is None:
        raise HTTPException(404, "Not found")
    audit(db, user, "LW_PARAM_REMOVED", "length_weight", pid, request)
    db.delete(p)
    db.commit()
    return {"ok": True}


@router.get("/videos/{video_id}/biomass")
def biomass(video_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Average weight of tracked animals from lengths using a registered species-specific W = a*L^b. Never a pond total from video."""
    v = _vid(db, user, video_id)
    tank = db.get(Tank, v.tank_id) if v.tank_id else None
    cal = db.scalar(select(UwCalibration).where(UwCalibration.video_id == v.id))
    rows = [r for r in _track_lengths(db, v, cal, True) if r["length_cm"]]
    key = tank.profile.key if tank else None
    p = db.scalar(select(LengthWeightParam).where(LengthWeightParam.species_key == key).order_by(LengthWeightParam.created_at.desc())) if key else None
    base = {"species_key": key, "n_tracks_with_length": len(rows)}
    if p is None:
        return {**base, "available": False, "reason": f"No length-weight parameters are registered for '{key}'. An administrator must add species-specific values with a source."}
    if not rows:
        return {**base, "available": False, "reason": "No confirmed tracks have a calibrated or expert-entered length."}
    w = [p.a * (r["length_cm"] ** p.b) for r in rows]
    avg = statistics.mean(w)
    pop = tank.current_population if tank else None
    return {**base, "available": True, "avg_weight_g": round(avg, 1), "tracked_total_g": round(sum(w), 1),
            "indicative_pond_biomass_kg": round(avg * pop / 1000, 1) if pop else None,
            "indicative_note": "Uses the population recorded in your farm records, not a count from video." if pop else "No stocked population recorded.",
            "parameters": {"a": p.a, "b": p.b, "source": p.source, "validated": p.validated},
            "length_basis": sorted({r["basis"] for r in rows}),
            "warnings": ["Estimate only. Accuracy depends on calibration, species parameters and sample size, and has not been validated against weighed samples."
                         + ("" if p.validated else " The length-weight parameters are marked NOT validated.")]}


# ------------------------------------------------------------------------------------------------- feeding intelligence
class FeedingIn(BaseModel):
    feed_start_s: float = Field(ge=0, le=7200)
    window_s: float = Field(60, ge=5, le=600)
    feeding_record_id: str | None = None


@router.post("/videos/{video_id}/feeding-analysis")
def feeding_analysis(video_id: str, body: FeedingIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    """Compares visible motion activity in the window before and after feed was added. It does not measure feed intake."""
    v = _vid(db, user, video_id, write=True)
    if v.detector != "motion_candidates":
        raise HTTPException(422, "Feeding analysis needs a video processed with the motion detector (it provides the motion measure)")
    if body.feeding_record_id:
        rec = db.get(FeedingRecord, body.feeding_record_id)
        if rec is None or rec.tank_id != v.tank_id:
            raise HTTPException(404, "Feeding record not found for this tank")
    fr = db.scalars(select(UwFrame).where(UwFrame.video_id == v.id, UwFrame.usable.is_(True))).all()
    t0, w = body.feed_start_s, body.window_s
    before = [f for f in fr if t0 - w <= f.t_sec < t0]
    after = [f for f in fr if t0 <= f.t_sec < t0 + w]
    res = {"feed_start_s": t0, "window_s": w, "feeding_record_id": body.feeding_record_id, "frames_before": len(before), "frames_after": len(after),
           "analysed_at": utcnow().isoformat(),
           "uneaten_feed_detection": "not available (no trained model)",
           "note": "Observed change in visible motion only. This is not feed consumption, intake or appetite, and open-pond footage cannot measure those."}
    if len(before) < 3 or len(after) < 3:
        res.update(result="insufficient_data", message="Need at least 3 usable frames before and after the feeding time. Use a longer clip or a shorter frame interval.")
    else:
        mb, ma = statistics.mean(f.motion_score for f in before), statistics.mean(f.motion_score for f in after)
        cb, ca = statistics.mean(f.n_detections for f in before), statistics.mean(f.n_detections for f in after)
        ratio = (ma / mb) if mb > 0 else None
        res.update(motion_before=round(mb, 5), motion_after=round(ma, 5), motion_ratio=round(ratio, 2) if ratio else None,
                   candidates_before=round(cb, 2), candidates_after=round(ca, 2),
                   result=("activity_increased" if ratio >= 1.5 else "activity_decreased" if ratio <= 0.67 else "no_clear_change") if ratio else "baseline_motionless")
    s = dict(v.summary or {})
    s["feeding_analysis"] = res
    v.summary = s
    audit(db, user, "UW_FEEDING_ANALYSIS", "uw_video", v.id, request, result=res["result"])
    db.commit()
    return res


@router.get("/feeding-report")
def feeding_report(tank_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = scope(select(UwVideo).order_by(UwVideo.created_at.desc()), UwVideo.farm_id, db, user)
    if tank_id:
        stmt = stmt.where(UwVideo.tank_id == tank_id)
    rows = []
    for v in db.scalars(stmt.limit(300)):
        fa = (v.summary or {}).get("feeding_analysis")
        if fa:
            rows.append({"video_id": v.id, "video": v.original_name, "tank_id": v.tank_id, "analysed_at": fa.get("analysed_at"),
                         "result": fa.get("result"), "motion_ratio": fa.get("motion_ratio"), "feed_start_s": fa.get("feed_start_s")})
    return {"generated_at": utcnow().isoformat(), "rows": rows,
            "limitations": ["Observed motion activity only; not measured feed quantity or verified consumption.",
                            "Feed quantities come from your manual Feeding Records or future feeder/weight sensors."]}
