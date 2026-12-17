"""Nearby services directory, enquiries, technician service requests and laboratory samples."""
from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import ACTIVE_JOB, get_farm, get_tank, scope
from app.core.common import audit, read_limited, save_bytes, save_image, to_dict, utcnow
from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, require_admin, require_farmer, require_farmer_or_admin
from app.models import (Enquiry, Farm, LabSample, Role, ServiceProvider, ServiceRequest, ServiceRequestUpdate, Tank, User)
from app.services.geo import haversine_km
from app.services.notify import notify

router = APIRouter(prefix="/api", tags=["services, technicians, laboratories"])
CATEGORIES = ("feed_shop", "technician", "laboratory", "input_shop", "expert")


# ------------------------------------------------------------------------------- directory
@router.get("/services/nearby")
def nearby(category: str | None = None, farm_id: str | None = None, lat: float | None = Query(None, ge=-90, le=90),
           lon: float | None = Query(None, ge=-180, le=180), radius_km: float = Query(50, gt=0, le=500),
           q: str | None = Query(None, max_length=100), verified_only: bool = False,
           user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Origin = browser location (if the user allowed it) or a registered farm's coordinates.
    Only real directory records are returned — nothing is generated."""
    if lat is None or lon is None:
        if not farm_id:
            raise HTTPException(422, "Provide lat/lon (with permission) or a farm_id with a saved location")
        f = get_farm(db, user, farm_id)
        if f.latitude is None:
            raise HTTPException(422, "This farm has no saved location. Set it on the farm page first.")
        lat, lon = f.latitude, f.longitude
    stmt = select(ServiceProvider).where(ServiceProvider.is_active.is_(True))
    if category:
        if category not in CATEGORIES:
            raise HTTPException(422, f"category must be one of {CATEGORIES}")
        stmt = stmt.where(ServiceProvider.category == category)
    if verified_only:
        stmt = stmt.where(ServiceProvider.verified.is_(True))
    if q:
        stmt = stmt.where(ServiceProvider.name.ilike(f"%{q}%") | ServiceProvider.district.ilike(f"%{q}%"))
    out = []
    for p in db.scalars(stmt):
        d = haversine_km(lat, lon, p.latitude, p.longitude)
        if d <= radius_km:
            out.append(to_dict(p, exclude={"user_id"}, extra={"distance_km": round(d, 2),
                       "directions_url": f"https://www.openstreetmap.org/directions?route={lat}%2C{lon}%3B{p.latitude}%2C{p.longitude}"}))
    out.sort(key=lambda x: x["distance_km"])
    return {"origin": {"lat": lat, "lon": lon}, "radius_km": radius_km, "count": len(out), "results": out,
            "notice": "Listings marked 'Verified' were checked by an AquaSmart administrator. Availability and stock are not guaranteed — please call to confirm."}


@router.get("/services/providers/{pid}")
def provider(pid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = db.get(ServiceProvider, pid)
    if p is None or not p.is_active:
        raise HTTPException(404, "Not found")
    return to_dict(p, exclude={"user_id"})


class EnquiryIn(BaseModel):
    provider_id: str
    farm_id: str | None = None
    kind: str = Field("enquiry", pattern="^(enquiry|quotation|delivery)$")
    message: str = Field(min_length=5, max_length=2000)


@router.post("/services/enquiries", status_code=201)
def enquire(body: EnquiryIn, request: Request, user: User = Depends(require_farmer), db: Session = Depends(get_db)):
    p = db.get(ServiceProvider, body.provider_id)
    if p is None or not p.is_active:
        raise HTTPException(404, "Provider not found")
    if body.farm_id:
        get_farm(db, user, body.farm_id)
    e = Enquiry(provider_id=p.id, farmer_id=user.id, farm_id=body.farm_id, kind=body.kind, message=body.message)
    db.add(e)
    if p.user_id and (pu := db.get(User, p.user_id)):
        notify(db, pu, f"New {body.kind} from {user.full_name}", body.message, "/tech/requests")
    audit(db, user, "ENQUIRY_SENT", "provider", p.id, request, kind=body.kind)
    db.commit()
    return {**to_dict(e), "notice": "Enquiry recorded. If the provider has no AquaSmart account, please also contact them by phone."}


@router.get("/services/enquiries")
def my_enquiries(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(Enquiry, ServiceProvider).join(ServiceProvider)
    if user.role == Role.FARMER:
        stmt = stmt.where(Enquiry.farmer_id == user.id)
    elif user.role == Role.TECHNICIAN:
        stmt = stmt.where(ServiceProvider.user_id == user.id)
    return [to_dict(e, extra={"provider_name": p.name, "provider_category": p.category})
            for e, p in db.execute(stmt.order_by(Enquiry.created_at.desc()).limit(300)).all()]


class EnquiryReply(BaseModel):
    response: str = Field(min_length=1, max_length=2000)
    status: str = Field("responded", pattern="^(responded|closed)$")


@router.post("/services/enquiries/{eid}/reply")
def reply(eid: str, body: EnquiryReply, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    e = db.get(Enquiry, eid)
    if e is None:
        raise HTTPException(404, "Not found")
    p = db.get(ServiceProvider, e.provider_id)
    if not (user.role == Role.SUPER_ADMIN or p.user_id == user.id):
        raise HTTPException(404, "Not found")
    e.response, e.status = body.response, body.status
    notify(db, db.get(User, e.farmer_id), f"Reply from {p.name}", body.response, "/services/enquiries")
    db.commit()
    return to_dict(e)


# ------------------------------------------------------------------------------- service requests
REQ_CATEGORIES = ["aerator_repair", "iot_sensor_installation", "cctv_installation", "electrical_maintenance",
                  "water_quality_equipment", "pond_equipment_servicing", "other"]
FLOW = {  # who may move a request to which status
    Role.FARMER: {"cancelled", "closed"},
    Role.TECHNICIAN: {"accepted", "in_progress", "completed"},
    Role.SUPER_ADMIN: {"assigned", "accepted", "in_progress", "completed", "closed", "cancelled", "open"},
}


class RequestIn(BaseModel):
    farm_id: str
    tank_id: str | None = None
    device_id: str | None = None
    aerator_id: str | None = None
    category: str
    description: str = Field(min_length=5, max_length=4000)
    priority: str = Field("normal", pattern="^(low|normal|high|urgent)$")
    share_location: bool = False
    preferred_provider_id: str | None = None


def req_out(db: Session, r: ServiceRequest, user: User) -> dict:
    farm = db.get(Farm, r.farm_id)
    farmer = db.get(User, r.farmer_id)
    tech = db.get(User, r.technician_id) if r.technician_id else None
    d = to_dict(r, extra={"farm_code": farm.code, "farm_name": farm.name, "farmer_name": farmer.full_name,
                          "technician_name": tech.full_name if tech else None,
                          "tank_code": db.get(Tank, r.tank_id).code if r.tank_id else None,
                          "updates": [to_dict(u) for u in db.scalars(select(ServiceRequestUpdate).where(
                              ServiceRequestUpdate.request_id == r.id).order_by(ServiceRequestUpdate.ts))]})
    show_contact = user.role != Role.TECHNICIAN or (r.technician_id == user.id and r.status in ACTIVE_JOB)
    d["farmer_mobile"] = farmer.mobile if show_contact else None
    if r.share_location and show_contact and farm.latitude is not None:
        d["location"] = {"lat": farm.latitude, "lon": farm.longitude, "address": farm.address,
                         "directions_url": f"https://www.openstreetmap.org/?mlat={farm.latitude}&mlon={farm.longitude}#map=16/{farm.latitude}/{farm.longitude}"}
    else:
        d["location"] = None
    return d


def _get_req(db, user, rid) -> ServiceRequest:
    r = db.get(ServiceRequest, rid)
    if r is None:
        raise HTTPException(404, "Not found")
    if user.role == Role.SUPER_ADMIN or (user.role == Role.FARMER and r.farmer_id == user.id) or \
            (user.role == Role.TECHNICIAN and r.technician_id == user.id):
        return r
    raise HTTPException(404, "Not found")


@router.get("/service-requests")
def list_requests(status: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(ServiceRequest).order_by(ServiceRequest.created_at.desc())
    if user.role == Role.FARMER:
        stmt = stmt.where(ServiceRequest.farmer_id == user.id)
    elif user.role == Role.TECHNICIAN:
        stmt = stmt.where(ServiceRequest.technician_id == user.id)
    if status:
        stmt = stmt.where(ServiceRequest.status == status)
    return [req_out(db, r, user) for r in db.scalars(stmt.limit(500))]


@router.post("/service-requests", status_code=201)
def create_request(body: RequestIn, request: Request, user: User = Depends(require_farmer), db: Session = Depends(get_db)):
    if body.category not in REQ_CATEGORIES:
        raise HTTPException(422, f"category must be one of {REQ_CATEGORIES}")
    farm = get_farm(db, user, body.farm_id, write=True)
    if body.tank_id and get_tank(db, user, body.tank_id).farm_id != farm.id:
        raise HTTPException(422, "Tank not in farm")
    n = (db.scalar(select(func.count()).select_from(ServiceRequest)) or 0) + 1
    r = ServiceRequest(code=f"SR-{n:06d}", farmer_id=user.id, **body.model_dump())
    db.add(r)
    db.flush()
    db.add(ServiceRequestUpdate(request_id=r.id, actor_id=user.id, actor_role="farmer", status="open", note="Request created"))
    for admin in db.scalars(select(User).where(User.role == Role.SUPER_ADMIN, User.is_active.is_(True))):
        notify(db, admin, f"New service request {r.code}", body.description[:200], "/admin/service-requests")
    audit(db, user, "SERVICE_REQUEST_CREATED", "service_request", r.id, request)
    db.commit()
    return req_out(db, r, user)


@router.get("/service-requests/{rid}")
def get_request(rid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return req_out(db, _get_req(db, user, rid), user)


@router.post("/service-requests/{rid}/photos")
async def add_photo(rid: str, file: UploadFile = File(...), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = _get_req(db, user, rid)
    rel = await save_image(file, f"farm/{r.farm_id}/service/{r.id}")
    if user.role == Role.TECHNICIAN:
        r.service_photos = [*(r.service_photos or []), rel]
    else:
        r.photos = [*(r.photos or []), rel]
    db.commit()
    return req_out(db, r, user)


class AssignIn(BaseModel):
    technician_id: str
    note: str = ""


@router.post("/service-requests/{rid}/assign")
def assign(rid: str, body: AssignIn, request: Request, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    r = _get_req(db, user, rid)
    tech = db.get(User, body.technician_id)
    if tech is None or tech.role != Role.TECHNICIAN or not tech.is_active:
        raise HTTPException(422, "Select an active technician account")
    r.technician_id, r.status = tech.id, "assigned"
    db.add(ServiceRequestUpdate(request_id=r.id, actor_id=user.id, actor_role="super_admin", status="assigned",
                                note=f"Assigned to {tech.full_name}. {body.note}".strip()))
    notify(db, tech, f"New assignment {r.code}", r.description[:200], f"/tech/requests/{r.id}", email=True)
    notify(db, db.get(User, r.farmer_id), f"Technician assigned to {r.code}", tech.full_name, f"/technician-support")
    audit(db, user, "SERVICE_REQUEST_ASSIGNED", "service_request", r.id, request, technician=tech.id)
    db.commit()
    return req_out(db, r, user)


class StatusIn(BaseModel):
    status: str
    note: str = Field("", max_length=4000)
    inspection_notes: str | None = Field(None, max_length=4000)
    repair_notes: str | None = Field(None, max_length=4000)
    outcome: str | None = Field(None, max_length=4000)


@router.post("/service-requests/{rid}/status")
def set_status(rid: str, body: StatusIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = _get_req(db, user, rid)
    if body.status not in FLOW[user.role]:
        raise HTTPException(403, f"You cannot set status '{body.status}'")
    if user.role == Role.TECHNICIAN and r.status in ("completed", "closed", "cancelled"):
        raise HTTPException(409, "Request is already finished")
    r.status = body.status
    for k in ("inspection_notes", "repair_notes", "outcome"):
        if getattr(body, k) is not None:
            setattr(r, k, getattr(body, k))
    db.add(ServiceRequestUpdate(request_id=r.id, actor_id=user.id, actor_role=user.role.value, status=body.status, note=body.note))
    if user.role != Role.FARMER:
        notify(db, db.get(User, r.farmer_id), f"{r.code} is now {body.status.replace('_', ' ')}", body.note, "/technician-support")
    audit(db, user, "SERVICE_REQUEST_STATUS", "service_request", r.id, request, status=body.status)
    db.commit()
    return req_out(db, r, user)


# ------------------------------------------------------------------------------- laboratory samples
class SampleIn(BaseModel):
    farm_id: str
    tank_id: str | None = None
    laboratory_id: str | None = None
    collection_date: date | None = None
    test_parameters: list[str] = Field(min_length=1)
    notes: str = Field("", max_length=2000)


class ResultsIn(BaseModel):
    results: dict
    status: str = Field("reported", pattern="^(collected|testing|reported)$")


class VerifyIn(BaseModel):
    verification_status: str = Field(pattern="^(verified|rejected)$")


def sample_out(db, s: LabSample) -> dict:
    lab = db.get(ServiceProvider, s.laboratory_id) if s.laboratory_id else None
    return to_dict(s, extra={"laboratory_name": lab.name if lab else None, "farm_code": db.get(Farm, s.farm_id).code,
                             "tank_code": db.get(Tank, s.tank_id).code if s.tank_id else None,
                             "report_file": s.report_path})


@router.get("/lab-samples")
def samples(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = scope(select(LabSample).order_by(LabSample.created_at.desc()), LabSample.farm_id, db, user)
    return [sample_out(db, s) for s in db.scalars(stmt.limit(500))]


@router.post("/lab-samples", status_code=201)
def request_sample(body: SampleIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    farm = get_farm(db, user, body.farm_id, write=True)
    if body.tank_id and get_tank(db, user, body.tank_id).farm_id != farm.id:
        raise HTTPException(422, "Tank not in farm")
    if body.laboratory_id:
        lab = db.get(ServiceProvider, body.laboratory_id)
        if lab is None or lab.category != "laboratory":
            raise HTTPException(422, "Select a laboratory from the directory")
    n = (db.scalar(select(func.count()).select_from(LabSample)) or 0) + 1
    s = LabSample(code=f"LS-{n:06d}", farmer_id=farm.owner_id, **body.model_dump())
    db.add(s)
    audit(db, user, "LAB_SAMPLE_REQUESTED", "lab_sample", s.code, request)
    db.commit()
    return sample_out(db, s)


def _sample(db, user, sid, write=False) -> LabSample:
    s = db.get(LabSample, sid)
    if s is None:
        raise HTTPException(404, "Not found")
    get_farm(db, user, s.farm_id, write)
    return s


@router.post("/lab-samples/{sid}/results")
def record_results(sid: str, body: ResultsIn, request: Request, user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    """Results transcribed from a lab report. They stay 'unverified' until an administrator verifies them."""
    s = _sample(db, user, sid, write=True)
    s.results, s.status, s.verification_status = body.results, body.status, "unverified"
    audit(db, user, "LAB_RESULTS_RECORDED", "lab_sample", s.id, request)
    db.commit()
    return sample_out(db, s)


@router.post("/lab-samples/{sid}/report")
async def upload_report(sid: str, file: UploadFile = File(...), user: User = Depends(require_farmer_or_admin), db: Session = Depends(get_db)):
    s = _sample(db, user, sid, write=True)
    raw = await read_limited(file, 20)
    if raw.startswith(b"%PDF"):
        ext = ".pdf"
    else:
        from app.core.common import image_ext
        ext = image_ext(raw)
    s.report_path = save_bytes(raw, f"farm/{s.farm_id}/lab", ext)
    s.status = "reported" if s.status != "reported" else s.status
    db.commit()
    return sample_out(db, s)


@router.post("/lab-samples/{sid}/verify")
def verify(sid: str, body: VerifyIn, request: Request, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = _sample(db, user, sid)
    s.verification_status, s.verified_by = body.verification_status, user.id
    notify(db, db.get(User, s.farmer_id), f"Lab result {s.code} {body.verification_status}", "", "/lab-reports")
    audit(db, user, "LAB_RESULT_VERIFIED", "lab_sample", s.id, request, status=body.verification_status)
    db.commit()
    return sample_out(db, s)
