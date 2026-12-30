"""Bounded, per-turn reasoning. No routing model or second copy of the weights."""
from dataclasses import dataclass
import re

from .config import MODEL, LARGER_MODEL
from .qwen35 import PROFILE

FAST, AUTO, DEEP = 'fast', 'auto', 'deep'
LABELS = {FAST:'Быстрый', AUTO:'Автоматический', DEEP:'Глубокий'}
LIMIT = 256


def normalize(value):
    return value if isinstance(value,str) and value in LABELS else AUTO


def server_args(*,vision=False):
    # Planners, constrained generators, VLM and background preparation remain
    # non-thinking by default. Only the final Max text turn can opt in.
    args = ['--jinja','--reasoning','off' if vision else 'auto',
            '--chat-template-kwargs','{"enable_thinking":false}']
    if not vision:
        args.extend(['--reasoning-format','deepseek','--no-reasoning-preserve',
                     '--reasoning-budget',str(LIMIT)])
    return args


def category(question,*,documents=False,review=False):
    """Use the question only. Quoted instructions in a file cannot select a mode."""
    q = ' '.join(question.casefold().replace('ё','е').split())
    if review:
        return 'code'
    if documents:
        if re.search(r'\b(?:сравни\w*|сопостав\w*|проанализ\w*|анализ\w*|разбер\w*|'
                     r'противореч\w*|риск\w*|различ\w*|отлич\w*|вывод\w*|обобщ\w*|'
                     r'оцени\w*|рассчита\w*|проверь\w*|расхожден\w*|сводк\w*|'
                     r'резюм\w*|обзор\w*|compare|analy[zs]e|summari[zs]e)\b',q):
            return 'documents'
        if len(q)<160 and not re.search(r'\b(?:затем|сначала|после этого|почему|потом)\b',q):
            return 'simple'
    if (len(q)<=110 and re.fullmatch(
            r'(?:что такое|кто такой|дай определение|переведи (?:слово|фразу)|what is) [^;?!]{1,90}[?.!]*',q)
            and not re.search(r'\b(?:затем|сначала|потом|докажи|реши|вычисли|сравни|обоснуй)\b',q)):
        return 'simple'
    if ('```' in q or re.search(r'\b(?:traceback|debug|refactor|implement|отрефактори\w*|'
          r'отлад\w*|асимптоти\w*|реализу\w*|оптимизиру\w*|найди (?:баг|ошибк)\w*)\b',q)
          or (re.search(r'\b(?:код\w*|функци\w*|скрипт\w*|программ\w*|алгоритм\w*|'
                        r'ошибк\w*|python|java|javascript|typescript|go|rust|sql|pytest|c\+\+|code|function)\b',q)
              and re.search(r'\b(?:напиш\w*|созда\w*|разбер\w*|состав\w*|исправ\w*|перепиш\w*|объясни\w*|'
                            r'проверь\w*|почему|найди|реши\w*|постро\w*|сдела\w*|вернет|выведет|write|fix)\b',q))):
        return 'code'
    if re.search(r'\b(?:докажи\w*|доказательств\w*|опроверг\w*|вероятност\w*|уравнени\w*|'
                 r'интеграл\w*|производн\w*|комбинатори\w*|реши\w* (?:систем\w*|задач\w*)|'
                 r'логическ\w*|головолом\w*|рассужда\w*|поразмышля\w*|подумай|пошагов\w*|'
                 r'логик\w*|высказывани\w*|истинн\w*|лжет|prove|puzzle|probability|equation)\b',q):
        return 'reasoning'
    if (len(re.findall(r'\b(?:раньше|позже|старше|младше|выше|ниже|тяжелее|легче|'
                       r'левее|правее|быстрее|медленнее|впереди|позади|между)\b',q))>=2
            or re.search(r'\b(?:если\b.*\bто\b|не (?:более|менее)\b.*\b(?:сколько|найди)|'
                         r'(?:брат|сестр)\w*\b.*\bсколько\b.*\b(?:брат|сестр)\w*)',q)):
        return 'logic'
    if (len(re.findall(r'\d+(?:[,.]\d+)?',q))>=2 and re.search(
            r'\b(?:сколько|найди|вычисли\w*|рассчита\w*|определи\w*|реши\w*|посчитай|calculate|solve)\b',q)):
        return 'math'
    if (re.search(r'\b(?:сначала|затем|после этого|потом|в несколько этапов|пошагово|обоснуй|'
                  r'сопостав\w*|проанализиру\w*|разработай|спроектиру\w*|step by step)\b',q)
            or re.search(r'\b(?:сравни\w*|оцени\w*|выбери)\b.*\b(?:аргумент\w*|почему|'
                         r'вывод\w*|предлож\w*|риски|рекоменду\w*|объясн\w*|план\w*)\b',q)
            or len(q)>420 and len(re.findall(r'\?|(?:\b\d+[.)] )',q))>=2):
        return 'steps'
    return 'simple'


