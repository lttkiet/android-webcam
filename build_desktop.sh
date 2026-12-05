#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

PYINSTALLER="$SCRIPT_DIR/.venv/bin/pyinstaller"
if [[ ! -x "$PYINSTALLER" ]]; then
  PYINSTALLER="$(command -v pyinstaller || true)"
fi
if [[ -z "$PYINSTALLER" ]]; then
  echo "pyinstaller not found. Install it in .venv first: .venv/bin/pip install pyinstaller" >&2
  exit 1
fi

"$PYINSTALLER" \
  --noconfirm \
  --clean \
  --onefile \
  --windowed \
  --name android-webcam \
  --paths "$SCRIPT_DIR" \
  --collect-all pyvirtualcam \
  --collect-all av \
  run.py

echo "Built executable: $SCRIPT_DIR/dist/android-webcam"
