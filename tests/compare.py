"""Sequential CPU comparison on synthetic Russian prompts. No user profile access."""
from pathlib import Path
import tempfile
import time
from luna.config import available_models
from luna.engine import Engine
from luna.context import build

QUESTIONS = [
    'Привет, Луна! Как дела?',
    'обьясни как рабоатет радуга',
    'А как это сделать?',
    'Объясни школьнику, как возникают молния и гром, почему мы видим вспышку раньше и как примерно определить расстояние до грозы. Приведи пример вычислений.',
    'Как зовут моего дедушку?',
    'В корзине было 15 яблок. Половину из десяти отдали, затем добавили два. Сколько теперь яблок? Покажи расчёт.',
    'Почему зимой день короче, чем летом? Ответь для северного полушария и укажи, что в это время происходит в южном.',
    'Какой мой любимый цвет и каков код маяка из документа? Укажи источник.'
]


def compare(folder,model):
    engine = Engine(folder,8192,model)
    try:
        start = time.monotonic()
        engine.start()
        print(model,'start',round(time.monotonic()-start,2),flush=True)
        with engine.client() as client:
            for i,question in enumerate(QUESTIONS):
                facts,docs = [],[]
                if i==len(QUESTIONS)-1:
                    facts = ['Предпочтения: Мой любимый цвет — бирюзовый.']
                    docs = [('экспедиция.pdf',[('стр. 79','Код маяка — 7234. Цвет башни красный.')],83)]
                messages,n,_ = build(client,engine.limit,[],question,facts,docs,lambda:False)
                obj = client.post('/v1/chat/completions',json=dict(model=model,messages=messages,
                    max_tokens=512,temperature=.15 if docs else .25,seed=42)).raise_for_status().json()
                assert abs(obj['usage']['prompt_tokens']-n)<=1
                timings = obj['timings']
                print(i,n,'tokens/s',round(timings['prompt_per_second'],2),
                      round(timings['predicted_per_second'],2),obj['choices'][0]['message']['content'],flush=True)
        print([s for s in Path(f'/proc/{engine.process.pid}/status').read_text().splitlines()
               if s.startswith(('VmRSS','VmHWM'))],flush=True)
    finally:
        engine.close()


with tempfile.TemporaryDirectory() as tmp:
    for name in available_models():
        compare(Path(tmp),name)
