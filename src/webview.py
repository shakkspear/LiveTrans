"""livetrans 的网页提词器：本机 127.0.0.1 上开一个小网页，用 SSE 实时推送英文和译文。"""
from __future__ import annotations

from collections import deque

import json
import re
import os
from pathlib import Path
import subprocess
import queue
import secrets
import signal
import threading
import time
from session import SessionState, TARGETS, summarize, estimate_summary, VERSION, FAILED, load_config, save_config
from theme import CAPTION_MOTION, THEME_SCRIPT, display_style, page_attributes, resolve_appearance, theme_css
from audio_input import export_srt
from assist import Assistance, Recaps, checked_text, stream_response, live_id
from session import count_words, read_events, resolve_sentence_id
from claude_key import redact_key
from i18n import CATALOG, UI_LANGUAGES, tr
import html
from urllib.parse import urlsplit, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OVERLAY_LATIN_TARGETS = {"fr", "fr-FR", "fr-CA", "es", "es-419"}

PAGE = r"""<!doctype html>
<html lang="{{UI_LANG}}" {{THEME_ATTRIBUTES}}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{{app_title}}</title>
<style>{{THEME_CSS}}
{{CLASS_CSS}}</style>
</head><body>
<header id="class-head">
<div class="class-title"><h1 id="course-title"></h1><span id="clock"><span id="dot"></span><time id="elapsed"></time></span></div>
<span id="class-source"></span>
</header>
<div id="stage"><div id="script">
<div id="lines"></div>
<p id="empty" data-i18n="listening">{{listening}}</p>
<p id="live" class="transcript-original"></p>
<p id="receipt" hidden></p>
</div></div>
<button id="latest" data-i18n="latest" hidden>{{latest}}</button>
<div id="dock">
<section id="recap-card" class="study-card" hidden aria-labelledby="recap-heading">
<div class="recap-header"><strong id="recap-heading" data-i18n="recap">{{recap}}</strong><button id="recap-close" type="button" data-aria="close">×</button></div>
<div class="recap-choices" role="group" data-aria="recap"><button type="button" data-minutes="1"></button><button type="button" data-minutes="3"></button><button type="button" data-minutes="5"></button></div>
<div id="recap-scroll"><p id="recap-time"></p>
<section id="recap-important" hidden><h3 data-i18n="recap_important">{{recap_important}}</h3><ul></ul></section>
<section id="recap-points" hidden><h3 data-i18n="recap_points">{{recap_points}}</h3><ul></ul></section>
<p id="recap-status" role="status"></p><button type="button" id="recap-retry" hidden data-i18n="recap_retry">{{recap_retry}}</button>
</div></section>
<div id="status" role="status"><span id="st"></span><span id="notice"></span><span id="summaryreason"></span></div>
<div id="bar" class="glass-toolbar" role="group" data-aria="class_controls">
<div id="active-actions">
<button class="pill" id="pausebtn"><span aria-hidden="true" id="pause-icon">Ⅱ</span> <span id="pause-label" data-i18n="pause">{{pause}}</span></button>
<button class="danger" id="endbtn"><span aria-hidden="true">■</span> <span data-i18n="end">{{end}}</span></button>
<span class="divider" aria-hidden="true"></span>
<button class="icon" id="overlaybtn" aria-pressed="false"><svg class="toolbar-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 3.5h10a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H9l-3.5 2.2v-2.2H5a3 3 0 0 1-3-3v-6a3 3 0 0 1 3-3ZM6 8h8m-8 3.2h5"/></svg></button>
<button class="icon" id="lookupbtn" data-aria="lookup"><svg class="toolbar-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.45" aria-hidden="true"><circle cx="8.5" cy="8.5" r="4.5"/><path d="m12 12 4 4"/></svg></button>
<button class="icon" id="recapbtn" data-aria="recap" disabled><svg class="toolbar-icon" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path d="m10 5-7 5 7 5zm7 0-7 5 7 5z"/></svg></button>
</div>
<div id="ended-actions" hidden>
<button class="primary" id="summarybtn" hidden disabled><span aria-hidden="true">✦</span> <span data-i18n="summarize_full">{{summarize_full}}</span><small id="summarycost"></small></button>
<button class="pill" id="exportbtn" data-i18n="srt_export">{{srt_export}}</button>
<button class="pill" id="revealbtn" data-i18n="rec_reveal">{{rec_reveal}}</button>
</div>
<button class="icon" id="zhbtn" data-aria="translation_toggle" aria-pressed="true"><svg class="toolbar-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 2.1l1 1.7M2 5h10M4 5c.8 3.5 2.8 6 5.6 7.5M10 5c-.9 3.6-3.3 6.6-7 8.1M10.7 17.7l3.6-9 3.7 9m-5.9-3.2h4.5"/></svg></button>
<div class="size-buttons" id="font-buttons">
<button id="dn" data-aria="font_smaller">A</button><span id="sz"></span><button id="up" data-aria="font_larger">A</button>
</div>
<span id="target-divider" class="divider" aria-hidden="true"></span>
<div id="target-control"><span id="target-caption" aria-hidden="true"></span><select id="target" data-aria="target_language">{{TARGET_OPTIONS}}</select></div>
<details id="more" class="menu-anchor">
<summary data-aria="more_actions"><span aria-hidden="true">•••</span></summary>
<div class="menu">
<label><span data-i18n="ui_language">{{ui_language}}</span><select id="ui-lang">{{UI_OPTIONS}}</select></label>
<button id="menu-latest" data-i18n="latest">{{latest}}</button>
<div id="share" hidden><a id="shareurl" target="_blank" rel="noreferrer"></a><button id="copy" data-i18n="copy">{{copy}}</button></div>
</div>
</details>
<button class="pill" id="homebtn" data-aria="back_home" hidden><svg class="toolbar-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 9.2 10 3.4l7 5.8M5 7.7v8.4h3.6v-4.6h2.8v4.6H15V7.7"/></svg><span class="home-label" data-i18n="back_home">{{back_home}}</span></button>
</div></div>
<dialog id="lookup-dialog" class="study-card" data-aria="lookup">
<form id="lookup-form"><input id="lookup-input" maxlength="160" autocomplete="off" spellcheck="false" data-aria="lookup">
<button type="button" id="lookup-close" data-aria="close">×</button></form>
<div id="lookup-scroll">
<div id="lookup-answer"><strong id="lookup-term"></strong> <button type="button" id="lookup-speak" data-aria="lookup_speak" disabled>🔊</button></div>
<div id="lookup-pronunciation"></div><div id="lookup-example"></div>
<div id="lookup-local"></div><div id="lookup-layers"></div>
<div id="lookup-status" role="status"></div><small id="lookup-hint"></small>
</div></dialog>
<dialog id="srtdlg" aria-labelledby="srttitle">
<form id="srtform">
<h2 id="srttitle" data-i18n="srt_export">{{srt_export}}</h2>
<label><span data-i18n="srt_format">{{srt_format}}</span><select id="srtformat">
<option value="original" data-i18n="srt_original">{{srt_original}}</option>
<option value="translation" data-i18n="srt_translation">{{srt_translation}}</option>
<option value="bilingual" data-i18n="srt_bilingual" selected>{{srt_bilingual}}</option>
</select></label><p id="srterr" role="alert"></p>
<div class="actions"><button type="button" id="srtcancel" data-i18n="cancel">{{cancel}}</button><button type="submit" data-i18n="srt_export">{{srt_export}}</button></div>
</form></dialog>
<script>
{{CLASS_JS}}
</script></body></html>"""

