#!/bin/sh
set -eu
cd "$(dirname "$0")/../robot/rust_osc"

if [ "$#" -eq 0 ]; then
    set -- --search
fi
exec cargo run --locked -- "$@"
