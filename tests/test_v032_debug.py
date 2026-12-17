"""Appearance regressions on macOS. The WebKit runner has no window or persistent store."""
import http.client
import json
import os
from pathlib import Path
import queue
import re
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
import host
import session
import theme
import webview
from test_theme_contrast import contrast, mix, rgb


class AppearanceServices(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = folder / "config.json"
        self.enterContext(patch.dict(os.environ, {"LIVETRANS_CONFIG": str(self.config)}))
        session.save_config({"ui_lang": "en"})
        self.view = webview.WebView(port=0)
        self.addCleanup(self.view.server.server_close)
        self.addCleanup(self.view.server.shutdown)
        self.addCleanup(self.view.finished.set)
        self.port = self.view.server.server_port

    def test_tunnel_appearance_is_forbidden(self):
        headers = {"Host": "class.trycloudflare.com", "Cf-Connecting-Ip": "192.0.2.1"}
        local = host.Host(self.config.parent)
        server = host.ThreadingHTTPServer(("127.0.0.1", 0), host.make_handler(local))
        local.port = server.server_port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        prefix = "/s/" + self.view.share_token

        def status(port, method, path):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                body = json.dumps({"appearance": "light"}) if method == "POST" else None
                conn.request(method, path, body, {**headers, "Content-Type": "application/json"})
                return conn.getresponse().status
            finally:
                conn.close()

        self.assertEqual(status(self.port, "GET", prefix + "/poll"), 200)
        self.assertEqual(status(self.port, "GET", "/s/unknown/poll"), 404)
        for port, base in ((local.port, ""), (self.port, ""), (self.port, prefix)):
            for method in ("POST", "GET"):
                with self.subTest(port=port, base=base, method=method):
                    self.assertEqual(status(port, method, base + "/api/appearance"), 403)
            self.assertEqual(status(port, "POST", base + "/api/config"), 403)
        self.assertEqual(session.load_config(), {"ui_lang": "en"})

    def test_watcher_recovers_from_malformed_legacy_source(self):
        events = queue.Queue()
        with self.view.lock:
            self.view.clients.append(events)
        for source in ([], {}):
            with self.subTest(source=source):
                session.atomic_write(self.config, json.dumps({"source": source, "accent": "rose"}))
                self.assertEqual(events.get(timeout=2)["appearance"]["accent"], "rose")
                session.save_config({"accent": "sage"})
                self.assertEqual(events.get(timeout=2)["appearance"]["accent"], "sage")

    def test_system_change_reaches_overlay_stream_and_share_poll(self):
        events = queue.Queue()
        with self.view.lock:
            self.view.clients.append(events)
        with patch.object(theme, "system_mode", return_value="light") as read_mode:
            session.save_config({"appearance": "system", "text_color": "blush"})
            for mode in ("light", "dark", "light"):
                read_mode.return_value = mode
                event = events.get(timeout=2)
                self.assertEqual(event["appearance"], dict(theme.DEFAULTS, appearance="system",
                                                           mode=mode, text_color="blush"))
                conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
                try:
                    conn.request("GET", "/s/" + self.view.share_token + "/poll",
                                 headers={"Host": "class.trycloudflare.com", "Cf-Connecting-Ip": "192.0.2.1"})
                    self.assertEqual(json.load(conn.getresponse())["appearance"], event["appearance"])
                finally:
                    conn.close()


class NativeOverlayAppearance(unittest.TestCase):
    def test_first_frame_uses_saved_appearance_without_transport(self):
        # Link the real app delegate as a library so its canvas can be inspected before
        # the first turn of the main run loop (no network callbacks or visible panel).
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "theme.json").write_bytes((SRC / "theme.json").read_bytes())
            lib = root / "libCaptions.dylib"
            sources = ["native/overlay/Overlay.swift", "native/overlay/CaptionMotion.swift", "native/overlay/Verification.swift", "native/overlay/Transport.swift",
                       "src/I18n.swift", "src/Theme.swift", "src/StudyPanels.swift"]
            subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-emit-library", "-emit-module",
                            "-enable-testing", "-module-name", "Captions", "-emit-module-path",
                            root / "Captions.swiftmodule", *(ROOT / name for name in sources), "-o", lib],
                           check=True, timeout=90)
            driver = root / "main.swift"
            driver.write_text("""
import AppKit
@testable import Captions
let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
if let mode = ProcessInfo.processInfo.environment["FIXTURE_SYSTEM_MODE"] {
    app.appearance = NSAppearance(named: mode == "dark" ? .darkAqua : .aqua)
}
let owner = OverlayController(Options())
owner.applicationDidFinishLaunching(Notification(name: NSApplication.didFinishLaunchingNotification))
print([owner.canvas.appearanceMode, owner.canvas.textChoice, String(Double(owner.panel.alphaValue))].joined(separator: " "))
precondition(owner.panel.alphaValue == 0)
owner.mode = 0
owner.connected = true
owner.handle(["type": "en", "id": "one", "en": "PRIVATE ORIGINAL"])
owner.handle(["type": "partial", "text": "PRIVATE PARTIAL"])
owner.handle(["type": "translation", "id": "one", "target": "yue-HK",
              "translation": "心血管病(cardiovascular disease) NHS"])
owner.canvas.render(animated: false)
precondition(owner.canvas.live.stringValue == "PRIVATE PARTIAL")
precondition(owner.canvas.rows["one"]?.en.stringValue == "PRIVATE ORIGINAL")
owner.handle(["type": "overlay_snapshot", "translation_only": true, "events": [
  ["type": "en", "id": "one", "en": "PRIVATE ORIGINAL"],
  ["type": "partial", "text": "PRIVATE PARTIAL"],
  ["type": "translation", "id": "one", "target": "yue-HK",
   "translation": "心血管病(cardiovascular disease) NHS"],
  ["type": "en", "id": "two", "en": "PRIVATE PENDING"]
] as [[String: Any]]])
precondition(owner.canvas.live.isHidden && owner.canvas.live.stringValue.isEmpty)
precondition(owner.canvas.rows["one"]?.en.stringValue == "")
precondition(owner.canvas.rows["one"]?.zh.stringValue == "心血管病")
precondition(owner.canvas.rows["two"]?.zh.stringValue == "…")
owner.handle(["type": "overlay_snapshot", "translation_only": false, "events": [
  ["type": "en", "id": "one", "en": "PRIVATE ORIGINAL"],
  ["type": "partial", "text": "PRIVATE PARTIAL"]
] as [[String: Any]]])
precondition(owner.canvas.rows["one"]?.en.stringValue == "PRIVATE ORIGINAL")
precondition(owner.canvas.live.stringValue == "PRIVATE PARTIAL")
owner.panel.orderOut(nil)
owner.transport.stop()
""")
            binary = root / "first-frame"
            subprocess.run(["xcrun", "swiftc", driver, "-I", root, "-L", root, "-lCaptions",
                            "-o", binary], check=True, timeout=90)
            config = root / "config.json"
            env = dict(os.environ, LIVETRANS_CONFIG=str(config), LIVETRANS_I18N=str(SRC / "i18n.json"))
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                for values, system, expected in (({"appearance": "light", "text_color": "blush"}, "dark", "light blush"),
                                                 ({"appearance": "system"}, "light", "light snow"),
                                                 ({"appearance": "system"}, "dark", "dark snow"),
                                                 ({"appearance": [], "text_color": {}}, "light", "dark snow"),
                                                 ({}, "light", "dark snow")):
                    config.write_text(json.dumps(values))
                    output = subprocess.check_output([binary, "--probe", "3", "--port", str(sock.getsockname()[1])],
                                                     env={**env, "FIXTURE_SYSTEM_MODE": system}, timeout=8, text=True)
                    self.assertIn(expected + " 0.0", output.splitlines())


