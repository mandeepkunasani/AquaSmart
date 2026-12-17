from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.access import get_camera, get_farm, get_tank, scope
from app.core.common import audit, save_image, to_dict, utcnow
from app.core.database import get_db
from app.core.security import get_current_user, require_farmer_or_admin
from app.ml import engine as ml
from app.models import Camera, CameraImage, Role, ScreeningRecord, User

router = APIRouter(prefix="/api", tags=["cameras & screening"])
CAMERA_TYPES = ["esp32_cam", "ip_camera", "network_camera", "usb_camera", "action_camera", "underwater_camera", "rtsp_camera"]


class CameraIn(BaseModel):
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(min_length=2, max_length=200)
    camera_type: str
    farm_id: str
    tank_id: str | None = None
    location_desc: str = ""
    address: str = ""
    stream_url: str = Field("", max_length=500)
    connection_method: str = "wifi"
    installed_on: date | None = None
    device_id: str | None = None
    mounting_depth_m: float | None = Field(None, ge=0, le=100)
    resolution: str = Field("", max_length=20)
    frame_rate: float | None = Field(None, gt=0, le=240)
    storage_info: str = Field("", max_length=200)


def cam_out(db: Session, c: Camera, user: User) -> dict:
    last = db.scalar(select(CameraImage).where(CameraImage.camera_id == c.id).order_by(CameraImage.captured_at.desc()).limit(1))
    d = to_dict(c, extra={"last_snapshot": last.path if last else None,
                          "last_snapshot_at": last.captured_at.isoformat() if last else None,
                          "live_supported": bool(c.stream_url)})
    if user.role == Role.TECHNICIAN:
        d["address"] = d["stream_url"] = ""
    return d


