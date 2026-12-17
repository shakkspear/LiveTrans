"""The palette shared by the local pages, native windows and the read-only share."""
from functools import lru_cache
import html
import json
import re
from pathlib import Path
import subprocess
import sys
import threading
import time

PALETTE = json.loads(Path(__file__).with_name("theme.json").read_text(encoding="utf-8"))
CAPTION_MOTION = PALETTE["caption_motion"]
OPTIONS = {
    "appearance": ("dark", "light", "system"),
    "accent": tuple(PALETTE["accent"]),
    "text_color": tuple(PALETTE["text"]),
    "translation_color": ("accent", "text"),
}
CUSTOM_COLORS = {
    "accent": ("accent_custom", "#6fa8ff"),
    "text_color": ("text_color_custom", "#eeeeee"),
    "translation_color": ("translation_color_custom", "#6fa8ff"),
}
DEFAULTS = {"appearance": "dark", "accent": "amber", "text_color": "snow", "translation_color": "accent"}
TRANSLATION_TEXT_WEIGHT = 100
_system_lock = threading.Lock()
_system_mode = "light"
_system_checked = float("-inf")

FONT_CATALOG = json.loads(Path(__file__).with_name("fonts.json").read_text(encoding="utf-8"))
FONT_GROUPS = {"original_font": "original", "translation_font": "translation", "translation_font_ko": "translation_ko"}
FONTS = {key: {font["id"]: font for font in FONT_CATALOG[group]} for key, group in FONT_GROUPS.items()}
SPACING = FONT_CATALOG["spacing"]
GLASS_LEVELS = ("clear", "standard", "frosted")
GLASS_BLUR = dict(zip(GLASS_LEVELS, (4, 14, 28)))

def glass_level(value):
    """Map the two former 0–40 sliders to the nearest visual range."""
    if type(value) is int and 0 <= value <= 40:
        return GLASS_LEVELS[0 if value < 8 else 1 if value < 20 else 2]
    return value

DISPLAY_CHOICES = {
    **{key: tuple(fonts) for key, fonts in FONTS.items()},
    "original_weight": (400, 500, 600, 700),
    "toolbar_material": ("glass", "frosted", "solid"),
    "toolbar_blur": GLASS_LEVELS,
}
DISPLAY_RANGES = {key: (item["min"], item["max"]) for key, item in SPACING.items()}
DISPLAY_DEFAULTS = {
    **{key: next(font["id"] for font in fonts.values() if font["default"]) for key, fonts in FONTS.items()},
    **{key: item["default"] for key, item in SPACING.items()},
    "original_weight": 600, "toolbar_material": "glass", "toolbar_blur": "standard",
}


def display_preferences(values, *, strict=False):
    result = {}
    for key, options in DISPLAY_CHOICES.items():
        if key in values:
            if values[key] in options and not isinstance(values[key], bool):
                result[key] = values[key]
            elif strict:
                raise ValueError("invalid_request")
    for key, (low, high) in DISPLAY_RANGES.items():
        if key in values:
            value = values[key]
            numeric = (int, float) if key.endswith("line_height") else (int,)
            if type(value) in numeric and low <= value <= high:
                result[key] = value
            elif strict:
                raise ValueError("invalid_request")
    return result


def display_style(config):
    values = DISPLAY_DEFAULTS | display_preferences(config)
    return {
        "original-font": FONTS["original_font"][values["original_font"]]["css"],
        "translation-font": FONTS["translation_font"][values["translation_font"]]["css"],
        "translation-font-ko": FONTS["translation_font_ko"][values["translation_font_ko"]]["css"],
        "original-weight": values["original_weight"],
        "original-line-height": values["original_line_height"],
        "translation-line-height": values["translation_line_height"],
        "translation-gap": f'{values["translation_gap"]}px',
        "sentence-gap": f'{values["sentence_gap"]}px',
        "glass-blur": f'{GLASS_BLUR[values["toolbar_blur"]]}px',
        "glass-level": values["toolbar_blur"],
        "material": values["toolbar_material"],
    }


