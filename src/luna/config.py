from pathlib import Path

import tomllib
ROOT = Path(__file__).resolve().parents[2]
VERSION = tomllib.loads((ROOT/'pyproject.toml').read_text())['project']['version']
FLASH = f'Luna {VERSION} Flash'
RUNTIME = ROOT/'.runtime'
MODEL = 'Qwen2.5-1.5B-Instruct-Q4_K_M'
CONTEXTS = (4096,8192,16384,32768)
DEFAULT_CONTEXT = 8192
OUTPUT = 512
MAX_FILES = 6

LARGER_MODEL = 'Qwen2.5-3B-Instruct-Q4_K_M'
LARGER_FILE = ROOT/'offline'/'qwen-3b.gguf'
LARGER_SIZE = 2104932768
LARGER_SHA = '626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d'
ANSWER_LIMITS = (256,512,1024,1536)


def available_models():
    choices = [MODEL]
    if LARGER_FILE.is_file() and LARGER_FILE.stat().st_size==LARGER_SIZE:
        choices.append(LARGER_MODEL)
    from .qwen35 import MODEL as four, PROFILE
    if four.path.is_file() and not four.path.is_symlink() and four.path.stat().st_size==four.size:
        choices.append(PROFILE)
    return choices
