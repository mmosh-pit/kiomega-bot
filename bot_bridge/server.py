import hmac
import json
import os
import fcntl
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .backend import Backend
from .config import Settings
from .service import Service
from .state import State, encoded
from .telegram import Telegram
from .public import PublicRegistry


def main():
    os.umask(0o077)
    c = Settings.environment()
    if not c.owner.isdigit() or int(c.owner) <= 0 or not c.telegram_token:
        raise SystemExit('Configure a numeric Telegram owner and bot token first')
    if c.public and c.writes:
        raise SystemExit('Public QA demo requires KIDUNA_WRITES=off')
    key = Path('/run/secrets/bridge_key').read_text().strip()
    if len(key) < 32:
        raise SystemExit('Missing private bridge capability key')
    path = Path(os.getenv('BOT_STATE_PATH', '/data/state.sqlite3'))
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = open(str(path) + '.lock', 'a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    state = State(path)
    with state.edit('owner_checked') as saved:
        if saved.get('owner') not in (None, c.owner):
            raise SystemExit('This state belongs to another Telegram owner; use separate volumes')
        saved['owner'] = c.owner
    state.recover()
    public = PublicRegistry(c, path, state) if c.public else None
    service = None if public else Service(state, Backend(c), Telegram(c, state), c)
    if public: public.start()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, status, result):
            data = encoded(result).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if not hmac.compare_digest(self.headers.get('Authorization', ''), 'Bearer ' + key):
                return self.reply(401, {'error': 'unauthorized'})
            body = {}
            target = service
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 12000:
                    raise ValueError('Invalid request size')
                body = json.loads(self.rfile.read(size))
                session = self.headers.get('X-Kiduna-Session', '')
                if public:
                    if self.path == '/session' and not session:
                        result = {'session': public.select(body.get('running'))}
                    elif self.path == '/worker-exit' and not session:
                        public.failed(body.get('session'))
                        result = {'ok': True}
                    elif self.path == '/snapshot' and not session:
                        result = {'public_mode': True, 'polling_stopped': public.poller.stopped}
                    else:
                        target = public.service(session, existing=True)
                        result = public.route(session, self.path, body)
                elif self.path == '/snapshot':
                    result = service.snapshot()
                elif self.path == '/receive':
                    result = {'message': service.receive()}
                elif self.path == '/reserve':
                    result = {'allowed': service.reserve()}
                elif self.path == '/dispatch':
                    result = service.dispatch(body)
                elif self.path == '/model-failed' and body.get('reason') in ('provider_failed', 'invalid_command'):
                    service.held('Omega model returned no supported command; check provider/model access and then resume')
                    result = {'ok': True}
                else:
                    return self.reply(404, {'error': 'not_found'})
                return self.reply(200, result)
            except ValueError as exc:
                if target: target.telegram.stop_typing()
                reason = target.clean(str(exc)) if target else 'Invalid public session or operation'
                if target and self.path == '/dispatch' and isinstance(body, dict) and body.get('op') in ('inspect', 'observe', 'decide', 'publish'):
                    try:
                        target.held(reason)
                    except Exception:
                        pass
                return self.reply(409, {'error': 'operation_held', 'reason': reason})
            except (TypeError, KeyError):
                if target: target.telegram.stop_typing()
                return self.reply(409, {'error': 'invalid_operation'})
            except Exception:
                if target: target.telegram.stop_typing()
                return self.reply(503, {'error': 'bridge_unavailable'})

    print('Kiduna bridge ready; credentials and message bodies are not logged.', flush=True)
    try:
        ThreadingHTTPServer(('0.0.0.0', 8091), Handler).serve_forever()
    finally:
        if public: public.close()
        else: service.telegram.close()
        state.close()


if __name__ == '__main__':
    main()