def page_for(lang, state, home_url=None, prefix='', appearance=None, display=None):
    def options(values,selected):
        return ''.join('<option value="'+html.escape(k)+'"'+(' selected' if k==selected else '')+'>'+html.escape(v)+'</option>' for k,v in values.items())
    values={**{k:html.escape(v) for k,v in CATALOG['strings'][lang].items()},
            'THEME_ATTRIBUTES':page_attributes(appearance or resolve_appearance({})),
            'THEME_CSS':theme_css(),'THEME_SCRIPT':THEME_SCRIPT,
            'UI_LANG':lang,'TARGET_OPTIONS':options({k:TARGETS[k] for k in state.get('targets',TARGETS) if k in TARGETS},state['target']),
            'UI_OPTIONS':options(UI_LANGUAGES,lang),
            'LANG_JSON':json.dumps(lang), 'STRINGS_JSON':json.dumps(CATALOG['strings'][lang],ensure_ascii=False).replace('<','\\u003c'),
            'STATE_JSON':json.dumps(state,ensure_ascii=False).replace('<','\\u003c'),
            'VERSION':VERSION,'HOME_JSON':json.dumps(home_url or ''),'PREFIX_JSON':json.dumps(prefix)}
    motion = CAPTION_MOTION
    styles = {"word-time": f'{motion["word_ms"]}ms', "fix-time": f'{motion["correction_ms"]}ms',
              "word-path": "cubic-bezier(" + ",".join(map(str, motion["curve"])) + ")",
              "fix-path": "cubic-bezier(" + ",".join(map(str, motion["correction_curve"])) + ")",
              "word-blur": f'{motion["blur_px"]}px', "word-rise": f'{motion["rise_em"]}em'}
    properties = ";".join(f"--caption-{key}:{value}" for key, value in styles.items())
    values["CLASS_CSS"] = f":root{{{properties}}}\n" + Path(__file__).with_name("classroom.css").read_text(encoding="utf-8")
    values["CAPTION_MOTION_JSON"] = json.dumps(motion)
    values["DISPLAY_JSON"] = json.dumps(display or display_style({})).replace("<", "\\u003c")
    template = PAGE.replace("{{CLASS_JS}}", Path(__file__).with_name("classroom.js").read_text(encoding="utf-8"))
    return re.sub(r'\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}', lambda m: values[m[1]], template)


