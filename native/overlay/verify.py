"""Opt-in, background integration run. Uses only Python's standard library.

python3 native/overlay/verify.py --output ~/Documents/Codex/work/livetrans_v020
Requires build.sh first. All UI is nonactivating; capture is restricted to the panel.
"""
import argparse
import json
import pathlib
import signal
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=pathlib.Path, required=True)
    parser.add_argument('--port', type=int, default=18765)
    parser.add_argument('--poll', action='store_true')
    args = parser.parse_args()
    root = pathlib.Path(__file__).resolve().parent
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    shots = out / ('poll_shots' if args.poll else 'overlay_shots')
    shots.mkdir(exist_ok=True)
    executable = root / '实时字幕.app/Contents/MacOS/LiveTransOverlay'
    children = []
    prefix = 'poll_' if args.poll else 'overlay_'
    with (out / (prefix + 'mock.log')).open('w') as serverlog, (out / (prefix + 'app.log')).open('w') as applog:
        try:
            command = [sys.executable, '-u', str(root / 'mock_server.py'), '--port', str(args.port)]
            if args.poll:
                command += ['--poll-only']
            server = subprocess.Popen(command, stdout=serverlog, stderr=subprocess.STDOUT)
            children.append(server)
            time.sleep(0.4)
            if server.poll() is not None:
                raise RuntimeError('mock failed to start; see log')
            command = [str(executable), '--port', str(args.port), '--qa', str(shots)]
            # Leave SSE as the default for --poll too: verify automatic fallback from 404.
            run_stamp = time.time()
            app = subprocess.Popen(command, stdout=applog, stderr=subprocess.STDOUT)
            children.append(app)
            print(f'MOCK_PID={server.pid} APP_PID={app.pid} port={args.port}', flush=True)
            started = time.monotonic()
            samples = []
            for at in [53, 58, 63, 68, 73]:
                while time.monotonic() - started < at and app.poll() is None:
                    time.sleep(0.2)
                if app.poll() is not None:
                    raise RuntimeError(f'app exited early: {app.returncode}; see log')
                result = subprocess.run(['ps', '-p', str(app.pid), '-o', 'pid=,%cpu=,etime=,comm='], capture_output=True, text=True, check=True)
                samples.append(result.stdout.strip())
                print('CPU ' + result.stdout.strip(), flush=True)
            (out / (prefix + 'cpu.txt')).write_text('\n'.join(samples) + '\n')
            app.wait(timeout=14)  # --qa executes the actual Quit menu item at t=78s.
            print(f'APP_EXIT={app.returncode} (Quit menu action)', flush=True)
            assert app.returncode == 0
            def snap(name):
                path = shots / (name + '.json')
                assert path.stat().st_mtime >= run_stamp, f'stale snapshot: {path}'
                return json.loads(path.read_text())
            first, replaced = snap('01_final'), snap('02_replaced')
            assert first['lines'][0]['id'] == replaced['lines'][0]['id'] == 'apple-1'
            assert first['rowObjectIDs']['apple-1'] == replaced['rowObjectIDs']['apple-1']
            assert replaced['lines'][0]['en'] == 'Today we are discussing person-centred care.'
            assert any(x['id'] == 'discard-me' for x in snap('03_before_discard')['lines'])
            assert all(x['id'] != 'discard-me' for x in snap('04_discarded')['lines'])
            assert not snap('07_disconnected')['connected']
            assert snap('07_disconnected')['statusLabel'] == '等待字幕…'
            assert snap('08_reconnected')['connected']
            assert snap('06_paused_push')['paused'] and snap('09_paused_menu')['paused']
            assert snap('13_passthrough_on')['ignoresMouseEvents']
            assert not snap('14_passthrough_off')['ignoresMouseEvents']
            assert snap('15_resized')['borderless'] and snap('15_resized')['nonactivating']
            for path in shots.glob('*.json'):
                j = json.loads(path.read_text())
                assert j['frontPID'] != app.pid, f'overlay stole foreground: {path}'
            assert snap('15_resized')['cgWindows'][0]['kCGWindowLayer'] == 25
            assert snap('13_passthrough_on')['underlayClicks'] == 1
            assert snap('14_passthrough_off')['underlayClicks'] == 1
            assert snap('14_passthrough_off')['overlayClicks'] > snap('13_passthrough_on')['overlayClicks']
            print('PASS: en updates same row; discard; pause push/menu; disconnect/reconnect; actual pointer routing on/off; borderless/nonactivating; layer=25; overlay never foreground', flush=True)
            log = (out / (prefix + 'mock.log')).read_text()
            for target in ['zh-Hans', 'zh-Hant-TW', 'yue-HK', 'yue-CN', 'fr-FR', 'fr-CA', 'es', 'es-419']:
                assert f'"target": "{target}"' in log
            assert 'CONTROL {"action": "pause"}' in log
            assert 'CONTROL {"action": "resume"}' in log
            for lang in ['zh-Hans','zh-Hant-TW','zh-Hant-HK','en','fr','es','ko']:
                assert f'"ui_lang": "{lang}"' in log
                j=snap('ui_'+lang)
                catalogue=json.loads(((root.parent/'i18n.json') if (root.parent/'i18n.json').is_file() else (root.parents[1]/'src'/'i18n.json')).read_text())
                assert j['ui_lang']==lang
                assert catalogue['strings'][lang]['target_language'] in j['menuTitles']
            assert log.count('CONTROL ') == 16
            print('PASS: mock received exactly 16 expected menu /control requests, including all 8 targets and all 6 UI languages', flush=True)
        finally:
            for child in reversed(children):
                if child.poll() is None:
                    child.send_signal(signal.SIGTERM)
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
            print('CLEANUP ' + ', '.join(f'{p.pid}: exit={p.returncode}' for p in children), flush=True)


if __name__ == '__main__':
    main()
