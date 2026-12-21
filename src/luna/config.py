from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT/'.runtime'
MODEL = 'Qwen2.5-1.5B-Instruct-Q4_K_M'
CONTEXTS = (4096,8192,16384,32768)
DEFAULT_CONTEXT = 8192
OUTPUT = 512
MAX_FILES = 6
