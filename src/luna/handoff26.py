"""Constrained input and delivery adapters. Wayland defaults to guided manual input."""
from dataclasses import dataclass
from typing import Protocol,Literal
from uuid import uuid4
import re

@dataclass(frozen=True)
class Focus:
    platform: str
    window: str|int
    pid: int
    generation: int
    human_input: int
    display: str
    scale: float

@dataclass(frozen=True)
class Gesture:
    kind: Literal['type','press','scroll','drag']
    target: str
    text: str=''

class InputDevice(Protocol):
    def observe(self) -> Focus: ...
    def apply_if_current(self,expected:Focus,step:Gesture) -> bool: ...
    def release(self) -> None: ...

def controlled_input(device:InputDevice,expected:Focus,steps,allowed,cancelled):
    """Only for devices with atomic focus and physical-input serial checks."""
    try:
        for step in steps:
            if cancelled() or not allowed() or device.observe()!=expected:
                raise InterruptedError
            if (not isinstance(step,Gesture) or step.kind not in ('type','press','scroll','drag')
                    or not step.target or cancelled() or not device.apply_if_current(expected,step)):
                raise InterruptedError
    finally:
        device.release()

@dataclass(frozen=True)
class Draft:
    recipient: str
    body: str
    id: str

class Delivery(Protocol):
    def send(self,draft:Draft) -> None: ...
    def confirmed(self,id:str) -> bool: ...

def deliver(e,state,cancelled):
    from .task_state import Checkpoint
    draft=state.get('draft26')
    if not draft:
        e.outcome='waiting'
        return 'Сначала подготовь черновик с адресатом и текстом.'
    channel=getattr(e,'delivery',None)
    if not channel:
        e.outcome='unavailable'
        return 'Почтовый сервис не подключён. Черновик остался в чате. Отправки не было.'
    cp=Checkpoint(e,state['chat_id'],'mail26')
    if cp.data.get('token')==draft.id:
        e.outcome='unknown'
        return 'Запрос уже передан. Проверь «Отправленные» вручную. Повтора не будет.'
    gen=e.access.generation
    def guard(consume=False):
        if (cancelled() or e.access.generation!=gen or state.get('draft26')!=draft
                or channel is not e.delivery):
            raise InterruptedError
        from .web import mode
        return (mode(e.access) in ('ask','auto') and all(e.access.decision(
            key,'mail',task=e.request_id,consume=consume) is not False for key in ('control','network')))
    if not guard():
        e.outcome='forbidden'
        return 'Нет разрешения на отправку письма.'
    if not e.approve or not e.approve('Отправить письмо один раз?',draft.recipient,draft.body):
        e.outcome='cancelled'
        return 'Отправка отменена.'
    if not guard(True):
        raise InterruptedError
    # The checkpoint holds no address, message, URL or bearer credential.
    cp.start('mail',token=draft.id,workspace=None,expected='receipt')
    cp.begin('send',True)
    if not guard():
        raise InterruptedError
    e.effect_requested=True
    e.outcome='unknown'
    try:
        channel.send(draft)
        if guard() and channel.confirmed(draft.id) is True:
            from .task_state import SUCCESS
            cp.finish(SUCCESS,'done')
            e.outcome='ok'
            state.pop('draft26',None)
            return 'Сервис подтвердил отправку.'
    except InterruptedError:
        raise
    except (OSError,ValueError):
        pass
    cp.save('unknown')
    return 'Подтверждения нет. Проверь «Отправленные». Повтор заблокирован.'

def handle(e,text,state,cancelled,progress):
    q=text.strip(' .!?').casefold().replace('ё','е')
    if q in ('отправь письмо','отправь черновик','отправь его') and 'draft26' in state:
        return deliver(e,state,cancelled)
    if q in ('не отправляй','отмени отправку','отмена отправки') and 'draft26' in state:
        e.outcome='cancelled'
        return 'Отправки не будет.'
    if m:=re.fullmatch(r'(?:подготовь |составь )?(?:черновик письма|письмо) (?:для |на )?'
                       r'([\w.+-]{1,64}@[a-zA-Z0-9.-]{1,128}\.[a-zA-Z]{2,20})\s*[:—]\s*(.{1,4096})',text,re.I|re.S):
        state['draft26']=Draft(m[1],m[2],uuid4().hex)
        return 'Черновик · '+m[1]+'\n'+m[2]+'\nОтправки не было.'
    if re.match(r'^(?:перетащи|перетащить|заполни форму|введи|напечатай|впиши|кликни|щелкни)\b',q):
        e.outcome='waiting'
        message='Wayland не позволяет надёжно отличить ручной ввод в этом режиме. '
        if q.startswith('перетащ'):
            return message+'Проверь окно назначения, зажми левую кнопку на объекте и отпусти над нужной областью.'
        return message+'Проверь активное окно и выполни ввод вручную. Пароли и коды в чат не присылай.'
    if re.match(r'^(?:скачай|загрузи|отправь|опубликуй|удали аккаунт|оплати|купи|установи программу)\b',q):
        e.outcome='unavailable'
        return 'Для этой операции нет проверенного способа выполнения. Ничего не отправляла и не изменяла.'
