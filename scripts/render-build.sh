#!/usr/bin/env bash
set -euo pipefail
npm ci
npm run build
python -m pip install -r backend/requirements.lock
