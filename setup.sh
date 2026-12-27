#!/bin/bash
set -euo pipefail
if [[ $# == 2 && $1 == --offline-from ]]; then
    source_dir=$(realpath -- "$2")
elif (( $# )); then
    echo 'bash setup.sh [--offline-from /путь/к/offline]' >&2
    exit 2
fi
cd "$(dirname "$0")"
if [[ -f SHA256SUMS ]]; then sha256sum --quiet -c SHA256SUMS; fi
python3 - <<'PY'
import platform,sys,sqlite3
if sys.version_info < (3,11):
    sys.exit('Требуется Python 3.14.')
import tomllib
with open('pyproject.toml','rb') as project:
    required = tomllib.load(project)['project']['requires-python']
sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE probe USING fts5(text)')
if required != f'=={sys.version_info.major}.{sys.version_info.minor}.*' or platform.machine()!='x86_64':
    sys.exit(f'Для этого комплекта требуются Python {required} и x86_64.')
PY
mkdir -p offline/wheels
if [[ -n ${source_dir:-} ]]; then
    while read -r hash path; do
        original="$source_dir/${path#offline/}"
        if [[ -e "$path" ]]; then
            echo "$hash  $path" | sha256sum --quiet -c -
        else
            cp --no-clobber --reflink=auto -- "$original" "$path"
        fi
    done < OFFLINE.SHA256SUMS
    sha256sum --quiet -c OFFLINE.SHA256SUMS
    export PIP_NO_INDEX=1 PIP_DISABLE_PIP_VERSION_CHECK=1
fi
fetch() {
    local expected
    expected=$(awk -v path="$1" '$2==path {print $1}' OFFLINE.SHA256SUMS)
    if [[ -f "$1" ]] && echo "$expected  $1" | sha256sum --quiet -c -; then
        return
    fi
    curl --proto "=https" --proto-redir "=https" -fL --retry 3 "$2" -o "$1.part"
    echo "$expected  $1.part" | sha256sum --quiet -c -
    mv "$1.part" "$1"
}
fetch offline/llama.tar.gz https://github.com/ggml-org/llama.cpp/releases/download/b13583/llama-b13583-bin-ubuntu-x64.tar.gz
fetch offline/qwen.gguf https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf
fetch offline/model_optimized.onnx https://huggingface.co/Vuy/rubert-tiny2-onnx/resolve/b30bfc9ab0662a1996b61c89c97e04dd90904d9d/model_optimized.onnx
fetch offline/vocab.txt https://huggingface.co/Vuy/rubert-tiny2-onnx/resolve/b30bfc9ab0662a1996b61c89c97e04dd90904d9d/vocab.txt
python3 -m venv .venv
stage=$(mktemp -d .install.XXXXXX)
trap 'rm -rf -- "$stage"' EXIT
if ! grep '  offline/wheels/' OFFLINE.SHA256SUMS | sha256sum --quiet -c - 2>/dev/null; then
    .venv/bin/python -m pip download --only-binary=:all: -d "$stage" -r requirements.txt
    while read -r hash file; do
        wheel="$stage/${file##*/}"
        echo "$hash  $wheel" | sha256sum --quiet -c -
        mv "$wheel" "$file"
    done < <(grep '  offline/wheels/' OFFLINE.SHA256SUMS)
fi
sha256sum --quiet -c OFFLINE.SHA256SUMS
mapfile -t wheels < <(awk '$2 ~ /^offline\/wheels\// {print $2}' OFFLINE.SHA256SUMS)
.venv/bin/python -m pip install --no-index --no-deps "${wheels[@]}"
.venv/bin/python -m pip check
.venv/bin/python src/luna/chimes.py
if ! command -v paplay >/dev/null; then echo "Звук отключён. В Fedora для звука нужен пакет pulseaudio-utils."; fi
mkdir "$stage/runtime"
tar -xzf offline/llama.tar.gz -C "$stage/runtime" --strip-components=1
"$stage/runtime/llama-server" --version
ln -s ../offline/qwen.gguf "$stage/runtime/qwen.gguf"
if [[ -d .runtime ]]; then mv .runtime "$stage/previous"; fi
if ! mv "$stage/runtime" .runtime; then
    if [[ -d "$stage/previous" ]]; then mv "$stage/previous" .runtime; fi
    exit 1
fi
chmod +x run.sh
.venv/bin/python - <<'PY'
import os
from pathlib import Path
root = Path.cwd()
text = (root/'Luna.desktop.in').read_text().replace('@ROOT@',str(root))
for path in (root/'Luna-Astra.desktop',):
    tmp = path.with_suffix('.desktop.tmp')
    tmp.write_text(text)
    tmp.chmod(0o755)
    tmp.replace(path)
PY
echo "Готово. Запустите Luna через ./run.sh"