def preferences(values, *, strict=False):
    """Return a validated appearance patch, without copying unrelated config fields."""
    result = {}
    for key, allowed in OPTIONS.items():
        if key not in values:
            continue
        if values[key] in allowed or (key in CUSTOM_COLORS and values[key] == "custom"):
            result[key] = values[key]
        elif strict:
            raise ValueError("invalid_request")
    for field, _ in CUSTOM_COLORS.values():
        if field not in values:
            continue
        value = values[field]
        if isinstance(value, str) and re.fullmatch(r"#[a-fA-F0-9]{6}", value):
            result[field] = value.lower()
        elif strict:
            raise ValueError("invalid_request")
    return result


def system_mode():
    global _system_checked, _system_mode
    if sys.platform != "darwin":
        return "dark"
    with _system_lock:
        now = time.monotonic()
        if now - _system_checked >= 1.0:  # 跟随系统：每秒最多查一次，避免长课里频繁起子进程
            try:
                result = subprocess.run(
                    ["/usr/bin/defaults", "read", "-g", "AppleInterfaceStyle"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=0.25,
                )
                _system_mode = "dark" if result.stdout.strip() == b"Dark" else "light"
            except (OSError, subprocess.TimeoutExpired):
                pass
            _system_checked = now
        return _system_mode


def resolve_appearance(config):
    validated = preferences(config)
    selected = {key: validated.get(key, default) for key, default in DEFAULTS.items()}
    for key, (field, default) in CUSTOM_COLORS.items():
        if selected[key] == "custom":
            selected[field] = validated.get(field, default)
    mode = selected["appearance"]
    return {**selected, "mode": system_mode() if mode == "system" else mode}


def page_attributes(appearance):
    colors = color_variables(appearance)
    style = ' style="' + html.escape(";".join(f"--{k}:{v}" for k, v in colors.items()), quote=True) + '"' if colors else ""
    return style + " " + " ".join(
        f'data-{name.replace("_", "-")}="{html.escape(appearance[name], quote=True)}"'
        for name in ("mode", *OPTIONS)
    )


def color_variables(appearance):
    colors = {}
    for key, (field, default) in CUSTOM_COLORS.items():
        if appearance[key] == "custom":
            colors[field.replace("_", "-")] = appearance.get(field, default)
    return colors


@lru_cache(maxsize=1)
def theme_css():
    def rule(selector, values):
        return selector + "{" + "".join(f"--{key}:{value};" for key, value in values.items()) + "}"

    rules = []
    for mode, neutral in PALETTE["neutral"].items():
        root = f':root[data-mode="{mode}"]'
        rules.append(rule(root, neutral) + f"{root}{{color-scheme:{mode}}}")
        for accent, by_mode in PALETTE["accent"].items():
            # 可选第 3、4 项：文字用色（ink）、色块展示色（swatch）；没有就都用主题色
            base, translation, *extra = by_mode[mode]
            ink = extra[0] if extra else base
            swatch = extra[1] if len(extra) > 1 else base
            rules.append(rule(f'{root}[data-accent="{accent}"]', {"accent": base, "accent-translation": translation, "accent-ink": ink}))
            rules.append(rule(f'{root} [data-theme-choice="accent"][data-value="{accent}"]', {"swatch": swatch}))
        for text, by_mode in PALETTE["text"].items():
            rules.append(rule(f'{root}[data-text-color="{text}"]', {"fg": by_mode[mode]}))
            rules.append(rule(f'{root} [data-theme-choice="text_color"][data-value="{text}"]', {"swatch": by_mode[mode]}))
    rules.append(rule(':root[data-mode="dark"][data-accent="amber"]', PALETTE["dark_amber"]))
    # Existing controls keep their v0.3.1 interaction styles under the default palette.
    legacy = '[data-mode="dark"][data-accent="amber"][data-text-color="snow"][data-translation-color="accent"]'
    custom = f':where(:root:not({legacy}))'
    rules.append(rule(':root' + legacy, {"button-hover-border": "var(--muted)", "notice-error": "var(--muted)"}))
    rules.extend([
        """:root {
  --guide:var(--accent);
  --zh:var(--accent-translation);
  --selection-bg:var(--accent);
  --selection-fg:var(--button-fg);
  --hover-accent:color-mix(in srgb,var(--accent) 92%,var(--fg));
  --focus-shadow:color-mix(in srgb,var(--accent) 18%,transparent);
  --accent-wash:color-mix(in srgb,var(--accent) 9%,transparent);
}
""",
        f"{custom}::selection, {custom} ::selection {{background:var(--selection-bg);color:var(--selection-fg)}}",
        f"{custom}, {custom} * {{scrollbar-color:var(--dim) transparent}}",
        f"{custom} a {{color:var(--accent-ink,var(--accent))}}",
        f"{custom} :focus-visible {{outline:2px solid var(--accent);outline-offset:2px}}",
        f"{custom} :is(input,select) {{accent-color:var(--accent)}}",
        f"{custom} select option {{background:var(--panel);color:var(--fg)}}",
        f"{custom} :is(input,textarea)::placeholder {{color:var(--muted)}}",
        ':root[data-translation-color="text"]{--zh:var(--original-color,var(--fg))}',
        """
:root[data-accent=custom] {
  --accent:var(--accent-custom);
  --accent-translation:var(--accent-custom);
  --accent-ink:color-mix(in srgb,var(--accent-custom) 60%,var(--fg));
  --button-fg:var(--custom-button-text,#111);
}
:root[data-text-color=custom]{--original-color:var(--text-color-custom)}
:root[data-translation-color=custom]{--zh:var(--translation-color-custom)}
:root{--glass-rim:rgba(255,255,255,.22);--glass-fill:rgba(255,255,255,.08);--glass-shadow:rgba(0,0,0,.28);--glass-highlight:rgba(255,255,255,.38);--glass-outline:transparent}
:root[data-mode=light]{--glass-rim:rgba(255,255,255,.90);--glass-fill:rgba(255,255,255,.45);--glass-shadow:rgba(40,35,29,.15);--glass-highlight:#fff;--glass-outline:rgba(40,35,29,.17)}
.glass-toolbar {
  border:0.5px solid var(--glass-rim);
  border-top-color:var(--glass-highlight);
  background:var(--glass-fill);
  -webkit-backdrop-filter:blur(var(--glass-blur,14px)) saturate(180%);
  backdrop-filter:blur(var(--glass-blur,14px)) saturate(180%);
  box-shadow:inset 0 1px 0 var(--glass-highlight),inset 0 -1px 0 rgba(0,0,0,.12),0 0 0 .5px var(--glass-outline),0 8px 28px var(--glass-shadow);
}
[data-glass-level=clear] .glass-toolbar {background:var(--glass-clear)}
:root{--glass-clear:rgba(255,255,255,.05);--glass-frosted:rgba(30,31,36,.55)}
:root[data-mode=light]{--glass-clear:rgba(255,255,255,.21);--glass-frosted:rgba(255,255,255,.72)}
[data-glass-level=frosted] .glass-toolbar {background:var(--glass-frosted)}
[data-material=frosted] .glass-toolbar {
  background:color-mix(in srgb,var(--panel) 76%,transparent);
  -webkit-backdrop-filter:blur(var(--glass-blur,14px));backdrop-filter:blur(var(--glass-blur,14px));
}
[data-material=frosted][data-glass-level=clear] .glass-toolbar {background:var(--glass-fill)}
[data-material=frosted][data-glass-level=frosted] .glass-toolbar {background:var(--glass-frosted)}
[data-material=solid] .glass-toolbar {
  background:var(--panel);-webkit-backdrop-filter:none;backdrop-filter:none;box-shadow:0 8px 28px var(--glass-shadow);
}
.transcript-original{font-family:var(--original-font,system-ui);font-weight:var(--original-weight,600);line-height:var(--original-line-height,1.35);color:var(--original-color,var(--fg))}
.transcript-translation{font-family:var(--translation-font,system-ui);line-height:var(--translation-line-height,1.5);color:var(--zh);margin-block-start:var(--translation-gap,6px)}
.transcript-translation:lang(ko){font-family:var(--translation-font-ko,'Apple SD Gothic Neo',sans-serif);word-break:keep-all;overflow-wrap:anywhere}
.transcript-pair{margin-block-end:var(--sentence-gap,24px)}
:root{
  --interaction-press:105ms;--interaction-release:235ms;--interaction-hover:150ms;--interaction-slide:210ms;
  --interaction-ease:cubic-bezier(.2,.72,.25,1);--interaction-spring:cubic-bezier(.2,1.45,.4,1);
  --interaction-scale:.97;--interaction-dim:.93;--interaction-bright:1.045;--interaction-lift:-1px;
}
:is(button,summary){
  transition:scale var(--interaction-release) var(--interaction-spring),translate var(--interaction-hover) var(--interaction-ease),
    filter var(--interaction-hover) var(--interaction-ease);
}
@media (hover:hover){
  :is(button,summary):not(:disabled,[aria-disabled=true]):hover{filter:brightness(var(--interaction-bright))}
  #startbtn:not(:disabled):hover{translate:0 var(--interaction-lift)}
}
:is(button,summary):not(:disabled,[aria-disabled=true]):active{
  scale:var(--interaction-scale);translate:none;filter:brightness(var(--interaction-dim));
  transition-duration:var(--interaction-press);
}
input[type=checkbox]:not(.switch){
  appearance:none;-webkit-appearance:none;display:inline-grid;place-items:center;flex:none;
  width:17px;height:17px;margin:0;border:1px solid var(--muted);border-radius:5px;
  background:var(--panel);cursor:pointer;vertical-align:middle;
  transition:background-color var(--interaction-hover),border-color var(--interaction-hover);
}
input[type=checkbox]:not(.switch):checked{background:var(--accent);border-color:var(--accent)}
input[type=checkbox]:not(.switch):checked::after{
  content:'';width:11px;height:9px;background:var(--button-fg);
  clip-path:polygon(0 53%,15% 35%,40% 65%,85% 0,100% 16%,40% 100%);
  mask-image:linear-gradient(#000,#000);mask-repeat:no-repeat;
  animation:checkbox-stroke var(--interaction-hover) var(--interaction-ease) both;
}
@keyframes checkbox-stroke{from{mask-size:0 100%}to{mask-size:100% 100%}}
input[type=checkbox]:disabled{opacity:.45;cursor:default}
@media (forced-colors:active){
  input[type=checkbox]:not(.switch){appearance:auto;-webkit-appearance:auto}
  input[type=checkbox]:not(.switch):checked::after{display:none}
}
@media (prefers-reduced-motion:reduce){
  :is(button,summary):not(:disabled,[aria-disabled=true]):is(:hover,:active){scale:none;translate:none}
  :is(button,summary),input[type=checkbox]:not(.switch){transition:none}
  input[type=checkbox]:not(.switch):checked::after{animation:none}
}

""",
    ])
    return "\n".join(rules)


THEME_SCRIPT = r"""
function setDisplayStyle(style) {
  if (!style) return;
  const {material, 'glass-level':glassLevel, ...variables}=style, root=document.documentElement;
  for (const [key,value] of Object.entries(variables)) root.style.setProperty('--'+key,value);
  root.dataset.material=material; root.dataset.glassLevel=glassLevel||"standard";
}
function luminance(color) {
  const hex=color.match(/^#([a-f0-9]{6})$/i);
  const channels=hex ? hex[1].match(/../g).map(part=>parseInt(part,16)/255) :
    (color.match(/[\d.]+/g)||[]).slice(0,3)
      .map(value=>Number(value)/(color.startsWith('color(srgb')?1:255));
  return channels.reduce((total,value,index)=>total+[.2126,.7152,.0722][index]*
    (value<=.04045?value/12.92:((value+.055)/1.055)**2.4),0);
}
function contrastRatio(a,b) {
  const first=luminance(a),second=luminance(b);
  return (Math.max(first,second)+.05)/(Math.min(first,second)+.05);
}
function applyAppearance(theme) {
  if(!theme)return;
  const root=document.documentElement,d=root.dataset;
  const before=d.appearance;
  d.appearance=theme.appearance;d.mode=theme.mode;d.accent=theme.accent;
  d.textColor=theme.text_color;d.translationColor=theme.translation_color;
  for(const key of ['accent_custom','text_color_custom','translation_color_custom']){
    const prop='--'+key.replaceAll('_','-'),value=theme[key];
    if(/^#[a-f0-9]{6}$/i.test(value||''))root.style.setProperty(prop,value);
    else root.style.removeProperty(prop);
  }
  if(theme.accent==='custom'){
    const color=theme.accent_custom||'#6fa8ff';
    root.style.setProperty('--custom-button-text',contrastRatio(color,'#ffffff')>contrastRatio(color,'#111111')?'#fff':'#111');
  }
  if(before!==d.appearance || d.mode!==applyAppearance.mode)sendNativeAppearance();
  applyAppearance.mode=d.mode;
}
function sendNativeAppearance() {
  const d=document.documentElement.dataset;
  native({type:'appearance',appearance:d.appearance,mode:d.mode});
}
"""
