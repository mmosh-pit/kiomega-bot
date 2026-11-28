import unittest
from unittest.mock import patch

import test_bridge
from bot_bridge.backend import ApiError
from bot_bridge.service import Service
from bot_bridge.state import State


class NotificationTests(unittest.TestCase):
    setUp = test_bridge.BridgeTests.setUp
    tearDown = test_bridge.BridgeTests.tearDown
    start = test_bridge.BridgeTests.start
    decide = test_bridge.BridgeTests.decide
    publish = test_bridge.BridgeTests.publish

    def wait(self, reason='Nothing changed'):
        self.service.dispatch({'op': 'wait', 'reason': reason})

    def due(self):
        return self.state.read()['goal']['next_check'] + 1

    def test_different_wait_wording_stays_quiet_and_keeps_scheduling(self):
        self.start()
        with patch('bot_bridge.service.time.time', return_value=10000):
            self.wait('No Actions yet')
            self.assertFalse(self.service.reserve())
        first_due = self.state.read()['goal']['next_check']
        with patch('bot_bridge.service.time.time', return_value=10010):
            self.wait('A fresh check found nothing; I will check later')
        self.assertEqual([], self.messages.sent)
        self.assertGreater(self.state.read()['goal']['next_check'], first_due)
        self.assertEqual('active', self.state.read()['goal']['status'])

    def test_wait_deduplication_survives_restart(self):
        self.start(); self.decide()
        self.wait('There are proposals')
        self.assertEqual(1, len(self.messages.sent))
        self.state.close(); self.state = State(self.path); self.state.recover()
        self.service = Service(self.state, self.api, self.messages, self.config)
        self.wait('Same proposals, different phrasing after restart')
        self.assertEqual(1, len(self.messages.sent))

    def test_quiet_legacy_wait_is_adopted_without_an_upgrade_notification(self):
        self.start(); self.decide()
        with self.state.edit('legacy_fixture') as s:
            s['goal']['waiting_reason'] = 'This was already reported by the old runtime'
        self.wait('New wording for the same wait')
        self.assertEqual([], self.messages.sent)
        self.assertIn('waiting', self.state.read()['goal']['notifications'])

    def test_action_order_and_check_timestamps_do_not_repeat_approval_notifications(self):
        self.start()
        self.transport.rows = [
            {'id': 'a', 'title': 'Review the chapter', 'status': 'needs_you',
             'confirmation': {'status': 'open', 'updated_at': 'first'},
             'rule_check': {'result': 'needs_confirmation', 'checkedAt': 'first'}},
            {'id': 'b', 'title': 'Read the evidence', 'status': 'open'}]
        self.service.dispatch({'op': 'observe'})
        self.assertIn('Approval required', self.messages.sent[-1])
        self.assertIn('Review the chapter', self.messages.sent[-1])
        self.wait()
        self.transport.rows.reverse()
        self.transport.rows[1]['confirmation']['updated_at'] = 'second'
        self.transport.rows[1]['rule_check']['checkedAt'] = 'second'
        self.service.dispatch({'op': 'observe'})
        self.wait('Another way to say nothing changed')
        self.assertEqual(1, len(self.messages.sent))
        self.transport.rows[1]['status'] = 'done'
        self.transport.rows[1]['confirmation']['status'] = 'confirmed'
        self.service.dispatch({'op': 'observe'})
        self.assertEqual(2, len(self.messages.sent))
        self.assertNotIn('Approval required', self.messages.sent[-1])
        self.state.close(); self.state = State(self.path); self.state.recover()
        self.service = Service(self.state, self.api, self.messages, self.config)
        self.service.dispatch({'op': 'observe'})
        self.assertEqual(2, len(self.messages.sent))

    def test_background_checks_continue_without_spending_exhausted_model_budget(self):
        self.start()
        self.config.daily_cap = 1
        self.assertTrue(self.service.reserve())
        self.wait()
        initial_calls = self.state.read()['goal']['calls']
        for _ in range(2):
            with patch('bot_bridge.service.time.time', return_value=self.due()):
                self.assertEqual('', self.service.receive())
                self.assertFalse(self.service.reserve())
        goal = self.state.read()['goal']
        self.assertEqual(2, goal['progress']['background_checks'])
        self.assertEqual(initial_calls, goal['calls'])
        self.assertEqual([], self.messages.sent)
        self.assertEqual('active', goal['status'])
        self.assertFalse(any(c[0] != 'GET' for c in self.transport.calls))

    def test_changed_backend_alerts_once_and_replanning_still_respects_model_budget(self):
        self.start(); self.service.dispatch({'op': 'observe'}); self.wait()
        self.config.daily_cap = 1
        self.assertTrue(self.state.reserve(1, 40, human=True))
        self.transport.rows = [{'id': 'new', 'title': 'New task', 'status': 'open'}]
        with patch('bot_bridge.service.time.time', return_value=self.due()):
            self.service.receive()
            self.assertFalse(self.service.reserve())
            self.assertTrue(self.state.read()['goal']['progress']['replan_pending'])
        with patch('bot_bridge.service.time.time', return_value=self.due()):
            self.service.receive()
        self.assertEqual(1, len(self.messages.sent))
        self.assertEqual(2, self.state.read()['goal']['progress']['background_checks'])
        # A fresh budget allows Omega to adapt; no extra backend write occurs.
        self.config.daily_cap = 2
        self.assertTrue(self.service.reserve())
        self.assertEqual(0, self.state.read()['goal']['next_check'])
        self.assertFalse(self.state.read()['goal']['progress']['replan_pending'])

    def test_repeated_backend_outage_is_quiet_then_recovery_notifies_once(self):
        self.start(); self.wait()
        original = self.api.steps
        self.api.steps = lambda _: (_ for _ in ()).throw(ApiError(503))
        for _ in range(2):
            with patch('bot_bridge.service.time.time', return_value=self.due()):
                self.service.receive()
        self.assertEqual(1, len(self.messages.sent))
        self.assertIn('checks failed', self.messages.sent[0])
        self.api.steps = original
        for _ in range(2):
            with patch('bot_bridge.service.time.time', return_value=self.due()):
                self.service.receive()
        self.assertEqual(2, len(self.messages.sent))
        self.assertIn('working again', self.messages.sent[1])

    def test_failed_notification_can_retry_without_a_false_backend_outage(self):
        self.start(); self.service.dispatch({'op': 'observe'}); self.wait()
        self.transport.rows = [{'id': 'new', 'status': 'open'}]
        original = self.messages.send
        self.messages.send = lambda _: (_ for _ in ()).throw(ValueError('Telegram unavailable'))
        with patch('bot_bridge.service.time.time', return_value=self.due()):
            self.service.receive()
        self.messages.send = original
        with patch('bot_bridge.service.time.time', return_value=self.due()):
            self.service.receive()
        self.assertEqual(1, len(self.messages.sent))
        self.assertIn('Actions changed', self.messages.sent[0])

    def test_wait_clears_stale_owner_reply_credit_on_later_wakes(self):
        self.start()
        self.service.new_request('Help me')
        self.wait()
        self.service.dispatch({'op': 'reply', 'text': 'Unrequested model status prose'})
        self.assertEqual([], self.messages.sent)

    def test_repeated_hold_notifies_once_across_restart_until_owner_retries(self):
        self.start()
        self.service.held('Connection needs attention')
        self.service.held('Connection needs attention')
        self.assertEqual(1, len(self.messages.sent))
        self.state.close(); self.state = State(self.path); self.state.recover()
        self.service = Service(self.state, self.api, self.messages, self.config)
        self.service.held('Connection needs attention')
        self.assertEqual(1, len(self.messages.sent))
        self.state.control('resume')
        self.service.held('Connection needs attention')
        self.assertEqual(2, len(self.messages.sent))
