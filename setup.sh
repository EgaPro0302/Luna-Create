#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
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
fetch() {
    local expected
    expected=$(awk -v path="$1" '$2==path {print $1}' SHA256SUMS)
    if [[ -f "$1" ]] && echo "$expected  $1" | sha256sum --quiet -c -; then
        return
    fi
    curl -fL --retry 3 "$2" -o "$1.part"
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
if ! grep '  offline/wheels/' SHA256SUMS | sha256sum --quiet -c - 2>/dev/null; then
    .venv/bin/python -m pip download --only-binary=:all: -d "$stage" -r requirements.txt
    while read -r hash file; do
        wheel="$stage/${file##*/}"
        echo "$hash  $wheel" | sha256sum --quiet -c -
        mv "$wheel" "$file"
    done < <(grep '  offline/wheels/' SHA256SUMS)
fi
.venv/bin/python -m pip install --no-index --find-links=offline/wheels -r requirements.txt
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
menu = Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')/'applications'
menu.mkdir(parents=True,exist_ok=True)
for path in (root/'Luna.desktop',menu/'luna-local.desktop'):
    tmp = path.with_suffix('.desktop.tmp')
    tmp.write_text(text)
    tmp.chmod(0o755)
    tmp.replace(path)
PY
if command -v kbuildsycoca6 >/dev/null; then kbuildsycoca6 --noincremental >/dev/null 2>&1 || echo "Обновление меню отложено."; fi
echo "Готово. Запустите Luna из меню KDE или через ./run.sh"
