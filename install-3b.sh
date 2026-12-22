#!/bin/bash
# Optional model. Keep the offline 1.5B bundle independent.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p offline
file=offline/qwen-3b.gguf
sha=626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d
if [[ -f $file ]]; then
    echo "$sha  $file" | sha256sum -c -
    exit
fi
stage=$(mktemp -d .install.XXXXXX)
trap 'rm -rf -- "$stage"' EXIT
curl -fL --retry 2 -o "$stage/model" https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/7dabda4d13d513e3e842b20f0d435c732f172cbe/qwen2.5-3b-instruct-q4_k_m.gguf
echo "$sha  $stage/model" | sha256sum -c -
mv -n "$stage/model" "$file"
echo "$sha  $file" | sha256sum -c -
echo 'В настройках Luna выбери Qwen2.5-3B и перезапусти приложение.'
