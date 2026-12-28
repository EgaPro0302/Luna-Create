#!/usr/bin/env bash
# Paired AB/BA blocks. Only completed blocks are skipped on restart.
set -eu
cd "$(dirname "$0")/.."
dest=${1:?output directory required}
mkdir -p "$dest"
base=${BASE24:-../Luna}
test "$(cat "$base/BUILD")" = 952e08b57050577c90e7206d82bfbcee940d835e
for lo in 0 3 12 21; do
  hi=$((lo+9)); if [ "$lo" = 0 ]; then hi=3; fi
  for i in 0 1 2; do
    order="24 25"
    if (( (lo+i)%2 )); then order="25 24"; fi
    for v in $order; do
      src=src
      if [ "$v" = 24 ]; then src="$base/src"; fi
      out="$dest/$i-$lo-$v.jsonl"
      if [ -f "$out" ]; then continue; fi
      PYTHONPATH="$src:." .venv/bin/python benchmarks/way25.py "$i" "$lo" "$hi" > "$out.part"
      test "$(wc -l < "$out.part")" = "$((2*(hi-lo)))"
      mv "$out.part" "$out"
    done
  done
done
