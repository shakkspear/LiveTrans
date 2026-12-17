"""Regenerate the bootstrap shell catalogue from the single i18n.json source."""
from pathlib import Path
import json, re, shlex
here=Path(__file__).resolve().parent
root=here.parent if here.name == 'src' else here
src=here if here.name == 'src' else here
VERSION=re.search(r"VERSION\s*=\s*'([^']+)'",(src/'session.py').read_text()).group(1)
BETA='Beta '+'.'.join(VERSION.split('.')[1:])
data=json.loads((src/'i18n.json').read_text())
catalog=data['strings']
expected=set().union(*(strings.keys() for strings in catalog.values()))
if catalog.keys()!=data['languages'].keys():
    raise SystemExit('i18n: languages and string catalogues differ')
for lang, strings in catalog.items():
    missing=expected-strings.keys()
    empty={key for key,value in strings.items() if not isinstance(value,str) or not value.strip()}
    if missing or empty:
        raise SystemExit(f'i18n: {lang} missing/empty keys: {sorted(missing | empty)}')
header=(src/'i18n.sh').read_text().split('# BEGIN GENERATED LOOKUP')[0]
body=['# BEGIN GENERATED LOOKUP', 'ui() {', '  local key="$1"; shift', '  local text name value', '  case "$UI_LANG:$key" in']
for lang, strings in data['strings'].items():
    for key, value in strings.items():body.append('    '+lang+':'+key+') text='+shlex.quote(value)+';;')
body+=['    *) text="$key";;','  esac','  while [ "$#" -ge 2 ]; do name="$1"; value="$2"; shift 2; text="${text//\\{$name\\}/$value}"; done', '  printf \'%s\\n\' "$text"', '}']
body+=['ui_select_install_language() {',
       '  local choice index=1',
       '  local codes=('+ ' '.join(data['languages']) +')',
       '  ui install_choose_language',
       *["  printf '  %s. %s\\n' \"$((index++))\" "+shlex.quote(label) for label in data['languages'].values()],
       "  printf '[%s] ' \"$UI_LANG\"",
       '  if read -r choice && [[ "$choice" =~ ^[1-'+str(len(data['languages']))+']$ ]]; then',
       '    export UI_LANG="${codes[choice-1]}" LIVETRANS_UI_LANG="${codes[choice-1]}"',
       '    export LIVETRANS_INSTALL_LANGUAGE_SELECTED=1',
       '  fi', '}']
(src/'i18n.sh').write_text(header+'\n'.join(body)+'\n')

languages=[('en','English'),('zh-Hans','简体中文'),('zh-Hant-TW','繁體中文（台灣）'),('zh-Hant-HK','繁體中文（香港）'),('fr','Français'),('es','Español'),('ko',data['languages']['ko'])]
parts=['Languages / 语言 / 語言 / 언어：'+' · '.join(label for _,label in languages),'']
for lang, label in languages:
    t=data['strings'][lang]
    parts.extend(['==== '+label+' ====','',t['app_title']+' v'+VERSION+' '+BETA])
    for section in ['setup','languages','online','glossary','controls','overlay','study','summary','archive','config','storage','update']:
        parts.extend(['',t['settings_storage_archive' if section=='storage' else 'doc_'+section],t['doc_'+section+'_body']])
        if section=='languages':
            parts.extend([t['ui_language']+': '+', '.join(data['languages'].values()),t['target_language']+': '+', '.join(data['targets'].values()),t['doc_variants']])
    parts.extend(['',t['copyright'],t['about_license']])
    parts.append('')
(root/'README.txt').write_text('\n'.join(parts).rstrip()+'\n',encoding='utf-8')
print(f'i18n: {len(catalog)} languages × {len(expected)} keys, no missing keys')
