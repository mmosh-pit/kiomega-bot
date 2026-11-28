"""Offline smoke fixture only. No model, Telegram or Kiduna calls."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import providers

MARKER = 'omega-native-smoke-memory-marker'
SEEN = []


class Client:
    def with_options(self, **_kwargs): return self


class Fixture(providers.LLMProvider):
    def start(self):
        self.i = 0
        self.delegate = self
        self._client = Client()

    def _ensure_client(self): pass

    def chat(self, *args):
        feedback = args[0].split('LAST_SKILL_USE_RESULTS:')[-1].split('CURRENT_GOAL_STATE')[0]
        if self.i == 2:
            assert 'REMEMBER-SUCCESS' in feedback, 'Native remember did not succeed; feedback=' + feedback[-1200:]
        if self.i == 3:
            assert MARKER in feedback, 'Native query did not return the remembered marker; feedback=' + feedback[-1200:]
        commands = ['kiduna {"op":"inspect"}', 'remember ' + MARKER,
                    'query ' + MARKER, 'kiduna {"op":"reply","text":"Native smoke finished"}']
        command = commands[min(self.i, len(commands) - 1)]
        self.i += 1
        SEEN.append(command)
        return command


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_): pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/reserve': result = {'allowed': True}
        elif self.path == '/snapshot': result = {'goal': {'status': 'active', 'objective': 'Offline smoke'}}
        elif self.path == '/receive': result = {'message': ''}
        elif self.path == '/dispatch':
            result = {'ok': True, 'synthetic': True}
            if body.get('op') == 'reply':
                from pathlib import Path
                Path('/tmp/native-smoke-result.json').write_text(json.dumps({'seen': SEEN, 'dispatch': body}))
        else: result = {'error': 'unknown'}
        raw = json.dumps(result).encode()
        self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers()
        self.wfile.write(raw)


def loadOmegaPlugin():
    threading.Thread(target=ThreadingHTTPServer(('127.0.0.1', 8091), Handler).serve_forever, daemon=True).start()
    providers.registerLLMProvider('Fixture', Fixture())
