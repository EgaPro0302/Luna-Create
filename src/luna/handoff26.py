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
    if cp.data.get('token')==draft.id or cp.data.get('status') in ('running','unknown'):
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

_ADDRESS = (r'(?a:[a-zA-Z0-9_+-]+(?:\.[a-zA-Z0-9_+-]+)*@'
            r'(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63})')
_DRAFT = re.compile(r'(?:(?:подготовь|составь|напиши) )?(?:черновик письма|письмо) (?:для |на )?'
                    r'(' + _ADDRESS + r')\s*[:—]\s*(.{1,4096})',re.I|re.S)
_RECIPIENT = re.compile(r'(?:измени|поменяй|замени) (?:получателя|адресата|адрес)(?: (?:письма|черновика))?'
                       r'(?: на|:)? (' + _ADDRESS + r')',re.I)
_BODY = re.compile(r'(?:измени|поменяй|замени) текст (?:письма|черновика)(?: на |\s*[:—]\s*)(.{1,4096})',re.I|re.S)

def edit_draft(e,text,state):
    current=state.get('draft26')
    recipient=_RECIPIENT.fullmatch(text)
    body=_BODY.fullmatch(text)
    if recipient or body:
        if not current:
            e.outcome='waiting'
            return 'Сначала подготовь письмо в этом чате.'
        address=recipient[1] if recipient else current.recipient
        content=body[1] if body else current.body
    elif m:=_DRAFT.fullmatch(text):
        address,content=m.groups()
    elif re.match(r'^(?:(?:подготовь|составь|напиши) )?(?:черновик письма|письмо) [^\s]*@'
                  r'|^(?:измени|поменяй|замени) (?:получателя|адресата|адрес письма)\b',text,re.I):
        e.outcome='waiting'
        return 'Нужны один адрес и текст письма. Получателя не меняла. Отправки не было.'
    else:
        return
    if len(address)>254 or len(address.split('@')[0])>64 or not content.strip() or '\0' in content:
        e.outcome='waiting'
        return 'Проверь адрес и текст письма.'
    if not current or (current.recipient,current.body)!=(address,content):
        state['draft26']=Draft(address,content,uuid4().hex)
    return 'Черновик · '+address+'\n'+content+'\nОтправки не было.'

def handle(e,text,state,cancelled,progress):
    q=text.strip(' .!?').casefold().replace('ё','е')
    if q in ('отправь письмо','отправь черновик','отправь его') and 'draft26' in state:
        return deliver(e,state,cancelled)
    if q in ('не отправляй','отмени отправку','отмена отправки') and 'draft26' in state:
        e.outcome='cancelled'
        return 'Отправки не будет.'
    from .transfers26 import handle as transfer
    result=transfer(e,text,state,cancelled,progress)
    if result is not None:
        return result
    result=edit_draft(e,text,state)
    if result is not None:
        return result
    if re.match(r'^(?:перетащи|перетащить|заполни форму|введи|напечатай|впиши|кликни|щелкни)\b',q):
        e.outcome='waiting'
        message='Wayland не позволяет надёжно отличить ручной ввод в этом режиме. '
        if q.startswith('перетащ'):
            return message+'Проверь окно назначения, зажми левую кнопку на объекте и отпусти над нужной областью.'
        return message+'Проверь активное окно и выполни ввод вручную. Пароли и коды в чат не присылай.'
    if re.match(r'^(?:скачай|загрузи|отправь|опубликуй|удали аккаунт|оплати|купи|установи программу)\b',q):
        e.outcome='unavailable'
        return 'Для этой операции нет проверенного способа выполнения. Ничего не отправляла и не изменяла.'
