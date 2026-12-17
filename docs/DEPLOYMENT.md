# AquaSmart: Deployment and Hardening Checklist

- [ ] `AQUASMART_ENV=production`, a long random `AQUASMART_JWT_SECRET`, and strong database and MQTT passwords in `.env`. Never commit `.env`.
- [ ] `AQUASMART_DEMO_MODE=false`. Do **not** run `app.seed` against production. Create the first admin with `python -m app.create_admin`.
- [ ] Put a TLS reverse proxy (Caddy or Nginx) in front of port 8000, and set `AQUASMART_CORS_ORIGINS` to your domain.
- [ ] Mosquitto: add a TLS listener on 8883, keep anonymous access off, and use per-device ACLs (`aquasmart/<uid>/#`). Flash devices with the CA certificate.
- [ ] Database: use Alembic migrations instead of `create_all` (`alembic init`, then autogenerate from `app.models`). For TimescaleDB: `SELECT create_hypertable('sensor_readings','ts', migrate_data => true);`, plus a retention policy and continuous aggregates for hourly and daily charts.
- [ ] Backups: a nightly `pg_dump` and a copy of the `storage` volume (media, datasets, model artifacts), stored off-site.
- [ ] Email: set `AQUASMART_SMTP_*`. SMS: integrate a gateway in `services/notify.py` (the integration point is marked).
- [ ] Logging: ship container logs to your log stack, and alert on `ACCESS_DENIED` spikes in the audit log.
- [ ] Before field use, retrain models on real AquaSmart hardware data (at least 4–6 weeks) and re-evaluate them. The demo models are evaluated on synthetic data only.
- [ ] Calibrate the analog probe curves in `firmware/aquasmart_node/aquasmart_node.ino`, and copy the tank's species thresholds into `config.h`.

**Verification status of this build:**
- Tested: the backend runs on SQLite **and on PostgreSQL 16**, with all 18 tests passing on both. The UI was checked in Chrome for the farmer, technician and admin roles.
- Not executed in this environment: the Docker image build, a live Mosquitto broker, and the firmware on real ESP32 hardware. Test these on your machine first.
