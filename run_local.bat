@echo off
REM Local run without Docker on Windows (SQLite). Requires Python 3.11+ and Node 18+.
cd /d %~dp0
python -m pip install -r backend\requirements.txt || exit /b 1
cd frontend && call npm install && call npm run build && cd ..
if exist backend\static rmdir /s /q backend\static
xcopy /e /i /q frontend\dist backend\static >nul
cd backend
if "%AQUASMART_JWT_SECRET%"=="" set AQUASMART_JWT_SECRET=local-dev-secret-change-me-0123456789abcdefghij
set AQUASMART_DATASET_PACKAGE=%~dp0data\dataset_package\data
if not exist aquasmart.db python -m app.seed
echo Open http://localhost:8000
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
