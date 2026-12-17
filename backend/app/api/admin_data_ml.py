"""ADMIN-ONLY dataset management + ML model registry/deployment.
Router-level require_admin: no dataset or model-management endpoint exists outside /api/admin."""
from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.common import audit, read_limited, to_dict, utcnow
from app.core.config import settings
from app.core.database import get_db
from app.core.security import require_admin
from app.ml import engine as ml
from app.models import AuditLog, Dataset, DatasetVersion, MLModel, MLModelVersion, Prediction, Tank, User
from app.services.dataset_validation import ValidationError, check_extension_and_magic, validate_bytes

router = APIRouter(prefix="/api/admin", tags=["admin: datasets & ML"], dependencies=[Depends(require_admin)])
CATEGORIES = ["water_quality", "dissolved_oxygen", "fish_images", "shrimp_images", "feeding", "mortality", "aerator_performance",
              "weather", "sensor_faults", "laboratory", "other"]
SOURCES = ["synthetic", "public_dataset", "aquasmart_hardware", "expert_verified", "unverified"]
TRANSITIONS = {"uploaded": {"rejected", "archived"}, "validated": {"approved", "rejected", "archived"},
               "validation_failed": {"rejected", "archived"}, "approved": {"archived"}, "rejected": {"archived"}, "archived": set()}


def v_out(v: DatasetVersion) -> dict:
    return to_dict(v)


def d_out(d: Dataset) -> dict:
    return to_dict(d, extra={"latest_version": v_out(d.versions[-1]) if d.versions else None, "version_count": len(d.versions)})


def _get(db, did) -> Dataset:
    d = db.get(Dataset, did)
    if d is None:
        raise HTTPException(404, "Dataset not found")
    return d


def _store(db: Session, d: Dataset, user: User, filename: str, raw: bytes, notes: str) -> DatasetVersion:
    try:
        ext = check_extension_and_magic(filename, raw[:16])
    except ValidationError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))
    sha = hashlib.sha256(raw).hexdigest()
    dup = db.scalar(select(DatasetVersion).where(DatasetVersion.sha256 == sha))
    if dup:
        raise HTTPException(409, f"Identical file already registered (dataset {dup.dataset.name} v{dup.version_number})")
    n = max((v.version_number for v in d.versions), default=0) + 1
    rel = Path(d.id) / f"v{n}_{uuid.uuid4().hex}{ext}"
    dest = settings.DATASET_STORAGE_DIR / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(raw)
    v = DatasetVersion(dataset_id=d.id, version_number=n, original_filename=Path(filename).name[:300], stored_path=str(rel),
                       file_format=ext.lstrip("."), size_bytes=len(raw), sha256=sha, notes=notes, uploaded_by=user.id)
    d.versions.append(v)
    res = validate_bytes(v.original_filename, raw)
    v.validation_status, v.quality_summary, v.labels = res["status"], res["summary"], res["labels"]
    v.row_count, v.column_count = res["summary"].get("rows"), res["summary"].get("columns")
    d.status = "validation_failed" if res["status"] == "failed" else "validated"
    return v


# ------------------------------------------------------------------------------- datasets
@router.get("/datasets/stats")
def ds_stats(db: Session = Depends(get_db)):
    return {"total_datasets": db.scalar(select(func.count()).select_from(Dataset)) or 0,
            "total_versions": db.scalar(select(func.count()).select_from(DatasetVersion)) or 0,
            "total_rows": db.scalar(select(func.coalesce(func.sum(DatasetVersion.row_count), 0))) or 0,
            "by_status": dict(db.execute(select(Dataset.status, func.count()).group_by(Dataset.status)).all()),
            "by_source_type": dict(db.execute(select(Dataset.source_type, func.count()).group_by(Dataset.source_type)).all()),
            "by_category": dict(db.execute(select(Dataset.category, func.count()).group_by(Dataset.category)).all())}


@router.get("/datasets")
def ds_list(category: str | None = None, status_: str | None = Query(None, alias="status"), source_type: str | None = None,
            q: str | None = None, db: Session = Depends(get_db)):
    stmt = select(Dataset).order_by(Dataset.updated_at.desc())
    for col, val in ((Dataset.category, category), (Dataset.status, status_), (Dataset.source_type, source_type)):
        if val:
            stmt = stmt.where(col == val)
    if q:
        stmt = stmt.where(Dataset.name.ilike(f"%{q}%"))
    return [d_out(d) for d in db.scalars(stmt)]


