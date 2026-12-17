"""Idempotent demo seed.

    python -m app.seed            # creates demo accounts, demo farm (FISH_TANK_01 + SHRIMP_TANK_01), devices,
                                  # aerators, cameras, 7 days of SIMULATED history, registers the dataset package,
                                  # trains + deploys the baseline models (evaluated on synthetic data only)

Demo credentials (change or disable in production — set AQUASMART_DEMO_MODE=false and do not run this seed):
  admin@aquasmart.example / Admin@12345
  farmer@aquasmart.example / Farmer@12345
  farmer2@aquasmart.example / Farmer@12345   (second farmer — demonstrates data isolation)
  technician@aquasmart.example / Tech@12345
"""
import logging
import secrets
from datetime import date, timedelta

import pandas as pd
from sqlalchemy import select

from app.core.common import utcnow
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password, hash_token
from app.main import ensure_profiles
from app.ml import engine as ml
from app.models import (Aerator, AeratorLog, Camera, Dataset, Device, Farm, MLModel, MLModelVersion, Role, SensorReading,
                        ServiceProvider, ServiceRequest, ServiceRequestUpdate, SpeciesProfile, Tank, User)

log = logging.getLogger("aquasmart.seed")
DEMO_LAT, DEMO_LON = 16.5449, 81.5212     # demo farm placed in West Godavari (AP) — a fictional farm, not a real address
COLS = {"Dissolved_Oxygen_MG_L": "dissolved_oxygen", "pH": "ph", "Water_Temperature_C": "temperature", "Turbidity_NTU": "turbidity",
        "Salinity_PPT": "salinity", "Ammonia_MG_L": "ammonia", "Nitrite_MG_L": "nitrite", "Water_Level_CM": "water_level"}
PACKAGE_FILES = [
    ("main/AquaSmart_Aquaculture_Water_Quality_10000.csv", "AquaSmart Water Quality 10k (synthetic)", "water_quality", "fish+shrimp", True),
    ("additional/AquaSmart_WQ_Additional_Test_2880.csv", "AquaSmart WQ External Test (synthetic)", "dissolved_oxygen", "fish+shrimp", True),
    ("additional/AquaSmart_Aerator_Performance.csv", "AquaSmart Aerator Performance (synthetic)", "aerator_performance", "fish+shrimp", False),
    ("additional/AquaSmart_Sensor_Fault_Detection_3000.csv", "AquaSmart Sensor Fault Windows (synthetic)", "sensor_faults", "fish+shrimp", False),
    ("additional/AquaSmart_Feeding_Mortality_Daily.csv", "AquaSmart Feeding & Mortality Daily (synthetic)", "feeding", "fish+shrimp", False),
    ("additional/AquaSmart_Weather_Hourly_2400.csv", "AquaSmart Weather Hourly (synthetic)", "weather", "n/a", False),
]


def user(db, email, name, role, pw, **kw) -> User:
    u = db.scalar(select(User).where(User.email == email))
    if u is None:
        u = User(email=email, full_name=name, role=role, password_hash=hash_password(pw), **kw)
        db.add(u)
        db.flush()
    return u


def restore_missing_files(d: "Dataset", package_file) -> None:
    """Rewrite seeded dataset files that the database knows about but the disk lost (e.g. after a cloud restart)."""
    import hashlib

    raw = None
    for v in d.versions:
        dest = settings.DATASET_STORAGE_DIR / v.stored_path
        if dest.exists():
            continue
        raw = raw if raw is not None else package_file.read_bytes()
        if hashlib.sha256(raw).hexdigest() == v.sha256:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)


