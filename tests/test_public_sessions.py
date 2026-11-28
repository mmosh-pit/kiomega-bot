import concurrent.futures
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from bot_bridge.config import Settings
from bot_bridge.backend import ApiError
from bot_bridge.public import PublicRegistry
from bot_bridge.state import State


def update(number, sender, message, chat_type='private', chat=None, bot=False):
    return {'update_id': number, 'message': {'text': message, 'from': {'id': sender, 'is_bot': bot},
                                           'chat': {'id': sender if chat is None else chat, 'type': chat_type}}}


class PublicSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'state.sqlite3'
        self.root = State(self.path)
        self.sent, self.polled = [], []
        def transport(method, url, body, headers, **kwargs):
            if url.endswith('/getUpdates'):
                self.polled.append(body);return 200, {'ok': True, 'result': []}
            self.sent.append((url.rsplit('/', 1)[-1], body))
            return 200, {'ok': True}
        self.config = Settings(owner='111', telegram_token='123:synthetic', public=True)
        self.registry = PublicRegistry(self.config, self.path, self.root, transport)

    def tearDown(self):
        self.registry.close();self.root.close();self.tmp.cleanup()

    def test_every_human_private_chat_can_start_and_reply_goes_to_that_chat(self):
        self.registry.ingest([update(1, 222, '/start')]);self.registry.tick()
        replies = [body for method, body in self.sent if method == 'sendMessage']
        self.assertEqual([222], [r['chat_id'] for r in replies])
        self.assertIn('anyone can message', replies[0]['text'])
        self.assertIn('context are shared', replies[0]['text'])
        self.assertIsNone(self.registry.service('222').state.read()['goal'])

    def test_groups_bots_and_mismatched_identities_are_ignored(self):
        self.registry.ingest([update(1, 222, 'group', 'group', -3), update(2, 333, 'bot', bot=True), update(3, 444, 'spoof', chat=555)])
        self.assertEqual([], self.registry.pending())
        self.assertEqual(4, self.root.read()['offset'])
        self.assertEqual([], self.sent)

    def test_duplicate_updates_are_not_delivered_twice(self):
        message = update(1, 222, 'Hello privately')
        self.registry.ingest([message, message])
        service = self.registry.service('222')
        self.assertEqual('Hello privately', service.telegram.receive())
        self.assertEqual('', service.telegram.receive())
        self.assertEqual([], self.polled, 'Chat workers must never call getUpdates')

    def test_telegram_conflict_stops_all_public_polling_and_workers(self):
        service = self.registry.service('222')
        service.state.start('alpha', 'Wait for actual backend evidence')
        def conflict(*args, **kwargs): raise ApiError(409)
        self.registry.poller.transport = conflict
        self.registry.tick()
        self.assertTrue(self.registry.poller.stopped)
        self.assertTrue(service.telegram.stopped)
        self.assertEqual('paused', service.state.read()['goal']['status'])
        self.assertIsNone(self.registry.select('222'))
        with self.assertRaises(ValueError):self.registry.route('222', '/reserve', {})

    def test_users_cannot_view_or_cancel_each_others_goals(self):
        alice = self.registry.service('111');bob = self.registry.service('222')
        alice.state.start('alpha', 'Private Alice goal stays in her own session')
        self.registry.ingest([update(1, 222, '/status')]);self.registry.tick()
        reply = [body for method, body in self.sent if method == 'sendMessage'][-1]
        self.assertEqual(222, reply['chat_id'])
        self.assertNotIn('Private Alice', reply['text'])
        self.registry.ingest([update(2, 222, '/cancel')]);self.registry.tick()
        self.assertEqual('active', alice.state.read()['goal']['status'])
        self.assertIsNone(bob.state.read()['goal'])

    def test_worker_cannot_operate_another_unassigned_or_unknown_session(self):
        self.registry.ingest([update(1, 111, 'First question'), update(2, 222, 'Second question')])
        self.assertEqual('111', self.registry.select(None))
        with self.assertRaises(ValueError): self.registry.route('222', '/snapshot', {})
        with self.assertRaises(ValueError): self.registry.route('999', '/snapshot', {})
        self.assertEqual(222, int(self.registry.service('222').config.owner))

    def test_worker_holds_current_turn_then_switches_without_leaking_messages(self):
        self.registry.ingest([update(1, 111, 'Private Alice question'), update(2, 222, 'Private Bob question')])
        self.registry.select(None)
        envelope = self.registry.route('111', '/receive', {})['message']
        self.assertIn('Private Alice', envelope)
        self.assertNotIn('Private Bob', envelope)
        self.assertEqual('111', self.registry.select('111'))
        self.assertTrue(self.registry.route('111', '/reserve', {})['allowed'])
        self.registry.route('111', '/dispatch', {'op': 'reply', 'text': 'Answer for Alice'})
        self.assertEqual('222', self.registry.select('111'))
        envelope = self.registry.route('222', '/receive', {})['message']
        self.assertIn('Private Bob', envelope)
        self.assertNotIn('Private Alice', envelope)
        self.assertEqual(111, [body for method, body in self.sent if method == 'sendMessage'][-1]['chat_id'])

    def test_shared_daily_budget_is_atomic_across_different_chat_ledgers(self):
        states = [self.registry.service(str(i)).state for i in range(111, 119)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            admitted = list(pool.map(lambda state: state.reserve(3, 40, human=True), states))
        self.assertEqual(3, sum(admitted))
        self.assertFalse(states[0].reserve(3, 40, human=True))
        self.assertEqual(3, sum(states[-1].read()['calls'].values()))

    def test_sessions_and_global_quota_survive_restart(self):
        alice = self.registry.service('111');bob = self.registry.service('222')
        alice.state.start('alpha', 'Alice persistent goal')
        bob.state.start('beta', 'Bob persistent goal')
        self.assertTrue(alice.state.reserve(1, 40, human=True))
        self.registry.close()
        self.registry = PublicRegistry(self.config, self.path, self.root, lambda *args, **kwargs: (200, {'ok': True, 'result': []}))
        self.assertEqual('Alice persistent goal', self.registry.service('111').state.read()['goal']['objective'])
        self.assertEqual('Bob persistent goal', self.registry.service('222', existing=True).state.read()['goal']['objective'])
        self.assertFalse(self.registry.service('222').state.reserve(1, 40, human=True))

    def test_previous_owner_goal_and_budget_are_migrated_without_deleting_legacy(self):
        self.registry.close()
        with self.root.edit('legacy_fixture') as saved:
            saved.pop('public_owner_migrated', None)
            saved['goal'] = {'id': 'legacy-private', 'status': 'paused', 'pending': None}
            saved['calls'] = {time.strftime('%Y-%m-%d', time.gmtime()): 24}
        self.registry = PublicRegistry(self.config, self.path, self.root)
        self.assertEqual('legacy-private', self.registry.service('111').state.read()['goal']['id'])
        self.assertEqual('legacy-private', self.root.read()['goal']['id'])
        self.assertIsNone(self.registry.service('222').state.read()['goal'])
        self.assertFalse(self.registry.service('222').state.reserve(24, 40, human=True))

    def test_background_read_only_checks_do_not_need_a_native_worker(self):
        service = self.registry.service('222')
        with patch.object(service, 'poll_background') as check:
            self.registry.tick()
            check.assert_called_once()

    def test_native_memory_and_chroma_paths_are_separate_and_session_cannot_traverse(self):
        source = Path(__file__).resolve().parents[1] / 'omega'
        spec = importlib.util.spec_from_file_location('public_runner_test', source / 'public_runner.py')
        runner = importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)
        root = Path(self.tmp.name) / 'Omega';(root/'config').mkdir(parents=True)
        with patch.object(runner, 'ROOT', root), patch.object(runner, 'SOURCE', source), patch.object(runner.os, 'chown'), patch.dict(runner.os.environ, {'OMEGA_MODEL':'synthetic-model'}):
            a, env_a = runner.prepare('111');b, env_b = runner.prepare('222')
            self.assertNotEqual(env_a['CHROMA_DB_PATH'], env_b['CHROMA_DB_PATH'])
            self.assertIn('kidunaSession=111', a)
            self.assertNotIn('OPENAI_API_KEY', env_a)
            self.assertNotEqual(a[-2], b[-2])
            self.assertIn('sessions/111', (root/'config/public-111.yaml').read_text())
            self.assertNotIn('sessions/222', (root/'config/public-111.yaml').read_text())
            with self.assertRaises(ValueError):runner.prepare('../111')
