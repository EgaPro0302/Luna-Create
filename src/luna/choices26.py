"""Profile choices are structured data, never authority or previous chat text."""
from datetime import datetime, timezone
import json
import re
from time import monotonic
from .task_state import Checkpoint, SUCCESS, UNKNOWN

SERVICES={'soundcloud':'SoundCloud','vk':'ВК'}
SERVICE_NAMES={'soundcloud':('soundcloud','саундклауд','саунд клауд'),
               'vk':('vk','вк','вконтакте','в контакте','vkontakte')}
SERVICE=re.compile(r'\b(sound\s*cloud|саунд\s*клауд[ае]?|вк|vk|вконтакте)\b')
YES={'да','давай','ага','конечно','подтверждаю','да, включи'}
NO={'нет','не надо','отмена','не хочу','нет, спасибо'}
RESUME={'готово','вошел','я вошел','вошла','продолжи','продолжай','продолжить'}

def read(access):
    rows=json.loads(access.settings().value('choices26','{}',type=str))
    if (type(rows)!=dict or any(not isinstance(record,dict) or
            not isinstance(record.get('value'),list) or not record['value'] or
            not all(isinstance(v,str) for v in record['value']) or
            type(record.get('confirmed'))!=bool or
            not all(isinstance(record.get(k),str) for k in ('date','source')) or
            (key=='music' and (len(record['value'])!=3 or record['value'][0] not in SERVICES))
            for key,record in rows.items())):
        raise ValueError('Не удалось прочитать предпочтения.')
    return rows

def save(access,rows):
    prefs=access.settings()
    prefs.setValue('choices26',json.dumps(rows,ensure_ascii=False))
    prefs.sync()
    from PySide6.QtCore import QSettings
    if prefs.status()!=QSettings.NoError:
        raise ValueError('Не удалось сохранить предпочтения.')

def remember(access,key,value,confirmed):
    rows=read(access)
    if not confirmed and rows.get(key,{}).get('confirmed'):
        return
    rows[key]=dict(value=value,confirmed=confirmed,scope='профиль',
                   source='выбор пользователя' if confirmed else 'проверенное действие',
                   date=datetime.now(timezone.utc).isoformat(timespec='seconds'))
    save(access,rows)

def describe(key,value):
    if key=='music':
        return ('лайки' if value[1]=='likes' else 'музыку')+' в '+SERVICES[value[0]]+' через браузер'
    return value[0]+' для '+key

