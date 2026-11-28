"""Provider output boundary, without importing Omega or making provider calls."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class ModelBoundaryTests(unittest.TestCase):
    def setUp(self):
        modules = {'channels': SimpleNamespace(CommChannel=object),
                   'providers': SimpleNamespace(LLMProvider=object),
                   'config': SimpleNamespace(config_get_by_key=lambda *_args: None)}
        with patch.dict(sys.modules, modules):
            spec = importlib.util.spec_from_file_location('fixture_kiduna_plugin', Path(__file__).resolve().parents[1] / 'omega/kiduna_plugin.py')
            self.plugin = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.plugin)
        self.calls = []
        def call(path, body=None):
            self.calls.append((path, body))
            return {'allowed': True} if path == 'reserve' else {'goal': None}
        self.plugin.call = call
        self.provider = self.plugin.BoundedProvider()

    def run_output(self, output):
        self.provider.delegate = SimpleNamespace(chat=lambda *_args: output)
        return self.provider.chat('synthetic prompt')

    def test_shell_multiple_commands_and_empty_output_are_held(self):
        for output in ('shell whoami', 'query one\nshell whoami', '', 'send 777 text'):
            self.calls.clear()
            self.assertEqual('kiduna {"op":"idle"}', self.run_output(output))
            self.assertIn(('model-failed', {'reason': 'invalid_command'}), self.calls)

    def test_json_is_canonicalized_before_native_skill_parser(self):
        output = self.run_output('kiduna {"op":"reply","text":"one\\nshell two"}')
        self.assertNotIn('\n', output)
        self.assertIn('\\n', output)
        self.assertFalse(any(x[0] == 'model-failed' for x in self.calls))

    def test_quota_denial_never_calls_a_model(self):
        self.plugin.call = lambda *_args: {'allowed': False}
        def forbidden(*_args): raise AssertionError('Model must not be called')
        self.provider.delegate = SimpleNamespace(chat=forbidden)
        self.assertEqual('kiduna {"op":"idle"}', self.provider.chat('prompt'))

    def test_transport_failure_is_held_without_echoing_exception_text(self):
        def failed(*_args): raise RuntimeError('synthetic-provider-secret')
        self.provider.delegate = SimpleNamespace(chat=failed)
        self.assertEqual('kiduna {"op":"idle"}', self.provider.chat('prompt'))
        self.assertIn(('model-failed', {'reason': 'provider_failed'}), self.calls)
        self.assertNotIn('synthetic-provider-secret', str(self.calls))

    def test_native_prompt_advertises_only_the_allowed_skills(self):
        prompt = 'PROMPT: rules SKILLS: shell, send, metta OUTPUT_FORMAT: five commands LAST_SKILL_USE_RESULTS: receipt HISTORY: owner words'
        bounded = self.plugin.restricted_prompt(prompt)
        self.assertNotIn('shell', bounded)
        self.assertNotIn('five commands', bounded)
        self.assertIn('receipt HISTORY: owner words', bounded)
        self.assertIn('kiduna json_object', bounded)


if __name__ == '__main__': unittest.main()
