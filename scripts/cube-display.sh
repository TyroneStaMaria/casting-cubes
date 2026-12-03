#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

python=robot/toio_python/.venv-tk/bin/python
if [ ! -x "$python" ]; then
    python=python3
fi
exec "$python" -m robot.toio_python --gui --print-state "$@"
