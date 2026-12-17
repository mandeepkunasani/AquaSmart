import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select

from app.api import (admin, admin_data_ml, aerators, alerts, assistant, auth, cameras, dashboard, device_api, devices, farms,
                     media, readings, records, reports, services, underwater, rov)
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.migrate import ensure_columns
from app.models import SpeciesProfile
from app.services.thresholds import DEFAULT_PROFILES
from app.workers import background, mqtt_bridge, uw_worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
STATIC = Path(__file__).resolve().parents[1] / "static"


def ensure_profiles():
    db = SessionLocal()
    try:
        for key, p in DEFAULT_PROFILES.items():
            if not db.scalar(select(SpeciesProfile).where(SpeciesProfile.key == key)):
                db.add(SpeciesProfile(key=key, name=p["name"], group=p["group"], culture_type=p["culture_type"],
                                      thresholds=p["thresholds"], control=p["control"],
                                      notes="Default configurable profile — adjust with local expert guidance."))
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)       # new tables
    ensure_columns(engine, Base.metadata)  # new columns on existing tables (idempotent)
    ensure_profiles()
    uw_worker.recover_interrupted()
    stop = asyncio.Event()
    task = uw_task = None
    if settings.BACKGROUND_WORKERS:
        task = asyncio.create_task(background.run_loops(stop))
        uw_task = asyncio.create_task(background.run_uw(stop))
        mqtt_bridge.start()
    yield
    stop.set()
    if task:
        await task
    if uw_task:
        await uw_task
    mqtt_bridge.stop()


app = FastAPI(title="AquaSmart API", version="1.0.0", lifespan=lifespan,
              description="AquaSmart — AI-Powered Intelligent Aquaculture Ecosystem")
app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


from app.core.ratelimit import SlidingWindow  # noqa: E402
_auth_limiter = SlidingWindow(settings.RATE_LIMIT_AUTH_PER_MIN)
_LIMITED = ("/api/auth/login", "/api/auth/register", "/api/auth/forgot-password", "/api/auth/reset-password")


@app.middleware("http")
async def rate_limit_auth(request: Request, call_next):
    if request.method == "POST" and request.url.path in _LIMITED:
        ip = request.client.host if request.client else "unknown"
        if not _auth_limiter.allow(f"{ip}:{request.url.path}"):
            return JSONResponse({"detail": "Too many attempts. Please wait a minute and try again."}, status_code=429,
                                headers={"Retry-After": "60"})
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return resp


for r in (auth.router, auth.profile, media.router, farms.router, devices.router, device_api.router, readings.router,
          aerators.router, cameras.router, alerts.router, records.router, services.router, reports.router, dashboard.router,
          assistant.router, admin.router, admin_data_ml.router, underwater.router, rov.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"status": "ok", "demo_mode": settings.DEMO_MODE, "mqtt": settings.MQTT_ENABLED}


@app.get("/api/meta")
def meta():
    return {"demo_mode": settings.DEMO_MODE, "stale_after_seconds": settings.STALE_AFTER_SECONDS,
            "sim_tick_seconds": settings.SIM_TICK_SECONDS}


# Serve the built React app (production image). SPA fallback for client-side routes.
if STATIC.exists():
    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        f = (STATIC / full_path).resolve()
        if full_path and STATIC.resolve() in f.parents and f.is_file():
            return FileResponse(f)
        return FileResponse(STATIC / "index.html")
