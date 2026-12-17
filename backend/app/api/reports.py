"""CSV and PDF reports. Every export states the data source (hardware / simulated / manual)."""
import csv
import io
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.access import get_tank, scope
from app.core.common import utcnow
from app.core.database import get_db
from app.core.security import get_current_user
from app.models import (Aerator, AeratorLog, Alert, Device, FeedingRecord, MortalityRecord, Prediction, ScreeningRecord,
                        SensorReading, ServiceRequest, Tank, User)
from app.services.thresholds import LABELS, PARAMS, UNITS

router = APIRouter(prefix="/api/reports", tags=["reports"])
KINDS = ["water_quality", "do", "predictions", "aerator_runtime", "devices", "feeding", "mortality", "screening", "service_history", "alerts"]


def _rows(db: Session, user: User, kind: str, tank_id: str | None, days: int) -> tuple[list[str], list[list]]:
    since = utcnow() - timedelta(days=days)
    tanks = db.scalars(scope(select(Tank), Tank.farm_id, db, user)).all()
    if tank_id:
        tanks = [get_tank(db, user, tank_id)]
    tid = {t.id: t for t in tanks}
    ids = list(tid) or ["-"]
    if kind in ("water_quality", "do"):
        cols = ["tank", "timestamp_utc"] + (PARAMS if kind == "water_quality" else ["dissolved_oxygen"]) + ["sensor_status", "risk_level", "data_source"]
        rs = db.scalars(select(SensorReading).where(SensorReading.tank_id.in_(ids), SensorReading.ts >= since).order_by(SensorReading.tank_id, SensorReading.ts))
        return cols, [[tid[r.tank_id].code, r.ts.isoformat()] + [getattr(r, p) for p in cols[2:-3]] + [r.sensor_status, r.risk_level, r.source] for r in rs]
    if kind == "predictions":
        cols = ["tank", "created_utc", "do_15", "do_30", "do_60", "risk_level", "risk_confidence", "model_version_id", "data_source"]
        rs = db.scalars(select(Prediction).where(Prediction.tank_id.in_(ids), Prediction.created_at >= since).order_by(Prediction.created_at))
        return cols, [[tid[p.tank_id].code, p.created_at.isoformat(), p.do_15, p.do_30, p.do_60, p.risk_level, p.risk_confidence, p.model_version_id, p.data_source] for p in rs]
    if kind == "aerator_runtime":
        aer = {a.id: a for a in db.scalars(select(Aerator).where(Aerator.tank_id.in_(ids)))}
        cols = ["aerator", "tank", "timestamp_utc", "event", "trigger", "do_mg_l", "runtime_min", "energy_wh", "detail"]
        rs = db.scalars(select(AeratorLog).where(AeratorLog.aerator_id.in_(list(aer) or ["-"]), AeratorLog.ts >= since).order_by(AeratorLog.ts))
        return cols, [[aer[l.aerator_id].code, tid[aer[l.aerator_id].tank_id].code, l.ts.isoformat(), l.event, l.trigger, l.do_value, l.runtime_min, l.energy_wh, l.detail] for l in rs]
    if kind == "devices":
        cols = ["device_uid", "name", "type", "tank", "status", "last_seen_utc", "firmware", "battery_pct", "rssi_dbm", "simulated"]
        rs = db.scalars(scope(select(Device), Device.farm_id, db, user))
        return cols, [[d.device_uid, d.name, d.device_type, tid[d.tank_id].code if d.tank_id in tid else "", d.status,
                       d.last_seen_at.isoformat() if d.last_seen_at else "", d.firmware_version, d.battery_pct, d.rssi_dbm, d.is_simulated] for d in rs]
    if kind == "feeding":
        cols = ["tank", "fed_at_utc", "feed_type", "brand", "quantity_g", "response", "wastage_g", "notes"]
        rs = db.scalars(select(FeedingRecord).where(FeedingRecord.tank_id.in_(ids), FeedingRecord.fed_at >= since).order_by(FeedingRecord.fed_at))
        return cols, [[tid[r.tank_id].code, r.fed_at.isoformat(), r.feed_type, r.brand, r.quantity_g, r.response, r.wastage_g, r.notes] for r in rs]
    if kind == "mortality":
        cols = ["tank", "recorded_at_utc", "count", "suspected_cause", "notes"]
        rs = db.scalars(select(MortalityRecord).where(MortalityRecord.tank_id.in_(ids), MortalityRecord.recorded_at >= since).order_by(MortalityRecord.recorded_at))
        return cols, [[tid[r.tank_id].code, r.recorded_at.isoformat(), r.count, r.suspected_cause, r.notes] for r in rs]
    if kind == "screening":
        cols = ["group", "tank", "created_utc", "model_status", "predicted_class", "confidence", "expert_status", "lab_status"]
        rs = db.scalars(select(ScreeningRecord).where(ScreeningRecord.tank_id.in_(ids), ScreeningRecord.created_at >= since))
        return cols, [[r.group, tid[r.tank_id].code, r.created_at.isoformat(), r.model_status, r.predicted_class, r.confidence, r.expert_status, r.lab_status] for r in rs]
    if kind == "service_history":
        cols = ["code", "category", "status", "priority", "created_utc", "updated_utc", "outcome"]
        stmt = scope(select(ServiceRequest), ServiceRequest.farm_id, db, user).where(ServiceRequest.created_at >= since)
        return cols, [[r.code, r.category, r.status, r.priority, r.created_at.isoformat(), r.updated_at.isoformat(), r.outcome] for r in db.scalars(stmt)]
    if kind == "alerts":
        cols = ["created_utc", "severity", "category", "title", "status", "occurrences"]
        stmt = scope(select(Alert), Alert.farm_id, db, user).where(Alert.created_at >= since)
        if tank_id:
            stmt = stmt.where(Alert.tank_id == tank_id)
        return cols, [[a.created_at.isoformat(), a.severity, a.category, a.title, a.status, a.occurrences] for a in db.scalars(stmt.order_by(Alert.created_at))]
    raise HTTPException(422, f"kind must be one of {KINDS}")


