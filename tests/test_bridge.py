import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest

from bot_bridge.backend import ApiError, Backend
from bot_bridge.config import Settings, base_url
from bot_bridge.service import Service
from bot_bridge.state import State
from bot_bridge.telegram import Telegram


class Messages:
    def __init__(self):
        self.sent, self.inbox = [], []
        self.typing = False
        self.typing_starts = 0

    def send(self, text): self.sent.append(text)
    def receive(self): return self.inbox.pop(0) if self.inbox else ''
    def start_typing(self, deadline):
        self.typing = True
        self.typing_starts += 1
    def stop_typing(self): self.typing = False


class ContractBackend:
    """Fixture matching the inspected routes; not a live Kiduna server."""
    def __init__(self):
        self.wallet = 'test-wallet'
        self.calls = []
        self.rows = []
        self.lost_response = False
        self.during_decide = lambda: None

    def __call__(self, method, url, body, headers):
        self.calls.append((method, url, copy.deepcopy(body), headers))
        if url.endswith('/is-auth'):
            return 200, {'data': {'is_auth': True, 'user': {'wallet': self.wallet}}}
        if url.endswith('/dunas/mine'):
            return 200, {'memberships': [{'id': 'alpha'}, {'id': 'beta'}]}
        if url.endswith('/decisions/actions'):
            self.during_decide()
            duna = url.split('/dunas/')[1].split('/')[0]
            action = {'id': 'pa_fixture', 'duna_id': duna, 'title': 'Join the chapter', 'kind': 'join a chapter',
                      'effect_class': 'binding', 'payload': {'type': 'join_chapter', 'chapter_id': 'chapter-1'},
                      'chapter_id': 'chapter-1', 'what_will_happen': 'Join after your confirmation',
                      'for_whom': 'you', 'next_owner': 'you', 'sharing_rule': 'DUNA', 'blocker': 'Nothing',
                      'confirmation_rule': 'Needs your yes', 'proposed_confirmer': 'you',
                      'rule_check': {'result': 'needs_confirmation', 'confirm_by': {'who': 'you', 'label': 'you'}}}
            return 200, {'guideLive': True, 'actions': [action], 'decision': {'logId': 'decision-fixture'}}
        if '/activities/guide%3A' in url:
            return 200, {'actions': copy.deepcopy(self.rows)}
        if method == 'GET' and '/internal/guide-steps?' in url:
            return 200, {'actions': copy.deepcopy(self.rows)}
        if method == 'POST' and url.endswith('/internal/guide-steps'):
            had = next((x for x in self.rows if x['idempotency_key'] == body['idempotency_key']), None)
            if had:
                return 409, {'error': 'key_used', 'action': had, 'card': {'id': had['id']}}
            action = {**body, 'id': 'stored-1', 'stored_status': 'draft', 'status': 'needs_you',
                      'confirmation': {'status': 'open', 'confirm_by': {'who': 'you'}}}
            self.rows.append(action)
            if self.lost_response:
                raise ApiError('unavailable')
            return 201, {'action': action, 'card': {'id': action['id'], 'activityId': 'guide:alpha'}}
        raise AssertionError((method, url))


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'state.sqlite'
        self.state = State(self.path)
        self.config = Settings(owner='123', backend_url='https://backend.test', ki_url='https://ki.test',
                               token='private-token', internal_key='private-internal-key', writes=True)
        self.transport = ContractBackend()
        self.api = Backend(self.config, self.transport)
        self.messages = Messages()
        self.service = Service(self.state, self.api, self.messages, self.config)

    def tearDown(self):
        self.state.close()
        self.tmp.cleanup()

    def start(self, duna='alpha'):
        return self.state.start(duna, 'Find a supported next step for this chapter goal')

    def decide(self):
        return self.service.dispatch({'op': 'decide', 'point': 'chapter', 'message': 'Help start the local chapter'})

    def publish(self):
        return self.service.dispatch({'op': 'publish', 'proposal_id': 'pa_fixture'})

    def test_decisions_are_me_only_and_backend_rules_still_hold(self):
        self.start()
        self.decide()
        self.publish()
        result = self.service.dispatch({'op': 'observe'})
        self.assertEqual('draft', result['observed']['pa_fixture']['stored_status'])
        with self.assertRaises(ValueError): self.service.dispatch({'op': 'complete'})
        asks = [x for x in self.transport.calls if '/decisions/actions' in x[1]]
        self.assertEqual({'point': 'chapter', 'as': 'me', 'message': 'Help start the local chapter'}, asks[0][2])
        self.assertEqual('Bearer private-token', asks[0][3]['Authorization'])
        writes = [x for x in self.transport.calls if x[0] == 'POST' and '/internal/guide-steps' in x[1]]
        self.assertEqual(1, len(writes))
        self.assertEqual({'x-internal-key': 'private-internal-key'}, writes[0][3])
        self.assertNotIn('status', writes[0][2])
        self.assertNotIn('receipt', writes[0][2])
        self.assertNotIn('private-token', json.dumps(self.service.snapshot()))
        self.assertNotIn('wallet', json.dumps(self.service.snapshot()))

    def test_empty_observation_is_recorded_and_next_step_is_a_decision(self):
        self.start()
        self.assertEqual('inspect', self.service.snapshot()['goal']['recommended_next_step'])
        self.service.dispatch({'op': 'observe'})
        snapshot = self.service.snapshot()['goal']
        self.assertEqual({}, snapshot['observed'])
        self.assertEqual(1, snapshot['progress']['observation_count'])
        self.assertGreater(snapshot['progress']['last_observed_at'], 0)
        self.assertEqual('plan', snapshot['recommended_next_step'])
        self.service.dispatch({'op': 'plan', 'steps': ['Request a real Guide decision']})
        self.assertEqual('decide', self.service.snapshot()['goal']['recommended_next_step'])
        self.assertEqual(0, self.state.read()['goal']['decision_count'])

    def test_unchanged_observation_loop_holds_without_writing_and_survives_restart(self):
        self.start()
        for _ in range(3):
            result = self.service.dispatch({'op': 'inspect'})
        self.assertTrue(result['held'])
        self.assertEqual('paused', self.state.read()['goal']['status'])
        self.assertFalse(self.state.reserve(24, 40))
        self.assertFalse(any(c[0] == 'POST' for c in self.transport.calls))
        self.assertIn('loop was stopped', self.messages.sent[-1])
        self.state.close()
        self.state = State(self.path)
        self.assertEqual(3, self.state.read()['goal']['progress']['observation_count'])
        self.state.control('resume')
        self.assertEqual(0, self.state.read()['goal']['progress']['unchanged_observations'])

    def test_wait_allows_a_later_fresh_check_without_triggering_loop_hold(self):
        self.start()
        for _ in range(3):
            self.service.dispatch({'op': 'observe'})
            self.service.dispatch({'op': 'wait', 'reason': 'Waiting for actual backend changes'})
        self.assertEqual('active', self.state.read()['goal']['status'])
        self.assertGreater(self.state.read()['goal']['next_check'], 0)
        self.assertFalse(self.state.reserve(24, 40))

    def test_empty_decision_is_recorded_and_recommends_waiting(self):
        self.start()
        self.service.dispatch({'op': 'inspect'})
        self.service.dispatch({'op': 'plan', 'steps': ['Ask the Guide']})
        original = self.transport.__call__
        def empty_decision(method, url, body, headers):
            if '/decisions/actions' in url:
                return 200, {'guideLive': True, 'actions': [], 'heldBack': [{'reason': 'No allowed step'}]}
            return original(method, url, body, headers)
        self.api.transport = empty_decision
        self.decide()
        snapshot = self.service.snapshot()['goal']
        self.assertEqual(1, snapshot['decision_count'])
        self.assertEqual(0, snapshot['progress']['last_decision']['action_count'])
        self.assertEqual(1, snapshot['progress']['last_decision']['held_back_count'])
        self.assertEqual('explain_no_actions_and_wait', snapshot['recommended_next_step'])
        self.assertEqual({}, snapshot['proposals'])

    def test_actual_completed_receipts_allow_step_completion(self):
        self.start(); self.decide(); self.publish()
        self.transport.rows[0]['stored_status'] = 'done'
        self.service.dispatch({'op': 'observe'})
        self.service.dispatch({'op': 'complete'})
        self.assertEqual('completed', self.state.read()['goal']['status'])

    def test_complete_rechecks_backend_and_rejects_a_missing_receipt(self):
        self.start(); self.decide(); self.publish()
        self.transport.rows[0]['stored_status'] = 'done'
        self.service.dispatch({'op': 'observe'})
        self.transport.rows.clear()
        with self.assertRaises(ValueError): self.service.dispatch({'op': 'complete'})
        self.assertEqual('active', self.state.read()['goal']['status'])

    def test_model_cannot_supply_http_approval_or_rewrite_a_proposal(self):
        self.start()
        for request in ({'op': 'approve', 'action_id': 'x'}, {'op': 'http', 'url': 'https://bad.test'},
                        {'op': 'publish', 'proposal_id': 'invented'},
                        {'op': 'decide', 'point': 'reply', 'message': 'hi', 'as': 'none'},
                        {'op': 'publish', 'proposal_id': 'pa_fixture', 'payload': {'type': 'send'}}):
            with self.assertRaises(ValueError): self.service.dispatch(request)
        self.assertFalse(any(x[0] != 'GET' or not x[1].endswith('/is-auth') for x in self.transport.calls))

    def test_any_valid_duna_and_optional_operator_allowlist(self):
        self.assertEqual('another-community', self.config.duna('another-community'))
        for invalid in ('../admin', 'alpha?x=y', 'Alpha', ''):
            with self.assertRaises(ValueError): self.config.duna(invalid)
        self.config.allowed_dunas = ('alpha',)
        with self.assertRaises(ValueError): self.config.duna('beta')
        self.start('alpha'); self.decide()
        self.state.control('cancel')
        self.start('beta')
        with self.assertRaises(ValueError): self.decide()

    def test_goal_duna_can_change_after_previous_goal_ends(self):
        self.start('alpha'); self.decide(); self.state.control('cancel')
        self.start('beta'); self.decide()
        self.assertEqual('beta', self.state.read()['goal']['proposals']['pa_fixture']['action']['duna_id'])

    def test_restart_recovers_saved_plan_and_wait_state(self):
        self.start()
        self.service.dispatch({'op': 'plan', 'steps': ['Ask the Guide', 'Wait for the real confirmation']})
        self.service.dispatch({'op': 'wait', 'reason': 'The app needs your confirmation'})
        self.state.close(); self.state = State(self.path); self.state.recover()
        g = self.state.read()['goal']
        self.assertEqual(2, len(g['plan']))
        self.assertFalse(self.state.reserve(24, 40))
        self.state.control('resume')
        self.assertTrue(self.state.reserve(24, 40))

    def test_interrupted_publish_reconciles_without_a_second_write(self):
        self.start(); self.decide()
        self.transport.lost_response = True
        with self.assertRaises(ApiError): self.publish()
        self.assertEqual('uncertain', self.state.read()['goal']['status'])
        with self.assertRaises(ValueError): self.state.control('resume')
        self.state.close(); self.state = State(self.path); self.state.recover()
        self.service.state = self.state
        self.assertTrue(self.service.reconcile()['ok'])
        self.assertEqual('paused', self.state.read()['goal']['status'])
        self.state.control('resume')
        self.publish()
        writes = [x for x in self.transport.calls if x[0] == 'POST' and '/internal/guide-steps' in x[1]]
        self.assertEqual(1, len(writes))

    def test_missing_receipt_stays_uncertain_and_new_goal_cannot_hide_it(self):
        self.start(); self.decide()
        with self.state.edit('injected_crash') as s: s['goal']['pending'] = 'pa_fixture'
        self.state.recover()
        with self.assertRaises(ValueError): self.service.reconcile()
        self.state.control('cancel')
        with self.assertRaises(ValueError): self.start('beta')

    def test_pause_during_decision_fences_the_late_result(self):
        self.start()
        self.transport.during_decide = lambda: self.state.control('pause')
        with self.assertRaises(ValueError): self.decide()
        self.assertEqual('paused', self.state.read()['goal']['status'])
        self.assertEqual({}, self.state.read()['goal']['proposals'])

    def test_rotated_account_does_not_inherit_goal_authority(self):
        self.start(); self.decide()
        self.transport.wallet = 'another-wallet'
        with self.assertRaises(ValueError): self.publish()
        self.assertEqual([], self.transport.rows)

    def test_publishing_is_off_by_default_and_expired_proposals_rejected(self):
        self.start(); self.decide(); self.config.writes = False
        with self.assertRaises(ValueError): self.publish()
        self.config.writes = True
        with self.state.edit('expiry') as s: s['goal']['proposals']['pa_fixture']['expires'] = 0
        with self.assertRaises(ValueError): self.publish()
        self.assertEqual([], self.transport.rows)

    def test_model_calls_are_atomically_bounded_and_paused_wakes_are_free(self):
        self.start()
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.state.reserve(3, 40))) for _ in range(12)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(3, sum(results))
        self.state.control('pause')
        self.assertFalse(self.state.reserve(24, 40))

    def test_no_goal_means_no_background_models_and_no_backend_calls(self):
        self.assertFalse(self.service.reserve())
        with self.assertRaises(ValueError): self.decide()
        self.assertEqual([], self.transport.calls)

    def test_owner_commands_start_the_goal_and_allow_no_goal_chat_continuation(self):
        self.messages.inbox = ['hello']
        self.assertIn('hello', self.service.receive())
        self.assertTrue(self.service.reserve())
        self.assertTrue(self.service.reserve())  # query -> reply continuation stays available
        self.messages.inbox = ['/goal beta Help coordinate the local chapter']
        self.service.receive()
        self.assertEqual('beta', self.state.read()['goal']['duna'])
        self.messages.inbox = ['/pause']
        self.service.receive()
        self.assertEqual('paused', self.state.read()['goal']['status'])
        self.assertFalse(self.service.reserve())

    def test_repeated_owner_messages_get_unique_native_loop_envelopes(self):
        self.messages.inbox = ['hello', 'hello']
        first, second = self.service.receive(), self.service.receive()
        self.assertNotEqual(first, second)
        self.assertIn('hello', first)
        self.assertIn('hello', second)

    def test_secret_redaction_does_not_corrupt_json(self):
        self.config.token = 'a"secret\\value'
        result = self.service.clean({'text': self.config.token, 'owner_wallet': 'wallet'})
        self.assertEqual({'text': '[redacted]'}, result)

    def test_telegram_conflict_also_pauses_goal_execution(self):
        self.start()
        self.service.telegram = Telegram(self.config, self.state,
            lambda *_args, **_kwargs: (409, {'ok': False, 'error_code': 409}))
        with self.assertRaises(ValueError): self.service.receive()
        self.assertEqual('paused', self.state.read()['goal']['status'])
        self.assertFalse(self.service.reserve())


