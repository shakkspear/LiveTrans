"""Regression tests for the v0.4.0 phase-one web pages and settings."""
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import host
import session
import theme
import webview
import test_v032_debug


class PhaseOneServices(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.folder / "config.json"
        self.archive = self.folder / "Lecture Notes"
        session.save_config({"archive_dir": str(self.archive), "ui_lang": "zh-Hans"}, self.config)
        self.enterContext(patch.dict(os.environ, {"LIVETRANS_CONFIG": str(self.config)}))
        self.host = host.Host(self.folder)

    def request(self, server, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            conn.request("POST" if body is not None else "GET", path,
                         None if body is None else json.dumps(body),
                         {"Content-Type": "application/json", **(headers or {})})
            response = conn.getresponse()
            return response.status, json.load(response)
        finally:
            conn.close()

    def start_host(self):
        server = host.ThreadingHTTPServer(("127.0.0.1", 0), host.make_handler(self.host))
        self.host.port = server.server_port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def test_prompt_uses_config_absolute_path_live_target_and_source(self):
        # Older configurations could contain a home-relative path.
        configured = "~/Lecture Notes"
        session.save_config({"archive_dir": configured})
        server = self.start_host()
        data = {"title": "法学 / Case 7", "source": "ja", "target": "zh-Hant-TW"}
        status, result = self.request(server, "/api/glossary/prompt?" + urlencode(data))
        self.assertEqual(status, 200)
        expected = (Path(configured).expanduser() / "术语表" / "法学 _ Case 7.txt").resolve()
        self.assertTrue(expected.is_absolute())
        self.assertIn("「法学 / Case 7」", result["prompt"])
        self.assertIn("日文 | zh-Hant-TW=繁體中文・台灣译法", result["prompt"])
        self.assertIn(str(expected), result["prompt"])
        self.assertEqual(result["path"], str(expected))
        self.assertNotIn(str(expected), result["before"])
        self.assertNotIn("药名", result["prompt"])
        with patch.object(host.subprocess, "run") as pbcopy:
            self.assertEqual(self.request(server, "/api/glossary/copy", data)[0], 200)
        pbcopy.assert_called_once_with(["/usr/bin/pbcopy"], input=result["prompt"].encode("utf-8"),
                                       check=True, timeout=3)

    def test_native_panel_resume_subtitle_uses_legacy_record_start(self):
        now = datetime.now().astimezone().replace(hour=9, minute=15, second=0, microsecond=0)
        title = "Same title"
        session.save_config({"title": title})
        self.archive.mkdir()
        (self.archive / f"{now:%Y-%m-%d_%H%M}_Same title.md").write_text(f"# {title}\n", encoding="utf-8")
        with patch.object(self.host, "has_key", return_value=False):
            status, payload = self.request(self.start_host(), "/api/native-status")
        self.assertEqual(status, 200)
        self.assertTrue(payload["can_resume"])
        self.assertFalse(payload["claude"])
        self.assertEqual(payload["previous"], {"title": title, "started_at": now.timestamp()})

    def test_summary_rejects_locked_record_before_key_lookup(self):
        journal = session.Journal(self.archive, "Same title", "mock", datetime.now(timezone.utc), ui_lang="en")
        self.addCleanup(journal.close)
        server = self.start_host()
        with patch.object(self.host, "session_status",
                          return_value={"record": str(journal.path.resolve()), "url": "http://127.0.0.1:8123/"}):
            status, payload = self.request(server, "/api/records")
        self.assertEqual(status, 200)
        self.assertTrue(payload["records"][0]["recording"])
        self.assertEqual(payload["records"][0]["url"], "http://127.0.0.1:8123/")
        with patch.object(self.host, "has_key", side_effect=AssertionError("unexpected credential lookup")):
            self.assertEqual(self.request(server, "/api/summarize", {"name": journal.path.name}),
                             (400, {"ok": False, "error_key": "not_ended", "detail": ""}))
        journal.finish()
        journal.close()
        self.assertFalse(self.host.records()[0]["recording"])

    def test_records_searches_old_markdown_and_measures_recorded_runs(self):
        self.archive.mkdir()
        old = self.archive / "2025-05-01_1450_Old.md"
        old.write_text("# Public health\n\n**[14:50:01]** Risk and resilience\n抗逆力\n\n"
                       "**[14:52:02]** Another sentence\n另一句\n", encoding="utf-8")
        result = self.host.records(" RESILIENCE ")
        self.assertEqual([entry["name"] for entry in result], [old.name])
        self.assertEqual(result[0]["duration"], 121)
        source = [
            {"type": kind, "at": f"2025-05-01T{clock}+00:00"}
            for kind, clock in (("session", "10:00:00"), ("finish", "10:01:00"),
                                ("resume", "12:00:00"), ("finish", "12:03:00"))
        ]
        self.assertEqual(host.recorded_duration(source, False), 240)

    def test_legacy_config_defaults_and_config_save(self):
        self.config.write_text('{"target":"zh-Hans","sidebar_width":null,"toolbar_blur":false}')
        server = self.start_host()
        with patch.object(self.host, "has_key", return_value=False):
            boot = self.host.boot()
        self.assertEqual(boot["config"]["sidebar_width"], 232)
        self.assertEqual(boot["config"]["toolbar_blur"], "standard")
        self.assertEqual(boot["config"]["overlay_style"], "flat")
        self.assertTrue(boot["config"]["menu_bar_keep_running"])
        self.assertEqual(boot["config"]["original_line_height"], 1.35)
        self.assertEqual(boot["config"]["translation_line_height"], 1.50)
        self.assertEqual(boot["config"]["sentence_gap"], 24)
        chosen = {"sidebar_width": 320, "records_sort": "duration", "records_group": "course",
                  "original_font": "georgia", "translation_line_height": 1.75, "menu_bar_timer": False,
                  "toolbar_material": "frosted", "translation_color": "custom", "translation_color_custom": "#6688AA"}
        status, saved = self.request(server, "/api/config", chosen)
        self.assertEqual(status, 200)
        self.assertEqual(saved["appearance"]["translation_color_custom"], "#6688aa")
        self.assertEqual(saved["display"]["original-font"], "Georgia, serif")
        self.assertEqual(saved["display"]["material"], "frosted")
        self.assertEqual(session.load_config()["records_group"], "course")
        for invalid in ({"sidebar_width": 321}, {"sentence_gap": 61}, {"accent_custom": "rgba(0,0,0,1)"}, {"overlay_style": []}):
            self.assertEqual(self.request(server, "/api/config", invalid)[0], 400)

    def test_ended_export_and_folder_stay_local(self):
        journal = session.Journal(self.archive, "Lifecycle", "mock", datetime.now(timezone.utc), ui_lang="en")
        self.addCleanup(journal.close)
        journal.sentence("en", 1, "It’s a well-known test.", end=3)
        journal.translated(1, "It’s a well-known test.", "测试。")
        view = webview.WebView(port=0)
        self.addCleanup(view.server.server_close)
        self.addCleanup(view.server.shutdown)
        self.addCleanup(view.finished.set)
        state = session.SessionState("Lifecycle", "zh-Hans", journal, save_preferences=False, ui_lang="en")
        view.bind_state(state)
        self.assertEqual(self.request(view.server, "/export-srt", {"mode": "bilingual"})[0], 400)
        journal.finish()
        journal.close()
        state.end()
        view.end()
        status, result = self.request(view.server, "/export-srt", {"mode": "bilingual"})
        self.assertEqual(status, 200)
        self.assertIn("It’s a well-known test.\n测试。", Path(result["path"]).read_text())
        _, local = self.request(view.server, "/poll")
        self.assertEqual(local["msgs"][-1], {"type": "end", "sentences": 1, "words": 4, "folder": self.archive.name})
        headers = {"Host": "class.trycloudflare.com", "Cf-Connecting-Ip": "192.0.2.1"}
        status, shared = self.request(view.server, "/s/" + view.share_token + "/poll", headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual(shared["msgs"][-1], {"type": "end", "sentences": 1, "words": 4})
        self.assertEqual(self.request(view.server, "/reveal", {}, headers)[0], 403)

    def test_installer_copies_fonts_and_web_assets(self):
        script = (ROOT / "安装.command").read_text()
        runtime = set(re.search(r"for name in ([^;]+); do", script).group(1).split())
        for name in ("fonts.json", "AppIcon.png", "host.css", "host.js", "classroom.css", "classroom.js"):
            with self.subTest(asset=name):
                self.assertIn(name, runtime)
                self.assertTrue((ROOT / "src" / name).is_file())


class PhaseOneWebKit(unittest.TestCase):
    setUpClass = classmethod(test_v032_debug.AppearancePages.setUpClass.__func__)
    page_test = test_v032_debug.AppearancePages.page_test
    home = test_v032_debug.AppearancePages.home

    def test_recording_row_has_return_action_and_no_summary(self):
        result = self.page_test(self.home(), """
            B.engine=true;
            records = [
              {name:'active.md',title:'Same course',timestamp:1763000000,sentences:3,duration:100,
               recording:true,url:'http://127.0.0.1:8771/',srt_available:true,summaries:2},
              {name:'finished.md',title:'Same course',timestamp:1762000000,sentences:8,duration:300,
               recording:false,srt_available:true,summaries:0}
            ];
            renderRecords();
            const active=$('reclist').querySelector('[data-record="active.md"]');
            const finished=$('reclist').querySelector('[data-record="finished.md"]');
            return [active.querySelector('.recording-tag')?.textContent,
                    [...active.querySelectorAll('.acts button')].map(b=>b.dataset.action),
                    active.querySelector('[data-action=return]').disabled,
                    !!finished.querySelector('[data-action=summarize]')];
        """)
        self.assertEqual(result, ["Recording", ["return"], False, True])

    def test_sidebar_clamps_and_restores_width_with_persistence(self):
        result = self.page_test(self.home(), """
            const writes=[];
            api=async(path,values)=>{writes.push(values);return {config:values}};
            const divider=$('sidebar-separator');
            persistSidebar(390);persistSidebar(70);
            divider.dispatchEvent(new MouseEvent('dblclick'));
            await configWrites;
            return [writes.map(value=>value.sidebar_width),divider.getAttribute('aria-valuenow'),
                    document.documentElement.style.getPropertyValue('--sidebar-width')];
        """)
        self.assertEqual(result, [[320, 180, 232], "232", "232px"])

    def test_modal_color_picker_and_glass_preview(self):
        result = self.page_test(self.home(), """
            show('settings-appearance');
            const trigger=document.querySelector('[data-theme-choice=accent][data-value=custom]');
            trigger.click();
            const modal=$('color-popover').matches(':modal');
            const controls=document.querySelector('[data-pref=toolbar_material]');
            const rect=controls.getBoundingClientRect();
            const inert=document.elementFromPoint(rect.x+4,rect.y+4)!==controls;
            $('color-popover').close();
            show('settings-overlay');
            const flatVisible=!$('opacity-row').hidden && $('frost-row').hidden;
            const motion=$('overlay-caption-motion'), motionDefault=motion.checked;
            const writes=[];
            api=async(path,values)=>{writes.push(values);return {config:values}};
            motion.click();await configWrites;
            B.config.overlay_style='glass';B.config.overlay_glass=100;renderSettings();
            return [modal,inert,flatVisible,!$('frost-row').hidden,$('opacity-row').hidden,
                    Number($('og').value),motionDefault,B.config.overlay_caption_motion,
                    writes.some(value=>Object.keys(value).length===1 && value.overlay_caption_motion===false)];
        """)
        self.assertEqual(result, [True, True, True, True, True, 100, True, False, True])

    def test_font_cancel_returns_row_to_download_state(self):
        result = self.page_test(self.home(), """
            show('settings-typography');
            LT.fontState(['sf_pro','pingfang_sc'],{songti_sc:46});
            const messages=[];native=message=>messages.push(message);
            const row=document.querySelector('[data-font-row=songti_sc]');
            const progress=row.querySelector('progress').value;
            row.querySelector('.font-cancel').click();
            LT.fontProgress('songti_sc','cancelled',0);
            const download=document.querySelector('[data-font-row=songti_sc] .font-download');
            return [progress,messages,!!download,!document.querySelector('.font-cancel')];
        """)
        self.assertEqual(result, [46, [{"type": "font_cancel", "id": "songti_sc"}], True, True])

    def test_sort_and_group_functions(self):
        result = self.page_test(self.home(), """
            const rows=[
              {name:'c',title:'Labs 10',timestamp:Date.UTC(2026,3,1,12)/1000,duration:3,sentences:5},
              {name:'a',title:'Labs 2',timestamp:Date.UTC(2026,3,2,12)/1000,duration:10,sentences:2},
              {name:'b',title:'Labs 2',timestamp:Date.UTC(2026,3,2,13)/1000,duration:6,sentences:7},
            ];
            const names=list=>list.map(r=>r.name).join('');
            const sorted=(by,order)=>sortRecords(rows,by,order,'en');
            return [names(sorted('time','descending')),names(sorted('title','ascending')),
                    names(sorted('duration','descending')),names(sorted('sentences','ascending')),
                    groupRecords(sorted('time','descending'),'date','ascending').map(([k,v])=>names(v)),
                    groupRecords(sorted('time','descending'),'course','ascending').map(([k,v])=>[k,names(v)]),
                    groupRecords(sorted('time','descending'),'none','ascending').map(([k,v])=>[k,names(v)]),
                    names(rows)];
        """)
        self.assertEqual(result, ["bac", "bac", "abc", "acb", ["c", "ba"],
                                  [["Labs 2", "ba"], ["Labs 10", "c"]], [["", "bac"]], "cab"])

    def test_color_typography_settings_preview_and_record_view_share_tokens(self):
        result = self.page_test(self.home(), """
            show('settings-typography');
            B.config.original_font='georgia';B.config.original_weight=700;
            B.config.original_line_height=1.65;B.config.translation_line_height=1.75;
            B.config.translation_gap=11;B.config.sentence_gap=32;renderSettings();
            renderAppearance({...savedTheme,translation_color:'custom',translation_color_custom:'#888888'});
            renderTranscript('**[09:02:17]** Text.\\n<!-- target: zh-Hans -->\\n译文。\\n\\n',$('recordbody'),'en');
            $('recorddlg').showModal();
            const origin=getComputedStyle($('recordbody').querySelector('.transcript-original'));
            const translation=getComputedStyle($('recordbody').querySelector('.transcript-translation'));
            return [origin.fontFamily.includes('Georgia'),origin.fontWeight,
                    parseFloat(origin.lineHeight)/parseFloat(origin.fontSize),
                    translation.marginBlockStart,translation.color,
                    getComputedStyle($('recordbody').querySelector('.transcript-pair')).marginBlockEnd];
        """)
        self.assertEqual(result[:2], [True, "700"])
        self.assertAlmostEqual(result[2], 1.65, places=2)
        self.assertEqual(result[3:], ["11px", "rgb(136, 136, 136)", "32px"])

    def test_friend_toolbar_can_toggle_translation_without_local_controls(self):
        state = session.SessionState("Sample", "zh-Hans", ui_lang="en", save_preferences=False).snapshot()
        page = webview.page_for("en", state, prefix="/s/test", display=theme.display_style({"toolbar_blur": "frosted"}))
        result = self.page_test(page, """
            handle({type:'en',id:'a',en:'A sentence.',stamp:'09:00'});
            handle({type:'translation',id:'a',translation:'一句话。'});
            window.LT.toggleTranslation();
            const stylesheet=getComputedStyle($('bar'));
            return [$('active-actions').hidden,$('ended-actions').hidden,$('target').hidden,
                    getComputedStyle(document.querySelector('.translation')).display,
                    stylesheet.backdropFilter||stylesheet.webkitBackdropFilter];
        """)
        self.assertEqual(result[:4], [True, True, True, "none"])
        self.assertIn("blur(28px)", result[4])


if __name__ == "__main__":
    unittest.main()
