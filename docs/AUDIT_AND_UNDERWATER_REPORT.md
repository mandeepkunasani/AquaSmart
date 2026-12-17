# AquaSmart v1.1: repository audit and Underwater Intelligence implementation report

Date: 2026-12-13. Scope of this change: Part 1 (audit) and the first slice of Phases 3 and 4 (video import, background
processing, quality checks, tracking, counting, review). Everything below states what was actually run.

## 1. Audit of the existing project (v1.0)

Inspected: 25 backend modules (about 5,350 lines), 9 frontend pages, firmware, docs, dataset package, 18 existing tests.
Baseline: all 18 existing tests passed before any change.

| Area | Finding |
|---|---|
| Auth, roles, tenant isolation | Implemented and tested. Unauthorised resources return 404. Technician read access only with an active job |
| Farms, tanks, readings, alerts, aerator engine, devices, reports, assistant | Implemented. Demo tanks carry SIMULATED labels |
| ML (DO forecast, pond risk) | RF / HistGB trained on SYNTHETIC data only; LSTM/GRU labelled not available |
| Cameras | Registration, snapshots, MJPEG/RTSP URL only. No video, no calibration fields, no maintenance history |
| Fish/shrimp screening | Upload and expert review work. No model is servable (metadata only) |
| Video, detection, tracking, counting, size, biomass, feeding AI, ROV module | Missing before this change |
| Migrations | None. Tables come from `create_all`. Alembic is recommended in DEPLOYMENT.md but not set up |
| Bug found | `useEffect` in `Services.tsx` returned a value, so the Assistant page crashed after an answer. Fixed |
| Not yet verified | Rate limiting, backups, MQTT against a live broker, firmware on hardware |

## 2. What was built in this change

| Item | Status |
|---|---|
| Tables `uw_videos`, `uw_frames`, `uw_tracks`, `uw_detections` | Done. Added alongside existing tables; existing data checked unchanged (4 users, 2 farms, 1,452 readings before and after) |
| Secure video import (extension allow-list, size cap, ffprobe validation, duration cap, SHA-256, duplicate flag, farm-scoped paths) | Done and tested |
| Microsd action-camera support through file import | Done (no live stream needed) |
| Background worker with its own loop, claim-before-run, crash recovery | Done and tested |
| Frame extraction at 0.5, 1, 2, 5 s; corrupt-frame handling | Done and tested |
| Quality: sharpness, brightness, contrast; reject reasons; visibility note | Done and tested (dark video rejected) |
| Status model: uploaded, queued, processing, completed, failed, requires_review | Done |
| ByteTrack-style tracker (two-stage association, Kalman-free velocity prediction) | Done, unit-tested on synthetic boxes |
| Counting: frame-level visible, unique tracks, estimated population = not estimated, validated count = person-entered | Done |
| Manual review: confirm/reject track, manual count; audit logged | Done |
| Farm-level media permission for frames and annotated images | Done, tested (other farm gets 404, anonymous 401) |
| UI: Video Upload and Inspections, inspection detail, frame browser, review | Done; driven through a real browser against a real upload |
| Tests | 16 new tests (34 total, all pass) |

## 3. Not done, and why

| Item | Reason / requirement |
|---|---|
| Trained fish detector (YOLO) and shrimp detector | Needs real, annotated underwater footage and training. No weights exist. `ultralytics`/`torch` are not installed. The app reports "no trained model deployed" |
| Model-serving runtime for detection models | Not implemented. Untested code against non-existent weights was deliberately not written |
| Fish size, biomass, camera calibration | Pending calibrated footage. Output is labelled pixel-based and never converted to cm or grams |
| Feeding Intelligence video analysis | Pending real footage. The existing manual feeding records are unchanged |
| Shrimp-specific pipeline | Same upload path works with species_group=shrimp. Shrimp detection needs its own dataset and model |
| Camera fields (depth, resolution, fps, calibration, maintenance) | Needs an `ALTER TABLE` migration; Alembic must be introduced first |
| ROV module | Not started (Phase 7); design module only, no simulated connection will be added |
| Phase 2 hardware (real ESP32, probes) | Needs hardware |
| Alembic migrations, rate limiting, backups | Not done |
| Frontend automated tests | None added; only type-check, build and a manual browser run |

## 4. Honest limitations of the current video analysis

* "Motion candidates" is classical background subtraction. It finds anything that moves and misses still animals. It is not AI, not species-specific and has not been evaluated on real footage.
* In the demo run, three synthetic swimmers produced 2 confirmed tracks. At a 1-second frame interval fast animals move farther than their own width between frames, so the tracker fragments them. A shorter interval reduces this but increases processing.
* Test videos are synthetic. No accuracy claim is made or implied.

## 5. Configuration

`AQUASMART_MAX_VIDEO_MB` (1000), `AQUASMART_MAX_VIDEO_SECONDS` (3600), `AQUASMART_MAX_FRAMES_PER_VIDEO` (1800). Requires `ffprobe` and OpenCV (`opencv-python-headless`) and SciPy on the server.

## 6. Next steps (recommended order)

1. Introduce Alembic, then the camera-field migration.
2. Collect and annotate real underwater fish footage; train and evaluate a detector offline; then add a model-serving runtime.
3. Camera calibration and size estimation on calibrated footage.
4. Phase 2 hardware tests with one ESP32 and a temperature probe.


---
## v1.2 additions (implemented and tested: 43 backend tests passing)
* Lightweight in-place migration (`core/migrate.py`), tested on a v1.0-style database; Alembic not introduced.
* Camera fields (mounting depth, resolution, frame rate, storage, calibration status, maintenance log); new types action / underwater / RTSP camera.
* Calibration, per-track size (pixels, or cm after calibration or expert entry), admin-registered length-weight parameters and indicative biomass. No parameters are shipped; biomass is "not available" until an admin enters a sourced parameter.
* Feeding-activity comparison (motion before and after feed). It reports motion change only, never consumption or uneaten feed.
* ROV design registry and manual session log. Status is always `not_connected`; there are no motor, telemetry or emergency-stop endpoints.
* Alerts for completed inspections and poor image quality; assistant answers underwater questions from the farm's own videos.
* Authentication rate limiting (30 requests per minute per IP); OpenCV fallback when ffprobe is missing.
* Frontend: calibration, size, biomass and feeding panels; ROV Management page; extended camera form.

## Still not done
Trained YOLO detector and serving (needs real annotated footage), model accuracy validation, ESP32/ROV hardware tests, Alembic, backups, frontend automated tests.
