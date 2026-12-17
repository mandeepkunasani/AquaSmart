"""Notifications + alerts with de-duplication, escalation and optional email/SMS."""
import logging
import smtplib
import threading
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.common import utcnow
from app.core.config import settings
from app.models import Alert, Farm, Notification, Role, User

log = logging.getLogger("aquasmart.notify")
SEV_ORDER = {"info": 0, "warning": 1, "high": 2, "critical": 3}


def _send_email(to: str, subject: str, body: str):
    if not settings.SMTP_HOST:
        log.info("EMAIL (SMTP not configured) to=%s subject=%s", to, subject)
        return
    try:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = settings.SMTP_FROM, to, subject
        msg.set_content(body)
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as s:
            s.starttls()
            if settings.SMTP_USER:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
    except Exception as e:  # never let email failure break monitoring
        log.warning("email failed: %s", e)


def notify(db: Session, user: User, title: str, body: str = "", link: str = "", severity: str = "info",
           alert_id: str | None = None, email: bool = False) -> Notification:
    n = Notification(user_id=user.id, title=title, body=body, link=link, severity=severity, alert_id=alert_id)
    db.add(n)
    if email and user.notify_email and user.email:
        n.email_sent = True
        threading.Thread(target=_send_email, args=(user.email, f"[AquaSmart] {title}", f"{body}\n\n{settings.FRONTEND_URL}{link}"),
                         daemon=True).start()
    # SMS: integration point (e.g. an SMS gateway) — intentionally not enabled without a provider contract.
    return n


def raise_alert(db: Session, farm_id: str, tank_id: str | None, category: str, severity: str, title: str, message: str,
                dedupe_key: str, link: str = "") -> Alert:
    a = db.scalar(select(Alert).where(Alert.dedupe_key == dedupe_key, Alert.status.in_(("open", "acknowledged"))))
    farm = db.get(Farm, farm_id)
    owner = db.get(User, farm.owner_id) if farm else None
    if a:
        a.occurrences += 1
        a.updated_at = utcnow()
        a.message = message
        if SEV_ORDER[severity] > SEV_ORDER[a.severity]:
            a.severity, a.title, a.status = severity, title, "open"     # escalation re-opens
            if owner:
                notify(db, owner, f"Escalated: {title}", message, link, severity, a.id, email=SEV_ORDER[severity] >= 2)
        return a
    a = Alert(farm_id=farm_id, tank_id=tank_id, category=category, severity=severity, title=title, message=message,
              dedupe_key=dedupe_key)
    db.add(a)
    db.flush()
    if owner:
        notify(db, owner, title, message, link, severity, a.id, email=SEV_ORDER[severity] >= 2)
    if severity == "critical":
        for admin in db.scalars(select(User).where(User.role == Role.SUPER_ADMIN, User.is_active.is_(True))):
            notify(db, admin, f"[{farm.code if farm else ''}] {title}", message, "/admin/alerts", severity, a.id)
    return a


def resolve_alerts(db: Session, dedupe_prefix: str, note: str = "Condition returned to normal"):
    for a in db.scalars(select(Alert).where(Alert.dedupe_key.startswith(dedupe_prefix), Alert.status.in_(("open", "acknowledged")))):
        a.status, a.resolved_at, a.updated_at = "resolved", utcnow(), utcnow()
        a.message = f"{a.message} — {note}"
