"""Core Audio helper bridge. Microphone capture continues through session.microphone_source."""
from __future__ import annotations
import json
import os
from pathlib import Path
import platform
import queue
import subprocess
import threading
import time

HERE = Path(__file__).resolve().parent
MODES = ('microphone', 'system', 'app')

def supported(version=None):
    try:
        parts = tuple(int(p) for p in (version or platform.mac_ver()[0]).split('.')[:2])
        return parts + (0,) * (2 - len(parts)) >= (14, 4)
    except (ValueError, TypeError):
        return False

def helper_path():
    override = os.environ.get('LIVETRANS_AUDIO_HELPER')
    if override:
        return Path(override)
    # Use the same signed helper for preflight, consent and capture. It ships inside the native App.
    try:
        meta = json.loads((HERE / '.livetrans-install.json').read_text())
        embedded = Path(meta['app']) / 'Contents/Helpers/LiveTransAudio'
        if embedded.is_file():
            return embedded
    except (OSError, ValueError, KeyError):
        pass
    return HERE / 'system_audio/build/LiveTransAudio'

def audio_status(apps=False):
    if not supported():
        return {'supported': False, 'permission': 'unsupported', 'apps': []}
    try:
        result = subprocess.run([str(helper_path()), '--list' if apps else '--status'],
                                capture_output=True, timeout=8, check=True)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {'supported': True, 'permission': 'unavailable', 'apps': [], 'error_key': 'audio_helper_failed'}

def validate(mode, app_id=''):
    if mode not in MODES:
        raise ValueError('invalid_request')
    if mode == 'microphone':
        return
    if not supported():
        raise ValueError('audio_requires_macos')
    if mode == 'app':
        import re
        if not isinstance(app_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{1,254}', app_id) or app_id.startswith('local.livetrans.'):
            raise ValueError('audio_select_app')
    status = audio_status()
    if status['permission'] in ('unknown', 'denied'):
        raise ValueError('audio_permission_guide')
    if status['permission'] != 'granted':
        # Unknown preflight is not evidence of permission; offer the request action, never silently listen.
        raise ValueError('audio_permission_unavailable')

def system_audio_source(args, raw, archive, notice, diagnostic=None):
    """Stream float32 little-endian, 16 kHz mono PCM into the existing ASR input gate."""
    import numpy as np
    try:
        validate(args.audio_source, args.audio_app)
    except ValueError as exc:
        notice({'key': str(exc)})
        raise
    argv = [str(helper_path())]
    if args.audio_source == 'app':
        argv += ['--app', args.audio_app]
    env = os.environ.copy()
    env['LIVETRANS_AUDIO_INSTALL'] = str(HERE)
    process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, bufsize=0)
    blocks = queue.Queue(maxsize=100)
    failures = []
    def events():
        for line in process.stderr:
            try:
                event = json.loads(line)
                if diagnostic:
                    diagnostic("AUDIO " + json.dumps(event, ensure_ascii=False))
                if event.get('event') == 'permission' and event.get('status') != 'granted':
                    failures.append('audio_permission_guide')
                key = event.get('key')
                if key:
                    notice({'key': key})
                    archive.record('device', key=key, values={})
            except (ValueError, OSError):
                continue
    def reader():
        pending = b''
        try:
            while not args.stop.is_set():
                data = process.stdout.read(1280 - len(pending))
                if not data:
                    break
                pending += data
                if len(pending) == 1280:
                    try: blocks.put(pending, timeout=0.5)
                    except queue.Full:
                        failures.append('audio_overrun'); break
                    pending = b''
        finally:
            try: blocks.put(None, timeout=0.5)
            except queue.Full: pass
    event_thread = threading.Thread(target=events, name='tap-events', daemon=True)
    read_thread = threading.Thread(target=reader, name='tap-pcm', daemon=True)
    event_thread.start(); read_thread.start()
    try:
        while not args.stop.is_set():
            if failures:
                raise RuntimeError(failures[0])
            try: block = blocks.get(timeout=0.25)
            except queue.Empty:
                if process.poll() is not None:
                    raise RuntimeError('audio_capture_failed')
                continue
            if block is None:
                if not args.stop.is_set():
                    raise RuntimeError(failures[0] if failures else 'audio_capture_failed')
                break
            raw.put(np.frombuffer(block, dtype='<f4').copy())
    except Exception as exc:
        notice({'key': str(exc) if str(exc) in ('audio_permission_guide', 'audio_permission_unavailable', 'audio_overrun') else 'audio_capture_failed'})
        raise
    finally:
        if process.poll() is None:
            process.terminate()
        try: process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill(); process.wait()
        read_thread.join(timeout=2); event_thread.join(timeout=2)
        process.stdout.close(); process.stderr.close()