class WebView:
    def __init__(self, port: int = 8765):
        self.state = SessionState("Lecture", "zh-Hans", save_preferences=False)
        from livetrans import load_anthropic_key
        self.assist = Assistance(load_anthropic_key)
        self.recaps = Recaps(load_anthropic_key)
        self.recap_available = False
        self.check_assist_key = False
        self.glossary = []
        self.finished = threading.Event()
        self.overlay_lock = threading.Lock()
        self.overlay_process = None
        self.overlay_session = secrets.token_urlsafe(18)
        self.overlay_stopped = threading.Event()
        self.overlay_host_pid = None
        self.summary_lock = threading.Lock()
        self.summary_busy = False
        self.summary_done = False
        self.summary_info = None
        self.last_heartbeat = None
        self.home_url = None  # set in App mode: where the 'back to home' button leads
        self.history: list[dict] = []
        self.clients: list[queue.Queue] = []
        self.overlay_clients: list[queue.Queue] = []
        self.lock = threading.Lock()
        self.partial = ""
        config = load_config()
        self.appearance = resolve_appearance(config)
        self.display = display_style(config)
        self.share_url = ""
        self.overlay_translation_only = config.get("overlay_translation_only", False)
        self.overlay_revision = 0
        self.overlay_display = self.overlay_preferences(config)
        self.overlay_actions = deque(maxlen=32)
        self.overlay_action_serial = 0
        self.overlay_lock_changed = threading.Condition(self.lock)
        self.overlay_lock_revision = 0
        self.overlay_locked = False  # v0.4.4: reported by the overlay, shown by the main App's menus
        self.latest_captions = {}
        self.caption_aliases = {}
        self.pending: set[str] = set()
        # Friends reach this page only as /s/<token>/ through the tunnel. Each class has a new token, so a link
        # from an earlier class (or a tunnel left behind by a crash) never shows a later class.
        self.share_token = secrets.token_urlsafe(12)
        view = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def json_response(self, status, value):
                body = json.dumps(value, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def local_control(self):
                from urllib.parse import urlsplit
                host = self.headers.get("Host", "").lower()
                allowed = {f"127.0.0.1:{view.port}", f"localhost:{view.port}"}
                if host not in allowed or self.client_address[0] != "127.0.0.1": return False
                # cloudflared preserves the public Host and adds CF-Connecting-IP.
                # Either indicator independently rejects tunnel/proxy traffic.
                for key in self.headers:
                    key = key.lower()
                    if key.startswith(("cf-", "x-forwarded-")) or key in ("forwarded", "x-real-ip"): return False
                origin = self.headers.get("Origin")
                if origin and origin not in {"http://"+h for h in allowed}: return False
                if self.headers.get("Sec-Fetch-Site") == "cross-site": return False
                return True

            def tunnel_request(self):
                """A friend's request through cloudflared: public trycloudflare Host plus Cloudflare's headers."""
                host = self.headers.get("Host", "").lower().split(":")[0]
                return (self.client_address[0] == "127.0.0.1" and host.endswith(".trycloudflare.com")
                        and self.headers.get("Cf-Connecting-Ip") is not None)

            def route_get(self):
                """Returns the local path to serve, or None after answering. Reads are checked like writes (Host, Origin),
                so a DNS-rebinding page cannot read the transcript; tunnel visitors get the read-only page under their token."""
                if self.local_control():
                    return self.path, ""
                if self.tunnel_request():
                    prefix = "/s/" + view.share_token
                    rest = self.path[len(prefix):] if self.path.startswith(prefix) else None
                    path = urlsplit(self.path).path
                    if path in ("/api/appearance", prefix + "/api/appearance", "/api/key", prefix + "/api/key") or path.removeprefix(prefix) in ("/lookup", "/speak", "/jump", "/recap", "/recap-present", "/overlay-lock-state", "/api/storage"):
                        self.json_response(403, {"ok": False, "error_key": "local_only"}); return None
                    if rest is not None and (rest == "" or rest[0] in "/?"):
                        rest = rest if rest.startswith("/") else "/" + rest
                        if urlsplit(rest).path in ("/", "/i18n", "/poll"):
                            return rest, prefix
                    self.json_response(404, {"ok": False, "error_key": "unknown_action"}); return None
                self.json_response(403, {"ok": False, "error_key": "local_only"}); return None

            def do_POST(self):
                if not self.local_control():
                    self.json_response(403, {"ok":False,"error_key":"local_only"}); return
                if self.path in ("/heartbeat", "/close"):
                    # A reload sends the same pagehide beacon as a closed tab. The summary
                    # watchdog gives the replacement page time to resume its heartbeat.
                    view.last_heartbeat = time.monotonic()
                    self.json_response(200, {"ok":True}); return
                if self.path not in ("/control", "/summarize", "/overlay", "/export-srt", "/reveal", "/copy-share", "/lookup", "/speak", "/jump", "/recap", "/recap-present"):
                    self.json_response(404, {"ok":False,"error_key":"unknown_action"}); return
                try:
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size <= 4096: raise ValueError("invalid_request")
                    if self.headers.get_content_type() != "application/json": raise ValueError("invalid_request")
                    data = json.loads(self.rfile.read(size))
                    if not isinstance(data, dict): raise ValueError("invalid_request")
                    if self.path == "/lookup":
                        query = checked_text(data.get("query"))
                        archive = view.state.archive
                        events, run = (), ""
                        if archive is not None:
                            with archive.lock:
                                events, run = tuple(archive.events), archive.run
                        stream_response(self, view.assist.lookup(query, source=view.state.source, target=view.state.target,
                                        title=view.state.title, events=events, terms=view.glossary, run=run,
                                        save=archive.assist_record if archive is not None else None))
                    elif self.path in ("/recap", "/recap-present"):
                        minutes = data.get("minutes")
                        if type(minutes) is not int or minutes not in (1, 3, 5):
                            raise ValueError("invalid_request")
                        if view.state.ended or view.state.ending:
                            raise ValueError("ended")
                        if self.path == "/recap-present":
                            if not view.recap_available:
                                raise ValueError("recap_no_key")
                            if not view.overlay_pids():
                                raise ValueError("overlay_missing")
                            view.publish_overlay_action("recap", minutes=minutes, expires=time.time()+3)
                            self.json_response(200, {"ok": True})
                        else:
                            archive = view.state.archive
                            if archive is None:
                                raise ValueError("recap_no_captions")
                            with archive.lock:
                                events, run = tuple(archive.events), archive.run
                            stream_response(self, view.recaps.generate(events, minutes=minutes, source=view.state.source,
                                            target=view.state.target, run=run, save=archive.assist_record))
                    elif self.path == "/speak":
                        view.assist.speak(data.get("text"), view.state.source, data.get("slow", False))
                        self.json_response(200, {"ok": True})
                    elif self.path == "/jump":
                        caption_id = data.get("id")
                        if not isinstance(caption_id, str):
                            raise ValueError("invalid_request")
                        view.jump(caption_id)
                        self.json_response(200, {"ok": True})
                    elif self.path == "/control":
                        result = view.state.control(data.get("action"), data.get("target"),data.get("ui_lang"),overlay_font=data.get("overlay_font"),web_font=data.get("web_font"),overlay_opacity=data.get("overlay_opacity"),overlay_translation_only=data.get("overlay_translation_only"))
                        if data.get("action") == "set_overlay_translation_only":
                            view.sync_preferences()
                            result.pop("title", None)
                        self.json_response(200, {"ok":True,"state":dict(result, recap_available=view.recap_available)})
                    elif self.path == "/overlay":
                        action = data.get("action", "open")
                        if action == "open": result = view.open_overlay()
                        elif action == "close": result = view.close_overlay()
                        elif action == "report_lock": result = view.report_overlay_lock(data.get("locked"))
                        elif action == "set_glass":
                            view.set_overlay_glass(data.get("value"), data.get("preview"))
                            result = {}
                        else: result = view.control_overlay(action)
                        self.json_response(200, {"ok":True, **result})
                    elif self.path in ("/export-srt", "/reveal"):
                        archive = view.state.archive
                        if not view.state.ended or archive is None:
                            raise ValueError("not_ended")
                        if self.path == "/export-srt":
                            self.json_response(200, export_srt(archive.path, read_events(archive.path.with_suffix(".jsonl")), data.get("mode", "bilingual")))
                        else:
                            subprocess.run(["/usr/bin/open", "-R", str(archive.path)], check=True)
                            self.json_response(200, {"ok": True})
                    elif self.path == "/copy-share":
                        if not view.share_url:
                            raise ValueError("invalid_request")
                        subprocess.run(["/usr/bin/pbcopy"], input=view.share_url.encode("utf-8"), check=True, timeout=3)
                        self.json_response(200, {"ok": True})
                    else:
                        view.request_summary()
                        self.json_response(200, {"ok":True})
                except (ValueError, TypeError) as exc:
                    self.json_response(400, {"ok":False,"error_key":str(exc) if str(exc) in CATALOG["strings"]["en"] else "invalid_request"})
                except Exception:
                    self.json_response(500, {"ok":False,"error_key":"operation_failed"})

            def do_GET(self):
                routed = self.route_get()
                if routed is None: return
                self.path, prefix = routed
                query = parse_qs(urlsplit(self.path).query)
                if urlsplit(self.path).path == "/overlay-lock-state":
                    try:
                        since = int(query.get("since", ["-1"])[0])
                    except ValueError:
                        self.json_response(400, {"error_key": "invalid_request"}); return
                    with view.overlay_lock_changed:
                        view.overlay_lock_changed.wait_for(lambda: view.overlay_lock_revision != since, timeout=12)
                        status = dict(locked=view.overlay_locked, revision=view.overlay_lock_revision)
                    self.json_response(200, status)
                    return
                if urlsplit(self.path).path == "/overlay-health":
                    if prefix or not self.local_control():
                        self.json_response(403, {"active": False}); return
                    session = query.get("session", [view.overlay_session])[0]
                    self.json_response(200, {"active": session == view.overlay_session and view.overlay_active(),
                                             "session": view.overlay_session}); return
                overlay = query.get("overlay") == ["1"]
                if overlay:
                    if prefix or not self.local_control():
                        self.json_response(403, {"ok":False,"error_key":"local_only"}); return
                    if "session" in query and (query["session"] != [view.overlay_session] or not view.overlay_active()):
                        self.json_response(410, {"active": False}); return
                    view.sync_preferences()
                if urlsplit(self.path).path == '/i18n':
                    lang=parse_qs(urlsplit(self.path).query).get('ui_lang',[view.state.ui_lang])[0]
                    if lang not in UI_LANGUAGES: self.json_response(400,{'error_key':'unsupported_ui'}); return
                    self.json_response(200,{'strings':CATALOG['strings'][lang]}); return
                if urlsplit(self.path).path == "/state":
                    state = view.snapshot()
                    if overlay:
                        state.pop("title", None)
                        with view.lock:
                            state["overlay_display"] = view.overlay_display
                    elif view.state.archive is not None:
                        state["record"] = str(view.state.archive.path.resolve())
                    self.json_response(200, state); return
                if self.path == "/native-status":
                    if prefix or not self.local_control():
                        self.json_response(403, {"ok":False,"error_key":"local_only"}); return
                    state = view.snapshot()
                    with view.lock:
                        original, translation = next(reversed(view.latest_captions.values()), ("", ""))
                        state.update(original=original, translation=translation, sentences=len(view.latest_captions),
                                     sharing=bool(view.share_url), overlay=bool(view.overlay_pids()),
                                     translation_only=view.overlay_translation_only, overlay_locked=view.overlay_locked,
                                     overlay_lock_revision=view.overlay_lock_revision)
                    self.json_response(200, state); return
                if self.path == "/overlay":
                    if not self.local_control(): self.json_response(403, {"ok":False,"error_key":"local_only"}); return
                    self.json_response(200, {"ok":True, "running":bool(view.overlay_pids())}); return
                if self.path.startswith("/poll"):
                    # 公网隧道会缓冲 SSE，朋友那边改用轮询
                    from urllib.parse import urlparse
                    try:
                        since = int(parse_qs(urlparse(self.path).query).get("since", ["0"])[0])
                    except ValueError:
                        since = 0
                    with view.lock:
                        messages = view.history[since:]
                        if prefix:
                            messages = [view.share_message(m) for m in messages
                                        if m["type"] not in ("share", "summary") and not m.get("local_only")]
                        partial = view.partial
                        if overlay:
                            if query.get("overlay_revision") != [str(view.overlay_revision)] or since == 0:
                                messages = [view.overlay_snapshot()]
                            else:
                                messages = [m for msg in messages if (m := view.overlay_message(msg)) is not None]
                            if view.overlay_translation_only:
                                partial = ""
                        payload = {"msgs": messages, "next": len(view.history), "partial": partial,
                                   "appearance": view.appearance}
                        if overlay:
                            payload["overlay_revision"] = view.overlay_revision
                            payload["overlay_display"] = view.overlay_display
                            payload["overlay_actions"] = list(view.overlay_actions)
                        else:
                            payload["display"] = view.display
                        body = json.dumps(payload, ensure_ascii=False).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path.startswith("/events"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                    q: queue.Queue = queue.Queue()
                    state = {"type": "state", **view.state.snapshot()}
                    with view.lock:
                        state = next((msg for msg in reversed(view.history) if msg["type"] == "state"), state)
                        clients = view.overlay_clients if overlay else view.clients
                        if overlay:
                            backlog = [view.overlay_snapshot(), view.overlay_message(state),
                                       {"type": "overlay_display", "overlay_display": view.overlay_display},
                                       *view.overlay_actions]
                        else:
                            backlog = [*view.history, state, {"type": "partial", "text": view.partial}]
                        backlog.append({"type": "appearance", "appearance": view.appearance})
                        if not overlay:
                            backlog.append({"type": "display", "display": view.display})
                        clients.append(q)
                    try:
                        for m in backlog:
                            self.wfile.write(f"data: {json.dumps(m, ensure_ascii=False)}\n\n".encode())
                        if not overlay:
                            self.wfile.write(b"event: replay-complete\ndata: {}\n\n")
                        self.wfile.flush()
                        while True:
                            try:
                                m = q.get(timeout=15)
                                self.wfile.write(f"data: {json.dumps(m, ensure_ascii=False)}\n\n".encode())
                            except queue.Empty:
                                self.wfile.write(b": ping\n\n")
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                    finally:
                        with view.lock:
                            if q in clients:
                                clients.remove(q)
                    return
                query=parse_qs(urlsplit(self.path).query)
                lang=query.get('ui_lang',[view.state.ui_lang])[0]
                if lang not in UI_LANGUAGES: lang=view.state.ui_lang
                body = page_for(lang,view.snapshot(shared=bool(prefix)),view.home_url if not prefix else None,prefix,view.appearance,view.display).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        last = None
        for p in range(port, port + 10):
            try:
                self.server = ThreadingHTTPServer(("127.0.0.1", p), Handler)
                self.port = self.server.server_port
                break
            except OSError as exc:
                last = exc
        else:
            raise last
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.port}/"
        threading.Thread(target=self.watch_appearance, daemon=True).start()

    def watch_assist_key(self):
        from claude_key import Keychain, KeychainError, keychain_identity
        while self.check_assist_key and not self.finished.wait(2):
            try:
                available = bool(os.environ.get("ANTHROPIC_API_KEY")) or Keychain(*keychain_identity()).exists()
            except KeychainError:
                available = False
            if available != self.recap_available:
                self.recap_available = available
                with self.state.lock:
                    self.publish_state({"type": "state", **self.state.snapshot()})

    def watch_appearance(self):
        # Both processes share the atomically updated local preferences.
        while not self.finished.wait(0.18):
            self.sync_preferences()

    def sync_preferences(self):
        with self.lock:
            config = load_config()
            appearance = resolve_appearance(config)
            only = config.get("overlay_translation_only", False)
            if only != self.overlay_translation_only:
                self.overlay_translation_only = only
                self.overlay_revision += 1
                if self.overlay_clients:
                    snapshot = self.overlay_snapshot()
                    for client in self.overlay_clients:
                        client.put(snapshot)
            overlay_display = self.overlay_preferences(config)
            if overlay_display != self.overlay_display:
                self.overlay_display = overlay_display
                for client in self.overlay_clients:
                    client.put({"type": "overlay_display", "overlay_display": overlay_display})
            style = display_style(config)
            if style != self.display:
                self.display = style
                for client in self.clients:
                    client.put({"type": "display", "display": style})
            if appearance != self.appearance:
                self.appearance = appearance
                message = {"type": "appearance", "appearance": appearance}
                for client in self.clients + self.overlay_clients:
                    client.put(message)

    def set_overlay_glass(self, value, preview):
        if type(value) is not int or not 0 <= value <= 100 or type(preview) is not bool:
            raise ValueError("invalid_request")
        if not preview:
            save_config({"overlay_glass": value})
            self.sync_preferences()
        with self.lock:
            for client in self.overlay_clients:
                client.put({"type": "overlay_glass", "value": value, "preview": preview})

    @staticmethod
    def overlay_preferences(config):
        keys = ("overlay_style", "overlay_glass", "overlay_caption_motion", "original_font", "translation_font", "translation_font_ko", "original_weight",
                "original_line_height", "translation_line_height", "translation_gap", "sentence_gap")
        return {key: config[key] for key in keys if key in config}

    @staticmethod
    def share_message(msg):
        if msg["type"] in ("end", "state"):
            return {key: value for key, value in msg.items() if key not in ("folder", "recap_available")}
        return msg

    def overlay_message(self, msg):
        kind = msg["type"]
        if kind == "end":
            return {"type": "end"}
        if kind == "state":
            return {key: value for key, value in msg.items() if key != "title"}
        if kind not in ("en", "final", "merge", "translation", "zh", "partial", "discard", "end", "appearance"):
            return None
        if not self.overlay_translation_only:
            return msg
        if kind in ("en", "final", "merge"):
            return {**msg, "en": ""}
        if kind == "partial":
            return {**msg, "text": ""}
        if kind in ("translation", "zh") and self.state.source == "en":
            key = "translation" if "translation" in msg else "zh"
            # The original also appears in English term glosses and names inside translations.
            text = re.sub(r"[（(][^()（）]*[A-Za-z][^()（）]*[）)]", "", msg[key])
            if msg.get("target") not in OVERLAY_LATIN_TARGETS:
                text = re.sub(r"[A-Za-z]+(?:[.'’/-][A-Za-z]+)*\.?", "", text)
            text = re.sub(r" {2,}", " ", text).strip()
            return {**msg, key: text}
        return msg

    def overlay_snapshot(self):
        events = [m for msg in self.history if (m := self.overlay_message(msg)) is not None]
        events.append(self.overlay_message({"type": "partial", "text": self.partial}))
        return {"type": "overlay_snapshot", "translation_only": self.overlay_translation_only, "events": events}

    def overlay_active(self):
        # Reading flags only: state.publish may call us while holding the session lock.
        state = self.state
        return not (self.overlay_stopped.is_set() or self.finished.is_set()
                    or state.ending or state.ended or (state.stop is not None and state.stop.is_set()))

    @staticmethod
    def overlay_executable():
        return Path(__file__).resolve().parent / "overlay/实时字幕.app/Contents/MacOS/LiveTransOverlay"

    def overlay_pids(self):
        child = self.overlay_process
        return [child.pid] if child is not None and child.poll() is None else []

    def overlay_processes(self):
        """Find duplicates of this session and orphaned pre-0.4.3 processes of this installation."""
        out = subprocess.run(["/bin/ps", "-axww", "-o", "pid=,command="], capture_output=True, text=True)
        executable = str(self.overlay_executable())
        for line in out.stdout.splitlines():
            pid, _, command = line.strip().partition(" ")
            if not pid.isdigit() or not (command == executable or command.startswith(executable + " ")):
                continue
            args = command[len(executable):].split()
            if "--qa" in args or "--smoke-ui" in args or "--probe" in args:
                continue
            if "--session-id" in args:
                index = args.index("--session-id") + 1
                if args[index:index + 1] == [self.overlay_session]:
                    yield int(pid)
                continue
            # Older overlays did not identify the class except by their owner PID.
            owner = next(iter(args[args.index("--owner-pid") + 1:]), "") if "--owner-pid" in args else ""
            if not owner or owner == str(os.getpid()):
                yield int(pid)
            elif owner.isdigit() and int(owner) > 0:
                try:
                    os.kill(int(owner), 0)
                except ProcessLookupError:
                    yield int(pid)
                except PermissionError:
                    pass

    def report_overlay_lock(self, locked):
        if not isinstance(locked, bool):
            raise ValueError("invalid_request")
        with self.overlay_lock_changed:
            if locked != self.overlay_locked:
                self.overlay_locked = locked
                self.overlay_lock_revision += 1
                self.overlay_lock_changed.notify_all()
            return {"locked": locked}

    def publish_overlay_action(self, action, **fields):
        with self.lock:
            self.overlay_action_serial += 1
            event = {"type": "overlay_action", "action": action, "serial": self.overlay_action_serial, **fields}
            self.overlay_actions.append(event)
            for client in self.overlay_clients:
                client.put(event)

    def jump(self, caption_id):
        with self.lock:
            caption_id = resolve_sentence_id(caption_id, self.caption_aliases)
            if caption_id not in self.latest_captions:
                raise ValueError("invalid_request")
        if self.overlay_active():
            self.open_overlay()
            self.publish_overlay_action("jump", id=caption_id)

    def control_overlay(self, action):
        # "passthrough" toggles the lock (v0.4.0 name); "lock"/"unlock" set it explicitly (v0.4.4).
        if action not in ("reset_window", "passthrough", "lock", "unlock", "bilingual", "english_only"):
            raise ValueError("invalid_request")
        with self.overlay_lock:
            if not self.overlay_active() or not self.overlay_pids():
                raise ValueError("overlay_missing")
            self.publish_overlay_action(action)
        return {"running": True}

    def _terminate_overlay(self):
        child = self.overlay_process
        pids = set(self.overlay_processes()) | set(self.overlay_pids())
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        if child is not None:
            try:
                child.wait(timeout=0.75)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=1)
        # Recheck identity after waiting so a recycled PID can't be killed.
        for pid in pids.intersection(self.overlay_processes()) if pids else ():
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.overlay_process = None

    def close_overlay(self):
        with self.overlay_lock:
            self._terminate_overlay()
        return {"running": False, "message_key": "overlay_closed"}

    def stop_overlay(self):
        with self.overlay_lock:
            if not self.overlay_stopped.is_set():
                self.overlay_stopped.set()
                self._terminate_overlay()

    def open_overlay(self):
        with self.overlay_lock:
            if not self.overlay_active():
                raise ValueError("ended")
            if self.overlay_pids():
                return {"already_running": True, "running": True, "message_key": "overlay_running"}
            executable = self.overlay_executable()
            if not executable.is_file():
                raise ValueError("overlay_missing")
            self._terminate_overlay()
            with self.lock:
                self.overlay_actions.clear()
            argv = [str(executable), "--port", str(self.port), "--owner-pid", str(os.getpid()),
                    "--session-id", self.overlay_session, "--ui-lang", self.state.ui_lang]
            if self.overlay_host_pid:
                argv += ["--host-pid", str(self.overlay_host_pid)]
            self.overlay_process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                    stderr=subprocess.DEVNULL, start_new_session=True)
        return {"already_running": False, "running": True, "message_key": "overlay_opened"}

    def snapshot(self, shared=False):
        state = self.state.snapshot()
        if not shared:
            state["recap_available"] = self.recap_available
        return state

    def publish_state(self, message):
        self.push({**message, "recap_available": self.recap_available})

    def bind_state(self, state):
        self.state = state
        state.publish = self.publish_state
        self.publish_state({"type":"state", **state.snapshot()})
        archive = state.archive
        if archive is not None:
            for row in archive.entries().values():
                key = live_id(row["id"], archive.run)
                self.push({"type": "en", "id": key, "stamp": row["stamp"], "en": row["en"], "local_only": True})
                if row.get("translation"):
                    self.push({"type": "translation", "id": key, "translation": row["translation"],
                               "target": row["target"], "local_only": True})

    def enable_summary(self, path, key, diag):
        self.summary_info = (path, key, diag)
        try:
            estimate = estimate_summary(path)
        except Exception:
            estimate = None
        self.summary_estimate = estimate
        self.push({"type":"summary", "available":bool(key), "key":"" if key else "summary_no_key", "estimate":estimate})
        def watch_close():
            while not self.finished.wait(2):
                if self.last_heartbeat is not None and time.monotonic()-self.last_heartbeat > 45 and not self.summary_busy:
                    self.finished.set()
        threading.Thread(target=watch_close, daemon=True).start()

    def request_summary(self):
        with self.summary_lock:
            if not self.state.ended or not self.summary_info: raise ValueError("not_ended")
            path, key, diag = self.summary_info
            if not key: raise ValueError("summary_no_key")
            if self.summary_busy: raise ValueError("summary_busy")
            if self.summary_done: raise ValueError("summary_already")
            self.summary_busy = True
            target = self.state.target
        estimate = getattr(self, "summary_estimate", None)
        self.push({"type":"summary", "available":True, "busy":True, "key":"summary_busy", "estimate":estimate})
        def run():
            try:
                output, used = summarize(path, target, key, diag, source=self.state.source)
                self.summary_done = True
                self.push({"type":"summary", "available":True, "done":True, "key":"summary_done_cost",
                           "values":{"path":output.name, "input":used["input_tokens"], "output":used["output_tokens"], "cost":used["cost"]}})
            except Exception as exc:
                diag(f"总结失败：{type(exc).__name__}: {redact_key(str(exc), key)}")
                self.push({"type":"summary", "available":True, "key":"summary_failed", "estimate":estimate})
            finally:
                self.summary_busy = False
        threading.Thread(target=run, daemon=True).start()

    def push(self, msg: dict, keep: bool = True):
        kind = msg.get("type")
        closing = kind == "end" or (kind == "state" and (msg.get("ended") or msg.get("ending")))
        if closing:
            with self.lock:
                if self.share_url:
                    # Invalidate the published link before waiting for either child to exit.
                    self.share_token = secrets.token_urlsafe(12)
                    self.share_url = ""
            self.stop_overlay()
        with self.lock:
            if kind == "share":
                if self.state.ending or self.state.ended:
                    return
                self.share_url = msg["url"]
            elif kind == "partial":
                self.partial = msg.get("text", "")
            elif kind == "final":
                # History and the live-line snapshot change in the same transaction.
                self.partial = ""
                self.pending.add(msg["id"])
            elif kind in ("en", "discard"):
                self.pending.discard(msg["id"])
            elif kind == "merge":
                self.pending.discard(msg["removed"])
            messages = [msg]
            if kind == "end":
                self.partial = ""
                messages = [{"type": "discard", "id": key} for key in sorted(self.pending)] + messages
                self.pending.clear()
            for message in messages:
                caption_id = message.get("id")
                event = message["type"]
                if event in ("en", "final", "merge"):
                    if event == "merge":
                        self.latest_captions.pop(message["removed"], None)
                        self.caption_aliases[message["removed"]] = caption_id
                    _, translated = self.latest_captions.get(caption_id, ("", ""))
                    self.latest_captions[caption_id] = (message["en"], "" if event == "merge" else translated)
                elif event in ("translation", "zh") and caption_id in self.latest_captions:
                    original, _ = self.latest_captions[caption_id]
                    self.latest_captions[caption_id] = (original, message.get("translation", message.get("zh", "")))
                elif event == "discard":
                    self.latest_captions.pop(caption_id, None)
                if keep:
                    self.history.append(message)
                for q in self.clients:
                    q.put(message)
                if self.overlay_clients:
                    overlay_message = self.overlay_message(message)
                    if overlay_message is not None:
                        for q in self.overlay_clients:
                            q.put(overlay_message)

    def final(self, key: str, stamp: str, english: str):
        self.push({"type": "final", "id": key, "stamp": stamp, "en": english})

    def discard(self, key: str):
        self.push({"type": "discard", "id": key})

    def en(self, key: str, stamp: str, english: str):
        self.push({"type": "en", "id": key, "stamp": stamp, "en": english})

    def merge(self, key: str, removed: str, stamp: str, english: str, target: str):
        self.push({"type": "merge", "id": key, "removed": removed, "stamp": stamp, "en": english, "target": target})

    def translation(self, key: str, text: str, target: str | None = None):
        self.push({"type": "translation", "id": key, "translation": text, "target": target})

    def end(self):
        archive = self.state.archive
        if archive is None:
            self.push({"type": "end", "sentences": 0, "words": 0})
            return
        with archive.lock:
            entries = archive.entries()
        words = count_words(" ".join(item["en"] for item in entries.values()), self.state.source)
        self.push({"type": "end", "sentences": len(entries), "words": words, "folder": archive.path.parent.name})


