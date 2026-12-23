#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/src"
exec .venv/bin/python -m luna.qwen35 "$@"
