"""Declarative read-only shortcuts. No paths, code, prompts or model dispatch."""
from dataclasses import dataclass
import json
from pathlib import Path
import re

CATALOG = Path(__file__).resolve().parents[2]/'assets/skills'
TOOLS = {'project':('search_files + read_file','Обзор проекта'),'active':('KWin','Активное окно'), 'windows':('KWin','Список окон'),
         'inventory':('list_directory','Список файлов рабочего стола')}


@dataclass(frozen=True)
class Skill:
    name: str
    version: int
    tool: str
    phrases: tuple[str,...]

    def run(self,engine,progress,cancelled):
        access = engine.access
        if access.preset=='deny' or not engine.desktop:
            raise ValueError('Доступ к рабочему столу закрыт.')
        state = 'Прерван'
        try:
            query = 'Покажи все файлы на рабочем столе' if self.tool=='inventory' else ''
            if self.tool=='windows':
                from .pilot import Run,windows
                result = windows(Run(engine,progress,cancelled))
            elif self.tool=='project':
                raise ValueError('Используй «Навык обзор проекта» в чате.')
            else:
                result = engine.desktop.run((self.tool,''),query,progress,cancelled)
                if self.tool=='inventory' and not engine.desktop.inventory.trace['complete']:
                    raise ValueError(result)
            if cancelled():
                raise InterruptedError
            if not isinstance(result,str) or not result.strip():
                raise ValueError('Нет подтверждённого результата.')
            state = 'Выполнено'
            return result
        finally:
            access.record('Навык',self.name,state)


def discover(folder=CATALOG):
    catalog = {}
    for file in sorted(folder.glob('*.json')):
        if file.is_symlink() or not re.fullmatch('[a-z][a-z0-9-]{0,47}',file.stem):
            continue
        try:
            with file.open('rb') as f:
                raw = json.loads(f.read(8193))
            if (not isinstance(raw,dict) or set(raw)!={'api','version','tool','phrases'}
                    or type(raw['api'])!=int or raw['api']!=1 or raw['tool'] not in TOOLS
                    or type(raw['version'])!=int or raw['version']!=1):
                raise ValueError
            phrases = raw['phrases']
            if (not isinstance(phrases,list) or not 1<=len(phrases)<=16 or
                    not all(isinstance(p,str) and re.fullmatch(r'[а-яёa-z0-9 -]{3,80}',p) for p in phrases)):
                raise ValueError
            if len(set(phrases))!=len(phrases) or any(
                    set([file.stem,*phrases]) & {s.name,*s.phrases} for s in catalog.values()):
                raise ValueError
            if raw['tool']=='project' and (file.stem!='project' or phrases!=['обзор проекта']):
                raise ValueError
            catalog[file.stem] = Skill(file.stem,raw['version'],raw['tool'],tuple(phrases))
        except (ValueError,TypeError,OSError) as exc:
            raise ValueError('Некорректный или несовместимый навык '+file.stem) from exc
    return catalog


def dispatch(engine,question,progress,cancelled,*,chat=None):
    q = question.strip(' !?.').casefold()
    toggle = re.fullmatch(r'(включи|отключи) навык ([a-z0-9-]+)',q)
    if not (toggle or q=='список навыков' or q.startswith('навык ')):
        return
    skills = discover()
    prefs = engine.access.settings()
    def enabled(skill):
        return prefs.value('skills/'+skill.name,True,type=bool)
    if toggle:
        if toggle[2] not in skills:
            raise ValueError('Навык не найден.')
        on = toggle[1]=='включи'
        prefs.setValue('skills/'+toggle[2],on)
        engine.access.record('Навык',toggle[2],toggle[1])
        return 'Навык включён.' if on else 'Навык отключён.'
    if q=='список навыков':
        return '\n'.join(f'{s.name} v{s.version} · {TOOLS[s.tool][1]} · {TOOLS[s.tool][0]} · '+
                         ('навык '+s.phrases[0] if enabled(s) else 'выключен')
                         for s in skills.values()) or 'Нет навыков.'
    matches = [s for s in skills.values() if enabled(s) and q[6:] in (s.name,*s.phrases)]
    if len(matches)!=1:
        raise ValueError('Уточни навык. Скажи «Список навыков».')
    skill=matches[0]
    if skill.tool=='inventory' and chat is not None:
        from .selection import snapshot
        key=engine.folder,chat,engine.tool_root
        for mapping in (engine.selections,engine.receipts,engine.last_files):
            mapping.pop(key,None)
        result=skill.run(engine,progress,cancelled)
        engine.selections[key]=snapshot(engine.desktop.inventory)
        return result
    return skill.run(engine,progress,cancelled)
