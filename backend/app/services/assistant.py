"""AquaSmart Assistant — answers ONLY from the authenticated user's authorised records.

It is a deterministic intent engine (no generative model), so it cannot invent readings, diagnoses,
businesses or availability. If data is missing it says so. Each answer lists the data it used.
(An LLM can be plugged in later as a phrasing layer on top of these grounded results.)"""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.readings import freshness, latest, live_payload, series
from app.core.access import scope
from app.core.common import utcnow
from app.models import Aerator, AeratorLog, Alert, Farm, ServiceProvider, Tank, User, UwVideo
from app.services.geo import haversine_km
from app.services.thresholds import LABELS, PARAMS, RISK, UNITS
from datetime import timezone as _tz
IST = _tz(timedelta(hours=5, minutes=30))

EXAMPLES = ["What is happening in my pond?", "What is the current DO level?", "Why did the aerator turn ON?",
            "Show my tank's last seven days of water-quality readings", "Which tank has the highest risk?",
            "Compare my fish and shrimp tanks", "Is my dissolved oxygen decreasing?", "What alerts have occurred today?",
            "Find nearby shrimp feed shops", "Find an aerator technician near my farm", "Find a nearby water-testing laboratory",
            "Show my aerator operating history"]


def _src(p):
    return " (SIMULATED demo data)" if p.get("data_source") == "simulated" else ""


def _tanks(db: Session, user: User, msg: str) -> list[Tank]:
    all_t = db.scalars(scope(select(Tank).where(Tank.status == "active").order_by(Tank.code), Tank.farm_id, db, user)).all()
    m = msg.lower()
    named = [t for t in all_t if t.code.lower() in m or t.name.lower() in m]
    if named:
        return named
    if "shrimp" in m and "fish" not in m:
        return [t for t in all_t if t.profile.group == "Shrimp"]
    if "fish" in m and "shrimp" not in m:
        return [t for t in all_t if t.profile.group == "Fish"]
    return list(all_t)


def _fmt(v, p):
    return "no reading" if v is None else f"{v:g} {UNITS[p]}".strip()