REAPER = ('while kill -0 "$1" 2>/dev/null && kill -0 "$2" 2>/dev/null; do sleep 1; done; '
          'if ! kill -0 "$1" 2>/dev/null; then kill -TERM "$2" 2>/dev/null; sleep 3; kill -KILL "$2" 2>/dev/null; fi; exit 0')


def spawn_reaper(owner_pid: int, child_pid: int):
    """Detached watchdog: if the class process dies without cleaning up (SIGKILL, crash), stop the child within ~1 s."""
    return subprocess.Popen(["/bin/sh", "-c", REAPER, "livetrans-reaper", str(owner_pid), str(child_pid)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def stop_tunnel(proc):
    """Reap cloudflared even when it ignores the normal shutdown signal."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2)


def start_tunnel(port: int, log_path, token: str, register=None, stop=None, timeout: float = 40.0):
    """开 Cloudflare 临时隧道（不用账号），返回 (进程, 朋友观看网址)。校园网拦 UDP，所以强制 http2。
    Runs in a background thread: register(proc) is called as soon as cloudflared exists so the class can always stop it."""
    import re
    import shutil
    exe = shutil.which("cloudflared") or str(Path.home() / ".local/bin/cloudflared")
    if not os.access(exe, os.X_OK):
        print(tr("share_unavailable"), file=__import__("sys").stderr, flush=True)
        return None, None
    with open(log_path, "w") as log:
        proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--protocol", "http2",
                                 "--url", f"http://127.0.0.1:{port}"], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    if register is not None and not register(proc):
        stop_tunnel(proc)
        return None, None
    spawn_reaper(os.getpid(), proc.pid)
    stopped = (lambda: stop is not None and stop.is_set())
    deadline = time.time() + timeout
    url = None
    while time.time() < deadline and proc.poll() is None and not stopped():
        text = open(log_path, encoding="utf-8", errors="ignore").read()
        m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", text)
        if m and "Registered tunnel connection" in text:
            url = m.group(0)
            # 等公网 DNS 生效；太早访问会被本机缓存成"域名不存在"。This wait no longer delays listening.
            end = time.time() + 10
            while time.time() < end and not stopped():
                time.sleep(0.25)
            break
        time.sleep(0.5)
    if url is None or stopped():
        return proc, None
    return proc, url + "/s/" + token + "/"
