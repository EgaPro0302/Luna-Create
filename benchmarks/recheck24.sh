#!/usr/bin/env bash
# Isolated comparison, no external browser or personal desktop actions.
set -euo pipefail
cd "$(dirname "$0")/.."
dest=$(mktemp -d)
printf 'Results in %s\n' "$dest"
mkdir "$dest/base" "$dest/home"
git archive 479f3833f99e0ddf54fe459b4221540a8b72289c | tar -xf - -C "$dest/base"
ln -s "$PWD/.runtime" "$PWD/offline" "$dest/base/"
export HOME="$dest/home" QT_QPA_PLATFORM=offscreen
export XDG_DATA_HOME="$HOME/data" XDG_CONFIG_HOME="$HOME/config" XDG_CACHE_HOME="$HOME/cache" XDG_STATE_HOME="$HOME/state"
py=.venv/bin/python
for script in tasks24 max24 paint23; do
    for v in 23 24; do
        export PYTHONPATH="$PWD/src:$PWD"
        if [[ $v == 23 ]]; then export PYTHONPATH="$dest/base/src:$PWD"; fi
        "$py" "benchmarks/$script.py" > "$dest/$script-dev$v.jsonl"
    done
done
"$py" benchmarks/replay23.py > "$dest/replay.jsonl"
"$py" -m unittest discover -s tests
for t in math_gui desk_gui p0_gui astra_input permission_gui requests_gui; do
    "$py" "tests/$t.py"
done
"$py" benchmarks/brain21.py --check
