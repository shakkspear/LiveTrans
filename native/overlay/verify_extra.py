"""Check persisted preferences and cold-start reconnection, without foreground activation."""
import argparse
import json
from pathlib import Path
import signal
import subprocess
import sys
import time

parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parent
out = args.output.resolve()
shots = out / 'startup_shots'
shots.mkdir(exist_ok=True)
exe = root / '实时字幕.app/Contents/MacOS/LiveTransOverlay'
previous = json.loads((out / 'overlay_shots/15_resized.json').read_text())
children = []
with (out / 'extra_app.log').open('w') as app_log, (out / 'extra_mock.log').open('w') as mock_log:
    try:
        print(subprocess.check_output([str(exe), '--version'], text=True).strip(), flush=True)
        app = subprocess.Popen([str(exe), '--port', '18767', '--qa', str(shots)], stdout=app_log, stderr=subprocess.STDOUT)
        children.append(app)
        time.sleep(2)
        assert app.poll() is None
        initial = json.loads((shots / '00_waiting.json').read_text())
        catalogue = root.parent/'i18n.json'
        if not catalogue.is_file(): catalogue = root.parents[1]/'src'/'i18n.json'
        assert not initial['connected'] and initial['statusLabel'] == json.loads(catalogue.read_text())['strings'][initial['ui_lang']]['waiting']
        for key in ['windowFrame', 'fontSize', 'backgroundOpacity', 'mode']:
            assert initial[key] == previous[key], (key, initial[key], previous[key])
        print('PASS: server absent: alive, waiting; restart restored frame/font/opacity/mode: ' + str({k: initial[k] for k in ['windowFrame', 'fontSize', 'backgroundOpacity', 'mode']}), flush=True)
        service_started = time.time()
        mock = subprocess.Popen([sys.executable, '-u', str(root / 'mock_server.py'), '--port', '18767'], stdout=mock_log, stderr=subprocess.STDOUT)
        children.append(mock)
        deadline = time.monotonic() + 14
        reconnected = shots / '08_reconnected.json'
        while time.monotonic() < deadline and not (reconnected.exists() and reconnected.stat().st_mtime >= service_started):
            time.sleep(0.2)
        assert reconnected.exists() and reconnected.stat().st_mtime >= service_started
        state = json.loads(reconnected.read_text())
        assert state['connected']
        print('PASS: service started after app: connected automatically; CGWindow layer=' + str(state['cgWindows'][0]['kCGWindowLayer']), flush=True)
    finally:
        for p in reversed(children):
            if p.poll() is None:
                p.send_signal(signal.SIGTERM)
                p.wait(timeout=5)
        print('CLEANUP ' + ', '.join(str(p.pid) + ': exit=' + str(p.returncode) for p in children), flush=True)
