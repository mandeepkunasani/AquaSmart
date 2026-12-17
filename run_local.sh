#!/usr/bin/env bash
# Local run without Docker (SQLite). Requires Python 3.11+ and Node 18+.
set -e
cd "$(dirname "$0")"
python3 -m pip install -r backend/requirements.txt
(cd frontend && npm install && npm run build) && rm -rf backend/static && cp -r frontend/dist backend/static
cd backend
export AQUASMART_JWT_SECRET="${AQUASMART_JWT_SECRET:-local-dev-secret-change-me-0123456789abcdefghij}"
export AQUASMART_DATASET_PACKAGE="$(cd .. && pwd)/data/dataset_package/data"
[ -f aquasmart.db ] || python3 -m app.seed
echo "Open http://localhost:8000"
python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000
