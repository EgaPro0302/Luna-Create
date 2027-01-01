#!/bin/sh
# Local checkout only. Never change the existing launcher or migrate permissions.
set -eu
umask 077
cd "$(dirname "$0")"
case "${1:-dev26}/${2:-}" in
  dev26/|dev26/--smoke) ;;
  *) echo "Use sh trial.sh dev26 [--smoke]" >&2; exit 2 ;;
esac
test "$(cat BUILD)" = "$(git rev-parse HEAD)"
git diff --quiet HEAD -- src assets pyproject.toml
export HOME="$PWD/.lab/dev26"
export XDG_CONFIG_HOME="$HOME/config" XDG_DATA_HOME="$HOME/data"
export XDG_CACHE_HOME="$HOME/cache" XDG_STATE_HOME="$HOME/state"
mkdir -p "$XDG_DATA_HOME" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_STATE_HOME"
unset LUNA_SYNTHETIC LUNA_COMPARE LUNA_PREFIX_LAB LUNA_ROI_LAB LUNA_WORD_LAB LUNA_VISION_READY
if [ "${2:-}" = --smoke ]; then
    export PYTHONPATH="$PWD/src:$PWD"
    exec .venv/bin/python benchmarks/smoke251.py
fi
exec ./run.sh
