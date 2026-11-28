from pathlib import Path
import tempfile
import unittest

from bot_bridge.backend import Backend, ApiError
from bot_bridge.config import Settings
from bot_bridge.service import Service
from bot_bridge.state import State


class Messages:
    def send(self, _text): pass
    def receive(self): return ''
    def start_typing(self, _deadline): pass
    def stop_typing(self): pass


class PublicApiTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.status = 200
        self.config = Settings(api_url='https://agents.test', token='my-kiduna-login', writes=True)
        def transport(method, url, body, headers, **kwargs):
            self.calls.append((method, url, body, headers))
            if url.endswith('/v1/me'): return 200, {'wallet': 'my-wallet'}
            if '/decisions/actions' in url: return 200, {'guideLive': True, 'actions': [{'id': 'pa_one'}]}
            if '/action-receipts/' in url or method == 'POST' and url.endswith('/actions'):
                return self.status, {'action': {'id': 'stored-one'}} if self.status == 200 else {'status': 'uncertain', 'request_id': 'req_one'}
            if url.endswith('/v1/chat'):
                return self.status, {'response': 'Ki answered', 'request_id': 'req_one', 'actionCards': [{'id': 'stored-one'}]} if self.status == 200 else {'status': 'uncertain', 'request_id': 'req_one'}
            return 200, {'actions': [], 'memberships': []}
        self.api = Backend(self.config, transport)

    def test_remote_connection_uses_one_url_and_only_the_persons_token(self):
        self.assertEqual('my-wallet', self.api.identity())
        self.api.dunas(); self.api.decide('alpha', 'chapter', 'Help the chapter'); self.api.steps('alpha')
        self.api.publish('alpha', 'ignored-caller-wallet', {'id': 'pa_one', 'payload': {'type': 'ignored'}})
        self.api.reconcile('alpha', 'ignored-caller-wallet', 'pa_one')
        self.assertTrue(all(x[1].startswith(self.config.api_url + '/v1/') for x in self.calls))
        self.assertTrue(all(x[3] == {'Authorization': 'Bearer my-kiduna-login'} for x in self.calls))
        written = next(x for x in self.calls if x[0] == 'POST' and x[1].endswith('/actions') and '/decisions/' not in x[1])
        self.assertEqual({'proposal_id': 'pa_one'}, written[2])
        self.assertFalse(any('/internal/' in x[1] for x in self.calls))

    def test_unknown_publication_does_not_fall_back_to_internal_writes(self):
        self.status = 202
        with self.assertRaises(ValueError): self.api.publish('alpha', 'wallet', {'id': 'pa_one'})
        self.assertEqual(1, len(self.calls))
        with self.assertRaises(ValueError): self.api.reconcile('alpha', 'wallet', 'pa_one')

    def test_known_api_refusal_pauses_without_an_unreconcilable_pending_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = State(Path(tmp) / 'state.db')
            state.start('alpha', 'Prepare the chapter through the real API')
            with state.edit('fixture') as s:
                s['goal']['proposals']['pa_one'] = {'expires': __import__('time').time() + 900,
                    'action': {'id': 'pa_one', 'effect_class': 'binding', 'rule_check': {'result': 'needs_confirmation'}}}
            self.status = 403
            service = Service(state, self.api, Messages(), self.config)
            with self.assertRaises(ApiError): service.dispatch({'op': 'publish', 'proposal_id': 'pa_one'})
            self.assertEqual('paused', state.read()['goal']['status'])
            self.assertIsNone(state.read()['goal']['pending'])
            state.control('resume')
            state.close()

    def test_ki_chat_passes_a_stable_idempotency_key_and_actual_answer(self):
        answer = self.api.ask('Hello Ki', 'stable-request-key', 'alpha')
        self.assertEqual('Ki answered', answer['response'])
        self.assertEqual('stable-request-key', self.calls[-1][3]['Idempotency-Key'])
        self.assertEqual({'message': 'Hello Ki', 'duna_id': 'alpha'}, self.calls[-1][2])
        self.status = 202
        self.assertEqual('uncertain', self.api.ask('Hello Ki', 'stable-request-key')['status'])

    def test_omega_can_ask_ki_without_creating_a_goal_but_requires_owner_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = State(Path(tmp) / 'state.db')
            service = Service(state, self.api, Messages(), self.config)
            with self.assertRaises(ValueError): service.dispatch({'op': 'ask', 'message': 'Hello Ki'})
            service.new_request('Ask Ki to help me')
            first = service.dispatch({'op': 'ask', 'message': 'Help me'})
            key = self.calls[-1][3]['Idempotency-Key']
            second = service.dispatch({'op': 'ask', 'message': 'Help me'})
            self.assertEqual(key, self.calls[-1][3]['Idempotency-Key'])
            self.assertEqual(first, second)
            self.assertIsNone(state.read()['goal'])
            state.close()

    def test_goal_records_ki_response_metadata_separately_from_guide_decisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = State(Path(tmp) / 'state.db')
            state.start('alpha', 'Ask Ki and retrieve real Guide decisions')
            service = Service(state, self.api, Messages(), self.config)
            service.dispatch({'op': 'ask', 'message': 'Help me'})
            progress = service.snapshot()['goal']['progress']
            self.assertEqual('answered', progress['last_ki_request']['status'])
            self.assertEqual('req_one', progress['last_ki_request']['request_id'])
            self.assertEqual(0, state.read()['goal']['decision_count'])
            self.assertNotIn('Ki answered', str(state.read()))
            self.status = 202
            service.dispatch({'op': 'ask', 'message': 'Another bounded test'})
            self.assertEqual('uncertain', service.snapshot()['goal']['progress']['last_ki_request']['status'])
            state.close()


if __name__ == '__main__': unittest.main()