class TelegramTests(unittest.TestCase):
    def test_groups_other_users_and_bots_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = State(Path(tmp) / 'state.db')
            def update(i, user, chat, kind='private', bot=False):
                return {'update_id': i, 'message': {'text': 'message-' + str(i),
                    'from': {'id': user, 'is_bot': bot}, 'chat': {'id': chat, 'type': kind}}}
            batch = [update(1, 123, -2, 'group'), update(2, 777, 777), update(3, 123, 123, bot=True), update(4, 123, 123)]
            t = Telegram(Settings(owner='123', telegram_token='1:secret'), state,
                         lambda *_args, **_kwargs: (200, {'ok': True, 'result': batch}))
            self.assertEqual('message-4', t.receive())
            self.assertEqual(5, state.read()['offset'])
            state.close()

    def test_conflict_stops_polling_without_revealing_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = State(Path(tmp) / 'state.db')
            def conflict(*_args, **_kwargs): raise ApiError(409)
            t = Telegram(Settings(owner='123'), state, conflict)
            with self.assertRaises(ValueError): t.receive()
            self.assertTrue(t.stopped)
            self.assertEqual('', t.receive())
            state.close()

    def test_telegram_conflict_http_response_is_also_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = State(Path(tmp) / 'state.db')
            t = Telegram(Settings(owner='123'), state,
                         lambda *_args, **_kwargs: (409, {'ok': False, 'error_code': 409}))
            with self.assertRaises(ValueError): t.receive()
            self.assertTrue(t.stopped)
            state.close()

    def test_url_and_settings_validation(self):
        for url in ('https://user:pass@host', 'file:///etc/passwd', 'https://host/path', 'https://host?token=x'):
            with self.assertRaises(ValueError): base_url(url)
        self.assertEqual('http://host.docker.internal:8000', base_url('http://host.docker.internal:8000/'))


if __name__ == '__main__': unittest.main()
