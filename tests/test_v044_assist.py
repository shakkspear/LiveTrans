"""Headless study tools and storage regression tests."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import fcntl
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import assist
import glossary
import host
import session
import storage
import webview

START = datetime(2026, 11, 19, 10, 42, tzinfo=timezone(timedelta(hours=10)))


def event(kind, offset, **data):
    return dict(type=kind, at=(START + timedelta(seconds=offset)).isoformat(), **data)


def transcript():
    return [
        event("session", 0),
        event("en", 5, id="r:early", en="Red blood cells carry oxygen.", target="zh-Hans"),
        event("translation", 6, id="r:early", translation="红细胞（red blood cells）携带氧气。"),
        event("marker", 45, key="pause"),
        event("en", 55, id="r:paused", en="Dropped sample", target="zh-Hans"),
        event("marker", 90, key="resume"),
        event("en", 93, id="r:question", en="What carries oxygen?", target="zh-Hans"),
        event("translation", 94, id="r:question", translation="什么携带氧气？"),
        event("partial", 98, id="not-final", text="Partial"),
        event("final", 99, id="tentative", en="Tentative"),
    ]


class LookupTests(unittest.TestCase):
    def test_local_record_and_glossary_match_with_stable_jumps(self):
        terms = glossary.parse("red blood cells = 红细胞\nerythrocytes = 红细胞")
        hits = assist.local_matches("红细胞", transcript(), terms, "r", "zh-Hans", START.timestamp()+130)
        self.assertEqual(hits, [
            dict(term="red blood cells", excerpt="Red blood cells carry oxygen.", id="early", minutes=2),
            dict(term="erythrocytes"),
        ])

    def test_layers_arrive_and_cache_without_storing_their_text_on_disk(self):
        usage = []
        apple_done = threading.Event()
        def apple(*args):
            apple_done.set()
            return "red cells"
        def claude(*args):
            self.assertTrue(apple_done.wait(1))
            yield "term", "red blood cells"
            yield "abbreviation", "RBCs"
        worker = assist.Assistance(lambda: "mock", apple=apple, model=claude)
        self.addCleanup(worker.workers.shutdown)
        options = dict(source="en", target="zh-Hans", events=transcript(), run="r",
                       save=lambda kind, **fields: usage.append((kind, fields)))
        rows = list(worker.lookup("红细胞", **options))
        self.assertEqual(rows[0]["layer"], "local")
        self.assertIn({"text": "red cells", "layer": "apple"}, rows)
        self.assertIn({"text": "RBCs", "field": "abbreviation", "layer": "claude"}, rows)
        self.assertEqual(rows, list(worker.lookup("红细胞", **options)))
        self.assertEqual([item[1]["term"] for item in usage], ["red blood cells", "red blood cells"])

    def test_apple_unavailable_skips_without_preparing_or_downloading(self):
        def unavailable(*args):
            return ""
        worker = assist.Assistance(lambda: None, apple=unavailable, google=lambda *args: "息切れ")
        self.addCleanup(worker.workers.shutdown)
        self.assertCountEqual(list(worker.lookup("essoufflement", source="ja", target="fr-FR")), [
            {"layer": "local", "items": []},
            {"layer": "apple", "hint": "lookup_apple_unavailable"},
            {"layer": "google", "text": "息切れ"},
        ])
        with patch.object(assist, "HELPER", ROOT / "nonexistent-helper"), patch.object(assist.subprocess, "run") as run:
            self.assertEqual(assist.apple_translation("红细胞", "zh-Hans", "en"), "")
            run.assert_not_called()

    def test_journal_retains_lookups_and_recaps_after_finish(self):
        with tempfile.TemporaryDirectory() as folder:
            journal = session.Journal(folder, "Test", "mock", START, ui_lang="zh-Hans")
            journal.assist_record("recap", items=[{"kind": "point", "text": "有两处要点", "ids": ["r:a"]}])
            journal.finish()
            journal.close()
            journal.assist_record("lookup", query="红细胞", term="red blood cells", source="en", target="zh-Hans")
            self.assertTrue(journal.file.closed)
            events = session.read_events(journal.path.with_suffix(".jsonl"))
            self.assertEqual([e["type"] for e in events][-3:], ["recap", "finish", "lookup"])
            text = journal.path.read_text()
            self.assertIn("刚才讲了啥", text)
            self.assertTrue(text.rstrip().endswith("红细胞 → red blood cells"))

    def test_saved_recaps_follow_merged_sentence_ids(self):
        with tempfile.TemporaryDirectory() as folder:
            journal = session.Journal(folder, "Test", "mock", START, ui_lang="zh-Hans")
            first = journal.sentence("en", 0, "First", "a")
            second = journal.sentence("en", 1, "second", "b")
            item = {"kind": "point", "text": "要点", "ids": [second]}
            journal.assist_record("recap", items=[item])
            journal.merge(first, second, "First second", 2)
            journal.assist_record("recap", items=[item])
            journal.close()
            events = session.read_events(journal.path.with_suffix(".jsonl"))
            self.assertEqual([e["items"][0]["ids"] for e in events if e["type"] == "recap"], [[first], [first]])


class RecapTests(unittest.TestCase):
    def test_uses_recorded_time_across_pauses_and_only_finalized_rows(self):
        now = START.timestamp()+115
        head, rows = assist.recap_input(transcript(), 1, now, "zh-Hans")
        self.assertEqual(head["seconds"], 60)
        self.assertEqual(head["start"], START.timestamp()+10)
        self.assertEqual([row["id"] for row in rows], ["r:question"])
        head, rows = assist.recap_input(transcript(), 5, now, "zh-Hans")
        self.assertEqual(head["seconds"], 70)
        self.assertEqual([row["id"] for row in rows], ["r:early", "r:question"])
        head, rows = assist.recap_input(transcript()[:5], 3, now, "zh-Hans")
        self.assertEqual(head["end"], START.timestamp()+45)

    def test_rejects_unavailable_source_ids_and_maps_valid_ones(self):
        _, rows = assist.recap_input(transcript(), 5, START.timestamp()+115, "zh-Hans")
        with patch.object(assist, "model_rows", return_value=[
            {"kind": "important", "text": "unsupported", "ids": ["2", "42"]},
            {"kind": "point", "text": "bad type", "ids": [["2"]]},
            {"kind": "point", "text": "valid", "ids": ["2", "2"]},
        ]):
            self.assertEqual(list(assist.recap_model("fake", "en", "zh-Hans", rows)),
                             [{"kind": "point", "text": "valid", "ids": ["r:question"]}])

    def test_no_key_disables_recap_before_model_is_called(self):
        worker = assist.Recaps(lambda: None, model=lambda *_: self.fail("model called"))
        self.addCleanup(worker.workers.shutdown)
        self.assertEqual(list(worker.generate(transcript(), minutes=3, source="en", target="zh-Hans", run="r")),
                         [{"error_key": "recap_no_key"}])

    def test_recap_stream_returns_caption_jump_and_records_validated_items(self):
        valid = dict(kind="point", text="红细胞携带氧气", ids=["r:early"])
        worker = assist.Recaps(lambda: "mock", model=lambda *args: iter([valid]))
        self.addCleanup(worker.workers.shutdown)
        written = []
        rows = list(worker.generate(transcript(), minutes=3, source="en", target="zh-Hans", run="r",
                                    now=START.timestamp()+115, save=lambda kind, **data: written.append((kind,data))))
        self.assertEqual(rows[1], dict(valid, layer="item", jump="early"))
        self.assertEqual(written[0][1]["items"], [valid])


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"LIVETRANS_CONFIG": str(self.folder/"config.json")}))
        self.view = webview.WebView(port=0)
        self.addCleanup(self.view.server.server_close)
        self.addCleanup(self.view.server.shutdown)
        self.addCleanup(self.view.finished.set)

    @staticmethod
    def request(port, method, endpoint, headers=None, payload=None):
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            data = json.dumps(payload) if payload is not None else None
            client.request(method, endpoint, data, {"Content-Type": "application/json", **(headers or {})})
            response = client.getresponse()
            return response.status, response.read()
        finally:
            client.close()

    def test_class_assistance_routes_reject_public_and_tokenized_tunnel_requests(self):
        headers = {"Host": "fixture.trycloudflare.com", "CF-Connecting-IP": "203.0.113.2"}
        token = "/s/" + self.view.share_token
        for endpoint in ("/lookup", "/recap", "/recap-present", "/speak", "/jump", "/overlay-lock-state", "/api/storage"):
            for prefix in ("", token):
                for method in ("GET", "POST"):
                    with self.subTest(endpoint=prefix+endpoint, method=method):
                        status, _ = self.request(self.view.port, method, prefix+endpoint, headers, {})
                        self.assertEqual(status, 403)

    def test_host_assistance_and_storage_routes_reject_tunnel_even_with_local_host(self):
        machine = host.Host(self.folder)
        server = host.ThreadingHTTPServer(("127.0.0.1", 0), host.make_handler(machine))
        machine.port = server.server_port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for endpoint in ("/lookup", "/speak", "/api/storage"):
            for method in ("GET", "POST"):
                status, _ = self.request(machine.port, method, endpoint, {"CF-Connecting-IP": "203.0.113.2"}, {})
                self.assertEqual(status, 403)

    def test_jump_uses_surviving_caption_after_a_concurrent_merge(self):
        self.view.en("a", "10:00", "Introduction")
        self.view.en("b", "10:00", "continues.")
        self.view.merge("a", "b", "10:00", "Introduction continues.", "zh-Hans")
        with patch.object(self.view, "open_overlay"), patch.object(self.view, "publish_overlay_action") as send:
            code, _ = self.request(self.view.port, "POST", "/jump", payload={"id": "b"})
            self.assertEqual(code, 200)
            send.assert_called_once_with("jump", id="a")

    def test_lock_updates_are_pushed_to_waiting_main_menu_request(self):
        def await_lock():
            return self.request(self.view.port, "GET", "/overlay-lock-state?since=0")
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(await_lock)
            self.request(self.view.port, "POST", "/overlay", payload={"action": "report_lock", "locked": True})
            status, raw = result.result(timeout=3)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw), {"locked": True, "revision": 1})


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.install = self.root/"install"
        self.archive = self.root/"archive"
        self.library = self.root/"Library"
        for folder in (self.install, self.archive, self.library):
            folder.mkdir()
        self.now = time.time()

    def file(self, path, days=0):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("fixture")
        os.utime(path, (self.now-days*storage.DAY,)*2)
        return path

    def test_storage_counts_hub_shared_blobs_once_and_ignores_unrelated_links(self):
        hub = self.root / "hub"
        model = hub / "models--whisper"
        weights = hub / "blobs/92/weights"
        weights.parent.mkdir(parents=True)
        with weights.open("wb") as f:
            f.truncate(3_083_520_416)
        blob = model / "blobs/weights"
        blob.parent.mkdir(parents=True)
        blob.symlink_to("../../blobs/92/weights")
        os.link(weights, blob.with_name("duplicate"))
        snapshot = model / "snapshots/current"
        snapshot.mkdir(parents=True)
        (snapshot / "weights.npz").symlink_to("../../blobs/weights")
        (snapshot / "missing").symlink_to("../../blobs/missing")
        (snapshot / "loop").symlink_to("loop")
        (snapshot / "dir").symlink_to("..", target_is_directory=True)
        unrelated = self.file(self.root / "elsewhere")
        (snapshot / "external").symlink_to(unrelated)
        self.file(hub / "blobs/unrelated")
        self.file(model / "refs/main")
        with patch.object(storage, "model_path", return_value=model):
            self.assertEqual(storage.usage(self.install, self.archive)["model"], weights.stat().st_size + 7)

    def test_storage_separates_install_cache_diagnostics_and_records(self):
        self.file(self.install / "bin/livetrans")
        self.file(self.install / "uv-cache/wheel")
        archive = self.install / "records"
        log = self.file(archive / "2026-11-19_1037_class.log")
        os.link(log, log.with_name("2026-11-19_1038_duplicate.log"))
        self.file(archive / "2026-11-19_1037_class.jsonl")
        self.file(archive / ("2026-11-19_1037_class.md.tmp-" + "0"*32))
        self.file(archive / "terms/2026-11-19_1037_other.log")
        (archive / "2026-11-19_1039_link.log").symlink_to(log)
        with patch.object(storage, "model_path", return_value=self.root / "uncached"):
            self.assertEqual(storage.usage(self.install, archive), {
                "install": 7, "cache": 7, "model": 0, "diagnostics": 7, "records": 14,
            })

    def test_daily_cleanup_keeps_records_models_shared_cache_and_locked_log(self):
        old_log = self.file(self.archive/"2026-09-18_0830_old.log", 40)
        recent_log = self.file(self.archive/"2026-11-16_0830_new.log", 3)
        current_log = self.file(self.archive/"2026-09-19_0830_active.log", 39)
        journal = self.file(current_log.with_suffix(".jsonl"), 39)
        temp = self.file(self.archive/("2026-09-18_0830_old.md.tmp-"+"0"*32), 40)
        cache = self.file(self.install/"uv-cache/wheel", 60)
        protected = [self.file(self.archive/name, 60) for name in
                     ("2026-09-18_0830_old.md", "2026-09-18_0830_old.jsonl", "2026-09-18_0830_old.总结.md", "术语表/Nursing.txt", "misc.log")]
        shared = self.file(self.root/"common-cache"/"uv"/"wheel", 60)
        link = self.archive/"2026-09-17_0830_link.log"
        link.symlink_to(shared)
        with journal.open() as recording:
            fcntl.flock(recording, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertTrue(storage.daily_cleanup(self.install, self.archive, self.now))
        self.assertFalse(storage.daily_cleanup(self.install, self.archive, self.now+2))
        self.assertFalse(old_log.exists())
        self.assertFalse(temp.exists())
        self.assertTrue(all(p.exists() for p in protected+[current_log, recent_log, cache, shared, link]))
        self.assertEqual(storage.clean_diagnostics(self.archive), 2)
        self.assertTrue(all(p.exists() for p in protected+[shared, link]))

    def test_install_cache_cleanup_is_scoped_and_uninstall_only_removes_owned_bundles(self):
        cache = self.file(self.install/"uv-cache/wheel")
        venv = self.file(self.install/".venv/lib/package")
        shared = self.file(self.root/"common-cache/uv/other")
        self.assertTrue(storage.clean_install_cache(self.install, self.archive))
        self.assertFalse(cache.exists())
        (self.install/"uv-cache").symlink_to(shared.parent, target_is_directory=True)
        self.assertFalse(storage.clean_install_cache(self.install, self.archive))
        for folder in ("Caches", "WebKit", "HTTPStorages"):
            for identifier in storage.BUNDLE_IDS:
                self.file(self.library/folder/identifier/"data")
            self.file(self.library/folder/"unrelated"/"data")
        storage.clean_bundle_data(self.library, self.archive)
        self.assertTrue((self.library/"WebKit"/storage.MAIN_BUNDLE/"data").exists())
        storage.clean_bundle_data(self.library, self.archive, uninstall=True)
        for folder in ("Caches", "WebKit", "HTTPStorages"):
            self.assertTrue((self.library/folder/"unrelated"/"data").exists())
            self.assertFalse(any((self.library/folder/identifier).exists() for identifier in storage.BUNDLE_IDS))
        self.assertTrue(venv.exists() and shared.exists())


class ReleaseChecks(unittest.TestCase):
    def test_required_strings_render_in_all_seven_languages(self):
        keys = {"lookup", "lookup_placeholder", "recap", "recap_no_key", "recap_important",
                "settings_shortcuts", "hotkey_occupied", "settings_storage", "storage_clear_cache"}
        for language, strings in webview.CATALOG["strings"].items():
            self.assertTrue(all(strings.get(key) for key in keys), language)
            self.assertIn(strings["recap"], webview.page_for(language, {"target": "zh-Hans"}))
        self.assertEqual(len(webview.CATALOG["strings"]), 7)

    def test_installer_copies_and_builds_the_new_components(self):
        script = (ROOT/"安装.command").read_text()
        for name in ["assist.py", "StudyPanels.swift", "AssistRuntime.swift", "StudyShortcuts.swift", "build-assist.sh", "storage.py"]:
            self.assertRegex(script, r"for name in [^;]*\b" + name.replace(".", r"\.") + r"\b")
        self.assertIn('build-assist.sh" "$INSTALL/assist-runtime"', script)

    @unittest.skipUnless(sys.platform == "darwin", "requires Carbon")
    def test_shortcuts_via_injected_carbon_registry(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder)/"shortcuts"
            subprocess.run(["xcrun", "swiftc", ROOT/"native/app/StudyShortcuts.swift",
                            ROOT/"tests/StudyShortcutsFixture.swift", "-o", binary], check=True)
            subprocess.run([binary], check=True)
