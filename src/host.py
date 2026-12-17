"""LiveTrans App backend.

Started by the native App as a child process. Serves the home page, class records,
settings and the session supervisor on 127.0.0.1 only. A class itself still runs in
livetrans.py (one child process); this module manages settings and never touches audio.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import fcntl
import html
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from claude_key import Keychain, KeychainError, clean_key, keychain_identity, mask_key, verify_key  # noqa: E402
from i18n import CATALOG, UI_LANGUAGES, system_language, tr  # noqa: E402
from session import FONT_DEFAULTS, FONT_RANGES, COPYRIGHT, TARGETS, SOURCES, SOURCE_TARGETS, VERSION, default_target, estimate_summary, find_previous, load_config, read_events, save_config, target_key, targets_for  # noqa: E402

from theme import (CUSTOM_COLORS, DEFAULTS as APPEARANCE_DEFAULTS, DISPLAY_DEFAULTS, FONT_CATALOG, OPTIONS,
                   THEME_SCRIPT, display_preferences, display_style, page_attributes, preferences, resolve_appearance, theme_css)
from session import HOTKEY_DEFAULTS, UI_CHOICES, UI_DEFAULTS, transcript_entries, ui_preferences

from audio_input import audio_status, helper_path, supported, validate, export_srt
import glossary  # noqa: E402
import storage
from assist import Assistance, checked_text, stream_response

DEFAULT_ARCHIVE = Path.home() / "Documents/实时翻译记录"


def recording(md):
    """A writer holds the journal's exclusive lock until it has saved the final record."""
    try:
        with md.with_suffix(".jsonl").open("rb") as journal:
            fcntl.flock(journal, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except FileNotFoundError:
        pass
    return False


def event_time(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


def recorded_duration(events, active):
    duration = 0.0
    start = last = None
    for event in events:
        at = event_time(event.get("at"))
        if at is None:
            continue
        kind = event.get("type")
        if kind in ("session", "resume"):
            if start is not None and last is not None:
                duration += max(0, last - start)
            start = at
        elif kind == "finish" and start is not None:
            duration += max(0, at - start)
            start = None
        last = at
    if start is not None:
        duration += max(0, (time.time() if active else last) - start)
    return int(duration)


def normalized_search(value):
    return unicodedata.normalize("NFKC", value).casefold()


def public_config(config):
    return {
        **APPEARANCE_DEFAULTS, **{field: default for field, default in CUSTOM_COLORS.values()}, **preferences(config),
        **DISPLAY_DEFAULTS, **display_preferences(config), **UI_DEFAULTS, **ui_preferences(config),
        **{key: config.get(key, default) for key, default in FONT_DEFAULTS.items()},
        "audio_source": config.get("audio_source", "microphone"),
        "overlay_translation_only": config.get("overlay_translation_only", False),
    }

PAGE = r"""<!doctype html>
<html lang="{{UI_LANG}}" {{THEME_ATTRIBUTES}}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{{app_title}}</title>
<style>
{{THEME_CSS}}
{{HOST_CSS}}
</style></head><body>
<div id="app">
<nav id="side" data-aria="main_navigation">
<div id="brand"><img src="/AppIcon.png" alt="" width="34" height="34"><span data-i18n="app_title">{{app_title}}</span></div>
<button class="tab" type="button" data-view="start" ><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 5l12 7-12 7z"/></svg><span data-i18n="nav_start">{{nav_start}}</span></button>
<button class="tab" type="button" data-view="records" ><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h8l5 5v13H6zM14 3v5h5M9 12h7M9 16h7"/></svg><span data-i18n="nav_records">{{nav_records}}</span></button>
<button class="tab" type="button" data-view="features" ><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l2 5 5 2-5 2-2 5-2-5-5-2 5-2zM19 15v6m-3-3h6"/></svg><span data-i18n="nav_features">{{nav_features}}</span></button>
<button class="tab" type="button" data-view="settings" aria-expanded="false" aria-controls="settings-nav"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h5m5 0h6M4 17h10m5 0h1M9 5v4h5V5zM14 15v4h5v-4z"/></svg><span data-i18n="nav_settings">{{nav_settings}}</span><svg class="chevron" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m2 4 4 4 4-4"/></svg></button>
<div id="settings-nav" hidden>
<button type="button" class="tab subtab" data-view="settings-general" data-i18n="settings_general">{{settings_general}}</button>
<button type="button" class="tab subtab" data-view="settings-appearance" data-i18n="appearance_title">{{appearance_title}}</button>
<button type="button" class="tab subtab" data-view="settings-typography" data-i18n="settings_typography">{{settings_typography}}</button>
<button type="button" class="tab subtab" data-view="settings-overlay" data-i18n="settings_overlay">{{settings_overlay}}</button>
<button type="button" class="tab subtab" data-view="settings-menu" data-i18n="settings_menu">{{settings_menu}}</button>
<button type="button" class="tab subtab" data-view="settings-translation" data-i18n="settings_translation">{{settings_translation}}</button>
<button type="button" class="tab subtab" data-view="settings-storage" data-i18n="settings_storage_archive">{{settings_storage_archive}}</button>
</div>
<button class="tab" type="button" data-view="about"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 8h.01M12 11v5M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z"/></svg><span data-i18n="nav_about">{{nav_about}}</span></button>
<footer id="side-footer"><span id="side-engine"></span><span>v{{VERSION}}</span></footer>
</nav>
<div id="sidebar-separator" tabindex="0" role="separator" aria-orientation="vertical" aria-controls="side" aria-valuemin="180" aria-valuemax="320" aria-valuenow="232" data-aria="sidebar_resize"></div>
<main id="main">
<section class="view" id="view-start">
<div class="banner" id="running" hidden><span class="running-label"><span class="running-dot" aria-hidden="true"></span><span id="running-text"></span><time id="running-clock"></time></span><span class="row" style="gap:8px"><button class="btn small" id="running-ov" type="button" aria-pressed="false">{{overlay_open_btn}}</button><button class="btn small" id="running-end" type="button" data-i18n="end">{{end}}</button><button class="btn small" id="running-go" data-i18n="session_return">{{session_return}}</button></span></div>
<h1 data-i18n="start_heading">{{start_heading}}</h1>
<form id="startform" autocomplete="off">
<div class="start-content">
<h2 class="group-label" data-i18n="start_course">{{start_course}}</h2>
<div class="setting-card">
<div class="setting-row"><label for="title" data-i18n="course_label">{{course_label}}</label><input type="text" id="title" maxlength="120"></div>
<div class="setting-row gloss-row" id="gloss-row">
<span data-i18n="glossary_label">{{glossary_label}}</span><span id="gloss-note" class="meta" role="status"></span>
<div class="gloss-actions">
<button class="btn small" type="button" id="gloss-import" data-i18n="glossary_import">{{glossary_import}}</button><button class="btn small" type="button" id="gloss-open" data-i18n="glossary_open">{{glossary_open}}</button><button class="btn small accent-soft" type="button" id="gloss-prompt" aria-expanded="false" aria-controls="prompt-popover"><span aria-hidden="true">⧉</span> <span data-i18n="glossary_prompt">{{glossary_prompt}}</span></button>
</div></div></div>
<dialog class="popover" id="prompt-popover" aria-labelledby="prompt-title">
<header><h3 id="prompt-title" data-i18n="glossary_prompt">{{glossary_prompt}}</h3><button class="close-popover" type="button" data-aria="close" autofocus><span aria-hidden="true">×</span></button></header>
<div id="prompt-text" tabindex="0"></div>
<div class="row popover-buttons"><button class="btn small primary" type="button" id="prompt-copy" data-i18n="prompt_copy">{{prompt_copy}}</button></div>
</dialog>
<h2 class="group-label" data-i18n="start_audio_language">{{start_audio_language}}</h2>
<div class="setting-card">
<div class="setting-row"><span data-i18n="default_sound">{{default_sound}}</span>
<select hidden class="compact-select" id="audio-source"><option value="microphone" data-i18n="sound_microphone">{{sound_microphone}}</option><option value="system" data-i18n="sound_system">{{sound_system}}</option><option value="app" data-i18n="sound_app">{{sound_app}}</option></select>
<div id="audio-segments" class="segments" role="group" data-aria="default_sound">
<button type="button" data-audio="microphone" aria-pressed="false" data-i18n="sound_microphone">{{sound_microphone}}</button>
<button type="button" data-audio="system" aria-pressed="false" data-i18n="sound_system">{{sound_system}}</button>
<button type="button" data-audio="app" aria-pressed="false" data-i18n="sound_app">{{sound_app}}</button></div>
</div>
<p class="hint setting-status" id="audio-compat"></p>
<div id="mic-access" hidden class="setting-status"><p class="meta error-note" id="mic-guide" role="status"></p><div class="row"><button class="btn small" type="button" id="mic-settings" data-i18n="open_privacy_settings">{{open_privacy_settings}}</button></div></div>
<div class="setting-row" id="audio-app-row" hidden><label for="audio-app" data-i18n="audio_select_app">{{audio_select_app}}</label><select class="compact-select" id="audio-app"></select></div>
<div id="audio-access" hidden class="setting-status"><p class="meta" id="audio-guide" role="status"></p><div class="row">
<button class="btn small" type="button" id="audio-request" data-i18n="audio_request">{{audio_request}}</button><button class="btn small" type="button" id="audio-settings" data-i18n="open_privacy_settings" hidden>{{open_privacy_settings}}</button><button class="btn small" type="button" id="audio-refresh" data-i18n="audio_refresh">{{audio_refresh}}</button></div></div>
<div class="setting-row"><label for="source" data-i18n="lecture_language">{{lecture_language}}</label><select class="compact-select" id="source">{{SOURCE_OPTIONS}}</select></div>
<div class="setting-row"><label for="target" data-i18n="translate_into">{{translate_into}}</label><select class="compact-select" id="target">{{TARGET_OPTIONS}}</select></div>
</div>
<h2 class="group-label" data-i18n="start_options">{{start_options}}</h2>
<div class="setting-card start-options">
<label class="setting-row" id="resume-row" hidden><span data-i18n="resume_previous">{{resume_previous}}</span><input class="switch" role="switch" type="checkbox" id="resume" checked></label>
<label class="setting-row"><span data-i18n="settings_overlay">{{settings_overlay}}</span><input class="switch" type="checkbox" role="switch" id="overlay"></label>
<label class="setting-row"><span data-i18n="share_class">{{share_class}}</span><input class="switch" type="checkbox" role="switch" id="share"></label>
</div>
<div class="start-actions"><kbd aria-hidden="true">⌘ ↩</kbd><button class="btn primary" id="startbtn" type="submit" aria-keyshortcuts="Meta+Enter"><span class="start-dot" aria-hidden="true"></span><span id="startlabel" data-i18n="start_class">{{start_class}}</span></button></div>
<div class="err" id="starterr" role="alert"></div>
</div>
</form>
</section>

<section class="view" id="view-records" hidden>
<div class="records-head">
<h1 data-i18n="records_heading">{{records_heading}}</h1>
<div class="records-controls">
<label class="search"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.5 4a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13zM16 16l4 4"/></svg><input type="search" id="records-search" data-aria="records_search" data-placeholder="records_search"></label>
<details id="records-sortmenu"><summary data-aria="records_sort_menu"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 6h16M7 12h10m-7 6h4"/></svg></summary>
<div class="sort-popover">{{SORT_CONTROLS}}</div>
</details></div></div>
<div id="reclist"></div>
</section>

<section class="view" id="view-features" hidden>
<h1 data-i18n="features_heading">{{features_heading}}</h1>
<div class="grid" id="featgrid"></div>
</section>

<section class="view settings-view" id="view-settings-general" hidden>
<h1 data-i18n="settings_general">{{settings_general}}</h1>
<div class="setting-card">
<div class="setting-row"><label for="set-ui" data-i18n="ui_language">{{ui_language}}</label><select class="compact-select" id="set-ui">{{UI_OPTIONS}}</select></div>
<div class="setting-row"><label for="set-audio" data-i18n="default_audio">{{default_audio}}</label><select class="compact-select" id="set-audio"><option value="microphone" data-i18n="sound_microphone">{{sound_microphone}}</option><option value="system" data-i18n="sound_system">{{sound_system}}</option><option value="app" data-i18n="sound_app">{{sound_app}}</option></select></div>
</div>
<h2 class="group-label" data-i18n="settings_shortcuts">{{settings_shortcuts}}</h2>
<div class="setting-card">
<div class="setting-row"><label for="hotkey-lookup"><span data-i18n="lookup">{{lookup}}</span> <kbd>⌃⌥L</kbd></label><span class="meta error-note" data-hotkey-status="hotkey_lookup" role="status"></span><input id="hotkey-lookup" type="checkbox"></div>
<div class="setting-row"><label for="hotkey-recap_1"><span data-i18n="recap">{{recap}}</span> <kbd>⌃⌥1</kbd></label><span class="meta error-note" data-hotkey-status="hotkey_recap_1" role="status"></span><input id="hotkey-recap_1" type="checkbox"></div>
<div class="setting-row"><label for="hotkey-recap_3"><span data-i18n="recap">{{recap}}</span> <kbd>⌃⌥3</kbd></label><span class="meta error-note" data-hotkey-status="hotkey_recap_3" role="status"></span><input id="hotkey-recap_3" type="checkbox"></div>
<div class="setting-row"><label for="hotkey-recap_5"><span data-i18n="recap">{{recap}}</span> <kbd>⌃⌥5</kbd></label><span class="meta error-note" data-hotkey-status="hotkey_recap_5" role="status"></span><input id="hotkey-recap_5" type="checkbox"></div>
</div>
</section>

<section class="view settings-view" id="view-settings-appearance" hidden>
<h1 data-i18n="appearance_title">{{appearance_title}}</h1>
<div id="appearance-preview" class="theme-preview">
<p lang="en" class="transcript-original" data-i18n="appearance_sample_original">{{appearance_sample_original}}</p>
<p id="preview-translation" class="transcript-translation preview-translation" data-i18n="appearance_sample_translation">{{appearance_sample_translation}}</p>
<div class="glass-toolbar preview-toolbar" aria-hidden="true"><span>Ⅱ</span><span class="preview-stop">■</span><span>文</span><span>A</span></div>
</div>
<div id="appearance-card">
{{THEME_CONTROLS}}
<h2 class="group-label" data-i18n="class_controls">{{class_controls}}</h2>
<div class="setting-card">
<div class="setting-row"><span data-i18n="toolbar_material">{{toolbar_material}}</span><div class="segments" role="group" data-aria="toolbar_material"><button type="button" data-pref="toolbar_material" data-value="glass" aria-pressed="false" data-i18n="toolbar_glass">{{toolbar_glass}}</button><button type="button" data-pref="toolbar_material" data-value="frosted" aria-pressed="false" data-i18n="toolbar_frosted">{{toolbar_frosted}}</button><button type="button" data-pref="toolbar_material" data-value="solid" aria-pressed="false" data-i18n="toolbar_solid">{{toolbar_solid}}</button></div></div>
<div class="setting-row" id="toolbar-blur-row"><span data-i18n="toolbar_blur">{{toolbar_blur}}</span><div class="segments" role="group" data-aria="toolbar_blur"><button type="button" data-pref="toolbar_blur" data-value="clear" aria-pressed="false" data-i18n="glass_clear">{{glass_clear}}</button><button type="button" data-pref="toolbar_blur" data-value="standard" aria-pressed="false" data-i18n="glass_standard">{{glass_standard}}</button><button type="button" data-pref="toolbar_blur" data-value="frosted" aria-pressed="false" data-i18n="glass_frosted">{{glass_frosted}}</button></div></div>
</div>

</div>
<dialog class="popover" id="color-popover" data-aria="color_custom">
<header><h3 data-i18n="color_custom">{{color_custom}}</h3><button class="close-popover" type="button" data-aria="close" autofocus><span aria-hidden="true">×</span></button></header>
<div id="color-square" tabindex="0" role="group" data-aria="color_square"><span aria-hidden="true"></span></div>
<input id="color-hue" type="range" min="0" max="359" step="1" data-aria="color_hue">
<div class="color-hex"><span id="color-sample" aria-hidden="true"></span><label for="color-hex" data-i18n="color_hex">{{color_hex}}</label><input type="text" maxlength="7" id="color-hex" spellcheck="false" autocomplete="off"></div>
<output class="contrast" id="color-contrast" aria-live="polite"></output>
</dialog>
</section>

<section class="view settings-view" id="view-settings-typography" hidden>
<h1 data-i18n="settings_typography">{{settings_typography}}</h1>
<div id="type-preview" class="theme-preview">
<div class="transcript-pair">
<p lang="en" class="transcript-original" data-i18n="appearance_sample_original">{{appearance_sample_original}}</p>
<p class="transcript-translation preview-translation" data-i18n="appearance_sample_translation">{{appearance_sample_translation}}</p></div>
<div class="transcript-pair"><p class="transcript-original" lang="en" data-i18n="layout_sample_original">{{layout_sample_original}}</p>
<p class="transcript-translation preview-translation" data-i18n="layout_sample_translation">{{layout_sample_translation}}</p></div></div>
<div class="font-columns">
<div><h2 class="group-label" data-i18n="font_original">{{font_original}}</h2><div class="font-options" id="original-font" role="group" data-aria="font_original"></div></div>
<div><h2 class="group-label" data-i18n="font_translation">{{font_translation}}</h2><div class="font-options" id="translation-font" role="group" data-aria="font_translation"></div></div>
</div>
<h2 class="group-label" data-i18n="typography_spacing">{{typography_spacing}}</h2>
<div class="setting-card">
<div class="setting-row"><span data-i18n="font_weight">{{font_weight}}</span><div class="segments" role="group" data-aria="font_weight"><button type="button" data-pref="original_weight" data-value="400" aria-pressed="false" data-i18n="weight_400">{{weight_400}}</button><button type="button" data-pref="original_weight" data-value="500" aria-pressed="false" data-i18n="weight_500">{{weight_500}}</button><button type="button" data-pref="original_weight" data-value="600" aria-pressed="false" data-i18n="weight_600">{{weight_600}}</button><button type="button" data-pref="original_weight" data-value="700" aria-pressed="false" data-i18n="weight_700">{{weight_700}}</button></div></div>
<div class="setting-row range-row"><div class="range-label"><label for="line-height" data-i18n="line_height">{{line_height}}</label>
<select id="line-kind" class="compact-select" data-aria="line_height">
<option value="original_line_height" data-i18n="text_original">{{text_original}}</option>
<option value="translation_line_height" data-i18n="text_translation">{{text_translation}}</option>
</select></div><input type="range" id="line-height"><output for="line-height" id="line-height-v"></output></div>
<div class="setting-row range-row"><label for="translation-gap" data-i18n="translation_gap">{{translation_gap}}</label><input type="range" id="translation-gap"><output for="translation-gap" id="translation-gap-v"></output></div>
<div class="setting-row range-row"><label for="sentence-gap" data-i18n="sentence_gap">{{sentence_gap}}</label><input type="range" id="sentence-gap"><output for="sentence-gap" id="sentence-gap-v"></output></div>
<div class="setting-row range-row" ><label for="wf" data-i18n="web_font_size">{{web_font_size}}</label><input type="range" id="wf" min="24" max="96" step="1"><output for="wf" id="wf-v"></output></div>
</div>
</section>

<section class="view settings-view" id="view-settings-overlay" hidden>
<h1 data-i18n="settings_overlay">{{settings_overlay}}</h1>
<h2 class="group-label" id="overlay-style-title" data-i18n="overlay_style">{{overlay_style}}</h2>
<div class="overlay-styles" role="group" aria-labelledby="overlay-style-title">
<button type="button" class="overlay-style" data-pref="overlay_style" data-value="flat" aria-pressed="false">
<span class="overlay-preview" aria-hidden="true"><span class="overlay-plate" id="overlay-plate">
<span lang="en" data-i18n="layout_sample_original">{{layout_sample_original}}</span><span class="preview-translation" data-i18n="layout_sample_translation">{{layout_sample_translation}}</span>
</span></span><span data-i18n="overlay_style_flat">{{overlay_style_flat}}</span></button>
<button type="button" class="overlay-style" data-pref="overlay_style" data-value="glass" aria-pressed="false">
<span class="overlay-preview" aria-hidden="true"><span class="overlay-plate glass-plate">
<span lang="en" data-i18n="layout_sample_original">{{layout_sample_original}}</span><span class="preview-translation" data-i18n="layout_sample_translation">{{layout_sample_translation}}</span>
</span></span><span data-i18n="overlay_style_glass">{{overlay_style_glass}}</span></button>
</div>
<h2 class="group-label" data-i18n="overlay_adjustments">{{overlay_adjustments}}</h2>
<div class="setting-card">
<div class="setting-row range-row glass-range" id="frost-row"><label for="og" data-i18n="overlay_glass">{{overlay_glass}}</label>
<div class="glass-scale"><input type="range" id="og" min="0" max="100" step="1" aria-describedby="glass-hint">
<div class="glass-ticks" aria-hidden="true"><span data-i18n="glass_clear">{{glass_clear}}</span><span data-i18n="glass_standard">{{glass_standard}}</span><span data-i18n="glass_frosted">{{glass_frosted}}</span></div></div>
<output for="og" id="og-v"></output><p class="hint" id="glass-hint" data-i18n="overlay_glass_hint">{{overlay_glass_hint}}</p></div>
<div class="setting-row range-row" id="opacity-row"><label for="oo" data-i18n="overlay_opacity">{{overlay_opacity}}</label><input type="range" id="oo" min="20" max="95" step="1"><output for="oo" id="oo-v"></output><p class="hint" id="flat-opacity-hint" data-i18n="overlay_flat_opacity_hint">{{overlay_flat_opacity_hint}}</p></div>
<div class="setting-row range-row" ><label for="of" data-i18n="overlay_font_size">{{overlay_font_size}}</label><input type="range" id="of" min="16" max="64" step="1"><output for="of" id="of-v"></output></div>
<label class="setting-row"><span data-i18n="overlay_caption_motion">{{overlay_caption_motion}}</span><input class="switch" type="checkbox" role="switch" id="overlay-caption-motion"></label>
<label class="setting-row"><span data-i18n="overlay_translation_only">{{overlay_translation_only}}</span><input class="switch" type="checkbox" role="switch" id="overlay-translation-only"></label>
</div>
</section>

<section class="view settings-view" id="view-settings-menu" hidden>
<h1 data-i18n="settings_menu">{{settings_menu}}</h1>
<div class="setting-card">
<label class="setting-row"><span data-i18n="menu_bar_icon">{{menu_bar_icon}}</span><input class="switch" type="checkbox" role="switch" id="menu-bar-icon"></label>
<label class="setting-row"><span data-i18n="menu_bar_timer">{{menu_bar_timer}}</span><input class="switch" type="checkbox" role="switch" id="menu-bar-timer"></label>
<label class="setting-row"><span data-i18n="menu_bar_keep_running">{{menu_bar_keep_running}}</span><input class="switch" type="checkbox" role="switch" id="menu-bar-keep-running"></label>
</div>
</section>

<section class="view settings-view" id="view-settings-translation" hidden>
<h1 data-i18n="settings_translation">{{settings_translation}}</h1>
<section id="key-card" class="card" aria-labelledby="key-title">
<h2 id="key-title" data-i18n="key_title">{{key_title}}</h2>
<a id="key-console" href="https://console.anthropic.com/" rel="noreferrer" target="_blank">console.anthropic.com</a>
<div id="key-status" role="status">
<span class="chip" id="key-state"></span>
<p class="hint" id="key-verification"></p>
<p class="hint" id="key-override"></p>
</div>
<form id="key-form">
<div class="field"><label for="key-input" data-i18n="key_input">{{key_input}}</label>
<input id="key-input" type="password" autocomplete="off" spellcheck="false" maxlength="4096">
</div>
<div class="row"><button class="btn" type="submit" id="key-save" data-i18n="key_verify_save" disabled>{{key_verify_save}}</button>
<button class="btn" type="button" id="key-delete" data-i18n="key_remove" disabled>{{key_remove}}</button></div>
</form>
<p id="key-message" class="hint" role="status"></p>
<div class="row" id="key-confirm" hidden>
<button class="btn" id="key-confirm-save" type="button" data-i18n="key_save_anyway">{{key_save_anyway}}</button>
<button class="btn" id="key-cancel" type="button" data-i18n="cancel">{{cancel}}</button>
</div>
</section>
<div class="setting-card">
<div class="setting-row"><label for="set-target" data-i18n="default_target">{{default_target}}</label><select class="compact-select" id="set-target">{{TARGET_OPTIONS}}</select></div>
<div class="setting-row"><span data-i18n="translation_engine">{{translation_engine}}</span><span class="chip" id="engine-chip"></span></div>
</div>
</section>

<section class="view settings-view" id="view-settings-storage" hidden>
<h1 data-i18n="settings_storage_archive">{{settings_storage_archive}}</h1>
<div class="setting-card">
<div class="setting-row archive-row"><label for="set-dir" data-i18n="archive_dir">{{archive_dir}}</label>
<div class="archive-controls"><input type="text" id="set-dir"><button class="btn small" type="button" id="choose" data-i18n="choose_folder">{{choose_folder}}</button></div></div>
<p class="hint archive-hint" data-i18n="archive_hint">{{archive_hint}}</p></div>
<h2 id="storage-heading" data-i18n="settings_storage">{{settings_storage}}</h2>
<div class="setting-card">
<table class="storage-table" aria-labelledby="storage-heading"><colgroup><col><col class="storage-size"><col class="storage-action"></colgroup><tbody>
<tr><th scope="row" data-i18n="storage_install">{{storage_install}}</th><td class="meta" data-storage-size="install">—</td><td></td></tr>
<tr><th scope="row" data-i18n="storage_cache">{{storage_cache}}</th><td class="meta" data-storage-size="cache">—</td><td><button class="btn small" type="button" data-storage-action="clean" data-storage-kind="cache" data-i18n="storage_clear_cache" disabled>{{storage_clear_cache}}</button></td></tr>
<tr><th scope="row" data-i18n="storage_model">{{storage_model}}</th><td class="meta" data-storage-size="model">—</td><td><button class="btn small" type="button" data-storage-action="reveal" data-storage-kind="model" data-i18n="rec_reveal" disabled>{{rec_reveal}}</button></td></tr>
<tr><th scope="row" data-i18n="storage_logs">{{storage_logs}}</th><td class="meta" data-storage-size="diagnostics">—</td><td><button class="btn small" type="button" data-storage-action="clean" data-storage-kind="diagnostics" data-i18n="storage_clear_diagnostics" disabled>{{storage_clear_diagnostics}}</button></td></tr>
<tr><th scope="row" data-i18n="settings_archive">{{settings_archive}}</th><td class="meta" data-storage-size="records">—</td><td><button class="btn small" type="button" data-storage-action="reveal" data-storage-kind="records" data-i18n="rec_reveal" disabled>{{rec_reveal}}</button></td></tr>
</tbody></table>
</div>
<p class="hint" id="storage-status" role="status"></p>
<p class="hint" data-i18n="storage_retention">{{storage_retention}}</p>
</section>

<section class="view" id="view-about" hidden>
<h1 data-i18n="app_title">{{app_title}}</h1>
<p class="meta" id="about-ver"></p>
<div class="card">
<p class="meta" data-i18n="about_privacy">{{about_privacy}}</p>
<p class="meta" data-i18n="about_license">{{about_license}}</p>
<div class="row"><button class="btn small" id="openreadme" data-i18n="about_open_readme">{{about_open_readme}}</button><button class="btn small" id="openlicense" data-i18n="about_open_license">{{about_open_license}}</button></div>
</div>
</section>
</main></div>
<div id="toast" role="status"></div>
<dialog id="sumdlg"><div class="hd"><span id="sumtitle"></span><button class="btn small" id="sumclose" data-i18n="close">{{close}}</button></div><div class="bd" id="sumbody"></div></dialog>
<dialog id="recorddlg" aria-labelledby="recordtitle"><div class="hd"><span id="recordtitle"></span><form method="dialog"><button class="btn small" data-i18n="close">{{close}}</button></form></div><div class="bd" id="recordbody"></div></dialog>
<dialog id="srtdlg" aria-labelledby="srttitle"><div class="hd"><span id="srttitle" data-i18n="srt_export">{{srt_export}}</span><form method="dialog"><button class="btn small" data-i18n="cancel">{{cancel}}</button></form></div>
<form class="bd" id="srtform"><div class="field"><label for="srtformat" data-i18n="srt_format">{{srt_format}}</label><select id="srtformat" class="full">
<option value="original" data-i18n="srt_original">{{srt_original}}</option><option value="translation" data-i18n="srt_translation">{{srt_translation}}</option><option value="bilingual" selected data-i18n="srt_bilingual">{{srt_bilingual}}</option>
</select></div><button type="submit" class="btn primary" data-i18n="srt_export">{{srt_export}}</button><p class="err" id="srterr" role="alert"></p></form></dialog>
<script>
{{HOST_JS}}
</script></body></html>"""


def appearance_controls(strings):
    labels = {"appearance": "appearance_mode", "accent": "appearance_accent",
              "text_color": "appearance_text", "translation_color": "appearance_translation"}
    groups = []
    for key, options in OPTIONS.items():
        if key in CUSTOM_COLORS:
            options = (*options, "custom")
        swatches = key in ("accent", "text_color")
        buttons = []
        if key == "appearance":
            options = ("light", "dark", "system")
        for value in options:
            label = "appearance_" + (key + "_" if swatches or key == "translation_color" else "") + value
            if value == "custom":
                label = "color_custom"
            text = html.escape(strings[label])
            kind = "swatch" if swatches else "btn small"
            content = '<i aria-hidden="true"></i>' if swatches else f'<span data-i18n="{label}">{text}</span>'
            buttons.append(f'<button type="button" class="{kind}" data-theme-choice="{key}" data-value="{value}" '
                           f'data-label="{label}" aria-pressed="false" aria-label="{text}" data-aria="{label}">{content}</button>')
        name = f'<output id="swatch-{key}" class="swatch-name"></output>' if swatches else ""
        group_class = "swatches" if swatches else "segments"
        legend = labels[key]
        if key == "appearance":
            groups.append('<h2 class="group-label" data-i18n="appearance_mode">'+html.escape(strings["appearance_mode"])+'</h2><div class="setting-card">')
        elif key == "accent":
            groups.append('</div><h2 class="group-label" data-i18n="appearance_colors">'+html.escape(strings["appearance_colors"])+'</h2><div class="setting-card">')
        caption = (f'<div><span data-i18n="{legend}">{html.escape(strings[legend])}</span>{name}</div>'
                   if key != "appearance" else "")
        groups.append(f'<div class="setting-row appearance-field">{caption}'
                      f'<div class="{group_class}" role="group" data-aria="{legend}">{"".join(buttons)}</div></div>')
    return "".join(groups) + "</div>"


def sort_controls(strings):
    groups = []
    for key in ("records_sort", "records_order", "records_group"):
        values = UI_CHOICES[key]
        label = key + "_label"
        buttons = (
            f'<button type="button" data-record-pref="{key}" data-value="{value}" aria-pressed="false">'
            f'<span data-i18n="{key}_{value}">{html.escape(strings[key + "_" + value])}</span></button>'
            for value in values
        )
        groups.append(f'<div role="group" data-aria="{label}"><span class="menu-label" data-i18n="{label}">'
                      f'{html.escape(strings[label])}</span>{"".join(buttons)}</div>')
    return "".join(groups)


def render_page(lang: str, boot: dict) -> bytes:
    def options(values, selected):
        return "".join('<option value="' + html.escape(k) + '"' + (" selected" if k == selected else "") + ">" + html.escape(v) + "</option>"
                       for k, v in values.items())
    strings = CATALOG["strings"][lang]
    config = {**boot["config"], **public_config(boot["config"])}
    boot = {**boot, "config": config, "fonts": FONT_CATALOG, "display": display_style(config),
            "korean_preview": {key: tr(key, "ko") for key in ("appearance_sample_translation", "layout_sample_translation")}}
    if "appearance" not in boot:
        boot = {**boot, "appearance": resolve_appearance(boot["config"])}
    values = {**{k: html.escape(v) for k, v in strings.items()},
              "UI_LANG": lang, "VERSION": VERSION,
              "TARGET_OPTIONS": options({k: TARGETS[k] for k in SOURCE_TARGETS["en"]}, boot["config"]["target"]),
              "SOURCE_OPTIONS": options(SOURCES, boot["config"]["source"]),
              "SOURCE_NAMES_JSON": json.dumps(SOURCES, ensure_ascii=False),
              "SOURCE_TARGETS_JSON": json.dumps(SOURCE_TARGETS),
              "UI_OPTIONS": options(UI_LANGUAGES, lang),
              "LANG_JSON": json.dumps(lang),
              "STRINGS_JSON": json.dumps(strings, ensure_ascii=False).replace("<", "\\u003c"),
              "BOOT_JSON": json.dumps(boot, ensure_ascii=False).replace("<", "\\u003c"),
              "THEME_ATTRIBUTES": page_attributes(boot["appearance"]),
              "THEME_SCRIPT": THEME_SCRIPT, "THEME_CSS": theme_css(), "THEME_CONTROLS": appearance_controls(strings),
              "TARGET_NAMES_JSON": json.dumps(TARGETS, ensure_ascii=False)}
    values["HOST_CSS"] = (HERE / "host.css").read_text(encoding="utf-8")
    values["SORT_CONTROLS"] = sort_controls(strings)
    template = PAGE.replace("{{HOST_JS}}", (HERE / "host.js").read_text(encoding="utf-8"))
    return re.sub(r"\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}", lambda m: values[m[1]], template).encode()


class Host:
    def __init__(self, root: Path):
        self.root = root
        marker = root / ".livetrans-install.json"
        try:
            info = json.loads(marker.read_text())
        except (OSError, ValueError):
            info = {}
        self.service, self.account = keychain_identity(info.get("service", "anthropic-api-key"),
                                                       info.get("account", "livetrans"))
        self.keychain = Keychain(self.service, self.account)
        self._key_lock = threading.RLock()
        self._key_result = ""
        self._key_pending: tuple[str, str] | None = None
        self.python = os.environ.get("LIVETRANS_PYTHON") or str(root / ".venv/bin/python")
        self.session_script = os.environ.get("LIVETRANS_SESSION_SCRIPT") or str(root / "livetrans.py")
        self.audio_request: subprocess.Popen | None = None
        self.proc: subprocess.Popen | None = None
        self.session_url = ""
        self.session_title = ""
        self.stderr_tail: list[str] = []
        self.lock = threading.RLock()
        # v0.4.1: one class at a time. Held from the running check until the new class is up (or failed),
        # so two quick clicks (or the home page and the menu bar) can never start a second class.
        self.start_lock = threading.Lock()
        self.stop_lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        self.stopping = threading.Event()
        self.url = ""
        self.port = 0
        self._key_cache = (0.0, False)
        self.assist = Assistance(self.assist_key)

    # ---- helpers
    def env(self) -> dict:
        env = os.environ.copy()
        env["LIVETRANS_KEYCHAIN_SERVICE"] = self.service
        env["LIVETRANS_KEYCHAIN_ACCOUNT"] = self.account
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PATH"] = str(self.root / "bin") + ":" + env.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")
        return env

    def assist_key(self):
        try:
            return os.environ.get("ANTHROPIC_API_KEY") or self.keychain.read()
        except KeychainError:
            return None

    def has_key(self) -> bool:
        if os.environ.get("LIVETRANS_APP_SELFTEST") == "appearance":
            return False
        with self._key_lock:
            now = time.monotonic()
            if now - self._key_cache[0] < 5:
                return self._key_cache[1]
            ok = bool(os.environ.get("ANTHROPIC_API_KEY"))
            if not ok:
                try:
                    ok = self.keychain.exists()
                except KeychainError:
                    ok = False
            self._key_cache = (now, ok)
            return ok

    def key_status(self) -> dict:
        with self._key_lock:
            key = self.keychain.read()
            environment = bool(os.environ.get("ANTHROPIC_API_KEY"))
            return {"mask": mask_key(key) if key else "", "environment": environment,
                    "engine": bool(key) or environment,
                    "verification_key": self._key_result or (self.keychain.verification() if key else "")}

    def _expire_key_confirmation(self, confirmation):
        with self._key_lock:
            if self._key_pending and self._key_pending[0] == confirmation:
                self._key_pending = None

    def manage_key(self, data: dict) -> dict:
        action = data.get("action")
        with self._key_lock:
            if action in ("confirm", "cancel"):
                pending = self._key_pending
                if not pending or pending[0] != data.get("confirmation"):
                    raise ValueError("key_confirmation_expired")
                self._key_pending = None
                if action == "cancel":
                    return self.key_status()
                return self._save_key(pending[1], "key_unverified")
            if action == "delete":
                self._key_pending = None
                self._key_cache = (0.0, False)
                self.keychain.delete()
                self._key_result = ""
                return {**self.key_status(), "message_key": "key_deleted", "next_class": self._class_active()}
            if action != "verify":
                raise ValueError("invalid_request")
            self._key_pending = None
            key = clean_key(data.get("key"))
            self._key_result = verify_key(key) if key else "key_format"
            if self._key_result == "key_verified":
                return self._save_key(key, self._key_result)
            state = self.key_status()
            if self._key_result in ("key_network", "key_rate_limit"):
                token = secrets.token_urlsafe(24)
                self._key_pending = (token, key)
                expiry = threading.Timer(120, self._expire_key_confirmation, args=(token,))
                expiry.daemon = True
                expiry.start()
                state.update(confirmation=token, message_key="key_confirm_unverified")
            return state

    def _save_key(self, key: str, verification: str) -> dict:
        self._key_cache = (0.0, False)
        self.keychain.save(key, verification)
        self._key_result = verification
        message = "key_saved" if verification == "key_verified" else "key_saved_unverified"
        return {**self.key_status(), "message_key": message, "next_class": self._class_active()}

    def _class_active(self) -> bool:
        state = self.session_status()
        return state["running"] and not state.get("ended")

    def archive_dir(self) -> Path:
        return Path(load_config().get("archive_dir", str(DEFAULT_ARCHIVE))).expanduser()

    def ui_lang(self) -> str:
        return load_config().get("ui_lang") or system_language()

    def boot(self) -> dict:
        config = load_config()
        return {"version": VERSION, "copyright": COPYRIGHT, "engine": self.has_key(),
                "appearance": resolve_appearance(config),
                "display": display_style(config), "fonts": FONT_CATALOG,
                "config": {**public_config(config), "target": default_target("en", config.get("target")), "source": config.get("source", "en"),
                           "targets": {src: default_target(src, config.get(target_key(src))) for src in SOURCES},
                           "title": config.get("title", tr("course_default", self.ui_lang())),
                           "overlay": bool(config.get("overlay", False)),
                           "audio_app": config.get("audio_app", ""), "archive_dir": str(self.archive_dir())},
                "session": self.session_status(), "previous": False, "audio": {"supported": supported(), "permission": "checking", "apps": []}}

    # ---- records
    def records(self, search="") -> list[dict]:
        folder = self.archive_dir()
        rows = []
        term = normalized_search(search.strip())
        active_status = None
        for md in folder.glob("*.md"):
            if ".总结" in md.stem or not md.is_file():
                continue
            row = self.describe(md, term)
            if not row:
                continue
            if row["recording"]:
                if active_status is None:
                    active_status = self.session_status(include_record=True)
                if active_status.get("record") == str(md.resolve()):
                    row["url"] = active_status["url"]
            rows.append(row)
        rows.sort(key=lambda r: (r["timestamp"], r["name"]), reverse=True)
        return rows[:500]

    def describe(self, md: Path, term="") -> dict | None:
        stem = md.stem
        title, at, target, source = stem, "", "", "en"
        journal = md.with_suffix(".jsonl")
        try:
            active = recording(md)
            text = md.read_text(encoding="utf-8")
            events = read_events(journal) if journal.is_file() else []
            if events:
                meta = next((e for e in events if e.get("type") == "session"), {})
                title = meta.get("title", stem)
                at = meta.get("at", "")
                target = meta.get("target", "")
                source = meta.get("source", "en")
                count = len(transcript_entries(events))
            else:
                first = text.splitlines()[:1]
                if first and first[0].startswith("# "):
                    title = re.sub(r" · .*$", "", first[0][2:]) or stem
                count = len(re.findall(r"^\*\*\[", text, re.M))
            if term and term not in normalized_search(title + "\n" + text):
                return None
            if not at:
                match = re.match(r"(\d{4}-\d{2}-\d{2})_(\d{2})(\d{2})", stem)
                at = f"{match[1]}T{match[2]}:{match[3]}:00" if match else datetime.fromtimestamp(md.stat().st_mtime).isoformat()
            timestamp = event_time(at) or md.stat().st_mtime
        except (OSError, ValueError):
            return None
        summaries = sum(1 for _ in md.parent.glob(md.stem + ".总结*.md"))
        try:
            estimate = None if active else estimate_summary(md)
        except (OSError, ValueError):
            estimate = None
        inputs = {e.get("audio_source", "microphone") for e in events if e.get("type") in ("session", "audio_source")}
        duration = recorded_duration(events, active)
        if not events:
            stamps = re.findall(r"^\*\*\[(\d{2}):(\d{2}):(\d{2})\]", text, re.M)
            if stamps:
                start, end = [int(h) * 3600 + int(m) * 60 + int(sec) for h, m, sec in (stamps[0], stamps[-1])]
                duration = (end - start) % 86400
        return {"name": md.name, "title": title, "at": at, "timestamp": timestamp, "target": target, "source": source,
                "sentences": count, "duration": duration, "estimate": estimate, "summaries": summaries, "recording": active,
                "srt_available": journal.is_file() and not any(str(e.get("id", "")).startswith("legacy:") and "timeline" not in e for e in events),
                "audio_source": "mixed" if len(inputs) > 1 else next(iter(inputs), "microphone")}

    def record_path(self, name) -> Path:
        if not isinstance(name, str) or "/" in name or "\\" in name or not name.endswith(".md") or ".总结" in name:
            raise ValueError("invalid_request")
        path = (self.archive_dir() / name).resolve()
        if path.parent != self.archive_dir().resolve() or not path.is_file():
            raise ValueError("invalid_request")
        return path

    def latest_summary(self, md: Path) -> Path | None:
        found = sorted(md.parent.glob(md.stem + ".总结*.md"), key=lambda p: p.stat().st_mtime)
        return found[-1] if found else None

    # ---- course glossary (v0.4.0)
    def glossary_path(self, title) -> Path:
        title = (title or "").strip()[:120] or tr("course_default", self.ui_lang())
        return glossary.course_path(self.archive_dir().resolve(), title)

    def glossary_status(self, title) -> dict:
        path = self.glossary_path(title)
        return {"count": len(glossary.load(path)), "exists": path.is_file()}

    def glossary_prompt(self, data, lang, *, split_path=False):
        title, source, target = data.get("title", ""), data.get("source"), data.get("target")
        if not isinstance(title, str) or len(title) > 120 or not isinstance(source, str) or source not in SOURCES or target not in targets_for(source):
            raise ValueError("invalid_request")
        title = title.strip() or tr("course_default", lang)
        values = {"title": title, "path": str(self.glossary_path(title)), "target": TARGETS[target],
                  "original": tr("glossary_original_" + source, lang), "target_code": target}
        template = tr("glossary_prompt_template", lang)
        if split_path:
            before, _, after = template.partition("{path}")
            return {"prompt": template.format(**values), "before": before.format(**values).rstrip(),
                    "path": values["path"], "after": after.format(**values).lstrip()}
        return template.format(**values)

    def import_glossary(self, data) -> dict:
        title = (data.get("title") or "").strip()[:120] or tr("course_default", self.ui_lang())
        paths = data.get("paths")
        if not isinstance(paths, list) or not paths or len(paths) > 20:
            raise ValueError("invalid_request")
        files = [Path(p).expanduser() for p in paths if isinstance(p, str)]
        if len(files) != len(paths) or not all(f.is_file() and f.suffix.lower() in glossary.DOCUMENT_TYPES for f in files):
            raise ValueError("glossary_bad_file")
        # 和总结一样放在子进程里做
        result = subprocess.run([self.python, "-B", str(self.root / "livetrans.py"), "--import-terms", *map(str, files),
                                 "--title", title, "--archive-dir", str(self.archive_dir()), "--ui-lang", self.ui_lang()],
                                env=self.env(), cwd=str(self.root), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, timeout=300)
        for line in result.stdout.splitlines():
            if line.startswith("LIVETRANS_GLOSSARY "):
                found = json.loads(line.split(" ", 1)[1])
                return {"added": found["added"], "total": found["total"]}
        raise ValueError("glossary_failed")

    # ---- summaries (run in a child so the credential stays inside livetrans.py)
    def summarize(self, name) -> None:
        md = self.record_path(name)
        if recording(md):
            raise ValueError("not_ended")
        if not self.has_key():
            raise ValueError("summary_no_key")
        with self.lock:
            if self.jobs.get(name, {}).get("state") == "busy":
                raise ValueError("summary_busy")
            self.jobs[name] = {"state": "busy"}
        info = self.describe(md) or {}
        target = info.get("target") if info.get("target") in TARGETS else load_config().get("target", "zh-Hans")

        def run():
            before = {p.name for p in md.parent.glob(md.stem + ".总结*.md")}
            try:
                result = subprocess.run([self.python, "-B", str(self.root / "livetrans.py"), "--summarize", str(md), "--target", target,
                                         "--ui-lang", self.ui_lang()], env=self.env(), cwd=str(self.root),
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=600)
                new = sorted(p.name for p in md.parent.glob(md.stem + ".总结*.md") if p.name not in before)
                usage = None
                for line in result.stdout.splitlines():
                    if line.startswith("LIVETRANS_SUMMARY "):
                        try:
                            usage = json.loads(line.split(" ", 1)[1])
                        except ValueError:
                            usage = None
                if result.returncode == 0 and new:
                    state = {"state": "done", "file": new[-1], "usage": usage}
                else:
                    state = {"state": "failed", "error_key": "summary_failed"}
            except Exception:
                state = {"state": "failed", "error_key": "summary_failed"}
            with self.lock:
                self.jobs[name] = state
        threading.Thread(target=run, daemon=True, name="summary-" + name).start()

    # ---- session supervisor
    def session_status(self, *, include_record=False) -> dict:
        with self.lock:
            proc = self.proc
            if proc is not None and proc.poll() is not None:
                self.proc = None
                self.session_url = ""
                proc = None
            if proc is None:
                return {"running": False}
            url, title = self.session_url, self.session_title
        ended = ending = False
        overlay = False
        record = None
        started_at = paused = None
        try:
            with urllib.request.urlopen(url + "state", timeout=0.8) as response:
                state = json.load(response)
                ended, ending = bool(state.get("ended")), bool(state.get("ending"))
                record = state.get("record")
                started_at, paused = state.get("started_at"), bool(state.get("paused"))
            overlay = bool(self.session_call("overlay", None, 1.5).get("running"))
        except Exception:
            pass
        status = {"running": True, "url": url, "title": title, "ended": ended, "ending": ending, "overlay": overlay,
                  "started_at": started_at, "paused": paused}
        if include_record:
            status["record"] = record
        return status

    def session_call(self, path: str, body: dict | None, timeout: float = 3.0, *, expected_url=None) -> dict:
        """Call the running class's local web server (it only accepts matching Host headers)."""
        with self.lock:
            url = self.session_url
        if not url or (expected_url is not None and url != expected_url):
            raise ValueError("operation_failed")
        request = urllib.request.Request(url + path, headers={"Host": urlsplit(url).netloc, "Content-Type": "application/json"},
                                         data=None if body is None else json.dumps(body).encode(), method="GET" if body is None else "POST")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())

    def overlay_action(self, action: str) -> dict:
        if action not in ("open", "close"):
            raise ValueError("invalid_request")
        status = self.session_status()
        if not status.get("running"):
            raise ValueError("operation_failed")
        try:
            return self.session_call("overlay", {"action": action}, 8.0)
        except urllib.error.HTTPError as exc:
            try:
                key = json.loads(exc.read()).get("error_key", "operation_failed")
            except Exception:
                key = "operation_failed"
            raise ValueError(key if key in CATALOG["strings"]["en"] else "operation_failed")

    def push_fonts(self, fonts: dict) -> None:
        """Live sync: tell a running class (web page and floating captions follow its state)."""
        status = self.session_status()
        if not status.get("running") or status.get("ended"):
            return
        host_port = urlsplit(status["url"]).netloc
        request = urllib.request.Request(status["url"] + "control", data=json.dumps({"action": "set_font", **fonts}).encode(),
                                         headers={"Content-Type": "application/json", "Host": host_port}, method="POST")
        try:
            urllib.request.urlopen(request, timeout=2).read()
        except Exception:
            pass

    def start_session(self, data: dict) -> dict:
        if not self.start_lock.acquire(blocking=False):
            raise ValueError("session_already_running")
        try:
            return self._start_session(data)
        finally:
            self.start_lock.release()

    def _start_session(self, data: dict) -> dict:
        title = data.get("title")
        target = data.get("target")
        source = data.get("source", "en")
        if source not in SOURCES:
            raise ValueError("invalid_request")
        if not isinstance(title, str) or not title.strip() or len(title) > 120:
            raise ValueError("invalid_request")
        if target not in targets_for(source):
            raise ValueError("unsupported_target")
        mode, app_id = data.get("audio_source", "microphone"), data.get("audio_app", "")
        validate(mode, app_id)
        title = title.strip()
        status = self.session_status()
        if status["running"]:
            if status.get("ended"):
                self.stop_session()  # an ended class only waits for a summary click; the home page replaces it
            else:
                raise ValueError("session_already_running")
        folder = self.archive_dir()
        folder.mkdir(parents=True, exist_ok=True)
        previous = find_previous(folder, title, source=source) if data.get("resume") else None
        save_config({"title": title, "source": source, target_key(source): target, "overlay": bool(data.get("overlay")), "audio_source": mode, "audio_app": app_id if mode == "app" else ""})
        ui_lang = self.ui_lang()
        argv = [self.python, "-B", self.session_script, "--title", title, "--source", source, "--target", target, "--ui-lang", ui_lang,
                "--archive-dir", str(folder), "--app-mode", "--host-pid", str(os.getpid()), "--home-url", self.url,
                "--audio-source", mode]
        if mode == "app":
            argv += ["--audio-app", app_id]
        if data.get("overlay"):
            argv.append("--overlay")
        if data.get("share"):
            argv.append("--share")
        if previous:
            argv += ["--resume", str(previous)]
        with self.lock:
            if self.stopping.is_set():
                raise ValueError("start_failed")
            proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, env=self.env(), cwd=str(self.root))
            self.proc, self.session_title, self.session_url = proc, title, ""
        ready = threading.Event()
        tail: list[str] = []

        def read_out():
            with proc.stdout:
                for line in proc.stdout:
                    if line.startswith("LIVETRANS_URL "):
                        with self.lock:
                            if self.proc is proc:
                                self.session_url = line.split(" ", 1)[1].strip()
                        ready.set()
            ready.set()

        def read_err():
            with proc.stderr:
                for line in proc.stderr:
                    tail.append(line.rstrip())
                    del tail[:-12]
        threading.Thread(target=read_out, daemon=True).start()
        threading.Thread(target=read_err, daemon=True).start()
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if ready.wait(0.2):
                with self.lock:
                    if self.stopping.is_set() or self.proc is not proc:
                        break
                    if self.session_url:
                        return {"url": self.session_url}
            if proc.poll() is not None:
                break
        detail = "\n".join(tail[-4:])
        self.stop_session()
        err = ValueError("start_failed")
        err.detail = detail
        raise err

    def stop_session(self, timeout: float = 45.0) -> None:
        # livetrans.py bounds its own save to ~15 s of translation draining plus the Apple helper's 8 s;
        # 45 s leaves margin so it is never killed mid-save (the App waits 60 s for us).
        with self.stop_lock:
            with self.lock:
                proc, self.proc, self.session_url = self.proc, None, ""
            if proc is None or proc.poll() is not None:
                return
            proc.terminate()  # SIGTERM: livetrans.py finishes saving the record, then exits
            try:
                proc.wait(timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    def request_audio_access(self):
        if not supported():
            raise ValueError("audio_requires_macos")
        with self.lock:
            if self.stopping.is_set():
                raise ValueError("operation_failed")
            if self.audio_request is None or self.audio_request.poll() is not None:
                self.audio_request = subprocess.Popen([str(helper_path()), "--request"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=self.env())
        return {"ok": True, "message_key": "audio_request_pending"}

    def export_srt(self, name, mode):
        md = self.record_path(name)
        journal = md.with_suffix(".jsonl")
        return export_srt(md, read_events(journal) if journal.is_file() else [], mode)

    def shutdown(self) -> None:
        if self.stopping.is_set():
            return
        self.stopping.set()
        with self.lock:
            request, self.audio_request = self.audio_request, None
        if request is not None:
            if request.poll() is None:
                request.terminate()
            try: request.wait(timeout=5)
            except subprocess.TimeoutExpired:
                request.kill(); request.wait()
        self.stop_session()


def make_handler(host: Host):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_json(self, status, value):
            body = json.dumps(value, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def local_only(self):
            allowed = {f"127.0.0.1:{host.port}", f"localhost:{host.port}"}
            if self.headers.get("Host", "").lower() not in allowed or self.client_address[0] != "127.0.0.1":
                return False
            for key in self.headers:
                key = key.lower()
                if key.startswith(("cf-", "x-forwarded-")) or key in ("forwarded", "x-real-ip"):
                    return False
            origin = self.headers.get("Origin")
            if origin and origin not in {"http://" + h for h in allowed}:
                return False
            return self.headers.get("Sec-Fetch-Site") != "cross-site"

        def fail(self, exc):
            key = str(exc) if isinstance(exc, ValueError) and str(exc) in CATALOG["strings"]["en"] else "operation_failed"
            self.send_json(400 if isinstance(exc, ValueError) else 500,
                           {"ok": False, "error_key": key, "detail": getattr(exc, "detail", "")})

        def do_GET(self):
            if not self.local_only():
                self.send_json(403, {"ok": False, "error_key": "local_only"})
                return
            parts = urlsplit(self.path)
            if parts.path == "/api/key":
                self.key_response(host.key_status)
                return
            query = parse_qs(parts.query)
            try:
                if parts.path == "/":
                    lang = query.get("ui_lang", [host.ui_lang()])[0]
                    if lang not in UI_LANGUAGES:
                        lang = host.ui_lang()
                    body = render_page(lang, host.boot())
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif parts.path == "/AppIcon.png":
                    body = (HERE / "AppIcon.png").read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif parts.path == "/i18n":
                    lang = query.get("ui_lang", [host.ui_lang()])[0]
                    if lang not in UI_LANGUAGES:
                        raise ValueError("unsupported_ui")
                    self.send_json(200, {"strings": CATALOG["strings"][lang]})
                elif parts.path == "/api/audio":
                    self.send_json(200, audio_status(apps=True))
                elif parts.path == "/api/records":
                    with host.lock:
                        jobs = dict(host.jobs)
                    self.send_json(200, {"records": host.records(query.get("q", [""])[0]), "jobs": jobs})
                elif parts.path == "/api/session":
                    self.send_json(200, host.session_status())
                elif parts.path == "/api/native-status":
                    config = load_config()
                    preferences = public_config(config)
                    with host.lock:
                        process, url = host.proc, host.session_url
                    state = {}
                    if process is not None and process.poll() is None and url:
                        try:
                            state = {**host.session_call("native-status", None, 0.8), "url": url}
                        except (OSError, ValueError):
                            pass
                    title = config.get("title")
                    previous = find_previous(host.archive_dir(), title, source=config.get("source", "en")) if title and (not state or state.get("ended")) else None
                    resume = None
                    if previous is not None and not recording(previous):
                        try:
                            events = read_events(previous.with_suffix(".jsonl"))
                        except FileNotFoundError:
                            events = []
                        started = next((event_time(e.get("at")) for e in events if e.get("type") == "session"), None)
                        if started is None:
                            try:
                                started = datetime.strptime(previous.name[:15], "%Y-%m-%d_%H%M").timestamp()
                            except ValueError:
                                try:
                                    started = previous.stat().st_mtime
                                except FileNotFoundError:
                                    started = None
                        if started is not None:
                            resume = {"title": title, "started_at": started}
                    self.send_json(200, {"preferences": {key: preferences[key] for key in
                                   ("menu_bar_icon", "menu_bar_timer", "menu_bar_keep_running", "toolbar_material", "toolbar_blur", "overlay_style", "overlay_glass", *HOTKEY_DEFAULTS)},
                                   "appearance": resolve_appearance(config), "lang": host.ui_lang(),
                                   "classroom": state, "can_resume": resume is not None,
                                   "previous": resume, "claude": host.has_key()})
                elif parts.path == "/api/appearance":
                    self.send_json(200, {"ok": True, "appearance": resolve_appearance(load_config())})
                elif parts.path == "/api/record":
                    record = host.record_path(query.get("name", [""])[0])
                    self.send_json(200, {"text": record.read_text(encoding="utf-8")})
                elif parts.path == "/api/storage":
                    archive = host.archive_dir()
                    self.send_json(200, {"sizes": storage.usage(host.root, archive),
                                         "available": {"model": storage.model_path().is_dir(), "records": archive.is_dir()}})
                elif parts.path == "/api/config":
                    self.send_json(200, {"ok": True, "config": self.current_config()})
                elif parts.path == "/api/previous":
                    title = query.get("title", [""])[0].strip()
                    source = query.get("source", ["en"])[0]
                    source = source if source in SOURCES else "en"
                    previous = find_previous(host.archive_dir(), title, source=source) if title else None
                    self.send_json(200, {"found": previous is not None and not recording(previous)})
                elif parts.path == "/api/glossary":
                    self.send_json(200, host.glossary_status(query.get("title", [""])[0]))
                elif parts.path == "/api/glossary/prompt":
                    inputs = {key: values[0] for key, values in query.items()}
                    prompt = host.glossary_prompt(inputs, self.prompt_language(inputs), split_path=True)
                    self.send_json(200, prompt)
                elif parts.path == "/api/summary":
                    summary = host.latest_summary(host.record_path(query.get("name", [""])[0]))
                    if summary is None:
                        raise ValueError("invalid_request")
                    self.send_json(200, {"text": summary.read_text(encoding="utf-8")})
                else:
                    self.send_json(404, {"ok": False, "error_key": "unknown_action"})
            except Exception as exc:
                self.fail(exc)

        def do_POST(self):
            if not self.local_only():
                self.send_json(403, {"ok": False, "error_key": "local_only"})
                return
            if self.path == "/api/key":
                self.key_response(lambda: host.manage_key(self.read_json()))
                return
            try:
                data = self.read_json()
                if self.path == "/lookup":
                    query = checked_text(data.get("query"))
                    config = load_config()
                    source = config.get("source", "en")
                    target = default_target(source, config.get(target_key(source)))
                    title = config.get("title", "")
                    terms = glossary.load(host.glossary_path(title)) if title and source == "en" else ()
                    stream_response(self, host.assist.lookup(query, source=source, target=target,
                                                            title=title, terms=terms))
                elif self.path == "/speak":
                    source = load_config().get("source", "en")
                    host.assist.speak(data.get("text"), source, data.get("slow", False))
                    self.send_json(200, {"ok": True})
                elif self.path == "/api/config":
                    config = self.apply_config(data)
                    self.send_json(200, {"ok": True, "config": config, "appearance": resolve_appearance(config), "display": display_style(config)})
                elif self.path == "/api/overlay-glass":
                    value, preview = data.get("value"), data.get("preview")
                    ui_preferences({"overlay_glass": value}, strict=True)
                    if type(preview) is not bool:
                        raise ValueError("invalid_request")
                    with host.lock:
                        url = host.session_url
                    delivered = False
                    if url:
                        try:
                            host.session_call("overlay", {"action": "set_glass", "value": value, "preview": preview},
                                              timeout=0.75, expected_url=url)
                            delivered = True
                        except (OSError, ValueError):
                            pass
                    if not preview and not delivered:
                        save_config({"overlay_glass": value})
                    self.send_json(200, {"ok": True, "config": self.current_config()} if not preview else {"ok": True})
                elif self.path == "/api/storage":
                    kind, action = data.get("kind"), data.get("action")
                    archive = host.archive_dir()
                    if action == "clean" and kind == "diagnostics":
                        storage.clean_diagnostics(archive)
                    elif action == "clean" and kind == "cache":
                        storage.clean_install_cache(host.root, archive)
                    elif action == "reveal" and kind in ("model", "records"):
                        path = storage.model_path() if kind == "model" else archive
                        if not path.is_dir():
                            raise ValueError("invalid_request")
                        subprocess.run(["/usr/bin/open", "-R", str(path)], check=True)
                    else:
                        raise ValueError("invalid_request")
                    self.send_json(200, {"ok": True})
                elif self.path == "/api/audio/request":
                    self.send_json(200, host.request_audio_access())
                elif self.path == "/api/export-srt":
                    self.send_json(200, host.export_srt(data.get('name'), data.get('mode', 'bilingual')))
                elif self.path == "/api/start":
                    self.send_json(200, {"ok": True, **host.start_session(data)})
                elif self.path == "/api/session/end":
                    url = data.get("url")
                    if not isinstance(url, str) or not url:
                        raise ValueError("invalid_request")
                    self.send_json(200, host.session_call("control", {"action": "end"}, expected_url=url))
                elif self.path == "/api/overlay":
                    self.send_json(200, {"ok": True, **host.overlay_action(data.get("action"))})
                elif self.path == "/api/glossary/import":
                    self.send_json(200, {"ok": True, **host.import_glossary(data)})
                elif self.path == "/api/glossary/copy":
                    prompt = host.glossary_prompt(data, self.prompt_language(data))
                    subprocess.run(["/usr/bin/pbcopy"], input=prompt.encode("utf-8"), check=True, timeout=3)
                    self.send_json(200, {"ok": True})
                elif self.path == "/api/summarize":
                    host.summarize(data.get("name"))
                    self.send_json(200, {"ok": True})
                elif self.path == "/api/open":
                    self.open_item(data)
                    self.send_json(200, {"ok": True})
                else:
                    raise ValueError("unknown_action")
            except Exception as exc:
                self.fail(exc)

        def prompt_language(self, values):
            requested = values.get("ui_lang")
            return requested if isinstance(requested, str) and requested in UI_LANGUAGES else host.ui_lang()

        def read_json(self):
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192 or self.headers.get_content_type() != "application/json":
                raise ValueError("invalid_request")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("invalid_request")
            return data

        def key_response(self, operation):
            try:
                result = operation()
            except KeychainError:
                self.send_json(500, {"error_key": "key_keychain_error"})
            except ValueError as exc:
                key = "key_confirmation_expired" if exc.args == ("key_confirmation_expired",) else "invalid_request"
                self.send_json(400, {"error_key": key})
            except Exception:
                # Neither subprocess diagnostics nor upstream responses belong in the client or host logs.
                self.send_json(500, {"error_key": "operation_failed"})
            else:
                self.send_json(200, result)

        def apply_config(self, data):
            values = preferences(data, strict=True) | display_preferences(data, strict=True) | ui_preferences(data, strict=True)
            if "audio_source" in data:
                if data["audio_source"] not in ("microphone", "system", "app"):
                    raise ValueError("invalid_request")
                values["audio_source"] = data["audio_source"]
            if "ui_lang" in data:
                if data["ui_lang"] not in UI_LANGUAGES:
                    raise ValueError("unsupported_ui")
                values["ui_lang"] = data["ui_lang"]
            if "target" in data:
                if data["target"] not in SOURCE_TARGETS["en"]:
                    raise ValueError("unsupported_target")
                values["target"] = data["target"]
            if "archive_dir" in data:
                raw = data["archive_dir"]
                if not isinstance(raw, str) or not raw.strip():
                    raise ValueError("invalid_request")
                path = Path(raw.strip()).expanduser()
                if not path.is_absolute() or path in (Path("/"), Path.home()):
                    raise ValueError("archive_invalid")
                path.mkdir(parents=True, exist_ok=True)
                if not os.access(path, os.W_OK):
                    raise ValueError("archive_invalid")
                values["archive_dir"] = raw.strip()
            fonts = {}
            for name, (low, high) in FONT_RANGES.items():
                if name in data:
                    if isinstance(data[name], bool) or not isinstance(data[name], int) or not low <= data[name] <= high:
                        raise ValueError("invalid_request")
                    fonts[name] = values[name] = data[name]
            if "overlay_translation_only" in data:
                if not isinstance(data["overlay_translation_only"], bool):
                    raise ValueError("invalid_request")
                values["overlay_translation_only"] = data["overlay_translation_only"]
            if values:
                save_config(values)
            if fonts:
                host.push_fonts(fonts)
            return self.current_config()

        def current_config(self):
            config = load_config()
            return {**public_config(config), "target": config.get("target", "zh-Hans"), "archive_dir": str(host.archive_dir())}

        def open_item(self, data):
            mode = data.get("mode")
            if mode == "readme":
                path = host.root / "README.txt"
                if not path.is_file():
                    raise ValueError("operation_failed")
                subprocess.run(["/usr/bin/open", str(path)], check=True)
                return
            if mode == "license":
                path = host.root / "LICENSE.txt"
                if not path.is_file():
                    raise ValueError("operation_failed")
                subprocess.run(["/usr/bin/open", str(path)], check=True)
                return
            if mode == "glossary":
                path = host.glossary_path(data.get("title"))
                glossary.merge_into(path, [])   # 没有就先建一份带说明的空表
                subprocess.run(["/usr/bin/open", "-t", str(path)], check=True)
                return
            md = host.record_path(data.get("name"))
            if mode == "open":
                subprocess.run(["/usr/bin/open", str(md)], check=True)
            elif mode == "reveal":
                subprocess.run(["/usr/bin/open", "-R", str(md)], check=True)
            else:
                raise ValueError("invalid_request")
    return Handler


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=HERE)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--watch-stdin", action="store_true", help="exit when the parent closes our stdin (the App holds the pipe)")
    args = parser.parse_args(argv)
    host = Host(args.root.resolve())
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(host))
    server.daemon_threads = True
    host.port = server.server_address[1]
    host.url = f"http://127.0.0.1:{host.port}/"
    done = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: done.set())
    threading.Thread(target=server.serve_forever, daemon=True, name="http").start()
    def clean_old_storage():
        try:
            storage.daily_cleanup(host.root, host.archive_dir())
        except OSError:
            pass
    if (host.root / ".livetrans-install.json").is_file() and not os.environ.get("LIVETRANS_APP_SELFTEST"):
        threading.Thread(target=clean_old_storage, daemon=True, name="storage-cleanup").start()
    parent = os.getppid()

    def watch():
        while not done.wait(1.0):
            if os.getppid() != parent:
                done.set()

    def watch_stdin():
        try:
            while sys.stdin.buffer.read(4096):
                pass
        except Exception:
            pass
        done.set()
    threading.Thread(target=watch, daemon=True, name="parent-watch").start()
    if args.watch_stdin:
        threading.Thread(target=watch_stdin, daemon=True, name="stdin-watch").start()
    print("LIVETRANS_HOME " + host.url, flush=True)
    done.wait()
    host.shutdown()
    server.shutdown()
    server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
