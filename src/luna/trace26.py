"""Opt-in in-memory diagnostics. Never keep text, paths, URLs, titles or IDs."""
from collections import deque
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import monotonic

active = ContextVar('luna_route', default=None)
HANDLERS = {
    'Поля окна':'field', 'Ввод и отправка':'draft', 'Предпочтения':'preference',
    'Помощь':'desktop', 'Сайты и приложения':'site', 'Браузер и медиа':'tab/media',
    'Файлы':'file', 'Luna Core':'app', 'Предложение действия':'goal',
    'Справка':'advice', 'Уточнение':'question', 'Ограничения':'restriction',
    'Интернет':'web', 'Рабочий стол':'desktop', 'Снимок экрана':'screen',
}
STATES = {'ok','waiting','forbidden','error','sent','unavailable','unknown','partial',
          'cancelled','not_found','failed','denied'}


@dataclass
class Route:
    started: float = field(default_factory=monotonic)
    handlers: deque = field(default_factory=lambda:deque(maxlen=12))
    rules: set = field(default_factory=set)
    calls: int = 0
    effect: bool = False
    result: str = 'running'

    def finish(self, engine, source, outcome):
        from .metrics import current
        if not self.handlers:
            self.handlers.append(HANDLERS.get(source,'other'))
        self.calls = getattr(current.get(),'calls',0)
        self.effect = bool(engine.effect_requested)
        self.result = outcome if outcome in STATES else 'other'
        self.elapsed = round((monotonic()-self.started)*1000)

    def describe(self):
        return (f"{' → '.join(self.handlers)} · модель {self.calls} · "
                f"права {', '.join(sorted(self.rules)) or '—'} · "
                f"запрос эффекта {int(self.effect)} · {self.result} · {self.elapsed} мс")


def observe(label):
    if (row := active.get()) is not None:
        row.handlers.append(HANDLERS.get(label,'other'))
