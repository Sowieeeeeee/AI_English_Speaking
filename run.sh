#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  echo "Creating virtual environment..."
  python3 -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate

echo "Installing dependencies..."
pip install -q -r requirements.txt

if [ ! -f ".env" ]; then
  echo "Copying .env.example -> .env (MOCK_MODE=true)"
  cp .env.example .env
fi

echo "Starting server at http://127.0.0.1:8000"
exec python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