RUNNER = r'''
import AppKit
import WebKit

final class Result: NSObject, WKScriptMessageHandler {
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        print(message.body as! String)
        exit(0)
    }
}
let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
config.userContentController.add(Result(), name: "result")
let web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1024, height: 768), configuration: config)
let html = String(decoding: FileHandle.standardInput.readDataToEndOfFile(), as: UTF8.self)
web.loadHTMLString(html, baseURL: nil)
app.run()
'''


class AppearancePages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        folder = Path(temp.name)
        swift = folder / "main.swift"
        swift.write_text(RUNNER)
        cls.runner = folder / "webkit-test"
        subprocess.run(["xcrun", "swiftc", str(swift), "-o", str(cls.runner)], check=True, timeout=90)

    def home(self, **chosen):
        config = {"source": "en", "target": "zh-Hans", "targets": {}, **session.FONT_DEFAULTS}
        return host.render_page("en", {"config": config, "appearance": theme.resolve_appearance(chosen),
                                       "audio": {"supported": False}}).decode()

    def page_test(self, page, script):
        # Stop background polling. Individual tests drive the actual event handlers and
        # choose the completion order at their network boundary.
        stub = """<script>
        window.fetch=async()=>({ok:true,json:async()=>({})});
        window.setInterval=window.setTimeout=()=>0;
        </script>"""
        report = """<script>(async()=>{
        try {const value=await (async()=>{SCRIPT})();window.webkit.messageHandlers.result.postMessage(JSON.stringify({value}))}
        catch(e){window.webkit.messageHandlers.result.postMessage(JSON.stringify({error:String(e)}))}
        })()</script>""".replace("SCRIPT", script)
        page = page.replace("<script>", stub + "<script>", 1).replace("</body>", report + "</body>")
        proc = subprocess.run([self.runner], input=page, text=True, capture_output=True, timeout=15, check=True)
        result = json.loads(proc.stdout)
        self.assertNotIn("error", result)
        return result["value"]

    def test_empty_and_undated_duration_groups(self):
        result = self.page_test(self.home(), """
            const rows=[{name:'old',title:'Lab',duration:0,timestamp:1},
                        {name:'new',title:'Lab',duration:10,timestamp:2}];
            return [groupRecords([],'date','ascending').length,
                    groupRecords(sortRecords(rows,'duration','descending','en'),'course','ascending')
                       .map(([title,rows])=>[title,rows.map(r=>r.name)]),showDuration(null)];
        """)
        self.assertEqual(result, [0, [["Lab", ["new", "old"]]], "0:00"])

    def test_custom_color_contrast_black_white_and_equal(self):
        result = self.page_test(self.home(), """
            return [contrastRatio('#000000','rgb(255, 255, 255)'),
                    contrastRatio('color(srgb 0.5 0.5 0.5)','#808080'),
                    contrastRatio('#c08030','#c08030')];
        """)
        self.assertEqual(result[0], 21)
        self.assertAlmostEqual(result[1], 1, delta=.01)
        self.assertEqual(result[2], 1)

    def test_shared_classroom_uses_web_toolbar(self):
        page = webview.page_for("en", {"target": "zh-Hans"}, prefix="/s/demo")
        result = self.page_test(page, """
            const bar=$('bar'), initial=size;
            $('up').click();$('zhbtn').click();
            return [getComputedStyle(bar).display!=='none', $('active-actions').hidden,
                    $('homebtn').hidden, size-initial, document.body.classList.contains('translations-off')];
        """)
        self.assertEqual(result, [True, True, True, 4, True])

    def test_font_download_failure_keeps_selection_and_allows_retry(self):
        page = self.home()
        result = self.page_test(page, """
            await fontDetection;
            const id='songti_sc',initial=B.config.translation_font;
            LT.fontState([],{});LT.fontProgress(id,'failed',0);
            const button=document.querySelector('[data-value="songti_sc"]');
            const failure=button.textContent.includes(t('font_download_failed'));
            button.click();
            return [failure,B.config.translation_font===initial,fontDownloads.get(id).status];
        """)
        self.assertEqual(result, [True, True, "progress"])

    def test_classroom_replaces_a_single_row_after_merge(self):
        state = session.SessionState("QA", "yue-HK", save_preferences=False).snapshot()
        page = webview.page_for("en", state, prefix="/s/demo")
        result = self.page_test(page, """
            handle({type:'final',id:'a',en:'The shop closes.',stamp:'12:00:00'});
            const first=lines.get('a');
            handle({type:'translation',id:'a',target:'yue-HK',translation:'過期譯文'});
            handle({type:'final',id:'b',en:'after six.',stamp:'12:00:01'});
            handle({type:'merge',id:'a',removed:'b',target:'yue-HK',en:'The shop closes after six.'});
            const pending=first.querySelector('.translation').textContent;
            handle({type:'translation',id:'a',target:'yue-HK',translation:'間舖六點後閂門。'});
            return [lines.size,lines.get('a')===first,first.querySelector('.en').textContent,pending,
                    first.querySelector('.translation').textContent];
        """)
        self.assertEqual(result, [1, True, "The shop closes after six.", "…", "間舖六點後閂門。"])

    def test_out_of_order_appearance_reads(self):
        result = self.page_test(self.home(), """
            const reads=[];
            api=()=>new Promise(resolve=>reads.push(resolve));
            const first=syncAppearance(), second=syncAppearance();
            reads[1]({appearance:{...savedTheme,accent:'rose'}});await second;
            reads[0]({appearance:{...savedTheme,accent:'amber'}});await first;
            return [currentAppearance().accent,$('swatch-accent').textContent];
        """)
        self.assertEqual(result, ["rose", host.CATALOG["strings"]["en"]["appearance_accent_rose"]])

    def test_language_race_preserves_latest_light_swatch_name(self):
        catalog = {lang: host.CATALOG["strings"][lang] for lang in ("fr", "es")}
        result = self.page_test(self.home(appearance="light"), """
            const catalog=CATALOG;
            let release,started,persisted='en';
            const waiting=new Promise(resolve=>started=resolve);
            api=async(path,body)=>{
              if(body){persisted=body.ui_lang;return {}}
              const lang=path.split('=')[1];
              if(lang==='fr'){started();await new Promise(resolve=>release=resolve)}
              return {strings:catalog[lang]};
            };
            const first=setUi('fr');await waiting;
            const second=setUi('es');await second;release();await first;
            return [UI_LANG,persisted,$('swatch-text_color').textContent];
        """.replace("CATALOG", json.dumps(catalog)))
        self.assertEqual(result, ["es", "es", catalog["es"]["appearance_text_color_snow_light"]])

    def test_rapid_choices_survive_language_change_during_save(self):
        strings = host.CATALOG["strings"]["fr"]
        result = self.page_test(self.home(), """
            let disk={...savedTheme}, release, started;
            const firstWrite=new Promise(resolve=>started=resolve);
            api=async(path,body)=>{
              if(path.startsWith('/i18n'))return {strings:STRINGS};
              if(body.ui_lang)return {};
              if(body.appearance){started();await new Promise(resolve=>release=resolve)}
              Object.assign(disk,body);disk.mode=disk.appearance;
              return {appearance:{...disk}};
            };
            function pick(key,value){
              document.querySelector('[data-theme-choice="'+key+'"][data-value="'+value+'"]').click();
            }
            pick('appearance','light');await firstWrite;
            pick('accent','sakura');pick('accent','rose');pick('text_color','blush');
            await setUi('fr');
            const pending=$('swatch-text_color').textContent;
            release();await appearanceWrites;
            return [pending,$('swatch-text_color').textContent,currentAppearance(),disk];
        """.replace("STRINGS", json.dumps(strings)))
        expected = theme.resolve_appearance({"appearance": "light", "accent": "rose", "text_color": "blush"})
        self.assertEqual(result, [strings["appearance_text_color_blush_light"]]*2 + [expected]*2)

    def test_default_hover_matches_legacy_on_both_pages(self):
        classroom = webview.page_for("en", {"target": "zh-Hans"})
        for page, button in ((self.home(), "#openlicense"), (classroom, "#pausebtn")):
            with self.subTest(button=button):
                color = self.page_test(page, """
                    // Give the real hover rules an equivalent, controllable pseudo-state.
                    for(const rule of document.styleSheets[0].cssRules){
                      if(rule.selectorText?.includes(':hover'))
                        rule.selectorText=rule.selectorText.replaceAll(':hover','.hovered');
                    }
                    const button=document.querySelector(BUTTON);
                    button.classList.add('hovered');
                    return getComputedStyle(button).borderTopColor;
                """.replace("BUTTON", json.dumps(button)))
                self.assertEqual(color, "rgb(154, 163, 178)")

    def test_light_idle_toolbar_text_contrast(self):
        page = webview.page_for("en", {"target": "zh-Hans"},
                                appearance=theme.resolve_appearance({"appearance": "light", "accent": "rose"}))
        values = self.page_test(page, """
            document.body.classList.add('idle');
            const bar=document.querySelector('#bar');
            bar.style.transition='none';
            const style=getComputedStyle(document.querySelector('#zhbtn'));
            return [style.color,style.backgroundColor,getComputedStyle(bar).opacity,
                    getComputedStyle(document.body).backgroundColor];
        """)
        def channels(css):
            return tuple(int(n)/255 for n in css.removeprefix("rgb(").removesuffix(")").split(","))
        fg, bg, alpha, under = values
        actual = contrast(mix(channels(fg), channels(under), float(alpha)),
                          mix(channels(bg), channels(under), float(alpha)))
        self.assertGreaterEqual(actual, 4.5, values)

    def test_default_selection_and_scrollbar_use_webkit_defaults(self):
        for page in (self.home(), webview.page_for("en", {"target": "zh-Hans"})):
            result = self.page_test(page, """
                const frame=document.createElement('iframe');
                document.body.appendChild(frame);
                const ref=frame.contentDocument;
                ref.body.style.color=getComputedStyle(document.body).color;
                ref.documentElement.style.colorScheme='dark';
                function colors(w,b){
                  const selected=w.getComputedStyle(b,'::selection');
                  return [selected.color,selected.backgroundColor,w.getComputedStyle(b).scrollbarColor];
                }
                return [colors(window,document.body),colors(frame.contentWindow,ref.body)];
            """)
            self.assertEqual(*result)

    def test_published_minimum_translation_contrast(self):
        changes = (ROOT / "CHANGELOG.md").read_text().split("## [v0.3.1")[0]
        claim = re.search(r"所有主题色的译文[^。\n]*?(\d+(?:\.\d+)?):1", changes)
        self.assertIsNotNone(claim, "Missing v0.3.2 minimum contrast claim")
        background = rgb(theme.PALETTE["neutral"]["light"]["bg"])
        for name, values in theme.PALETTE["accent"].items():
            with self.subTest(accent=name):
                self.assertGreaterEqual(contrast(rgb(values["light"][1]), background), float(claim[1]))

    def test_live_labels_ink_and_swatch(self):
        for lang, strings in host.CATALOG["strings"].items():
            result = self.page_test(self.home(), """
                T=STRINGS;renderUi();
                let chosen={...savedTheme,text_color:'blush'};
                const swatch=document.querySelector('[data-theme-choice="accent"][data-value="rose"] i');
                const text=document.querySelector('[data-theme-choice="text_color"][data-value="blush"]');
                const rows=[];
                for(const mode of ['light','dark']){
                  renderAppearance({...chosen,mode,appearance:mode,accent:'rose'});
                  rows.push([$('swatch-text_color').textContent,text.title,text.getAttribute('aria-label'),
                             getComputedStyle(swatch).backgroundColor,getComputedStyle($('engine-chip')).color]);
                }
                return rows;
            """.replace("STRINGS", json.dumps(strings)))
            for row, mode in zip(result, ("light", "dark")):
                label = strings["appearance_text_color_blush" + ("_light" if mode == "light" else "")]
                self.assertEqual(row[:3], [label]*3, lang)
                palette = theme.PALETTE["accent"]["rose"][mode]
                colors = (palette[3], palette[2]) if len(palette) == 4 else (palette[0], palette[0])
                for css, expected in zip(row[3:], colors):
                    self.assertEqual(css, "rgb(%d, %d, %d)" % tuple(round(n*255) for n in rgb(expected)))

    def test_optional_ink_without_swatch_uses_base_for_chip(self):
        rose = theme.PALETTE["accent"]["rose"]
        base, translation, ink, _ = rose["light"]
        theme.theme_css.cache_clear()
        self.addCleanup(theme.theme_css.cache_clear)
        with patch.dict(rose, light=[base, translation, ink]):
            values = self.page_test(self.home(appearance="light", accent="rose"), """
                const root=getComputedStyle(document.documentElement);
                const chip=document.querySelector('[data-theme-choice="accent"][data-value="rose"]');
                return [root.getPropertyValue('--accent-ink').trim(),
                        getComputedStyle(chip).getPropertyValue('--swatch').trim()];
            """)
        self.assertEqual(values, [ink, base])

    def test_rendered_palette_matches_all_128_combinations(self):
        errors = self.page_test(self.home(), """
            const palette=PALETTE,ctx=document.createElement('canvas').getContext('2d');
            const title=document.createElement('button');title.className='record-title hovered';
            document.body.append(title);
            for(const rule of document.styleSheets[0].cssRules){
              if(rule.selectorText==='.record-title:hover')rule.selectorText='.record-title.hovered';
            }
            function pixels(css){
              ctx.fillStyle=css;ctx.fillRect(0,0,1,1);
              return [...ctx.getImageData(0,0,1,1).data].slice(0,3);
            }
            const errors=[];
            for(const mode of ['dark','light'])for(const [accent,colors] of Object.entries(palette.accent))
            for(const [text,fg] of Object.entries(palette.text))for(const translation of ['accent','text']){
              renderAppearance({appearance:mode,mode,accent,text_color:text,translation_color:translation});
              const [base,translated,ink=base,swatch=base]=colors[mode],bg=palette.neutral[mode].bg;
              const chip=document.querySelector('[data-theme-choice="accent"][data-value="'+accent+'"] i');
              const checks=[
                [getComputedStyle(document.body).color,fg[mode]],
                [getComputedStyle(document.body).backgroundColor,bg],
                [getComputedStyle(chip).backgroundColor,swatch],
                [getComputedStyle(document.querySelector('.feat .ico')).color,ink],
                [getComputedStyle($('engine-chip')).color,ink],
                [getComputedStyle(title).textDecorationColor,ink],
                [getComputedStyle($('preview-translation')).color,translation==='accent'?translated:
                      'color-mix(in srgb,'+fg[mode]+' WEIGHT%,'+bg+')']
              ];
              for(const [actual,expected] of checks)if(String(pixels(actual))!==String(pixels(expected)))
                errors.push([mode,accent,text,translation,actual,expected]);
            }
            return errors;
        """.replace("PALETTE", json.dumps(theme.PALETTE)).replace("WEIGHT", str(theme.TRANSLATION_TEXT_WEIGHT)))
        self.assertEqual(errors, [])