@dataclass(frozen=True)
class Plan:
    mode: str
    task: str
    budget: int = 0
    guide: str = ''
    limited: bool = False

    def controls(self,model):
        if model!=PROFILE:
            return {}
        return dict(chat_template_kwargs={'enable_thinking':bool(self.budget)},
                    reasoning_format='deepseek',reasoning_budget_tokens=self.budget)

    @property
    def extra(self):
        # Server budget counts reasoning separately from its closing delimiters.
        return self.budget+8 if self.budget else 0

    def annotate(self,row):
        row.update(thinking_mode=self.mode,task_category=self.task,thinking_budget=self.budget,
                   thinking_requested=bool(self.budget),thinking_observed=False,
                   reasoning_chunks=0,thinking_limited=self.limited,assisted=bool(self.guide))


def decide(mode,model,question,*,documents=False,review=False,constrained=False,load=None):
    mode=normalize(mode)
    if constrained or mode==FAST:
        return Plan(mode,'format' if constrained else 'simple')
    task=category(question,documents=documents,review=review)
    if mode==AUTO and task=='simple':
        return Plan(mode,task)
    if model==PROFILE:
        budget=(LIMIT if task in ('code','documents','steps','reasoning') else 192) if mode==DEEP else (
            160 if task in ('code','documents','steps','reasoning') else 112)
        if load and (load.pressure or (load.cpu_temp or 0)>=78 or (load.cpu or 0)>=85):
            return Plan(mode,task,64 if mode==DEEP else 0,limited=True)
        return Plan(mode,task,budget)
    if model in (MODEL,LARGER_MODEL):
        # Qwen2.5 Instruct has no switchable thinking channel. One short task
        # instruction, no extra model pass, no fabricated reasoning trace.
        guide={
            'code':'Проверь типы, границы и результат на примере. Соблюдай формат ответа.',
            'documents':'Сверь числа, даты и исправления с источниками. При противоречии укажи его.',
            'steps':'Проверь каждое условие и порядок действий. Соблюдай формат ответа.',
        }.get(task,'Проверь все условия и порядок действий. Выведи только запрошенный ответ без объяснений.'
              if re.search(r'\b(?:только|одним словом|ответь числом)\b',question,re.I)
              else 'Проверь все условия и порядок действий. Соблюдай формат ответа.')
        return Plan(mode,task,guide=guide)
    return Plan(mode,task)


def details(stats):
    """Summarize what happened, independent of the picker state in a later turn."""
    rows=stats.get('inference') or ()
    if not rows:
        return 'Локальная команда без генерации.' if stats.get('kind')=='adapter' else ''
    row=rows[-1]
    mode=LABELS.get(row.get('thinking_mode'))
    if not mode:
        return ''
    if row.get('empty_retry'):
        text='После пустого ответа модель ответила в быстром режиме.'
    elif row.get('thinking_observed'):
        text=f'Встроенное рассуждение · лимит {row["thinking_budget"]} токенов'
    elif row.get('thinking_requested'):
        text='Серверу передан запрос на рассуждение, отдельный поток не получен.'
    elif row.get('assisted'):
        text='Подсказка для самопроверки в одном запросе.'
    else:
        text='Прямой ответ без отдельного рассуждения.'
    if row.get('thinking_limited'):
        text+='\nБюджет уменьшен с учётом нагрузки или свободного контекста.'
    return f'Режим мышления · {mode}\n{text}'
