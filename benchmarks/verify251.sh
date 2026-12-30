#!/bin/sh
# Local checks only. No real GUI session, personal profile or GGUF required.
set -eu
cd "$(dirname "$0")/.."
umask 077
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HOME=$tmp XDG_DATA_HOME=$tmp/data XDG_CONFIG_HOME=$tmp/config XDG_CACHE_HOME=$tmp/cache XDG_STATE_HOME=$tmp/state
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1 QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
unset LUNA_SYNTHETIC LUNA_COMPARE LUNA_PREFIX_LAB LUNA_ROI_LAB LUNA_WORD_LAB LUNA_VISION_READY LUNA_SCREEN_DIR LUNA_NO_QUEUE LUNA_OLD_DRAW
mkdir -p "$XDG_DATA_HOME" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_STATE_HOME"
py=.venv/bin/python
"$py" -m unittest discover -s tests
for test in queue25 queue251 max_warmup_gui thinking_gui permission_gui math_gui requests_gui p0_gui desktop_pages_gui desk_gui astra_input; do
    echo "Qt offscreen · $test"
    timeout 45 "$py" "tests/$test.py"
done
"$py" benchmarks/brain21.py --check
"$py" benchmarks/report251.py docs/release/dev25.1/raw > "$tmp/report.md"
cmp docs/release/dev25.1/summary.md "$tmp/report.md"
echo "OK · Qt, Luna Brain, JSONL"