@router.get("/cameras")
def list_cameras(tank_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = scope(select(Camera).order_by(Camera.code), Camera.farm_id, db, user)
    if tank_id:
        stmt = stmt.where(Camera.tank_id == tank_id)
    return [cam_out(db, c, user) for c in db.scalars(stmt)]


def _validate(db, user, body: CameraIn):
    if body.camera_type not in CAMERA_TYPES:
        raise HTTPException(422, f"camera_type must be one of {CAMERA_TYPES}")
    if body.stream_url and not body.stream_url.lower().startswith(("http://", "https://", "rtsp://")):
        raise HTTPException(422, "stream_url must be http(s):// or rtsp://")
    get_farm(db, user, body.farm_id, write=True)
    if body.tank_id and get_tank(db, user, body.tank_id, write=True).farm_id != body.farm_id:
        raise HTTPException(422, "Tank does not belong to this farm")


@router.post("/cameras", status_code=201)
def create_camera(body: CameraIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    _validate(db, user, body)
    if db.scalar(select(Camera).where(Camera.code == body.code)):
        raise HTTPException(409, "Camera ID already exists")
    c = Camera(**body.model_dump())
    db.add(c)
    db.flush()
    audit(db, user, "CAMERA_REGISTERED", "camera", c.id, request, code=c.code)
    db.commit()
    return cam_out(db, c, user)


@router.patch("/cameras/{camera_id}")
def update_camera(camera_id: str, body: CameraIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    c = get_camera(db, user, camera_id, write=True)
    _validate(db, user, body)
    for k, v in body.model_dump(exclude={"code"}).items():
        setattr(c, k, v)
    audit(db, user, "CAMERA_UPDATED", "camera", c.id, request)
    db.commit()
    return cam_out(db, c, user)


@router.delete("/cameras/{camera_id}")
def delete_camera(camera_id: str, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    c = get_camera(db, user, camera_id, write=True)
    audit(db, user, "CAMERA_DELETED", "camera", c.id, request)
    db.delete(c)
    db.commit()
    return {"ok": True}


class Maintenance(BaseModel):
    note: str = Field(min_length=3, max_length=300)


@router.post("/cameras/{camera_id}/maintenance", status_code=201)
def add_maintenance(camera_id: str, body: Maintenance, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Maintenance entries may be added by the owner, an admin, or a technician with an active job on the farm (read access)."""
    c = get_camera(db, user, camera_id, write=user.role != Role.TECHNICIAN)
    c.maintenance_log = [*(c.maintenance_log or []), {"at": utcnow().isoformat(), "by": user.full_name, "role": user.role.value, "note": body.note}]
    audit(db, user, "CAMERA_MAINTENANCE", "camera", c.id, request)
    db.commit()
    return c.maintenance_log


@router.get("/cameras/{camera_id}/snapshots")
def snapshots(camera_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = get_camera(db, user, camera_id)
    return [to_dict(i) for i in db.scalars(select(CameraImage).where(CameraImage.camera_id == c.id)
                                           .order_by(CameraImage.captured_at.desc()).limit(100))]


@router.post("/cameras/{camera_id}/snapshots", status_code=201)
async def upload_snapshot(camera_id: str, file: UploadFile = File(...), user: User = Depends(require_farmer_or_admin),
                          db: Session = Depends(get_db)):
    """Manual image capture/upload (browser camera or file) associated with a camera."""
    c = get_camera(db, user, camera_id, write=True)
    rel = await save_image(file, f"farm/{c.farm_id}/cameras/{c.id}")
    img = CameraImage(camera_id=c.id, farm_id=c.farm_id, tank_id=c.tank_id, path=rel, source="upload", uploaded_by=user.id)
    db.add(img)
    db.commit()
    return to_dict(img)


# ------------------------------------------------------------------------------- fish / shrimp screening
@router.get("/screening/{group}")
def list_screening(group: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if group not in ("fish", "shrimp"):
        raise HTTPException(404, "Not found")
    stmt = scope(select(ScreeningRecord).where(ScreeningRecord.group == group).order_by(ScreeningRecord.created_at.desc()),
                 ScreeningRecord.farm_id, db, user)
    return [to_dict(r) for r in db.scalars(stmt.limit(300))]


@router.post("/screening/{group}", status_code=201)
async def screen(group: str, request: Request, tank_id: str = Form(...), notes: str = Form("", max_length=1000),
                 file: UploadFile = File(...), user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    if group not in ("fish", "shrimp"):
        raise HTTPException(404, "Not found")
    t = get_tank(db, user, tank_id, write=True)
    if t.profile.group.lower() != group:
        raise HTTPException(422, f"Selected tank is a {t.profile.group} tank")
    rel = await save_image(file, f"farm/{t.farm_id}/screening")
    mv = ml.deployed_version(db, f"{group}_image")
    rec = ScreeningRecord(group=group, farm_id=t.farm_id, tank_id=t.id, species=t.species_name, image_path=rel,
                          created_by=user.id, farmer_notes=notes, model_status="no_model_deployed")
    if mv is not None:
        # Image models are registered metadata-only in this build (no controlled image-serving runtime yet).
        rec.model_status, rec.model_version_id = "model_registered_not_servable", mv.id
    db.add(rec)
    audit(db, user, "SCREENING_UPLOADED", "screening", rec.id, request, group=group)
    db.commit()
    return {**to_dict(rec), "message": (
        "Image saved for expert review. No validated image-classification model is deployed, so no automatic result is shown. "
        "Any future AI result will be a screening suggestion, never a confirmed diagnosis.")}


class ExpertReview(BaseModel):
    expert_status: str = Field(pattern="^(confirmed|rejected|pending)$")
    expert_notes: str = Field("", max_length=2000)
    predicted_class: str | None = Field(None, max_length=100)
    lab_status: str | None = Field(None, pattern="^(not_tested|requested|positive|negative)$")


@router.post("/screening/record/{record_id}/review")
def review(record_id: str, body: ExpertReview, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Expert/technician/admin records a visual assessment. Labelled as expert opinion; lab status tracked separately."""
    rec = db.get(ScreeningRecord, record_id)
    if rec is None:
        raise HTTPException(404, "Not found")
    get_farm(db, user, rec.farm_id)
    if user.role == Role.FARMER:
        raise HTTPException(403, "Only experts, technicians or administrators can review screenings")
    rec.expert_status, rec.expert_notes, rec.expert_id = body.expert_status, body.expert_notes, user.id
    if body.predicted_class:
        rec.predicted_class = body.predicted_class
    if body.lab_status:
        rec.lab_status = body.lab_status
    audit(db, user, "SCREENING_REVIEWED", "screening", rec.id, request, status=body.expert_status)
    db.commit()
    return to_dict(rec)
