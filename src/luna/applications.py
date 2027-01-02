"""The fixed launch catalog is independent of model output and desktop file contents."""
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
import os
import re

FIREFOX = r'(?:fire\s*fox|фаре фокс|фа[йи]?[еэ]?р[ -]?фокс)(?:е|а|у|ом)?'
CATALOG = {
    'firefox': ('firefox','фаерфокс','файрфокс','лису','с лисой'),
    'code': ('vs code','вс код','vs код','vscode','ви эс код','визуал студио код'),
    'google-chrome': ('chrome','хром','google chrome'),
    'chromium': ('chromium','хромиум'),
    'brave-browser': ('brave','брейв'),
    'kate': ('kate','кейт'),
    'dolphin': ('dolphin','долфин','дельфин'),
    'kcalc': ('kcalc','калькулятор','кей кальк'),
}


@dataclass(frozen=True)
class Command:
    original: str
    kind: str
    target: str = ''
    clarification: str = ''


def installed(name):
    if name not in CATALOG:
        return False
    binary = Path('/usr/bin')/name
    return binary.is_file() and os.access(binary,os.X_OK)


def application_command(text):
    q = ' '.join(text.casefold().replace('ё','е').split()).strip(' !?.')
    q = re.sub(r'^(?:(?:луна?|luna),? )?(?:пожалуйста,? )?', '',q)
    command = re.sub(r',? пожалуйста$','',q)
    command = re.sub(r',? пожалуйста,? ', ' ',command)
    command = re.sub(r'^(открой|запусти)(?:,? \1)+ ',r'\1 ',command)
    if re.fullmatch(r'(?:аль?т[ -]?(?:абнись|табнись|тб)|перейди (?:в другое окно|к другому окну))',command):
        return Command(text,'remote','alt-tab')
    if command in ('перейди обратно','нет, верни предыдущее окно','нет верни предыдущее окно'):
        return Command(text,'back')
    if re.fullmatch(r'можно (?:мне )?(?:лису|'+FIREFOX+r') открыть',command):
        return Command(text,'launch','firefox')
    target = re.fullmatch(r'(?:(?:открой|запусти)|(?:можешь|можно) (?:открыть|запустить)) '
                          r'(?:мне )?(?:(?:приложение|браузер) )?(.+)',command)
    if not target:
        return
    name = target[1]
    if name=='браузер':
        choices = [item for item in ('firefox','chromium','google-chrome','brave-browser')
                   if os.access('/usr/bin/'+item,os.X_OK)]
        if len(choices)>1:
            return Command(text,'clarify',clarification='Какой браузер нужен? '+', '.join(choices))
        return (Command(text,'launch',choices[0]) if choices else
                Command(text,'clarify',clarification='Не найден доступный браузер.'))
    if re.fullmatch(FIREFOX,name):
        return Command(text,'launch','firefox')
    for key,aliases in CATALOG.items():
        if normalize(name) in map(normalize,aliases):
            return Command(text,'launch',key)
    # A phonetic guess can only request clarification, never activate a window.
    if not re.fullmatch('[a-zа-я]{5,20}',name):
        return
    candidates = [key for key,aliases in CATALOG.items() if installed(key)
                  and any(SequenceMatcher(None,name,alias).ratio()>=.84 for alias in aliases)]
    if candidates:
        return Command(text,'clarify',clarification='Уточни приложение. Возможно, '+ ' или '.join(candidates)+'?')


def default_browser(handler=None):
    """Use a known HTTPS desktop ID. Never execute a command parsed from it."""
    import subprocess
    if handler is None:
        try:
            handler=subprocess.check_output(['/usr/bin/xdg-mime','query','default','x-scheme-handler/https'],
                                            text=True,timeout=1,stderr=subprocess.DEVNULL).strip()
        except (OSError,subprocess.SubprocessError,UnicodeError):
            return None
    ids={'org.mozilla.firefox.desktop':'firefox','firefox.desktop':'firefox',
         'google-chrome.desktop':'google-chrome','chromium.desktop':'chromium',
         'brave-browser.desktop':'brave-browser','org.chromium.Chromium.desktop':'chromium'}
    if handler:
        app=ids.get(handler) or next((k for k,v in FLATPAK.items() if handler==v+'.desktop'),None)
        if app and not installed(app) and flatpak_browser(app):
            return 'desktop:'+FLATPAK[app]
        return app if app and installed(app) else None
    choices=[app for app in sorted(set(ids.values())) if installed(app)]
    return choices[0] if len(choices)==1 else None


def normalize(name):
    import unicodedata
    value = unicodedata.normalize('NFKC',name).casefold().replace('ё','е')
    return re.sub(r'[ -]','',value).translate(str.maketrans('ѕосехаі','socexai'))



BROWSERS={normalize(alias):key for key in ('firefox','google-chrome','chromium','brave-browser')
          for alias in (*CATALOG[key],key)}
BROWSERS[normalize('фаре фокс')]='firefox'
FLATPAK={'firefox':'org.mozilla.firefox','google-chrome':'com.google.Chrome',
         'brave-browser':'com.brave.Browser','chromium':'org.chromium.Chromium'}


def browser_key(name):
    return BROWSERS.get(normalize(name))


def flatpak_browser(key):
    from .catalog import entries,verified
    item=entries().get(FLATPAK.get(key))
    return item if item and getattr(item,'installation',None) and verified(item) else None


def window_browser(window):
    """Match browser identity by desktop id or resource, never page title."""
    for field in ('app','resource'):
        label=window.get(field,'').casefold()
        key=browser_key(label) or next((k for k,v in FLATPAK.items() if v.casefold()==label),None)
        if key:
            return key