def srt_text(events, mode='bilingual'):
    """Final sentence events are the truth source. Timeline survives resume and midnight.

    New records use explicit run timelines; older runs concatenate at their last sentence,
    rather than creating overlapping timestamps from offsets that reset on resume.
    """
    if mode not in ('original', 'translation', 'bilingual'):
        raise ValueError('invalid_request')
    from session import FAILED
    entries = {}; run_bases = {}; last_end = 0.0
    for event in events:
        kind = event.get('type'); key = event.get('id')
        if kind in ('en', 'final'):
            run = str(key).split(':', 1)[0]
            if run not in run_bases:
                run_bases[run] = last_end
            try:
                start = float(event.get('timeline', run_bases[run] + float(event.get('offset', 0))))
            except (TypeError, ValueError):
                continue
            import math
            if not math.isfinite(start) or start < 0:
                continue
            previous = entries.get(key, {})
            entries[key] = {**previous, **event, 'start': start}
            last_end = max(last_end, start + 3)
        elif kind in ('translation', 'zh') and key in entries:
            entries[key]['translation'] = event.get('translation', event.get('zh', ''))
        elif kind == 'discard':
            entries.pop(key, None)
    ordered = sorted(entries.values(), key=lambda e: e['start'])
    def stamp(value):
        ms = max(0, round(value * 1000))
        h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
        return f'{h:02}:{m:02}:{s:02},{ms:03}'
    def clean(text):
        import re
        return re.sub(r'[\x00-\x1f\x7f]+', ' ', str(text)).replace('-->', '→').strip()
    rows = []
    for i, item in enumerate(ordered):
        original = clean(item.get('en', '')); translated = clean(item.get('translation', ''))
        if translated.startswith(FAILED) or not item.get('translation'):
            translated = ''
        texts = [original] if mode == 'original' else [translated] if mode == 'translation' else [original, translated]
        texts = [text for text in texts if text]
        if not texts:
            continue
        start = item['start']; end = start + 8
        if isinstance(item.get('end'), (int, float)) and item['end'] > float(item.get('offset', 0)):
            end = start + item['end'] - float(item.get('offset', 0))
        if i + 1 < len(ordered) and ordered[i + 1]['start'] > start:
            end = min(end, ordered[i + 1]['start'])
        if isinstance(item.get('end'), (int, float)) and item['end'] > float(item.get('offset', 0)):
            end = min(end, start + item['end'] - float(item.get('offset', 0)))
        end = max(start + .001, end)
        rows.append(f'{len(rows) + 1}\n{stamp(start)} --> {stamp(end)}\n' + '\n'.join(texts) + '\n')
    return '\n'.join(rows) + ('\n' if rows else '')


def export_srt(md, events, mode):
    if not events:
        raise ValueError('srt_unavailable')
    if any(str(e.get('id', '')).startswith('legacy:') and 'timeline' not in e for e in events):
        raise ValueError('srt_unavailable')
    text = srt_text(events, mode)
    if not text:
        raise ValueError('srt_empty')
    # Exclusive creation: repeated exports never overwrite a user's subtitle edits.
    for index in range(10000):
        out = md.with_name(md.stem + '.' + mode + (f'.{index}' if index else '') + '.srt')
        try:
            with out.open('x', encoding='utf-8', newline='\n') as f:
                f.write(text)
            return {"ok": True, "path": str(out)}
        except FileExistsError:
            continue
    raise ValueError('operation_failed')
