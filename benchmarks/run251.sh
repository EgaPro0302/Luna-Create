#!/bin/bash
# Run from candidate directory. Each argument is one trial; do not overlap suites.
set -eu
dest=$(realpath -m "$1")
mkdir -p "$dest"
shift
here=$PWD
runtime=$(mktemp -d)
trap 'rm -rf "$runtime"' EXIT
export HOME=$runtime PYTHONDONTWRITEBYTECODE=1 QT_QPA_PLATFORM=wayland
export XDG_DATA_HOME=$HOME/data XDG_CONFIG_HOME=$HOME/config XDG_STATE_HOME=$HOME/state XDG_CACHE_HOME=$HOME/cache
strikes=0
for spec; do
    read -ra items <<< "$spec"
    dir=$here
    if [[ ${items[0]} = old ]]; then dir=$here/../dev25; fi
    cd "$dir"
    test "$(cat BUILD)" = "$(git rev-parse HEAD)"
    git diff --quiet HEAD -- src assets pyproject.toml
    file="$dest/${spec// /-}.jsonl"
    if [[ -e $file ]]; then echo "already recorded $spec"; continue; fi
    echo "$(date +%T) $spec"
    rc=0
    PYTHONPATH="$dir/src:$here" timeout -k 8 220 .venv/bin/python -u "$here/benchmarks/${items[1]}251.py" "${items[@]:2}" > "$file" 2>"$file.log" || rc=$?
    if [[ $rc = 85 ]]; then
        strikes=$((strikes+1))
        if [[ $strikes -ge 2 ]]; then exit 85; fi
    elif [[ $rc != 0 ]]; then tail -20 "$file.log"; exit "$rc"; fi
    sleep 15
done
