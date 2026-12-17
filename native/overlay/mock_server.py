#!/usr/bin/env python3
"""Standard-library-only overlay fixture. Bind loopback; never calls ASR or paid APIs."""
import argparse
import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

parser = argparse.ArgumentParser()
parser.add_argument('--port', type=int, default=18765)
parser.add_argument('--poll-only', action='store_true')
args = parser.parse_args()
lock = threading.RLock()
history, clients = [], []
partial = ''
state = dict(paused=False, target='zh-Hans', ui_lang='zh-Hans', version='0.2.2', title='Overlay verification')
started = False
unavailable_until = 0


def log(text):
    print(f'{time.time():.3f} {text}', flush=True)


def push(msg):
    global partial
    with lock:
        if msg['type'] == 'partial':
            partial = msg['text']
        else:
            history.append(msg)
            if msg['type'] == 'final':
                partial = ''
        for q in clients:
            q.put(msg)
    log('EVENT ' + json.dumps(msg, ensure_ascii=False, sort_keys=True))


def scenario():
    global unavailable_until
    events = [
        (1, dict(type='partial', text='Today we are discussing')),
        (2, dict(type='final', id='apple-1', stamp='00:02', en='Today we discuss patient centred care.')),
        (4, dict(type='en', id='apple-1', stamp='00:02', en='Today we are discussing person-centred care.')),
        (5, dict(type='translation', id='apple-1', translation='今天我们讨论以人为本的护理。')),
        (6, dict(type='final', id='discard-me', stamp='00:06', en='This sentence must be discarded.')),
        (7, dict(type='discard', id='discard-me')),
        (8, dict(type='final', id='apple-2', stamp='00:08', en='Listening is part of good nursing.')),
        (10, dict(type='en', id='apple-2', stamp='00:08', en='Careful listening is part of good nursing.')),
        (11, dict(type='translation', id='apple-2', translation='认真倾听是优质护理的一部分。')),
        (12, dict(type='partial', text='Every patient has a different story…')),
        (16, dict(type='state', paused=True, target='zh-Hans', ui_lang='zh-Hans', version='0.2.2', title='Overlay verification')),
        (18, dict(type='state', paused=False, target='zh-Hans', ui_lang='zh-Hans', version='0.2.2', title='Overlay verification')),
        (20, dict(type='partial', text='')),
    ]
    start = time.monotonic()
    for when, msg in events:
        time.sleep(max(0, start + when - time.monotonic()))
        if msg['type'] == 'state':
            with lock:
                state.update({k: v for k, v in msg.items() if k != 'type'})
        push(msg)
    time.sleep(max(0, start + 22 - time.monotonic()))
    with lock:
        unavailable_until = time.monotonic() + 5
        for q in clients:
            q.put(None)
    log('SIMULATED_DISCONNECT: /events and /poll unavailable for 5 seconds')


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *unused):
        pass

    def reply(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        global started
        path = urlparse(self.path)
        if path.path == '/state':
            with lock:
                self.reply(200, dict(state))
            return
        if path.path not in ('/events', '/poll'):
            self.reply(404, dict(error='not found'))
            return
        if path.path == '/events' and args.poll_only:
            self.reply(404, dict(error='poll-only fixture'))
            return
        if time.monotonic() < unavailable_until:
            self.reply(503, dict(error='simulated outage'))
            return
        with lock:
            if not started:
                started = True
                threading.Thread(target=scenario, daemon=True).start()
        if path.path == '/poll':
            since = int(parse_qs(path.query).get('since', ['0'])[0])
            with lock:
                self.reply(200, dict(msgs=history[since:], next=len(history), partial=partial))
            return
        log('SSE_CONNECT')
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Connection', 'close')
        self.end_headers()
        q = queue.Queue()
        with lock:
            backlog = list(history) + [dict(type='state', **state), dict(type='partial', text=partial)]
            clients.append(q)
        try:
            for msg in backlog:
                self.wfile.write(('data: ' + json.dumps(msg, ensure_ascii=False) + '\r\n\r\n').encode())
            self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=10)
                    if msg is None:
                        return
                    wire = ('data: ' + json.dumps(msg, ensure_ascii=False) + '\n\n').encode()
                    # Split UTF-8 deliberately; URLSession must reassemble safely.
                    for offset in range(0, len(wire), 7):
                        self.wfile.write(wire[offset:offset + 7])
                except queue.Empty:
                    self.wfile.write(b': ping\n\n')
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with lock:
                clients.remove(q)
            log('SSE_DISCONNECT')

    def do_POST(self):
        if self.path != '/control':
            self.reply(404, dict(error='not found'))
            return
        try:
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))))
        except (ValueError, json.JSONDecodeError):
            self.reply(400, dict(ok=False))
            return
        with lock:
            if body == {'action': 'pause'}:
                state['paused'] = True
            elif body == {'action': 'resume'}:
                state['paused'] = False
            elif body.get('action') == 'set_ui_lang' and body.get('ui_lang') in ('zh-Hans','zh-Hant-TW','zh-Hant-HK','en','fr','es','ko'):
                state['ui_lang'] = body['ui_lang']
            elif body.get('action') == 'set_target' and body.get('target') in ('zh-Hans', 'zh-Hant-TW', 'yue-HK', 'yue-CN', 'fr-FR', 'fr-CA', 'es', 'es-419'):
                state['target'] = body['target']
            else:
                self.reply(400, dict(ok=False))
                return
            snapshot = dict(state)
            log('CONTROL ' + json.dumps(body, ensure_ascii=False, sort_keys=True))
            push(dict(type='state', **snapshot))
            self.reply(200, dict(ok=True, state=snapshot))


server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
server.daemon_threads = True
log(f'LISTEN 127.0.0.1:{args.port} poll_only={args.poll_only}')
try:
    server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    server.server_close()
