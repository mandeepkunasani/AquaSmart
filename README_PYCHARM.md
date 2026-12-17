# AquaSmart v1.2: run in PyCharm (Windows / Mac / Linux)

The web app is already built into `backend/static`, so you do NOT need Node.js.

## 1. Open and set up
1. PyCharm → **File → Open** → select the `aquasmart-platform` folder.
2. **Settings → Project → Python Interpreter → Add Interpreter → Virtualenv** (Python 3.11 or newer; 3.13 works).
3. Open the PyCharm **Terminal** and run:
   ```
   pip install -r backend/requirements.txt
   ```

## 2. Environment variables
Create two Run Configurations (Run → Edit Configurations) and set **Environment variables** to:
```
AQUASMART_JWT_SECRET=local-dev-secret-change-me-0123456789abcdefghij
AQUASMART_DATASET_PACKAGE=<full path to>/aquasmart-platform/data/dataset_package/data
```
(On Windows use backslashes in the path. With no `DATABASE_URL`, a local SQLite file is used, so no Docker or PostgreSQL is needed.)

## 3. Seed demo data (once)
Run Configuration **A**: *Module name* `app.seed`, *Working directory* `aquasmart-platform/backend`. It takes about 25 seconds.

## 4. Start the server
Run Configuration **B**: *Module name* `uvicorn`, *Parameters* `app.main:app --port 8000`, *Working directory* `aquasmart-platform/backend`.
Open http://localhost:8000

## Demo logins
| Role | Email | Password |
|---|---|---|
| Admin | admin@aquasmart.example | Admin@12345 |
| Farmer | farmer@aquasmart.example | Farmer@12345 |
| Technician | technician@aquasmart.example | Tech@12345 |
| Farmer 2 | farmer2@aquasmart.example | Farmer@12345 |

## 5. Tests
Run Configuration **C**: *Module* `pytest`, *Parameters* `tests -q`, *Working directory* `backend` → 43 tests should pass.

## Underwater video notes
* Open **Video Upload and Inspections**, choose a video (.mp4 .mov .avi .mkv .webm .m4v), pick *Motion candidates* and upload.
* `ffmpeg/ffprobe` is optional; OpenCV is used if it is missing.
* To change the frontend you need Node.js: `cd frontend && npm install && npm run build`, then copy `dist` to `backend/static`.

## What is NOT included (honest status)
No trained fish/shrimp detector, no real-pond validation, no ESP32 or ROV hardware testing. The "motion candidates" option is a baseline, not AI. Models in the app are trained on synthetic data only.
