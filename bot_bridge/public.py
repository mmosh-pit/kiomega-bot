"""One Telegram poller, private per-chat ledgers, and a bounded Omega scheduler."""
import copy
from dataclasses import replace
import re
import threading
import time

from .backend import Backend, ApiError, request
from .service import Service
from .state import State
from .telegram import Telegram

SESSION = re.compile(r'^[1-9][0-9]{0,19}$')
DIRECT = {'/start', '/help', '/status', '/dunas', '/pause', '/cancel', '/reconcile'}


class QueuedTelegram(Telegram):
    """Replies are fixed to this chat; only the registry polls Telegram."""
    def receive(self):
        if self.stopped:
            return ''
        with self.state.lock:
            row = self.state.db.execute('SELECT id FROM public_inbox WHERE session=? ORDER BY id LIMIT 1',
                                        (self.config.owner,)).fetchone()
        if not row:
            return ''
        with self.state.edit('telegram_message_claimed'):
            row = self.state.db.execute('SELECT id,message FROM public_inbox WHERE session=? ORDER BY id LIMIT 1',
                                        (self.config.owner,)).fetchone()
            if not row:
                return ''
            self.state.db.execute('DELETE FROM public_inbox WHERE id=?', (row[0],))
            return row[1]


class PublicRegistry:
    def __init__(self, config, path, root, transport=request):
        self.config, self.path, self.root, self.transport = config, path, root, transport
        self.lock = threading.RLock()
        self.services = {}
        self.current = None
        self.processing = set()
        self.inference = {}
        self.blocked = set()
        self.closed = threading.Event()
        self.poller = Telegram(config, root, transport)
        self.thread = None
        # Preserve the previous owner's saved goal; other chats start empty.
        legacy = root.read()
        owner = self.service(config.owner)
        if not legacy.get('public_owner_migrated'):
            with owner.state.edit('private_owner_migrated') as saved:
                if not saved.get('goal'):
                    saved['goal'] = copy.deepcopy(legacy.get('goal'))
            with root.edit('public_mode_enabled') as saved:
                for day, calls in legacy.get('calls', {}).items():
                    root.db.execute('INSERT INTO public_budget VALUES(?,?) ON CONFLICT(day) DO UPDATE SET calls=max(calls,excluded.calls)', (day, calls))
                saved['public_owner_migrated'] = True
        owner.state.recover()

    def service(self, session, *, existing=False):
        if not isinstance(session, str) or not SESSION.fullmatch(session):
            raise ValueError('Invalid chat session')
        with self.lock:
            if session not in self.services:
                if existing:
                    with self.root.lock:
                        found = self.root.db.execute('SELECT 1 FROM public_ledger WHERE session=?', (session,)).fetchone()
                    if not found: raise ValueError('Unknown chat session')
                state = State(self.path, session=session)
                state.recover()
                config = replace(self.config, owner=session)
                telegram = QueuedTelegram(config, state, self.transport)
                self.services[session] = Service(state, Backend(config), telegram, config)
            return self.services[session]

    def ingest(self, updates):
        for update in updates:
            uid = update.get('update_id')
            if not isinstance(uid, int) or uid < 0: continue
            message = update.get('message') or {}
            sender, chat = message.get('from') or {}, message.get('chat') or {}
            session = str(chat.get('id', ''))
            accepted = (SESSION.fullmatch(session) and chat.get('type') == 'private'
                        and str(sender.get('id')) == session and not sender.get('is_bot')
                        and isinstance(message.get('text'), str) and message['text'].strip())
            if accepted:
                self.service(session)
                self.blocked.discard(session)
            with self.root.edit('telegram_public_update') as saved:
                if saved.get('offset') is not None and uid < saved['offset']: continue
                if accepted:
                    count = self.root.db.execute('SELECT count(*) FROM public_inbox WHERE session=?', (session,)).fetchone()[0]
                    if count < 5:
                        self.root.db.execute('INSERT INTO public_inbox(session,message) VALUES(?,?)', (session, message['text'][:2500]))
                saved['offset'] = uid + 1

    def pending(self):
        with self.root.lock:
            return self.root.db.execute('SELECT session,min(id) FROM public_inbox GROUP BY session ORDER BY min(id)').fetchall()

    def select(self, running):
        if self.poller.stopped: return None
        if running:
            service = self.service(running, existing=True)
            busy = (service.operations.locked() or self.inference.get(running, 0) > time.monotonic()
                    or service.reply_credit and time.monotonic() < service.dialogue_until
                    and (service.human_pending or service.dialogue_calls > 0))
            if busy:
                self.current = running
                return running
        for session, _ in self.pending():
            if session not in self.processing and session not in self.blocked:
                self.current = session
                return session
        # Goals continue from durable state, but do not reserve a worker while
        # waiting. Read-only scheduled checks run independently in tick().
        with self.root.lock:
            sessions = [r[0] for r in self.root.db.execute('SELECT session FROM public_ledger')]
        for session in sessions:
            if session in self.processing or session in self.blocked: continue
            service = self.service(session, existing=True)
            saved = service.state.read(); goal = saved.get('goal')
            day = time.strftime('%Y-%m-%d', time.gmtime())
            if (goal and goal['status'] == 'active' and not goal.get('pending')
                    and saved['calls'].get(day, 0) < self.config.daily_cap and goal['calls'] < self.config.goal_cap
                    and (not goal.get('next_check') or goal['next_check'] <= time.time()
                         or goal.get('progress', {}).get('replan_pending'))):
                self.current = session
                return session
        self.current = None
        return None

    def route(self, session, path, body):
        if self.poller.stopped: raise ValueError('Telegram polling stopped after a conflict; operator review required')
        service = self.service(session, existing=True)
        # Only the currently assigned native worker can run model operations.
        if session != self.current: raise ValueError('This chat is not assigned to the Omega worker')
        if path == '/snapshot': return service.snapshot()
        if path == '/receive': return {'message': service.receive()}
        if path == '/reserve':
            allowed = service.reserve()
            self.inference[session] = time.monotonic() + 50 if allowed else 0
            return {'allowed': allowed}
        try:
            if path == '/dispatch': return service.dispatch(body)
            if path == '/model-failed' and body.get('reason') in ('provider_failed', 'invalid_command'):
                service.held('Omega returned no supported answer; please retry or review /status')
                return {'ok': True}
            raise ValueError('Unsupported worker operation')
        finally:
            self.inference[session] = 0

    def failed(self, session):
        service = self.service(session, existing=True)
        self.blocked.add(session)
        self.inference[session] = 0
        service.held('The Omega worker stopped. Review /status and retry your request; an interrupted action is not confirmed')

    def tick(self):
        if self.poller.stopped: return
        now = time.monotonic()
        if now >= self.poller.next_poll:
            self.poller.next_poll = now + 2
            try:
                result = self.poller.call('getUpdates', {'offset': self.root.read()['offset'], 'timeout': 0,
                                          'limit': 5, 'allowed_updates': ['message']}, timeout=10)
                if result.get('ok'): self.ingest(result.get('result') or [])
            except ApiError as exc:
                if exc.status == 409:
                    self.poller.stopped = True
                    for service in list(self.services.values()):
                        service.telegram.stopped = True
                        service.held('Telegram poll conflict; polling stopped for operator review')
                    return
        for session, _ in self.pending():
            if session == self.current: continue
            service = self.service(session, existing=True)
            with service.state.lock:
                row = service.state.db.execute('SELECT message FROM public_inbox WHERE session=? ORDER BY id LIMIT 1', (session,)).fetchone()
            if row and row[0].partition(' ')[0] in DIRECT:
                with self.lock: self.processing.add(session)
                try: service.receive()
                finally:
                    with self.lock: self.processing.discard(session)
                break
        # Read-only checks remain active even when no native worker is running
        # or the shared daily model budget has been exhausted.
        for service in list(self.services.values()):
            try: service.poll_background()
            except Exception: pass  # A failing chat must not stop other chats.

    def start(self):
        def run():
            while not self.closed.is_set():
                try: self.tick()
                except Exception: pass  # Polling/network errors retry; no payloads are logged.
                self.closed.wait(.5)
        self.thread = threading.Thread(target=run, name='public-telegram', daemon=True)
        self.thread.start()

    def close(self):
        self.closed.set()
        if self.thread: self.thread.join(timeout=12)
        self.poller.close()
        for service in list(self.services.values()):
            service.telegram.close()
            service.state.close()
