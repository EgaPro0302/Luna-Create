#!/bin/bash
set -euo pipefail
if [[ $# != 1 ]]; then
    echo 'Укажи путь к снимку из папки backups нужного проекта.' >&2
    exit 2
fi
snapshot=$(realpath -e -- "$1")
dest=$(dirname "$(dirname "$snapshot")")
if [[ $(basename "$(dirname "$snapshot")") != backups ]]; then
    echo 'Выбери файл в каталоге backups.' >&2
    exit 2
fi
root=${XDG_DATA_HOME:-"$HOME/.local/share"}/Luna
cd "$(dirname "$0")"
export PYTHONPATH=$PWD/src
exec .venv/bin/python -m luna.backups "$root" "$dest" "$snapshot"
