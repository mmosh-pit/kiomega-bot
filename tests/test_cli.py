from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bot


class SetupTests(unittest.TestCase):
    def test_setup_keeps_credentials_private_and_leaves_backend_unconfigured(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(bot, 'ROOT', Path(directory)):
            with patch('builtins.input', side_effect=['OpenAI', 'example-model', '123']), \
                 patch('getpass.getpass', side_effect=['123:synthetic-bot-token', "synthetic-key$#'value"]), \
                 patch('builtins.print'):
                bot.setup()
            env = Path(directory, '.env')
            self.assertEqual(0o600, env.stat().st_mode & 0o777)
            self.assertEqual(0o600, Path(directory, '.local/bridge-key').stat().st_mode & 0o777)
            self.assertIn("KIDUNA_WRITES='off'", env.read_text())
            self.assertIn("KIDUNA_BACKEND_URL=''", env.read_text())
            self.assertNotIn('DUNA_ID', env.read_text())
            old = env.read_bytes()
            with self.assertRaises(ValueError): bot.setup()
            self.assertEqual(old, env.read_bytes())

    def test_unsafe_model_is_rejected_before_prompting_for_secrets(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(bot, 'ROOT', Path(directory)), \
             patch('builtins.input', side_effect=['OpenAI', 'model; echo unsafe']), \
             patch('getpass.getpass') as hidden:
            with self.assertRaises(ValueError): bot.setup()
            hidden.assert_not_called()
            self.assertFalse(Path(directory, '.env').exists())

    def test_quote_rejects_multiline_values(self):
        with self.assertRaises(ValueError): bot.quote('secret\ninjected=value')


if __name__ == '__main__': unittest.main()
