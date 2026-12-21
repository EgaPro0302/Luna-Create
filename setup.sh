#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p offline/wheels
fetch() {
    if [[ ! -f "$1" ]]; then
        curl -fL --retry 3 "$2" -o "$1.part"
        mv "$1.part" "$1"
    fi
}
fetch offline/llama.tar.gz https://github.com/ggml-org/llama.cpp/releases/download/b13583/llama-b13583-bin-ubuntu-x64.tar.gz
fetch offline/qwen.gguf https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf
head -n 2 SHA256SUMS | sha256sum --quiet -c -
python3 -m venv .venv
if ! sha256sum --quiet -c SHA256SUMS 2>/dev/null; then
    .venv/bin/python -m pip download --only-binary=:all: -d offline/wheels -r requirements.txt
fi
sha256sum --quiet -c SHA256SUMS
.venv/bin/python -m pip install --no-index --find-links=offline/wheels -r requirements.txt
mkdir -p .runtime
tar -xzf offline/llama.tar.gz -C .runtime --strip-components=1
ln -sfn ../offline/qwen.gguf .runtime/qwen.gguf
python3 - <<'PY'
from pathlib import Path
root = Path.cwd()
p = root/'Luna.desktop'
lines = (root/'Luna.desktop.in').read_text().splitlines()
lines = [f'Exec="{root}/run.sh"' if x.startswith('Exec=') else f'Icon={root}/assets/luna.svg' if x.startswith('Icon=') else x for x in lines]
p.write_text('\n'.join(lines)+'\n')
PY
chmod +x run.sh Luna.desktop
echo "Готово. Запуск — ./run.sh"
