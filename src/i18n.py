"""Shared UI catalogue. Translation target and UI language are independent."""
from __future__ import annotations
import json
import os
from pathlib import Path
import plistlib
import subprocess

CATALOG_PATH = Path(__file__).with_name('i18n.json')
CATALOG = json.loads(CATALOG_PATH.read_text(encoding='utf-8'))
UI_LANGUAGES = CATALOG['languages']

def system_language(preferred=None):
    if preferred is None:
        try:
            raw=subprocess.run(['/usr/bin/defaults','export','NSGlobalDomain','-'],capture_output=True,timeout=5).stdout
            preferred=plistlib.loads(raw).get('AppleLanguages',['en'])[0]
        except Exception: preferred='en'
    code=preferred.replace('_','-').lower()
    if code.startswith('zh'):
        if code.startswith(('zh-hant-tw','zh-tw')): return 'zh-Hant-TW'
        if code.startswith(('zh-hant-hk','zh-hk','zh-mo','zh-hant-mo')): return 'zh-Hant-HK'
        return 'zh-Hans'
    if code.startswith('fr'):return 'fr'
    if code.startswith('es'):return 'es'
    if code.split('-',1)[0]=='ko':return 'ko'
    return 'en'

CURRENT_LANG = os.environ.get('LIVETRANS_UI_LANG') or system_language()
if CURRENT_LANG not in UI_LANGUAGES: CURRENT_LANG='en'

def set_language(lang):
    global CURRENT_LANG
    if lang not in UI_LANGUAGES: raise ValueError('unsupported_ui')
    CURRENT_LANG=lang
    return lang

def tr(key, lang=None, **values):
    # A missing translation falls back to English, then to the key itself, instead of raising.
    strings=CATALOG['strings']
    text=strings.get(lang or CURRENT_LANG,{}).get(key) or strings['en'].get(key) or key
    for name,value in values.items():text=text.replace('{'+name+'}',str(value))
    return text
