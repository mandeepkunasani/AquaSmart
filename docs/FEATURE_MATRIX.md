# AquaSmart: Feature Matrix (spec section → implementation status)

**Legend**

| Mark | Meaning |
|---|---|
| ✅ | Working, with backend logic and database integration |
| 🟡 | Working, but simplified (see the note) |
| ⏳ | Integration pending. It is clearly labelled as pending in the app |

| # | Spec section | Status | Where / notes |
|---|---|---|---|
| 1 | Registration, login, logout, password recovery | ✅ | `api/auth.py`. PBKDF2 password hashes and JWT. The reset link is emailed, or written to the log if SMTP is not configured. No account enumeration |
| 1 | Three roles; strict data isolation | ✅ | `core/access.py`. Unauthorised resources return 404. Roles are re-read on every request. Tested in `tests/test_platform.py` |
| 1 | Farmer profile, avatar, password, statistics, privacy | ✅ | My Profile and Settings pages |
| 1 | Admin user management (add, edit, suspend, deactivate) | ✅ | Admin → User Management |
| 1 | Technician portal | ✅ | Assigned requests with status updates, inspection, repairs, outcome and photos. Read-only view of the assigned farm |
| 2 | Multiple farms, codes, acreage, photos, species | ✅ | My Farms |
| 2 | GPS: browser geolocation with permission, accuracy, timestamp, map picker, correction, navigation | ✅ | Leaflet + OpenStreetMap. Coordinates are private (technicians see them only if the farmer shares them on a request) |
| 2 | Admin geographic distribution | ✅ | Admin → GPS Farm Map |
| 3 | Unlimited tanks with dimensions, area, volume, stocking, population, age, status | ✅ | Pond and Tank Management, plus a dashboard for each tank |
| 4 | Parameters: DO, pH, temperature, turbidity, salinity, NH₃, NO₂, level, ORP | ✅ | `services/thresholds.py`. Species-specific profiles that admins can edit |
| 4 | DO dashboard (current, history, rate, min/max, prediction, risk, profile, connectivity) | ✅ | DO Monitoring and Prediction |
| 4 | Hourly, daily, weekly and monthly views; tank comparison; anomalies; downloads | ✅ | Water Quality Monitoring tabs and PDF/CSV export |
| 4 | Real vs simulated data; explicit STALE warning | ✅ | Every reading carries `source`, and freshness is checked on every view |
| 5 | AI risk, DO forecast at 15/30/60 min, confidence, contributing parameters, recommended actions | ✅ | `ml/engine.py`, AI Intelligence |
| 5 | Random Forest, gradient boosting, XGBoost | 🟡 | RF and HistGradientBoosting are built in. XGBoost works if the package is installed |
| 5 | LSTM / GRU | ⏳ | Labelled "not available in this build" |
| 5 | Inputs: feeding, mortality, weather | 🟡 | The model uses water-quality features and time. Feeding, mortality and weather are recorded and in the dataset for future models |
| 6 | Aerator registration and dashboard (status, mode, runtime, energy, faults, last command/communication) | ✅ | Aerator Management |
| 6 | Auto, manual, DO-based, predictive, scheduled, emergency; independent control | ✅ | `services/aerator_control.py` |
| 6 | Min/max runtime, minimum off-time, manual override, sensor fail-safe, failure alerts, command acknowledgement, energy | ✅ | Unacknowledged commands time out and raise an alert |
| 6 | Local safety without internet or AI | ✅ | `firmware/aquasmart_node` runs the same rules on the device. Server-side reconciliation of local decisions via heartbeat |
| 7 | Camera registration (ESP32-CAM, IP, network, USB) | ✅ | Camera Management |
| 7 | CCTV grid, live feed if reachable, snapshots, capture/upload, history, offline alerts | ✅ | Media is served only to authenticated users |
| 7 | AI camera analysis (activity, feeding behaviour, surface activity) | ⏳ | Labelled integration-pending. No observations are invented |
| 8 | Device registration (all types), keys, status, logs, MQTT and REST, heartbeat, reconnect, offline buffer | ✅ | Per-device API key is shown once and stored hashed. Buffered batch replay. Firmware reconnects automatically |
| 9 | Fish and shrimp screening (upload, camera capture, tank, history, comparison, expert and lab status) | 🟡 | The full workflow works. AI classification is ⏳ until a validated image model is trained (dataset sources are listed in `data/…/docs/01`) |
| 10 | Nearby feed shops, technicians, labs, input shops, experts (distance, map, filters, call, directions, enquiry, quotation) | ✅ | Only real directory records, with Verified/Unverified badges. AI never prescribes medicines |
| 11 | Technician support (request, photos, tank/device/aerator, share location, tracking, assignment, reports) | ✅ | |
| 12 | Laboratory samples (request, tests, results, report upload, verification) | ✅ | Feeding verified results into the dataset pipeline is planned (an admin can upload them as a dataset) |
| 13 | Feeding records (quantity, time, response, wastage, consumption); supplier enquiries | ✅ | Stock availability is never claimed |
| 14 | Farmer dashboard and reports (water quality, DO, AI, aerator runtime, devices, feeding, mortality, screening, service history) as PDF and CSV | ✅ | ReportLab PDF |
| 15 | AI assistant grounded in the farmer's own records | ✅ | Deterministic intent engine, so it cannot hallucinate. An LLM phrasing layer could be added later |
| 16 | Admin centre (users, farms, tanks, devices, sensors, aerators, cameras, live, analytics, datasets, models, deployment, prediction logs, alerts, providers, requests, audit, settings) | ✅ | All 24 admin navigation items are wired to the API |
| 16 | Statistics from the database, not hard-coded | ✅ | `/api/admin/stats` |
| 16 | Never execute uploaded scripts | ✅ | ZIPs are inspected, not extracted. Code and pickles are rejected. Only artifacts built by the server are loaded |
| 17 | Dataset registry with versioning, licences, validation and approval | ✅ | Admin only |
| 18 | Notifications (in-app, email, alert history, severity, acknowledge, escalate) | ✅ | |
| 18 | SMS | ⏳ | The settings toggle is marked pending; it needs an SMS gateway contract |
| 19 | Relational schema (about 30 tables), indexes | ✅ | `app/models.py`. Tables are created on startup. Alembic migrations are recommended for production (DEPLOYMENT.md) |
| 20 | Stack as specified | ✅ | |
| 21 | Brand, colours, all farmer and admin navigation items | ✅ | |
| 22 | Phases 1–8 | ✅ | Integrated |

| 23 | Underwater video import, quality checks, motion-candidate tracking, review (v1.1) | 🟡 | Works end to end. Detector is a motion baseline, not a trained model. See `AUDIT_AND_UNDERWATER_REPORT.md` |
| 23 | Trained fish/shrimp detection, size, biomass, feeding video analysis, ROV | ⏳ | Needs real footage, training and hardware |

| 24 | Calibration, size, biomass, feeding motion, ROV registry, migration, rate limit | Implemented (software, tested on synthetic data) | No trained detector; no hardware validation |
