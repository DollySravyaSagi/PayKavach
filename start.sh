#!/usr/bin/env bash
set -e

export MOCK_BANK_URL="${MOCK_BANK_URL:-http://127.0.0.1:9000}"

# Start mock bank + UPI switch in background
uvicorn demo.mock_bank:app --host 127.0.0.1 --port 9000 &

# Start main Risk API + Dashboard + Control Panel on $PORT (Render/Railway/Fly.io)
exec uvicorn api.main:app --host 0.0.0.0 --port "${PORT:-8000}"
