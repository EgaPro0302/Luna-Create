#!/bin/sh
# Separate, persistent, initially empty HOME for each local checkout.
set -eu
umask 077
cd "$(dirname "$0")"
lab="$(dirname "$PWD")/.lab"
case "${1:-dev25.1}" in
  dev25.1) tag=251 ;;
  dev25) tag=25; cd ../dev25 ;;
  *) echo "Use sh trial.sh dev25.1 or sh trial.sh dev25" >&2; exit 2 ;;
esac
test "$(cat BUILD)" = "$(git rev-parse HEAD)"
git diff --quiet HEAD -- src assets pyproject.toml
export HOME="$lab/$tag" XDG_DATA_HOME="$lab/data" QT_QPA_PLATFORM=wayland
export XDG_CONFIG_HOME="$HOME/config" XDG_CACHE_HOME="$HOME/cache" XDG_STATE_HOME="$HOME/state"
mkdir -p "$HOME" "$XDG_DATA_HOME" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_STATE_HOME"
unset LUNA_SYNTHETIC LUNA_COMPARE LUNA_PREFIX_LAB LUNA_ROI_LAB LUNA_WORD_LAB LUNA_VISION_READY
if [ "${2:-}" = --smoke ]; then
    export PYTHONPATH="$PWD/src:../Luna"
    exec .venv/bin/python ../Luna/benchmarks/smoke251.py
fi
exec ./run.sh
