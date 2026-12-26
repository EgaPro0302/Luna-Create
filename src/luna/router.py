"""Luna Route 0.1. Nearest centroid classifier over character n-grams."""
import json, math, re
from functools import lru_cache
from collections import Counter
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[2] / "assets"
DATA = {
    "summary": "перескажи текст|выдели главное|о чем этот файл|составь краткое содержание|подведи итоги|резюме статьи|основные мысли|суммаризируй документ|кратко изложи суть|дай обзор|сделай выжимку|перечисли ключевые пункты",
    "lookup": "найди в тексте|какая сумма указана|когда встреча|какой срок сдачи|покажи цитату|кто автор|где упоминается|сколько стоит|какая дата|что сказано про оплату|во сколько начало|найди номер заказа|какой адрес",
    "chat": "привет|добрый день|как тебя зовут|что ты умеешь|напиши письмо|помоги придумать|расскажи историю|объясни простыми словами|как дела|поговорим|составь план|напиши код|спасибо|как работает|переведи на русский"
}

def unit(v):
    norm = math.sqrt(sum(x*x for x in v.values())) or 1
    return {k:x/norm for k,x in v.items()}

def vector(text):
    return unit(Counter(word[i:i+n] for w in re.findall(r'\w+', text.lower().replace("ё","е"))
                        for word in [" "+w+" "] for n in (3,4) for i in range(len(word)-n+1)))

def fit():
    model = {}
    for kind, samples in DATA.items():
        total = Counter()
        for sample in samples.split("|"):
            total.update(vector(sample))
        model[kind] = unit(total)
    (ASSETS/"route.json").write_text(json.dumps(model, ensure_ascii=False))

@lru_cache(maxsize=1)
def _centroids(path, modified, size):
    return json.loads(path.read_text())


def classify(text):
    path = ASSETS/'route.json'
    info = path.stat()
    model = _centroids(path,info.st_mtime_ns,info.st_size)
    v = vector(text)
    score, kind = max((sum(x*c.get(k,0) for k,x in v.items()), label) for label,c in model.items())
    return kind if score > .075 else "chat"

if __name__ == "__main__":
    fit()
