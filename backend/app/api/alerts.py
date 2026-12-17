from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.access import get_farm, scope
from app.core.common import audit, to_dict, utcnow
from app.core.database import get_db
from app.core.security import get_current_user, require_admin
from app.models import Alert, Farm, Notification, Role, Tank, User
from app.services.notify import notify

router = APIRouter(prefix="/api", tags=["alerts & notifications"])


def alert_out(db, a: Alert) -> dict:
    t = db.get(Tank, a.tank_id) if a.tank_id else None
    f = db.get(Farm, a.farm_id)
    return to_dict(a, extra={"tank_code": t.code if t else None, "farm_code": f.code if f else None})


@router.get("/alerts")
def list_alerts(status: str | None = None, severity: str | None = None, tank_id: str | None = None, limit: int = Query(200, le=1000),
                user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = scope(select(Alert).order_by(Alert.updated_at.desc()), Alert.farm_id, db, user)
    if status:
        stmt = stmt.where(Alert.status == status)
    if severity:
        stmt = stmt.where(Alert.severity == severity)
    if tank_id:
        stmt = stmt.where(Alert.tank_id == tank_id)
    return [alert_out(db, a) for a in db.scalars(stmt.limit(limit))]


@router.get("/alerts/summary")
def summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = scope(select(Alert.severity, func.count()).where(Alert.status != "resolved").group_by(Alert.severity), Alert.farm_id, db, user)
    return dict(db.execute(stmt).all())


def _get(db, user, alert_id) -> Alert:
    a = db.get(Alert, alert_id)
    if a is None:
        raise HTTPException(404, "Alert not found")
    get_farm(db, user, a.farm_id)
    return a


@router.post("/alerts/{alert_id}/acknowledge")
def ack(alert_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = _get(db, user, alert_id)
    if a.status == "open":
        a.status, a.acknowledged_by, a.acknowledged_at = "acknowledged", user.id, utcnow()
        audit(db, user, "ALERT_ACKNOWLEDGED", "alert", a.id, request)
        db.commit()
    return alert_out(db, a)


@router.post("/alerts/{alert_id}/resolve")
def resolve(alert_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = _get(db, user, alert_id)
    a.status, a.resolved_at = "resolved", utcnow()
    audit(db, user, "ALERT_RESOLVED", "alert", a.id, request)
    db.commit()
    return alert_out(db, a)


class EscalateIn(BaseModel):
    technician_id: str


@router.post("/alerts/{alert_id}/escalate")
def escalate(alert_id: str, body: EscalateIn, request: Request, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    a = _get(db, user, alert_id)
    tech = db.get(User, body.technician_id)
    if tech is None or tech.role != Role.TECHNICIAN or not tech.is_active:
        raise HTTPException(422, "Select an active technician")
    a.escalated_to = tech.id
    notify(db, tech, f"Escalated alert: {a.title}", a.message, "/tech/requests", a.severity, a.id, email=True)
    audit(db, user, "ALERT_ESCALATED", "alert", a.id, request, technician=tech.id)
    db.commit()
    return alert_out(db, a)


@router.get("/notifications")
def notifications(unread_only: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc())
    if unread_only:
        stmt = stmt.where(Notification.read.is_(False))
    items = [to_dict(n) for n in db.scalars(stmt.limit(100))]
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user.id, Notification.read.is_(False)))
    return {"unread": unread, "items": items}


@router.post("/notifications/read-all")
def read_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == user.id).values(read=True))
    db.commit()
    return {"ok": True}


@router.post("/notifications/{nid}/read")
def read_one(nid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, nid)
    if n is None or n.user_id != user.id:
        raise HTTPException(404, "Not found")
    n.read = True
    db.commit()
    return {"ok": True}
