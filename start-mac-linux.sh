#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  echo "Creating Python virtual environment..."
  python3 -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate
echo "Installing/updating dependencies..."
pip install -q -r requirements.txt

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "[NOTE] ffmpeg not found. Install it for 1080p/4K merging and MP3:"
  echo "       macOS:  brew install ffmpeg"
  echo "       Ubuntu: sudo apt install ffmpeg"
  echo ""
fi

echo ""
echo "Starting SaveFrame server..."
echo "  PC:    http://127.0.0.1:8000"
echo "  Phone: http://<YOUR-PC-IP>:8000 (same Wi-Fi)"
echo ""
exec uvicorn server:app --host 0.0.0.0 --port 8000
