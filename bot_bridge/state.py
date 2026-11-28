"""Small durable ledger. Transactional single-instance limits and restart fencing."""
import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


class QuotaDenied(Exception):
    pass


class State:
    def __init__(self, path, session=None):
        self.lock = threading.RLock()
        self.session = session
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS ledger (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL)')
        self.db.execute('INSERT OR IGNORE INTO ledger VALUES(1,?)', (encoded({'goal': None, 'offset': None, 'calls': {}}),))
        self.db.execute('CREATE TABLE IF NOT EXISTS public_ledger (session TEXT PRIMARY KEY, body TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS public_events (id INTEGER PRIMARY KEY, session TEXT NOT NULL, at REAL NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS public_budget (day TEXT PRIMARY KEY, calls INTEGER NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS public_inbox (id INTEGER PRIMARY KEY, session TEXT NOT NULL, message TEXT NOT NULL)')
        if session is not None:
            self.db.execute('INSERT OR IGNORE INTO public_ledger VALUES(?,?)',
                            (session, encoded({'goal': None, 'offset': None, 'calls': {}})))

    def read(self):
        with self.lock:
            if self.session is None:
                return json.loads(self.db.execute('SELECT body FROM ledger WHERE id=1').fetchone()[0])
            result = json.loads(self.db.execute('SELECT body FROM public_ledger WHERE session=?', (self.session,)).fetchone()[0])
            result['calls'] = dict(self.db.execute('SELECT day,calls FROM public_budget').fetchall())
            return result

    @contextmanager
    def edit(self, kind, detail=None):
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                data = self.read()
                yield data
                if self.session is None:
                    self.db.execute('UPDATE ledger SET body=? WHERE id=1', (encoded(data),))
                    self.db.execute('INSERT INTO events(at,kind,body) VALUES(?,?,?)', (time.time(), kind, encoded(detail or {})))
                else:
                    self.db.execute('UPDATE public_ledger SET body=? WHERE session=?', (encoded(data), self.session))
                    self.db.execute('INSERT INTO public_events(session,at,kind,body) VALUES(?,?,?,?)',
                                    (self.session, time.time(), kind, encoded(detail or {})))
                self.db.execute('COMMIT')
            except BaseException:
                self.db.execute('ROLLBACK')
                raise

    def start(self, duna, objective):
        if not 10 <= len(objective) <= 1500:
            raise ValueError('Goal must contain 10–1500 characters')
        with self.edit('goal_started', {'duna': duna}) as s:
            if s['goal'] and s['goal'].get('pending'):
                raise ValueError('Reconcile the interrupted write before replacing this goal')
            if s['goal'] and s['goal']['status'] not in ('completed', 'cancelled'):
                raise ValueError('Pause/cancel or finish the existing goal first; only one open goal per bot')
            s['goal'] = {'id': uuid.uuid4().hex, 'duna': duna, 'objective': objective,
                         'status': 'active', 'revision': 1, 'calls': 0, 'plan': [], 'proposals': {},
                         'receipts': {}, 'observed': {}, 'pending': None, 'identity': None,
                         'next_check': 0, 'created': time.time(), 'decision_count': 0}
        return self.read()['goal']

    def control(self, action):
        with self.edit('owner_' + action) as s:
            g = s['goal']
            if not g or g['status'] in ('completed', 'cancelled'):
                raise ValueError('No open goal')
            if action == 'resume' and g.get('pending'):
                raise ValueError('An interrupted write needs receipt reconciliation first: /reconcile')
            g['status'] = {'pause': 'paused', 'cancel': 'cancelled', 'resume': 'active'}[action]
            g['revision'] += 1
            g['next_check'] = 0
            g.setdefault('progress', {})['unchanged_observations'] = 0

    def reserve(self, daily_cap, goal_cap, *, human=False):
        day = time.strftime('%Y-%m-%d', time.gmtime())
        if self.session is not None:
            try:
                # The shared budget and this chat's goal counter commit in one
                # SQLite transaction, including across separate State objects.
                with self.edit('model_call_reserved') as s:
                    g = s['goal']
                    if not human and (not g or g['status'] != 'active' or g['next_check'] > time.time()):
                        raise QuotaDenied()
                    active = g and g['status'] == 'active'
                    used = s['calls'].get(day, 0)
                    if used >= daily_cap or active and g['calls'] >= goal_cap:
                        raise QuotaDenied()
                    self.db.execute('INSERT INTO public_budget VALUES(?,?) ON CONFLICT(day) DO UPDATE SET calls=excluded.calls', (day, used + 1))
                    if active: g['calls'] += 1
                return True
            except QuotaDenied:
                return False
        with self.lock:
            s = self.read()
            g = s['goal']
            if not human and (not g or g['status'] != 'active' or g['next_check'] > time.time()):
                return False
            if s['calls'].get(day, 0) >= daily_cap or g and g['calls'] >= goal_cap:
                return False
            with self.edit('model_call_reserved') as s:
                s['calls'] = {day: s['calls'].get(day, 0) + 1}
                if s['goal']:
                    s['goal']['calls'] += 1
        return True

    def recover(self):
        with self.edit('bridge_restarted') as s:
            if s['goal'] and s['goal'].get('pending') and s['goal']['status'] != 'cancelled':
                s['goal']['status'] = 'uncertain'

    def close(self):
        self.db.close()