@router.get("/{kind}.csv")
def csv_report(kind: str, tank_id: str | None = None, days: int = Query(7, ge=1, le=365),
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cols, rows = _rows(db, user, kind, tank_id, days)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    w.writerows(rows)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="aquasmart_{kind}_{days}d.csv"'})


@router.get("/{kind}.pdf")
def pdf_report(kind: str, tank_id: str | None = None, days: int = Query(7, ge=1, le=365),
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    cols, rows = _rows(db, user, kind, tank_id, days)
    styles = getSampleStyleSheet()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28,
                            title=f"AquaSmart {kind} report")
    story = [Paragraph(f"AquaSmart — {kind.replace('_', ' ').title()} report", styles["Title"]),
             Paragraph(f"Generated {utcnow():%Y-%m-%d %H:%M} UTC for {user.full_name} · last {days} days · {len(rows)} records", styles["Normal"])]
    sources = {r[-1] for r in rows} if rows and cols[-1] == "data_source" else set()
    if "simulated" in sources:
        story.append(Paragraph("<b>Note:</b> this report contains SIMULATED demo data, not hardware measurements.", styles["Normal"]))
    if kind in ("water_quality", "do") and rows:
        story.append(Spacer(1, 8))
        stat_rows = [["Tank", "Parameter", "Min", "Mean", "Max", "Readings"]]
        for code in sorted({r[0] for r in rows}):
            sub = [r for r in rows if r[0] == code]
            for i, p in enumerate(cols[2:-3], start=2):
                vals = [r[i] for r in sub if r[i] is not None]
                if vals:
                    stat_rows.append([code, f"{LABELS[p]} ({UNITS[p]})", f"{min(vals):.2f}", f"{sum(vals) / len(vals):.2f}", f"{max(vals):.2f}", len(vals)])
        t = Table(stat_rows, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b4f6c")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                               ("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1"))]))
        story += [Paragraph("Summary statistics", styles["Heading2"]), t]
    story.append(Spacer(1, 10))
    shown = rows[:400]
    data = [cols] + [["" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))[:40] for v in r] for r in shown]
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b4f6c")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTSIZE", (0, 0), (-1, -1), 6.5), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")]),
                           ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1"))]))
    story += [Paragraph(f"Records{' (first 400 — download CSV for all)' if len(rows) > 400 else ''}", styles["Heading2"]), t]
    doc.build(story)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/pdf",
                             headers={"Content-Disposition": f'attachment; filename="aquasmart_{kind}_{days}d.pdf"'})