def answer(db: Session, user: User, message: str) -> dict:
    m = message.lower().strip()
    tanks = _tanks(db, user, m)
    used: list[str] = []

    def reply(text, table=None, kind="answer"):
        return {"answer": text, "table": table, "kind": kind, "data_used": used, "examples": EXAMPLES if kind == "help" else None}

    if not tanks and not re.search(r"shop|technician|lab|expert|supplier", m):
        return reply("You have no active tanks yet. Add a farm and a tank first, then connect sensors.", kind="no_data")

    # --- underwater inspections (from the user's own imported videos only)
    if re.search(r"underwater|inspection|fish activity|fish tracking|tracked fish|video", m):
        vids = db.scalars(scope(select(UwVideo).order_by(UwVideo.created_at.desc()).limit(5), UwVideo.farm_id, db, user)).all()
        used.append("underwater video inspections")
        if not vids:
            return reply("You have not imported any underwater videos yet, so there are no inspection results to show.", kind="no_data")
        rows = [{"Video": v.original_name, "Status": v.status.replace("_", " "), "Detector": v.detector_label if hasattr(v, "detector_label") else v.detector,
                 "Tracks seen": (v.summary or {}).get("unique_tracks_observed", "—"), "Imported": v.created_at.astimezone(IST).strftime("%d %b %H:%M")} for v in vids]
        top = vids[0]
        extra = ""
        if top.detector == "motion_candidates":
            extra = " These are motion candidates, not AI fish detections, and need your review."
        return reply(f"Your latest underwater inspection is '{top.original_name}' ({top.status.replace('_', ' ')}).{extra} "
                     "Counts describe what the camera saw, not the pond population.", rows)

    # --- nearby services
    svc = None
    if re.search(r"feed|shop", m) and "medicine" not in m:
        svc = "feed_shop"
    if re.search(r"technician|repair|electrician|install", m):
        svc = "technician"
    if re.search(r"\blab|laborator|testing", m):
        svc = "laboratory"
    if re.search(r"medicine|input|supplier", m):
        svc = "input_shop"
    if re.search(r"expert|consultant|vet", m):
        svc = "expert"
    if svc and re.search(r"find|near|nearby|where|show|list", m):
        farm = next((f for f in db.scalars(scope(select(Farm), Farm.id, db, user)) if f.latitude is not None), None)
        if farm is None:
            return reply("I can't search nearby without a location. Save your farm's GPS location on the My Farms page first.", kind="no_data")
        used.append(f"farm location {farm.code}")
        rows = []
        for p in db.scalars(select(ServiceProvider).where(ServiceProvider.category == svc, ServiceProvider.is_active.is_(True))):
            if svc == "feed_shop" and "shrimp" in m and "shrimp" not in [c.lower() for c in p.details.get("feed_categories", [])]:
                continue
            if svc == "technician" and "aerator" in m and "aerator_repair" not in p.details.get("services", []):
                continue
            if svc == "laboratory" and "water" in m and "water_quality" not in p.details.get("tests", []):
                continue
            d = haversine_km(farm.latitude, farm.longitude, p.latitude, p.longitude)
            if d <= 100:
                rows.append({"Name": p.name, "Distance km": round(d, 1), "Phone": p.phone or "—",
                             "Verified": "Yes" if p.verified else "No (unverified listing)", "Hours": p.operating_hours or "—"})
        rows.sort(key=lambda r: r["Distance km"])
        used.append("AquaSmart service directory (admin-managed)")
        if not rows:
            return reply("I found no matching listings within 100 km in the AquaSmart directory. I won't guess other businesses — "
                         "ask your administrator to add verified local providers.", kind="no_data")
        return reply(f"Found {len(rows)} listing(s) within 100 km of {farm.name}. Please call to confirm stock and availability.", rows[:8])

    # --- aerator: why on / history
    if "aerator" in m:
        aers = db.scalars(select(Aerator).where(Aerator.tank_id.in_([t.id for t in tanks]))).all()
        if not aers:
            return reply("No aerators are registered for these tanks.", kind="no_data")
        if re.search(r"why|reason", m):
            lines = []
            for a in aers:
                ev = db.scalar(select(AeratorLog).where(AeratorLog.aerator_id == a.id, AeratorLog.event == "ON").order_by(AeratorLog.ts.desc()).limit(1))
                used.append(f"aerator log {a.code}")
                if ev:
                    why = {"auto_do": "DO fell below the ON threshold", "emergency": "DO was critically low",
                           "predictive_trend": "DO was falling quickly towards the threshold",
                           "predictive_ml": "the DO forecast model predicted low DO within 30 minutes",
                           "sensor_fallback": "DO data was missing/stale, so the fail-safe switched it ON",
                           "scheduled": "a scheduled aeration window started", "manual": "it was switched on manually",
                           "manual_emergency": "emergency activation by a user", "local_controller": "the local controller switched it on"}.get(ev.trigger, ev.trigger)
                    lines.append(f"• {a.name} ({a.code}) turned ON at {ev.ts.astimezone(IST):%d %b %H:%M} because {why}"
                                 + (f" (DO {ev.do_value} mg/L)." if ev.do_value is not None else "."))
                else:
                    lines.append(f"• {a.name}: no ON events recorded.")
            return reply("\n".join(lines))
        rows = []
        for a in aers:
            used.append(f"aerator log {a.code}")
            for ev in db.scalars(select(AeratorLog).where(AeratorLog.aerator_id == a.id, AeratorLog.ts >= utcnow() - timedelta(days=7))
                                 .order_by(AeratorLog.ts.desc()).limit(15)):
                rows.append({"Aerator": a.code, "Time": f"{ev.ts.astimezone(IST):%d %b %H:%M}", "Event": ev.event, "Trigger": ev.trigger or "—",
                             "DO": ev.do_value if ev.do_value is not None else "—", "Runtime min": ev.runtime_min or "—"})
        return reply(f"Aerator operating history (last 7 days, latest {len(rows)} events):" if rows else "No aerator events in the last 7 days.", rows or None)

    # --- alerts today
    if "alert" in m:
        start = utcnow() - timedelta(hours=24) if "today" in m or "24" in m else utcnow() - timedelta(days=7)
        al = db.scalars(scope(select(Alert).where(Alert.created_at >= start).order_by(Alert.created_at.desc()), Alert.farm_id, db, user)).all()
        used.append("alerts")
        if not al:
            return reply("No alerts were raised in that period.")
        return reply(f"{len(al)} alert(s):", [{"Time": f"{a.created_at.astimezone(IST):%d %b %H:%M}", "Severity": a.severity, "Title": a.title, "Status": a.status} for a in al[:15]])

    # --- seven-day history
    if re.search(r"(seven|7)\s*days|history|last week", m):
        rows = []
        for t in tanks[:2]:
            used.append(f"readings {t.code} (7d)")
            pts = series(db, t, "7d")
            for p in PARAMS:
                v = [x[p] for x in pts if x[p] is not None]
                if v:
                    rows.append({"Tank": t.code, "Parameter": LABELS[p], "Min": round(min(v), 2), "Mean": round(sum(v) / len(v), 2),
                                 "Max": round(max(v), 2), "Unit": UNITS[p]})
        if not rows:
            return reply("No readings were recorded in the last 7 days.", kind="no_data")
        sim = any(x["source"] == "simulated" for t in tanks[:2] for x in series(db, t, "24h"))
        return reply("Water quality over the last 7 days" + (" (includes SIMULATED demo data)" if sim else "") +
                     ". Open Water Quality Monitoring for the hourly chart and CSV export.", rows)

    # --- compare
    if "compare" in m:
        rows = []
        for t in tanks:
            p = live_payload(db, t)
            used.append(f"latest reading {t.code}")
            r = p["reading"] or {}
            rows.append({"Tank": t.code, "Species": t.profile.group, "Risk": p["risk_level"], "DO": r.get("dissolved_oxygen"),
                         "Temp °C": r.get("temperature"), "pH": r.get("ph"), "Ammonia": r.get("ammonia"),
                         "Data": p["freshness"]["state"] + _src(p)})
        return reply("Side-by-side latest values (each tank is judged against its own species profile):", rows)

    # --- highest risk
    if "highest risk" in m or "riskiest" in m or ("which" in m and "risk" in m):
        ps = [live_payload(db, t) for t in tanks]
        used += [f"latest reading {t.code}" for t in tanks]
        ps.sort(key=lambda p: -RISK.index(p["risk_level"]))
        top = ps[0]
        why = ", ".join(f"{c['label']} {c['value']} {c['unit']} ({c['severity']})" for c in top["contributing"][:3]) or "no parameter outside its normal range"
        return reply(f"{top['tank']['code']} has the highest current risk: {top['risk_level']} — {why}.{_src(top)}",
                     [{"Tank": p["tank"]["code"], "Risk": p["risk_level"], "Data": p["freshness"]["state"]} for p in ps])

    # --- DO decreasing / trend
    if re.search(r"decreas|falling|dropping|trend|going down", m):
        lines = []
        for t in tanks:
            used.append(f"DO readings {t.code} (2h)")
            pts = [p for p in series(db, t, "6h") if p["dissolved_oxygen"] is not None][-24:]
            if len(pts) < 3:
                lines.append(f"• {t.code}: not enough recent DO readings.")
                continue
            first, last_ = pts[0], pts[-1]
            from datetime import datetime
            hrs = (datetime.fromisoformat(last_["ts"]) - datetime.fromisoformat(first["ts"])).total_seconds() / 3600 or 1
            rate = (last_["dissolved_oxygen"] - first["dissolved_oxygen"]) / hrs
            word = "decreasing" if rate < -0.1 else "increasing" if rate > 0.1 else "stable"
            lines.append(f"• {t.code}: DO is {word} ({rate:+.2f} mg/L per hour, now {last_['dissolved_oxygen']:.2f} mg/L).")
        return reply("\n".join(lines))

    # --- current DO
    if re.search(r"\bdo\b|oxygen", m):
        lines = []
        for t in tanks:
            p = live_payload(db, t)
            used.append(f"latest reading {t.code}")
            r = p["reading"]
            if p["freshness"]["state"] != "live":
                lines.append(f"• {t.code}: {p['freshness']['message']}" + (f" Last value was {r['dissolved_oxygen']} mg/L." if r and r['dissolved_oxygen'] is not None else ""))
            else:
                st = p["parameters"][0]["status"] if p["parameters"] else None
                lines.append(f"• {t.code}: DO {_fmt(r['dissolved_oxygen'], 'dissolved_oxygen')} — {st or 'unknown'} for {t.profile.group.lower()} profile{_src(p)}.")
        return reply("\n".join(lines))

    # --- what is happening / status
    if re.search(r"happening|status|how is|pond|tank|overview|summary", m):
        lines = []
        for t in tanks:
            p = live_payload(db, t)
            used.append(f"latest reading + alerts {t.code}")
            if p["reading"] is None:
                lines.append(f"• {t.code}: no data received yet.")
                continue
            issues = ", ".join(f"{c['label']} {c['value']} {c['unit']}" for c in p["contributing"][:3])
            aer = ", ".join(f"{a['code']} {a['state'].upper()}" for a in p["aerators"]) or "no aerators"
            lines.append(f"• {t.code} ({t.profile.group}): {p['risk_level']}" + (f" — {issues}" if issues else " — all parameters normal")
                         + f". Aerators: {aer}. Data: {p['freshness']['state']}{_src(p)}.")
        return reply("\n".join(lines) + "\n\nSuggestions are inspection guidance only — not a diagnosis.")

    return reply("I can answer questions about your own farms using your recorded data. Try one of these:", kind="help")
