#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p offline
base=https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/resolve/52d6c8ffea26cc873ac5ad116f8631268d7eb503
while read -r hash file; do
    if echo "$hash  $file" | sha256sum -c --quiet - 2>/dev/null; then continue; fi
    curl --proto '=https' --proto-redir '=https' -fL --retry 5 -C - "$base/${file##*/}" -o "$file.part"
    echo "$hash  $file.part" | sha256sum -c -
    mv -- "$file.part" "$file"
done < vision.sha256
sha256sum -c vision.sha256
