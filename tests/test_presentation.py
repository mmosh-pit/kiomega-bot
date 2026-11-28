import unittest

import test_bridge
from bot_bridge.backend import ApiError


class TelegramPresentationTests(unittest.TestCase):
    setUp = test_bridge.BridgeTests.setUp
    tearDown = test_bridge.BridgeTests.tearDown
    start = test_bridge.BridgeTests.start
    decide = test_bridge.BridgeTests.decide
    publish = test_bridge.BridgeTests.publish

    def command(self, command):
        self.messages.inbox.append(command)
        self.assertEqual('', self.service.receive())
        self.assertEqual({}, self.state.read()['calls'], 'Deterministic replies must not spend model calls')
        return self.messages.sent[-1]

    def test_memberships_explain_role_without_inventing_voting_rights_or_leaking_ids(self):
        self.api.dunas = lambda: {'memberships': [{
            'dunaId': 'cosmic-humanity', 'role': 'mage', 'standing': 'participant',
            'status': 'active', 'votes': False, 'userId': 'private-account-uuid',
            'joinedAt': 'private-timestamp', 'wallet': 'private-wallet',
            'says': 'No adopted admission rule gave you a vote.',
            'admitted': {'internal': 'private-approval-record'},
        }]}
        reply = self.command('/dunas')
        self.assertIn('Cosmic Humanity', reply)
        self.assertIn('Mage', reply)
        self.assertIn('Participant', reply)
        self.assertIn('Voting: Not currently granted', reply)
        self.assertIn('No adopted admission rule', reply)
        for value in ('private-account-uuid', 'private-timestamp', 'private-wallet', 'private-approval-record', '{', '"memberships"'):
            self.assertNotIn(value, reply)

    def test_missing_voting_data_is_unknown_and_empty_memberships_are_clear(self):
        self.api.dunas = lambda: {'memberships': [{'dunaId': 'alpha', 'role': 'member'}]}
        self.assertIn('Voting: Not reported', self.command('/dunas'))
        self.api.dunas = lambda: {'memberships': []}
        self.assertIn('no DUNA memberships', self.command('/dunas'))

    def test_status_without_goal_stays_readable_and_needs_no_backend_call(self):
        reply = self.command('/status')
        self.assertIn('No saved goal', reply)
        self.assertIn('Model calls today (UTC): 0/24', reply)
        self.assertNotIn('{', reply)
        self.assertEqual([], self.transport.calls)

    def test_status_keeps_approval_and_completion_distinct_without_more_writes(self):
        self.start(); self.decide(); self.publish()
        before = len(self.transport.calls)
        reply = self.command('/status')
        self.assertIn('Approval needed', reply)
        self.assertIn('Kiduna’s Action Center', reply)
        self.assertIn('publication does not mean execution', reply)
        self.assertNotIn('stored-1', reply)
        self.assertNotIn('pa_fixture', reply)
        self.assertEqual(before, len(self.transport.calls))

    def test_readable_reconciliation_never_repeats_publication_or_claims_execution(self):
        self.start(); self.decide(); self.transport.lost_response = True
        with self.assertRaises(ApiError): self.publish()
        reply = self.command('/reconcile')
        self.assertIn('matching Action receipt', reply)
        self.assertIn('does not mean the Action has been carried out', reply)
        self.assertNotIn('stored-1', reply)
        writes = [c for c in self.transport.calls if c[0] == 'POST' and '/internal/' in c[1]]
        self.assertEqual(1, len(writes))
