"""Off-screen storage and Korean localization regressions."""
import json
from pathlib import Path
import queue
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import host
import i18n
import session
import theme
import webview
import test_v032_debug

ROOT = Path(__file__).resolve().parents[1]


class KoreanLocalization(unittest.TestCase):
    def test_system_language_and_catalogue(self):
        for locale in ("ko", "ko-KR", "ko_KR", "KO-KR"):
            self.assertEqual(i18n.system_language(locale), "ko")
        english = i18n.CATALOG["strings"]["en"]
        korean = i18n.CATALOG["strings"]["ko"]
        deliberately_unchanged = {"app_title", "appearance_sample_original", "layout_sample_original", "copyright", "toolbar_glass"}
        unchanged = {key for key, value in korean.items() if value == english[key]}
        self.assertEqual(unchanged, deliberately_unchanged)
        self.assertTrue(all(re.search("[가-힣]", value) for key, value in korean.items()
                            if key not in deliberately_unchanged | {"appearance_sample_language"}))
        self.assertIn("==== 한국어 ====", (ROOT / "README.txt").read_text())

    def test_installer_language_picker_and_uninstaller_strings(self):
        shell = 'source src/i18n.sh; ui_select_install_language; ui install_title'
        text = subprocess.check_output(["/bin/bash", "-c", shell], cwd=ROOT, text=True,
                                       input="7\n", env={"LIVETRANS_UI_LANG": "en"})
        self.assertIn("7. 한국어", text)
        self.assertIn("설치", text.splitlines()[-1])
        text = subprocess.check_output(["/bin/bash", "卸载.command", "--ui-smoke"], cwd=ROOT,
                                       text=True, env={"LIVETRANS_UI_LANG": "ko"})
        self.assertIn(i18n.tr("uninstall_ask", "ko"), text)

    def test_korean_font_setting_is_independent(self):
        self.assertEqual(theme.DISPLAY_DEFAULTS["translation_font_ko"], "apple_sd_gothic_neo")
        selected = theme.display_style({"translation_font": "songti_sc", "translation_font_ko": "apple_myungjo"})
        self.assertIn("Songti SC", selected["translation-font"])
        self.assertTrue(selected["translation-font-ko"].startswith("'AppleMyungjo', 'Apple SD Gothic Neo'"))
        self.assertTrue("translation_font_ko" in webview.WebView.overlay_preferences({"translation_font_ko": "apple_myungjo"}))


class NarrowKoreanPages(unittest.TestCase):
    setUpClass = classmethod(test_v032_debug.AppearancePages.setUpClass.__func__)
    page_test = test_v032_debug.AppearancePages.page_test

    def test_home_sections_and_storage_columns_at_narrow_width(self):
        page = host.render_page("ko", {"config": {"target": "ko-KR", "source": "en", "targets": {}}, "audio": {"supported": False}}).decode()
        page = page.replace("</head>", "<style>#app{width:470px;grid-template-columns:145px minmax(0,1fr)}"
                            "#side{padding-inline:7px}.view{padding-inline:12px}</style></head>")
        result = self.page_test(page, """
            const overflow=[];
            for(const page of ['start','records','features','about',...settingsPages]){
              show(page);
              const box=$('view-'+page);
              if(box.scrollWidth>box.clientWidth+1)overflow.push(page);
            }
            show('settings-archive');
            const content=$('view-settings-storage');
            const numbers=[...content.querySelectorAll('[data-storage-size]')];
            numbers.forEach((node,i)=>node.textContent=['671.1 MB','0 B','3.1 GB','530.9 KB','802.3 KB'][i]);
            const places=numbers.map(node=>node.getBoundingClientRect().right);
            LT.fontState(['sf_pro','apple_sd_gothic_neo','apple_myungjo'],{});
            return [overflow,view,new Set(places).size,getComputedStyle(numbers[0]).fontVariantNumeric,
                    getComputedStyle(content).fontFamily,$('translation-font').children.length];
        """)
        self.assertEqual(result[:4], [[], "settings-storage", 1, "tabular-nums"])
        self.assertIn("Apple SD Gothic Neo", result[4])
        self.assertEqual(result[5], 4)

    def test_classroom_korean_translation_uses_its_own_font(self):
        styles = theme.display_style({"translation_font": "pingfang_sc", "translation_font_ko": "apple_myungjo"})
        page = webview.page_for("ko", {"target": "ko-KR", "source": "en"}, display=styles)
        result = self.page_test(page, """
            handle({type:'en',id:'ko',en:'This is a caption.',stamp:'12:00:01'});
            handle({type:'zh',id:'ko',zh:'한국어 자막입니다.',target:'ko-KR'});
            const text=document.querySelector('.translation');
            return [document.documentElement.lang,text.lang,getComputedStyle(text).fontFamily];
        """)
        self.assertEqual(result[:2], ["ko", "ko-KR"])
        self.assertTrue(result[2].startswith("AppleMyungjo"), result[2])

class GlassSettings(unittest.TestCase):
    def test_legacy_presets_and_preference_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config.json"
            for legacy, current in (("clear", 0), ("standard", 50), ("frosted", 100), (21, 100)):
                config.write_text(json.dumps({"overlay_frost": legacy}))
                self.assertEqual(session.load_config(config)["overlay_glass"], current)
            config.write_text('{"overlay_frost":"clear", "overlay_glass":63}')
            self.assertEqual(session.load_config(config)["overlay_glass"], 63)
            for value in (-1, 101, True, 1.5, "50", None):
                with self.assertRaises(ValueError):
                    session.ui_preferences({"overlay_glass": value}, strict=True)

    def test_preview_is_ephemeral_and_only_reaches_the_overlay(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {"LIVETRANS_CONFIG": str(Path(folder) / "config.json")}):
            view = webview.WebView(port=0)
            self.addCleanup(view.server.server_close)
            self.addCleanup(view.server.shutdown)
            self.addCleanup(view.finished.set)
            overlay, classroom = queue.Queue(), queue.Queue()
            with view.lock:
                view.overlay_clients.append(overlay)
                view.clients.append(classroom)
            view.set_overlay_glass(27, True)
            self.assertEqual(overlay.get_nowait(), {"type": "overlay_glass", "value": 27, "preview": True})
            self.assertNotIn("overlay_glass", session.load_config())
            self.assertTrue(classroom.empty())
            view.set_overlay_glass(79, False)
            self.assertEqual(session.load_config()["overlay_glass"], 79)
            self.assertEqual(overlay.get_nowait()["overlay_display"]["overlay_glass"], 79)
            self.assertEqual(overlay.get_nowait(), {"type": "overlay_glass", "value": 79, "preview": False})
            self.assertTrue(classroom.empty())
