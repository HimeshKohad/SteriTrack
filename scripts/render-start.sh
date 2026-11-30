#!/usr/bin/env bash
set -euo pipefail
cd backend
# One instance/worker for this portfolio demo. Never run the bulk seeder on restart.
python -m alembic upgrade head
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
