from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import test_bridge
from bot_bridge.backend import ApiError
from bot_bridge.config import Settings
from bot_bridge.state import State
from bot_bridge.telegram import Telegram
from bot_bridge.typing_indicator import TypingIndicator


class IndicatorTests(unittest.TestCase):
    def test_refreshes_while_work_is_running_and_stops_before_reply(self):
        pulses = []
        refreshed = threading.Event()
        def send():
            pulses.append(1)
            if len(pulses) >= 2: refreshed.set()
        indicator = TypingIndicator(send, interval=.01)
        self.addCleanup(indicator.close)
        indicator.start(time.monotonic() + 1)
        self.assertTrue(refreshed.wait(1))
        indicator.stop()
        count = len(pulses)
        refreshed.clear()
        self.assertFalse(refreshed.wait(.04))
        self.assertEqual(count, len(pulses))
        self.assertFalse(indicator.active)

    def test_deadline_expires_without_leaving_a_permanent_indicator(self):
        clock = [10]
        sent = threading.Event()
        pulses = []
        def send():
            pulses.append(1)
            clock[0] = 200
            sent.set()
        indicator = TypingIndicator(send, clock=lambda: clock[0], interval=.01)
        self.addCleanup(indicator.close)
        indicator.start(12)
        self.assertTrue(sent.wait(1))
        self.assertFalse(indicator.active)
        sent.clear()
        self.assertFalse(sent.wait(.04))
        self.assertEqual(1, len(pulses))

    def test_long_requested_deadline_is_bounded_to_three_minutes(self):
        indicator = TypingIndicator(lambda: None, clock=lambda: 10)
        self.addCleanup(indicator.close)
        indicator.start(99999)
        self.assertEqual(190, indicator.deadline)

    def test_cosmetic_transport_failure_does_not_prevent_real_reply(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = State(Path(tmp) / 'state.db')
            self.addCleanup(state.close)
            attempted = threading.Event()
            messages = []
            def transport(_method, url, body, _headers, **_kwargs):
                if url.endswith('/sendChatAction'):
                    attempted.set()
                    raise ApiError(503)
                messages.append(body['text'])
                return 200, {'ok': True}
            telegram = Telegram(Settings(owner='123'), state, transport)
            self.addCleanup(telegram.close)
            telegram.start_typing(time.monotonic() + 30)
            self.assertTrue(attempted.wait(1))
            telegram.send('Actual answer')
            self.assertEqual(['Actual answer'], messages)
            self.assertFalse(telegram.typing_indicator.active)

    def test_telegram_chat_action_is_fixed_to_owner_and_has_a_short_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = State(Path(tmp) / 'state.db')
            self.addCleanup(state.close)
            calls = []
            def transport(*args, **kwargs):
                calls.append((args, kwargs))
                return 200, {'ok': True}
            telegram = Telegram(Settings(owner='123'), state, transport)
            self.addCleanup(telegram.close)
            self.assertTrue(telegram.typing())
            self.assertTrue(calls[0][0][1].endswith('/sendChatAction'))
            self.assertEqual({'chat_id': 123, 'action': 'typing'}, calls[0][0][2])
            self.assertEqual(2, calls[0][1]['timeout'])
            telegram.stopped = True
            self.assertFalse(telegram.typing())
            self.assertEqual(1, len(calls))


class ForegroundActivityTests(unittest.TestCase):
    setUp = test_bridge.BridgeTests.setUp
    tearDown = test_bridge.BridgeTests.tearDown
    start = test_bridge.BridgeTests.start

    def test_request_starts_indicator_only_when_model_work_is_allowed(self):
        self.service.new_request('Ask Ki a question')
        self.assertEqual(0, self.messages.typing_starts)
        self.assertTrue(self.service.reserve())
        self.assertTrue(self.messages.typing)
        self.service.dispatch({'op': 'reply', 'text': 'Ki answered'})
        self.assertFalse(self.messages.typing)
        self.assertEqual(['Ki answered'], self.messages.sent)

    def test_wait_and_pause_clear_the_indicator_even_without_a_wait_message(self):
        self.start(); self.service.new_request('Review the goal')
        self.service.reserve()
        self.service.dispatch({'op': 'wait', 'reason': 'No changes'})
        self.assertFalse(self.messages.typing)
        self.assertEqual([], self.messages.sent)
        self.service.new_request('Review it again'); self.service.reserve()
        self.messages.inbox = ['/pause']
        self.service.receive()
        self.assertFalse(self.messages.typing)

    def test_exhausted_quota_returns_one_honest_message_with_no_typing_or_model_call(self):
        self.config.daily_cap = 1
        self.assertTrue(self.state.reserve(1, 40, human=True))
        self.service.new_request('Ask Ki a question')
        self.assertFalse(self.service.reserve())
        self.assertFalse(self.service.reserve())
        self.assertEqual(0, self.messages.typing_starts)
        self.assertEqual(1, len(self.messages.sent))
        self.assertIn('daily model-call limit', self.messages.sent[0])

    def test_background_checks_never_show_typing(self):
        self.start()
        self.service.dispatch({'op': 'wait', 'reason': 'Waiting quietly'})
        due = self.state.read()['goal']['next_check'] + 1
        with patch('bot_bridge.service.time.time', return_value=due):
            self.service.receive()
        self.assertEqual(0, self.messages.typing_starts)
        self.assertEqual([], self.messages.sent)

    def test_slow_deterministic_command_shows_activity_and_stops_on_error(self):
        def failed(_duna=None):
            self.assertTrue(self.messages.typing)
            raise ValueError('Backend temporarily unavailable')
        self.api.dunas = failed
        self.messages.inbox = ['/dunas']
        self.service.receive()
        self.assertEqual(1, self.messages.typing_starts)
        self.assertFalse(self.messages.typing)
        self.assertIn('Backend temporarily unavailable', self.messages.sent[0])
