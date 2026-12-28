from dataclasses import dataclass
from pathlib import Path

import tomllib
ROOT = Path(__file__).resolve().parents[2]
VERSION = tomllib.loads((ROOT/'pyproject.toml').read_text())['project']['version'].replace('dev25+1','dev25.1')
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




@dataclass(frozen=True)
class Profile:
    title: str
    path: Path
    size: int
    ram: float
    projector: Path | None = None
    quantization: str = 'Q4_K_M'

    @property
    def installed(self):
        try:
            return self.path.is_file() and self.path.stat().st_size == self.size and (
                self.path == RUNTIME/'qwen.gguf' or not self.path.is_symlink())
        except OSError:
            return False


def profiles():
    from . import qwen35 as q
    return {
        MODEL: Profile('Luna Lite', RUNTIME/'qwen.gguf',1117320736,1.5),
        LARGER_MODEL: Profile('Luna Medium',LARGER_FILE,LARGER_SIZE,4),
        q.PROFILE: Profile('Luna Max',q.MODEL.path,q.MODEL.size,5,q.PROJECTOR.path),
    }


def public_name(model):
    from .qwen35 import VISION, PROFILE
    if model == VISION:
        model = PROFILE
    if model == 'Qwen3-VL-2B-Instruct':
        return 'Базовое зрение'
    profile = profiles().get(model)
    return profile.title if profile else 'Luna'


def available_models():
    installed = [key for key,profile in profiles().items() if profile.installed]
    # Keep the recovery screen usable even on a source-only installation.
    return installed or [MODEL]


def model_identity(model):
    from .qwen35 import PROFILE,VISION
    visual = model in (VISION,'Qwen3-VL-2B-Instruct')
    base = 'Qwen3.5-4B' if model in (PROFILE,VISION) else model.removesuffix('-Q4_K_M')
    return dict(id=model,base=base,profile=public_name(model),
                role='зрение' if visual else 'текст',quantization='Q4_K_M')


def model_label(model):
    spec = model_identity(model)
    return f"{spec['profile']} · {spec['role']}"


def build_id():
    import re
    try:
        value = (ROOT / 'BUILD').read_text('ascii').strip()
    except (OSError, UnicodeError):
        return None
    return value if re.fullmatch('[a-f0-9]{40}',value) else None
