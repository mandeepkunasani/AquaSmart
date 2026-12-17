# AquaSmart: AI-Powered Intelligent Aquaculture Ecosystem

A full-stack platform for fish and shrimp farms. It brings together live water-quality monitoring, dissolved-oxygen forecasting, automatic aerator control with local fail-safes, CCTV, IoT device management, alerts, nearby services, technician and laboratory workflows, reports, an AI assistant, and an admin-only data and ML centre.

```
FARMER → FARM → POND/TANK → WATER SENSORS → IoT (MQTT/REST) → AI/ML PREDICTION → DO RISK
       → AUTOMATIC AERATOR (local safety) → CCTV → ALERTS → TECHNICIANS → LABS → SUPPLIERS → REPORTS → DATASETS → RETRAINING
```

| Layer | Stack |
|---|---|
| Frontend | React 18, TypeScript, Tailwind CSS, Recharts, Leaflet + OpenStreetMap |
| Backend | Python, FastAPI, SQLAlchemy 2, background workers, MQTT bridge (paho-mqtt) |
| Database | PostgreSQL / TimescaleDB (Docker) or SQLite (local) |
| AI/ML | pandas, NumPy, scikit-learn (Random Forest, Gradient Boosting); XGBoost if installed |
| IoT | ESP32 + ESP32-CAM (Arduino), MQTT, REST device API with per-device keys |

## Run it

### Option A: Docker (recommended; PostgreSQL + MQTT + app)
```bash
cp .env.example .env               # set POSTGRES_PASSWORD and AQUASMART_JWT_SECRET
docker compose up -d --build
docker compose exec app python -m app.seed      # demo accounts, demo farm, 7-day history, trained models
```
Then open http://localhost:8000.

### Option B: Local, without Docker (SQLite)
`./run_local.sh` (Linux/macOS) or `run_local.bat` (Windows). It needs Python 3.11+ and Node 18+.

Frontend dev mode with hot reload: run `cd frontend && npm run dev` (Vite on :5173, proxied to the API on :8000).

### Demo accounts (created by the seed; demo mode only)
| Role | Email | Password |
|---|---|---|
| Super Administrator | admin@aquasmart.example | Admin@12345 |
| Farmer (demo farm with FISH_TANK_01 + SHRIMP_TANK_01) | farmer@aquasmart.example | Farmer@12345 |
| Second farmer (to show data isolation) | farmer2@aquasmart.example | Farmer@12345 |
| Technician | technician@aquasmart.example | Tech@12345 |

For a real deployment, do not run the seed. Set `AQUASMART_DEMO_MODE=false` and create the first admin with `python -m app.create_admin`.

## What the first prototype supports
- One fish tank and one shrimp tank, each with independent sensor readings and separate DO monitoring.
- Two aerators that are controlled independently, plus two ESP32-CAM cameras.
- Farmer, technician and administrator accounts with strict data isolation.
- Dataset upload and ML model registry: **admin only**.
- A nearby-services directory, and a responsive layout for laptop and mobile.
- It scales to many farmers, farms and tanks, because nothing is hard-coded to the two demo tanks.

## Honesty rules built into the product
- **Simulated data:** demo-mode data is labelled **SIMULATED** in the API, the UI and every report. Stale or disconnected sensors show **STALE**; old values are never shown as live.
- **Models:** an unavailable model is shown as *not available*. The deployed baselines say they were evaluated on synthetic data only.
- **Image screening:** results are always *possible conditions* and never a diagnosis. There is no image model yet, so the app says so plainly.
- **Services directory:** shows only admin-entered records, with *Verified* and *Unverified* badges. The demo listings are clearly marked `[SAMPLE]`.
- **Aerator safety:** the logic runs on the ESP32 itself. The ML model can only add an earlier start; it never turns an aerator off.

## Repository layout
```
backend/     FastAPI app (app/api, app/services, app/ml, app/workers), tests/, seed
frontend/    React + TypeScript app
firmware/    ESP32 sensor/aerator node (local safety logic, MQTT, offline buffer), ESP32-CAM, device simulator
data/        AquaSmart synthetic dataset package (scripts, CSVs, data dictionary, reports)
docs/        ARCHITECTURE, FEATURE_MATRIX, DEMO_GUIDE, DEPLOYMENT
```

## Tests
```bash
cd backend && pytest -q        # 18 end-to-end API tests: isolation, roles, ingestion, alerts, aerator fail-safe, ML, reports
```