def handle(e,text,state,cancelled,progress):
    q=' '.join(text.casefold().replace('ё','е').strip(' .!?').split())
    from .navigator26 import MEDIA
    if q in MEDIA:
        return
    memory=state['memory']
    offer=state.pop('offer',None)
    current=state.get('music_wait')
    reply=q in YES|NO and offer
    forget=re.fullmatch(r'забудь(?:,? где я (?:обычно )?слушаю музыку| (?:предпочтение |выбор )?для ([\w -]{2,52})| музыкальные предпочтения)',q)
    generic=re.fullmatch(r'(?:включи|вруби|поставь|запусти|воспроизведи)(?: мне)? (?:музык[ау]|музычку|музычк[аи]|треки|песни)(?: .+)?',q)
    pair=re.fullmatch(r'(?:(всегда|сегодня) )?(?:запусти|открой) (?:программу )?([\w .+()-]{1,60}) для ([\w -]{2,52})',q)
    select=re.fullmatch(r'(?:открой|запусти) (?:программу|приложение) для ([\w -]{2,52})',q)
    override=re.fullmatch(r'(?:а |теперь )?(сегодня|разово|всегда) (?:хочу (?:послушать|слушать) (?:музыку )?)?(?:через|в) (.+)',q)
    resume=q in RESUME
    if resume and (state.get('media_wait') or state.get('paused_media') and not current and not state.get('visit')):
        return
    if not (reply or forget or generic or pair or select or override or resume):
        return
    def waiting(msg):
        e.outcome='waiting'
        return msg
    if forget:
        key=forget[1] or 'music'
        rows=read(e.access)
        rows.pop(key,None)
        save(e.access,rows)
        for other in e.dialogue.by_chat.values():
            other.pop('offer',None)
            if key=='music':
                other.pop('music_wait',None)
        if key=='music':
            forget_music(e)
        return 'Удалила выбор и предложение из предпочтений.'
    rows=read(e.access) if memory else {}
    key='music'
    explicit=False
    permanent=False
    temporary=False
    if reply:
        key,record,generation,deadline=offer
        if generation!=e.access.generation or monotonic()>deadline or rows.get(key)!=record:
            return waiting('Выбор или доступ изменился. Повтори просьбу.')
        if q in NO:
            rows.pop(key,None)
            save(e.access,rows)
            e.outcome='cancelled'
            return 'Предложение отклонено. Ничего не запускаю.'
        value=record['value']
        permanent=True
    elif resume:
        if not current:
            if not e.folder or state.get('visit') or not memory:
                return
            checkpoint=Checkpoint(e,state['chat_id'],'music26')
            if (checkpoint.data.get('status')!='waiting' or
                    checkpoint.data.get('epoch')!=epoch(e)):
                return
            current=checkpoint.data.get('target')
            if current and checkpoint.data.get('submitted'):
                # The profile may have lost ephemeral tab IDs. Observe only.
                from .navigator26 import MUSIC
                if tuple(current[:2]) in MUSIC:
                    state['visit']=MUSIC[tuple(current[:2])]
            state['candidate_pending']=checkpoint.data.get('candidate',False)
        value=current
        explicit=state.get('candidate_pending',False)
    elif select:
        key=select[1]
        value=None
    elif pair:
        key=pair[3]
        if key=='music':
            return waiting('Укажи название действия, отличное от служебного ключа music.')
        value=[pair[2]]
        permanent=pair[1]=='всегда'
        temporary=pair[1]=='сегодня'
        explicit=True
    else:
        if override and not ('слушать' in q or state.get('music_topic') or 'music' in rows):
            return
        matches=list(SERVICE.finditer(q))
        if (len(matches)>1 or re.search(r'\b(?:и|затем|потом|сначала)\b',q) or re.search(r'\b(?:кроме|не|или|но|если|без|вместо|затем)\b',q)
                or re.search(r'\b(?:скачай|отправь|добавь|запиши|опубликуй|удали)\b',q)):
            return waiting('Уточни один сервис и коллекцию для воспроизведения.')
        if not matches and not re.fullmatch(r'(?:включи|вруби|поставь|запусти|воспроизведи)(?: мне)? (?:музык[ау]|музычку|треки|песни)(?: в браузере)?',q):
            return waiting('Из какого сервиса и какой коллекции включить музыку?')
        if matches and re.search(r'плейлист|альбом|исполнител|станци|радио|приложени|локально|скачан',q):
            return waiting('Могу проверить только музыку или лайки в браузере. Какую коллекцию выбрать?')
        state['music_topic']=True
        permanent=bool(override and override[1]=='всегда')
        temporary=bool(override and not permanent)
        value=None
        if matches:
            explicit=True
            service='vk' if matches[0][1] in ('вк','vk','вконтакте') else 'soundcloud'
            collection='likes' if re.search(r'лайк|понравивш|избранн',q) else 'music'
            from .navigator26 import MUSIC
            if (service,collection) not in MUSIC:
                return waiting('Доступны лайки в SoundCloud или музыка в ВК. Какую коллекцию выбрать?')
            value=[service,collection,'browser']
    if not value:
        if key not in rows:
            return waiting('Из какого сервиса и какой коллекции включить музыку?' if key=='music' else
                           'Какую программу открыть для '+key+'?')
        record=rows[key]
        value=record['value']
        if not record['confirmed']:
            state['offer']=(key,record,e.access.generation,monotonic()+120)
            return waiting(('Включить ' if key=='music' else 'Открыть ')+describe(key,value)+'?')
    if cancelled():
        raise InterruptedError
    if key!='music':
        from .executive import resolve,execute,Request,Plan
        app=resolve(value[0])
        if app in (None,'?') or not e.desktop:
            return waiting('Уточни установленное приложение для '+key+'.')
    if permanent:
        if not memory:
            return waiting('Память выключена. Могу выполнить разовый запрос.')
        remember(e.access,key,value,True)
    if key=='music':
        from .navigator26 import music
        if (type(value)!=list or len(value)!=3 or value[0] not in SERVICES or
                value[1] not in ('likes','music') or value[2]!='browser'):
            return waiting('Уточни источник музыки заново.')
        cp=Checkpoint(e,state['chat_id'],'music26')
        cp.start('music',target=value if memory else None,expected='playing',workspace=None,
                 epoch=epoch(e),candidate=explicit and not temporary)
        cp.begin('music',True)
        state.pop('music_wait',None)
        e.outcome='unknown'
        result=music(e,*value,state,cancelled,progress)
        if cancelled():
            raise InterruptedError
        cp.data['submitted']=bool(e.effect_requested or state.get('visit'))
        cp.finish(SUCCESS if e.outcome=='ok' else UNKNOWN,e.outcome)
        if e.outcome=='waiting':
            state['music_wait']=value
            state['candidate_pending']=explicit and not temporary
    else:
        req=Request(e.request_id,state['chat_id'],e.folder,text,(),e.access.preset)
        result,_=execute(e,req,Plan('launch',(app,)),cancelled,progress)
    if not cancelled() and memory and explicit and not temporary and not permanent and e.outcome=='ok':
        remember(e.access,key,value,False)
    return result

def clear_pending(e,state):
    cp=Checkpoint(e,state['chat_id'],'music26')
    if cp.data:
        cp.save('cancelled',target=None)


def epoch(e):
    return e.access.settings().value('musicEpoch26','0',type=str)


def forget_music(e):
    from uuid import uuid4
    prefs=e.access.settings()
    prefs.setValue('musicEpoch26',uuid4().hex)
    prefs.sync()
    for other in e.dialogue.by_chat.values():
        for key in ('offer','music_wait','candidate_pending','music_topic','media_ref','paused_media','media_wait'):
            other.pop(key,None)
    # Invalidate all pending music checkpoints, including inactive chats.
    for key in tuple(e.checkpoints):
        if key[2]=='music26':
            del e.checkpoints[key]
    if e.folder and (e.folder/'history.sqlite3').exists():
        from contextlib import closing
        import sqlite3
        with closing(sqlite3.connect(e.folder/'history.sqlite3')) as db,db:
            db.execute("DELETE FROM task_state WHERE kind='music26'")


def recovery(e,chat):
    """Offer inspection only. Loading a chat must never dispatch a step."""
    for kind in ('music26','astra','project-editor'):
        cp=Checkpoint(e,chat,kind)
        if cp.data.get('status') not in ('running','waiting','unknown','partial'):
            continue
        if kind=='music26':
            if cp.data.get('epoch')!=epoch(e) or not cp.data.get('target'):
                continue
            if cp.data['status']=='waiting':
                return 'Музыка ожидает доступа. Воспроизведение не подтверждено. После проверки скажи «Продолжи».'
            return 'Музыка · состояние не подтверждено. Проверь плеер перед новой командой.'
        count=sum(step['outcome']==SUCCESS for step in cp.data.get('steps',()))
        return f'Незавершённая задача · проверено шагов {count}. Скажи «Проверь запуск» перед повтором.'
    return ''
