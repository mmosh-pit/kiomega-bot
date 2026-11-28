"""Small durable ledger. Transactional single-instance limits and restart fencing."""
import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


class State:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS ledger (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL)')
        self.db.execute('INSERT OR IGNORE INTO ledger VALUES(1,?)', (encoded({'goal': None, 'offset': None, 'calls': {}}),))

    def read(self):
        with self.lock:
            return json.loads(self.db.execute('SELECT body FROM ledger WHERE id=1').fetchone()[0])

    @contextmanager
    def edit(self, kind, detail=None):
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                data = self.read()
                yield data
                self.db.execute('UPDATE ledger SET body=? WHERE id=1', (encoded(data),))
                self.db.execute('INSERT INTO events(at,kind,body) VALUES(?,?,?)', (time.time(), kind, encoded(detail or {})))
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
