#!/bin/bash
# Run in the prepared repository root.
set -eu
export PYTHONPATH="$PWD/src:$PWD" QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
export HOME="$(mktemp -d)"
for file in tests/{desk_gui,p0_gui,math_gui,paste_gui,astra_input,status22,tasks22,sound22}.py \
            benchmarks/{accept_dev20,scenarios_v1}.py \
            tests/{bubbles,layout_gui,intro_gui,permission_gui,kit_gui,kit_events,requests_gui,large_txt,thinking_gui}.py; do
    echo "$file"
    timeout 110 .venv/bin/python "$file"
done