@router.post("/datasets", status_code=201)
async def ds_create(request: Request, file: UploadFile = File(...), name: str = Form(..., min_length=3, max_length=200),
                    category: str = Form(...), source_type: str = Form(...), license: str = Form(..., min_length=2),
                    source: str = Form(""), species: str = Form("mixed"), description: str = Form(""), notes: str = Form(""),
                    admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if category not in CATEGORIES or source_type not in SOURCES:
        raise HTTPException(422, "Invalid category or source_type")
    if db.scalar(select(Dataset).where(Dataset.name == name)):
        raise HTTPException(409, "A dataset with this name exists — upload a new version instead")
    raw = await read_limited(file, settings.MAX_UPLOAD_MB)
    d = Dataset(name=name, category=category, source_type=source_type, license=license, source=source, species=species,
                description=description, created_by=admin.id)
    db.add(d)
    db.flush()
    v = _store(db, d, admin, file.filename or "upload", raw, notes)
    audit(db, admin, "DATASET_UPLOADED", "dataset", d.id, request, version=v.version_number, sha256=v.sha256, validation=v.validation_status)
    db.commit()
    return d_out(d)


@router.get("/datasets/{did}")
def ds_get(did: str, db: Session = Depends(get_db)):
    return d_out(_get(db, did))


@router.get("/datasets/{did}/versions")
def ds_versions(did: str, db: Session = Depends(get_db)):
    return [v_out(v) for v in _get(db, did).versions]


@router.post("/datasets/{did}/versions", status_code=201)
async def ds_add_version(did: str, request: Request, file: UploadFile = File(...), notes: str = Form(""),
                         admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    d = _get(db, did)
    if d.status == "archived":
        raise HTTPException(409, "Archived datasets cannot receive new versions")
    raw = await read_limited(file, settings.MAX_UPLOAD_MB)
    v = _store(db, d, admin, file.filename or "upload", raw, notes)
    audit(db, admin, "DATASET_VERSION_ADDED", "dataset", d.id, request, version=v.version_number)
    db.commit()
    return d_out(d)


@router.post("/datasets/{did}/validate")
def ds_validate(did: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    d = _get(db, did)
    if not d.versions or d.status in ("approved", "archived"):
        raise HTTPException(409, "Nothing to validate in this state")
    v = d.versions[-1]
    res = validate_bytes(v.original_filename, (settings.DATASET_STORAGE_DIR / v.stored_path).read_bytes())
    v.validation_status, v.quality_summary, v.labels = res["status"], res["summary"], res["labels"]
    d.status = "validation_failed" if res["status"] == "failed" else "validated"
    audit(db, admin, "DATASET_VALIDATED", "dataset", d.id, request, result=res["status"])
    db.commit()
    return d_out(d)


class DsStatus(BaseModel):
    status: str
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/datasets/{did}/status")
def ds_status(did: str, body: DsStatus, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    d = _get(db, did)
    if body.status not in TRANSITIONS.get(d.status, set()):
        raise HTTPException(409, f"Cannot change status from '{d.status}' to '{body.status}'")
    old, d.status = d.status, body.status
    audit(db, admin, f"DATASET_{body.status.upper()}", "dataset", d.id, request, previous=old, reason=body.reason)
    db.commit()
    return d_out(d)


@router.get("/datasets/{did}/versions/{n}/preview")
def ds_preview(did: str, n: int, rows: int = Query(25, ge=1, le=500), db: Session = Depends(get_db)):
    v = next((x for x in _get(db, did).versions if x.version_number == n), None)
    if v is None:
        raise HTTPException(404, "Version not found")
    p = settings.DATASET_STORAGE_DIR / v.stored_path
    if v.file_format == "csv":
        df = pd.read_csv(p, nrows=rows)
    elif v.file_format == "xlsx":
        df = pd.read_excel(p, nrows=rows, engine="openpyxl")
    else:
        return {"columns": [], "rows": [], "note": "Preview available for CSV/XLSX only"}
    df = df.astype(object).where(pd.notna(df), None)
    return {"columns": [str(c) for c in df.columns], "rows": df.values.tolist()}


@router.get("/datasets/{did}/versions/{n}/download")
def ds_download(did: str, n: int, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    d = _get(db, did)
    v = next((x for x in d.versions if x.version_number == n), None)
    if v is None:
        raise HTTPException(404, "Version not found")
    path = (settings.DATASET_STORAGE_DIR / v.stored_path).resolve()
    if settings.DATASET_STORAGE_DIR.resolve() not in path.parents:
        raise HTTPException(400, "Invalid storage path")
    audit(db, admin, "DATASET_DOWNLOADED", "dataset", d.id, request, version=n)
    db.commit()
    return FileResponse(path, filename=v.original_filename, media_type="application/octet-stream")


@router.get("/datasets/{did}/audit")
def ds_audit(did: str, db: Session = Depends(get_db)):
    _get(db, did)
    return [to_dict(a) for a in db.scalars(select(AuditLog).where(AuditLog.entity_type == "dataset", AuditLog.entity_id == did)
                                           .order_by(AuditLog.created_at.desc()).limit(300))]


# ------------------------------------------------------------------------------- ML registry
class ModelIn(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    task: str
    description: str = ""


class TrainIn(BaseModel):
    algorithm: str
    dataset_version_id: str
    notes: str = ""


class ExternalIn(BaseModel):
    algorithm: str = Field(min_length=2, max_length=60)
    metrics: dict = {}
    training_info: dict = {}
    notes: str = ""


def mv_out(mv: MLModelVersion) -> dict:
    return to_dict(mv, extra={"model_name": mv.model.name, "task": mv.model.task, "has_artifact": bool(mv.artifact_path)})


@router.get("/ml/catalog")
def catalog():
    return {"tasks": ml.TASKS, "trainable_tasks": sorted(ml.TRAINABLE), "algorithms": ml.ALGORITHMS, "not_available": ml.NOT_AVAILABLE}


@router.get("/ml/models")
def models(db: Session = Depends(get_db)):
    return [to_dict(m, extra={"versions": [mv_out(v) for v in m.versions]}) for m in db.scalars(select(MLModel).order_by(MLModel.created_at))]


@router.post("/ml/models", status_code=201)
def create_model(body: ModelIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if body.task not in ml.TASKS:
        raise HTTPException(422, f"task must be one of {list(ml.TASKS)}")
    if db.scalar(select(MLModel).where(MLModel.name == body.name)):
        raise HTTPException(409, "Model name exists")
    m = MLModel(**body.model_dump())
    db.add(m)
    db.flush()
    audit(db, admin, "ML_MODEL_CREATED", "ml_model", m.id, request, task=m.task)
    db.commit()
    return to_dict(m, extra={"versions": []})


def _model(db, mid) -> MLModel:
    m = db.get(MLModel, mid)
    if m is None:
        raise HTTPException(404, "Model not found")
    return m


@router.post("/ml/models/{mid}/train", status_code=202)
def train(mid: str, body: TrainIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    m = _model(db, mid)
    if m.task not in ml.TRAINABLE:
        raise HTTPException(422, f"Task '{m.task}' cannot be trained in this build")
    if body.algorithm not in ml.ALGORITHMS:
        raise HTTPException(422, ml.NOT_AVAILABLE.get(body.algorithm, f"Algorithm must be one of {list(ml.ALGORITHMS)}"))
    dv = db.get(DatasetVersion, body.dataset_version_id)
    if dv is None or dv.dataset.status != "approved":
        raise HTTPException(422, "Select a version of an APPROVED dataset")
    n = max((v.version for v in m.versions), default=0) + 1
    mv = MLModelVersion(model_id=m.id, version=n, algorithm=body.algorithm, dataset_version_id=dv.id, status="training",
                        notes=body.notes, created_by=admin.id)
    db.add(mv)
    db.flush()
    audit(db, admin, "ML_TRAINING_STARTED", "ml_model_version", mv.id, request, dataset=dv.dataset.name, algorithm=body.algorithm)
    db.commit()
    ml.train_in_background(mv.id)
    return mv_out(mv)


@router.post("/ml/models/{mid}/register-external", status_code=201)
def register_external(mid: str, body: ExternalIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Records an externally trained model (metadata + reported metrics only). No artifact is uploaded or executed;
    such versions cannot be deployed for serving until a controlled serving environment is added."""
    m = _model(db, mid)
    n = max((v.version for v in m.versions), default=0) + 1
    mv = MLModelVersion(model_id=m.id, version=n, algorithm=body.algorithm, status="registered", metrics=body.metrics,
                        training_info={**body.training_info, "external": True}, notes=body.notes, created_by=admin.id)
    db.add(mv)
    db.flush()
    audit(db, admin, "ML_EXTERNAL_REGISTERED", "ml_model_version", mv.id, request)
    db.commit()
    return mv_out(mv)


class VersionAction(BaseModel):
    action: str = Field(pattern="^(approve|deploy|deactivate|rollback)$")
    reason: str = Field("", max_length=500)


@router.post("/ml/versions/{vid}/action")
def version_action(vid: str, body: VersionAction, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    mv = db.get(MLModelVersion, vid)
    if mv is None:
        raise HTTPException(404, "Version not found")
    task = mv.model.task
    if body.action == "approve":
        if mv.status != "trained":
            raise HTTPException(409, "Only trained versions can be approved")
        mv.status = "approved"
    elif body.action in ("deploy", "rollback"):
        if mv.status not in ("approved", "deactivated") or not mv.artifact_path:
            raise HTTPException(409, "Only approved (or previously deployed) versions with a server-built artifact can be deployed")
        for other in db.scalars(select(MLModelVersion).join(MLModel).where(MLModel.task == task, MLModelVersion.status == "deployed")):
            other.status = "deactivated"
        mv.status, mv.deployed_at = "deployed", utcnow()
    elif body.action == "deactivate":
        if mv.status != "deployed":
            raise HTTPException(409, "Version is not deployed")
        mv.status = "deactivated"
    audit(db, admin, f"ML_{body.action.upper()}", "ml_model_version", mv.id, request, task=task, reason=body.reason)
    db.commit()
    return mv_out(mv)


@router.get("/ml/prediction-logs")
def prediction_logs(tank_id: str | None = None, limit: int = Query(300, le=2000), db: Session = Depends(get_db)):
    stmt = select(Prediction, Tank).join(Tank).order_by(Prediction.created_at.desc())
    if tank_id:
        stmt = stmt.where(Prediction.tank_id == tank_id)
    return [to_dict(p, extra={"tank_code": t.code, "farm_code": t.farm.code}) for p, t in db.execute(stmt.limit(limit)).all()]
