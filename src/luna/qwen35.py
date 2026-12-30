"""Pinned optional ggml-org distribution. Never download at application startup."""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

from .config import ROOT

REVISION = '8d43d974efc48399cb58957ad49c8b26bf5a109c'
BASE = 'https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF/resolve/'+REVISION+'/'
PROFILE = 'Luna-1.5 (тестовая)'
VISION = 'Qwen3.5-4B-Vision'


def text_cpu_args(context,threads):
    """Avoid a second CPU weight layout only on the measured configuration."""
    if context!=8192 or threads!=4 or os.getenv('LUNA_MAX_REPACK')=='1':
        return []
    try:
        cpu=Path('/proc/cpuinfo').read_text(errors='replace').split('\n\n',1)[0]
    except OSError:
        return []
    return ['--no-repack'] if 'i5-13420H' in cpu else []


def checked_digest(path, expected, cancelled):
    """Hash only the same file revision that will be pinned for the server."""
    from .file_tools import stamp
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        # A pathname may have changed and changed back around open().
        if stamp(os.fstat(stream.fileno())) != expected:
            raise ValueError('Открыт другой файл весов. Запуск остановлен.')
        while block := stream.read(1024**2):
            if cancelled():
                raise InterruptedError
            digest.update(block)
        if stamp(os.fstat(stream.fileno())) != expected or stamp(path.stat()) != expected:
            raise ValueError('Файл весов изменился при проверке.')
    return digest.hexdigest()


@dataclass(frozen=True)
class Component:
    name: str
    path: Path
    size: int
    sha: str

    def verify(self,cancelled=lambda:False,*,expected=None):
        from .file_tools import stamp
        if self.path.is_symlink() or not self.path.is_file():
            raise ValueError('Нет корректного файла Luna Max. Выбери прежнюю модель.')
        info = self.path.stat()
        revision = stamp(info)
        if info.st_size != self.size or expected is not None and revision != expected:
            raise ValueError('Файл весов не соответствует ожидаемой версии.')
        digest = checked_digest(self.path, revision, cancelled)
        if digest!=self.sha:
            raise ValueError('Не совпадает SHA-256 Luna Max. Выбери прежнюю модель.')
        return digest


MODEL = Component('Qwen3.5-4B-Q4_K_M.gguf',ROOT/'offline/qwen-4b.gguf',3032091584,
                  '217002fa8008ef4fc6d548353a3aebef055a96e6ff8e0e2c0953ef8254a89c14')
PROJECTOR = Component('mmproj-Qwen3.5-4B-Q8_0.gguf',ROOT/'offline/mmproj-4b.gguf',366894560,
                      '5a5ba634d46f9888599963bfc52194eadf099e1efdbee46d71957d911cf62654')


def install(component):
    file = component.path
    file.parent.mkdir(exist_ok=True)
    if not file.exists():
        with tempfile.TemporaryDirectory(dir=file.parent) as folder:
            stage = Path(folder)/'model'
            for _ in range(12):
                result = subprocess.run(['curl','--http1.1','-fLsS','--proto','=https','--proto-redir','=https',
                                         '--connect-timeout','20','--speed-limit','1024','--speed-time','60',
                                         '-C','-','-o',str(stage),BASE+component.name])
                if not result.returncode:
                    break
            from dataclasses import replace
            replace(component,path=stage).verify()
            os.link(stage,file)
    print(component.name,component.verify(),flush=True)


if __name__=='__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--vision',action='store_true')
    args = parser.parse_args()
    install(MODEL)
    if args.vision:
        install(PROJECTOR)
