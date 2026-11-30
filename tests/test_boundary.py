"""The job's command boundary: only result, notebook and logic-engine commands pass."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
from boundary import check_weigh, decode_result, restrict_command, restrict_reply, restricted_prompt  # noqa: E402

JOB = {'mode': 'think', 'notebook': None, 'contexts': [{'ref': 'note:1', 'revision': '1', 'text': 'x'}]}
NOTEBOOK = dict(JOB, notebook='a' * 64)
WEIGH = dict(JOB, mode='weigh')
NAL = '(|- ((--> option_a meets_goal) (stv 0.8 0.5)) ((--> option_a meets_goal) (stv 0.3 0.4)))'
PLN = ('(|~ ((Implication (Inheritance $1 (IntSet Feathered)) (Inheritance $1 Bird)) (stv 1.0 0.9)) '
       '((Inheritance Pingu (IntSet Feathered)) (stv 1.0 0.9)))')


class Result(unittest.TestCase):
    def test_result_is_encoded(self):
        command, kind = restrict_command('kiduna {"text": "Use B", "source_refs": ["note:1"]}', JOB)
        self.assertEqual(kind, 'result')
        self.assertEqual(decode_result(command.split(' ', 1)[1]), {'text': 'Use B', 'source_refs': ['note:1']})

    def test_result_over_several_lines_and_fences(self):
        raw = '```\nkiduna\n{"text": "a\\nb", "source_refs": []}\n```'
        self.assertEqual(restrict_command(raw, JOB)[1], 'result')

    def test_unknown_source_refused(self):
        with self.assertRaises(ValueError):
            restrict_command('kiduna {"text": "x", "source_refs": ["web:evil"]}', JOB)

    def test_extra_fields_refused(self):
        with self.assertRaises(ValueError):
            restrict_command('kiduna {"text": "x", "source_refs": [], "send": "all"}', JOB)


class Commands(unittest.TestCase):
    def test_omega_tools_refused(self):
        for raw in ('shell rm -rf /', 'send hello', 'metta (shell "ls")', 'write-file a b', 'websearch x', 'pin x'):
            with self.assertRaises(ValueError, msg=raw):
                restrict_command(raw, NOTEBOOK)

    def test_notebook_only_with_notebook(self):
        with self.assertRaises(ValueError):
            restrict_command('query earlier tests', JOB)
        self.assertEqual(restrict_command('query earlier tests', NOTEBOOK), ('query earlier tests', 'query'))
        self.assertEqual(restrict_command('remember "B failed on judges"', NOTEBOOK)[1], 'remember')

    def test_notebook_text_cleaned(self):
        self.assertEqual(restrict_command('remember a_quote_ (shell x)', NOTEBOOK)[0], 'remember a (shell x)')
        self.assertEqual(restrict_command('remember a"b\\c', NOTEBOOK)[0], 'remember abc')
        with self.assertRaises(ValueError):
            restrict_command('remember " "', NOTEBOOK)

    def test_other_lines_dropped_never_run(self):
        commands, kinds = restrict_reply('Let me check.\nquery skills first\nshell rm -rf /\nsend hi', NOTEBOOK)
        self.assertEqual((commands, kinds), ('query skills first', ['query']))

    def test_commands_then_result(self):
        raw = 'query earlier tests\nremember B failed with judges\nkiduna {"text": "Try B", "source_refs": ["note:1"]}'
        commands, kinds = restrict_reply(raw, NOTEBOOK)
        self.assertEqual(kinds, ['query', 'remember'])          # the result waits for what the query returns
        self.assertEqual(len(commands.splitlines()), 2)


class Weigh(unittest.TestCase):
    def test_only_in_weigh_mode(self):
        with self.assertRaises(ValueError):
            restrict_command('weigh ' + NAL, JOB)
        self.assertEqual(restrict_command('weigh ' + NAL, WEIGH), ('weigh ' + NAL, 'weigh'))

    def test_nal_and_pln_pass(self):
        self.assertEqual(check_weigh(NAL), NAL)
        self.assertTrue(check_weigh(PLN).startswith('(|~'))
        check_weigh('(|- ((--> (× sam garfield) friend) (stv 1.0 0.9)) ((--> garfield ([] calm)) (stv 1.0 0.9)))')

    def test_anything_else_refused(self):
        bad = [
            '(shell "ls")', '(|- (shell ls) (x))', '(add-atom &self (x))', '!(|- a b)',
            '(|- ((--> a b) (stv 0.8 0.5)))',                                   # one premise
            '(|- ((--> a b) (stv 1.2 0.5)) ((--> a b) (stv 0.5 0.5)))',          # frequency > 1
            '(|- ((--> a b) (stv 0.8 1.0)) ((--> a b) (stv 0.5 0.5)))',          # confidence 1
            '(|- ((py-call a b) (stv 0.8 0.5)) ((--> a b) (stv 0.5 0.5)))',      # unknown head
            '(|- ((--> a_quote_b c) (stv 0.8 0.5)) ((--> a b) (stv 0.5 0.5)))',  # normalizer marker
            '(|- ((--> a b) (stv 0.8 0.5)) ((--> a b) (stv 0.5 0.5)))(shell x)',  # second expression
        ]
        for expression in bad:
            with self.assertRaises(ValueError, msg=expression):
                check_weigh(expression)


class Prompt(unittest.TestCase):
    PROMPT = ('PROMPT: be useful SKILLS: - Execute shell command: shell string OUTPUT_FORMAT: x '
              'SAVE_PERMANENT_FILES_DIR: /data LAST_SKILL_USE_RESULTS: r HISTORY: h :-:-:-: HUMAN-MSG: go')

    def test_omega_skill_list_replaced(self):
        text = restricted_prompt(self.PROMPT, NOTEBOOK)
        self.assertNotIn('shell', text)
        self.assertNotIn('/data', text)
        self.assertIn('query short_phrase', text)
        self.assertNotIn('weigh', text)
        self.assertIn('weigh expression', restricted_prompt(self.PROMPT, WEIGH))


if __name__ == '__main__':
    unittest.main()


class GluedAndOrdered(unittest.TestCase):
    def test_glued_commands_are_split(self):
        raw = 'weigh ' + NAL + 'weigh ' + NAL + 'kiduna {"text": "made up numbers", "source_refs": []}'
        commands, kinds = restrict_reply(raw, WEIGH, weighed=0)
        self.assertEqual(kinds, ['weigh', 'weigh'])           # the result waits for the engine
        self.assertNotIn('kiduna', commands)

    def test_result_only_after_engine(self):
        raw = 'kiduna {"text": "ready", "source_refs": []}'
        with self.assertRaises(ValueError):
            restrict_reply(raw, WEIGH, weighed=0)
        self.assertEqual(restrict_reply(raw, WEIGH, weighed=1)[1], ['result'])

    def test_result_text_may_mention_commands(self):
        raw = 'kiduna {"text": "I ran weigh (|- a b) and query x", "source_refs": []}'
        self.assertEqual(restrict_reply(raw, NOTEBOOK, lessons=1)[1], ['result'])

    def test_underscore_glued_start(self):
        self.assertEqual(restrict_reply('_weigh ' + NAL, WEIGH)[1], ['weigh'])


class Notebook(unittest.TestCase):
    JOB = dict(NOTEBOOK, task='Compare A and B')

    def test_notes_are_read_before_the_result(self):
        raw = 'query earlier tests\nkiduna {"text": "Use B", "source_refs": []}'
        self.assertEqual(restrict_reply(raw, self.JOB, lessons=0)[1], ['query'])

    def test_a_lesson_is_kept_with_a_first_result(self):
        commands, kinds = restrict_reply('kiduna {"text": "Use B", "source_refs": []}', self.JOB, lessons=0)
        self.assertEqual(kinds, ['remember', 'result'])
        self.assertTrue(commands.startswith('remember Earlier task: Compare A and B Answer then: Use B'))

    def test_no_extra_lesson_once_one_was_kept(self):
        kinds = restrict_reply('kiduna {"text": "Use B", "source_refs": []}', self.JOB, lessons=1)[1]
        self.assertEqual(kinds, ['result'])
        kinds = restrict_reply('remember B won\nkiduna {"text": "Use B", "source_refs": []}', self.JOB, lessons=0)[1]
        self.assertEqual(kinds, ['remember', 'result'])