def run(train_models: bool = True, history_days: int = 7):
    Base.metadata.create_all(engine)
    ensure_profiles()
    db = SessionLocal()
    try:
        admin = user(db, "admin@aquasmart.example", "Platform Administrator", Role.SUPER_ADMIN, "Admin@12345", mobile="9000000001")
        farmer = user(db, "farmer@aquasmart.example", "Ravi Kumar (demo)", Role.FARMER, "Farmer@12345", mobile="9000000002",
                      state="Andhra Pradesh", district="West Godavari", village="Bhimavaram")
        farmer2 = user(db, "farmer2@aquasmart.example", "Lakshmi Devi (demo)", Role.FARMER, "Farmer@12345", mobile="9000000003",
                       state="Andhra Pradesh", district="Krishna", village="Kaikaluru")
        tech = user(db, "technician@aquasmart.example", "Suresh Babu (demo technician)", Role.TECHNICIAN, "Tech@12345", mobile="9000000004",
                    state="Andhra Pradesh", district="West Godavari")
        profiles = {p.key: p for p in db.scalars(select(SpeciesProfile))}

        farm = db.scalar(select(Farm).where(Farm.code == "FARM-DEMO-01"))
        if farm is None:
            farm = Farm(code="FARM-DEMO-01", owner_id=farmer.id, name="AquaSmart Demo Farm", address="Demo farm (fictional), near Bhimavaram",
                        state="Andhra Pradesh", district="West Godavari", village="Bhimavaram", acreage=4.5, num_ponds=2,
                        species_cultivated="Rohu, L. vannamei", latitude=DEMO_LAT, longitude=DEMO_LON, gps_accuracy_m=25,
                        location_captured_at=utcnow(), location_method="map", is_demo=True)
            db.add(farm)
            db.flush()
        if not db.scalar(select(Farm).where(Farm.owner_id == farmer2.id)):
            db.add(Farm(code="FARM-DEMO-02", owner_id=farmer2.id, name="Kolleru Fish Ponds (demo, no devices)", state="Andhra Pradesh",
                        district="Krishna", village="Kaikaluru", acreage=3.0, num_ponds=1, species_cultivated="Rohu"))

        tanks = {}
        for code, name, key, l, w, d, qty, age in (("FISH_TANK_01", "Fish Tank 01 — Rohu", "FISH_ROHU", 20, 10, 1.5, 2000, 60),
                                                    ("SHRIMP_TANK_01", "Shrimp Tank 01 — Vannamei", "SHRIMP_VANNAMEI", 20, 10, 1.2, 25000, 40)):
            t = db.scalar(select(Tank).where(Tank.farm_id == farm.id, Tank.code == code))
            if t is None:
                t = Tank(farm_id=farm.id, code=code, name=name, species_profile_id=profiles[key].id, species_name=profiles[key].name,
                         length_m=l, width_m=w, depth_m=d, stocking_date=date.today() - timedelta(days=age), stocking_quantity=qty,
                         current_population=int(qty * 0.95), is_demo=True)
                db.add(t)
                db.flush()
            tanks[code] = t

        def device(uid, name, dtype, tank, fw="1.0.0"):
            dv = db.scalar(select(Device).where(Device.device_uid == uid))
            if dv is None:
                dv = Device(device_uid=uid, name=name, device_type=dtype, manufacturer="Espressif (ESP32)", farm_id=farm.id, tank_id=tank.id,
                            installed_on=date.today() - timedelta(days=30), firmware_version=fw, comm_method="mqtt",
                            api_key_hash=hash_token(secrets.token_urlsafe(32)), is_simulated=True, status="never_seen")
                db.add(dv)
                db.flush()
            return dv

        ctrl = {}
        for g, t in (("FISH", tanks["FISH_TANK_01"]), ("SHRIMP", tanks["SHRIMP_TANK_01"])):
            ctrl[g] = device(f"ESP32-{g}-01", f"{g.title()} tank controller", "esp32_controller", t)
            device(f"DO-{g}-01", f"{g.title()} DO probe", "do_sensor", t)
            device(f"PH-{g}-01", f"{g.title()} pH probe", "ph_sensor", t)
            device(f"TEMP-{g}-01", f"{g.title()} temperature probe", "temperature_sensor", t)
            cam_dev = device(f"ESP32CAM-{g}-01", f"{g.title()} ESP32-CAM", "esp32_cam", t)
            code = f"AER_{g}_01"
            if not db.scalar(select(Aerator).where(Aerator.code == code)):
                db.add(Aerator(code=code, name=f"{g.title()} paddlewheel aerator", farm_id=farm.id, tank_id=t.id,
                               aerator_type="Paddlewheel" if g == "FISH" else "Paddlewheel (2 HP)", manufacturer="Demo",
                               power_w=746 if g == "FISH" else 1492, voltage=230, installed_on=date.today() - timedelta(days=30),
                               controller_device_id=ctrl[g].id, mode="auto", is_simulated=True, connection_status="simulated",
                               schedule=[{"start": "01:00", "end": "05:00"}] if g == "SHRIMP" else []))
            cc = f"CAM_{g}_01"
            if not db.scalar(select(Camera).where(Camera.code == cc)):
                db.add(Camera(code=cc, name=f"{g.title()} tank camera", camera_type="esp32_cam", farm_id=farm.id, tank_id=t.id,
                              location_desc="Pond edge, facing feeding tray", connection_method="wifi", device_id=cam_dev.id,
                              installed_on=date.today() - timedelta(days=30), is_simulated=True, status="never_seen"))
        db.commit()

        # ---------------- 7 days of SIMULATED history from the synthetic dataset, time-shifted to end now
        main_csv = settings.DATASET_PACKAGE_DIR / "main/AquaSmart_Aquaculture_Water_Quality_10000.csv"
        if main_csv.exists():
            df = pd.read_csv(main_csv)
            for code, t in tanks.items():
                if db.scalar(select(SensorReading.id).where(SensorReading.tank_id == t.id).limit(1)):
                    continue
                part = df[df.Tank_ID == code].tail(history_days * 96).reset_index(drop=True)
                end = utcnow().replace(second=0, microsecond=0) - timedelta(minutes=1)
                start = end - timedelta(minutes=15 * (len(part) - 1))
                rows = []
                for i, r in part.iterrows():
                    ts = start + timedelta(minutes=15 * i)
                    vals = {dst: (None if pd.isna(r[src]) else float(r[src])) for src, dst in COLS.items()}
                    rows.append(SensorReading(tank_id=t.id, ts=ts, received_at=ts, sensor_status=r["Sensor_Status"], source="simulated",
                                              risk_level=r["Risk_Level"], **vals))
                    if r["Aerator_Status"] != "OFF" and (i == 0 or part.loc[i - 1, "Aerator_Status"] == "OFF"):
                        a = db.scalar(select(Aerator).where(Aerator.tank_id == t.id))
                        trig = {"Auto_DO": "auto_do", "Auto_Predictive": "predictive_trend", "Emergency": "emergency",
                                "Scheduled": "scheduled", "Manual": "manual", "Sensor_Fallback": "sensor_fallback"}.get(r["Aerator_Mode"], "auto_do")
                        db.add(AeratorLog(aerator_id=a.id, ts=ts, event="ON", trigger=trig, do_value=vals["dissolved_oxygen"],
                                          detail="historical (simulated demo data)"))
                    if r["Aerator_Status"] == "OFF" and i > 0 and part.loc[i - 1, "Aerator_Status"] != "OFF":
                        a = db.scalar(select(Aerator).where(Aerator.tank_id == t.id))
                        on_i = i - 1
                        while on_i > 0 and part.loc[on_i - 1, "Aerator_Status"] != "OFF":
                            on_i -= 1
                        mins = (i - on_i) * 15
                        db.add(AeratorLog(aerator_id=a.id, ts=ts, event="OFF", trigger="do_recovered", do_value=vals["dissolved_oxygen"],
                                          runtime_min=mins, energy_wh=a.power_w * mins / 60, detail="historical (simulated demo data)"))
                        a.total_runtime_min += mins
                        a.energy_wh += a.power_w * mins / 60
                db.add_all(rows)
            db.commit()

        # ---------------- dataset registry + models
        from app.api.admin_data_ml import _store
        main_dv = None
        for rel, name, cat, species, approve in PACKAGE_FILES:
            p = settings.DATASET_PACKAGE_DIR / rel
            d = db.scalar(select(Dataset).where(Dataset.name == name))
            if d is None and p.exists():
                d = Dataset(name=name, category=cat, source_type="synthetic", species=species,
                            source="AquaSmart synthetic generator (dataset_package/scripts, seed 2026)",
                            license="AquaSmart project — synthetic data", created_by=admin.id,
                            description="SYNTHETIC — not real pond measurements. See dataset_package/docs.")
                db.add(d)
                db.flush()
                _store(db, d, admin, p.name, p.read_bytes(), "Seeded from dataset package")
                if approve and d.status == "validated":
                    d.status = "approved"
            if d is not None and p.exists():
                restore_missing_files(d, p)
            if d is not None and name.startswith("AquaSmart Water Quality 10k"):
                main_dv = d.versions[-1]
        db.commit()

        if train_models and main_dv is not None:
            for task, mname in (("do_forecast", "DO Forecast — Random Forest"), ("risk_classification", "Pond Risk — Random Forest")):
                m = db.scalar(select(MLModel).where(MLModel.name == mname))
                if m is None:
                    m = MLModel(name=mname, task=task, description="Baseline trained by the seed on the approved synthetic dataset.")
                    db.add(m)
                    db.flush()
                if not m.versions:
                    mv = MLModelVersion(model_id=m.id, version=1, algorithm="random_forest", dataset_version_id=main_dv.id,
                                        status="training", created_by=admin.id)
                    db.add(mv)
                    db.flush()
                    ml.train_version(db, mv)
                    mv.status, mv.deployed_at = "deployed", utcnow()
                    mv.notes = "Deployed for the prototype demo. Metrics are from SYNTHETIC data — re-train on real sensor data before field use."
            # Hosts with an ephemeral disk lose model files on restart while the registry stays in the database.
            for mv in db.scalars(select(MLModelVersion).where(MLModelVersion.status == "deployed")):
                if mv.artifact_path and not (settings.STORAGE_DIR / mv.artifact_path).exists():
                    log.info("re-training missing model artifact %s", mv.id)
                    ml.train_version(db, mv)
                    mv.status = "deployed"
            for task, mname in (("fish_image", "Fish Health Screening (image)"), ("shrimp_image", "Shrimp Health Screening (image)"),
                                ("sensor_fault", "Sensor Fault Detector")):
                if not db.scalar(select(MLModel).where(MLModel.name == mname)):
                    db.add(MLModel(name=mname, task=task, description="Not trained yet — shown as unavailable in the app."))
            db.commit()

        # ---------------- clearly-labelled SAMPLE directory entries (not real businesses)
        if not db.scalar(select(ServiceProvider).limit(1)):
            samples = [
                ("feed_shop", "[SAMPLE] Fish & Shrimp Feed Store", 0.03, 0.02, {"feed_categories": ["Fish", "Shrimp"], "brands": ["Brand A", "Brand B"], "delivery": True}),
                ("feed_shop", "[SAMPLE] Village Fish Feed Depot", -0.05, 0.04, {"feed_categories": ["Fish"], "brands": ["Brand C"], "delivery": False}),
                ("technician", "[SAMPLE] Aerator & Pump Repair Service", 0.02, -0.03, {"services": ["aerator_repair", "electrical_maintenance", "pond_equipment_servicing"], "experience_years": 8, "availability": "Mon–Sat", "coverage_km": 40}),
                ("technician", "[SAMPLE] IoT & CCTV Installer", -0.04, -0.02, {"services": ["iot_sensor_installation", "cctv_installation", "water_quality_equipment"], "experience_years": 4, "availability": "On call", "coverage_km": 60}),
                ("laboratory", "[SAMPLE] Aqua Water Testing Lab", 0.06, 0.01, {"tests": ["water_quality", "ammonia", "nitrite", "pathogen", "shrimp_disease_pcr"], "sample_collection": True}),
                ("input_shop", "[SAMPLE] Aquaculture Inputs Supplier", -0.02, 0.05, {"products": ["Probiotics", "Lime", "Mineral mix"], "note": "Treatments only on professional advice"}),
                ("expert", "[SAMPLE] Aquaculture Consultant", 0.08, -0.04, {"specialties": ["Shrimp health", "Farm management"], "qualification": "—"}),
            ]
            for cat, name, dlat, dlon, details in samples:
                db.add(ServiceProvider(category=cat, name=name, latitude=DEMO_LAT + dlat, longitude=DEMO_LON + dlon, state="Andhra Pradesh",
                                       district="West Godavari", operating_hours="09:00–18:00", details=details, verified=False,
                                       listing_source="demo_sample", address="Sample location for demonstration",
                                       verification_note="SAMPLE listing for demo only — not a real business. Replace with admin-verified listings.",
                                       user_id=tech.id if cat == "technician" and "Aerator" in name else None))
            db.commit()

        if not db.scalar(select(ServiceRequest).limit(1)):
            r = ServiceRequest(code="SR-000001", farmer_id=farmer.id, farm_id=farm.id, tank_id=tanks["SHRIMP_TANK_01"].id,
                               category="aerator_repair", description="Aerator makes a grinding noise at night. Please inspect the gearbox.",
                               priority="normal", share_location=True, status="assigned", technician_id=tech.id)
            db.add(r)
            db.flush()
            db.add(ServiceRequestUpdate(request_id=r.id, actor_id=farmer.id, actor_role="farmer", status="open", note="Request created"))
            db.add(ServiceRequestUpdate(request_id=r.id, actor_id=admin.id, actor_role="super_admin", status="assigned", note="Assigned to demo technician"))
            db.commit()
        print("Seed complete. Demo logins: admin@ / farmer@ / farmer2@ / technician@aquasmart.example")
    finally:
        db.close()


if __name__ == "__main__":
    run()
