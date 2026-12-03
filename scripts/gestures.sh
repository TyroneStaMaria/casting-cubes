#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

python=gesture_detection/.venv/bin/python
if [ ! -x "$python" ]; then
    python=python3
fi
exec "$python" -m gesture_detection "$@"
