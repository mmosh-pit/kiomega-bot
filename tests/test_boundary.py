"""The job's command boundary: only result, notebook and logic-engine commands pass."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
from boundary import (check_weigh, decode_result, restrict_command, restrict_reply, restricted_prompt,  # noqa: E402
                      turn_note)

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


class UnquotedResultFields(unittest.TestCase):
    def test_only_missing_field_quotes_are_repaired(self):
        expected = {'text': 'Keep the supplied conclusion.', 'source_refs': ['note:1']}
        for raw in (
            '{text: "Keep the supplied conclusion.", source_refs: ["note:1"]}',
            '{"text": "Keep the supplied conclusion.", source_refs: ["note:1"]}',
            '{source_refs: ["note:1"], text: "Keep the supplied conclusion."}',
            '{\n text : "Keep the supplied conclusion.",\n "source_refs" : ["note:1"]\n}',
        ):
            for wrap in ('{}', '({})', '(({}))'):
                with self.subTest(raw=raw, wrap=wrap):
                    command, kinds = restrict_reply(wrap.format('kiduna ' + raw), JOB)
                    self.assertEqual(kinds, ['result'])
                    self.assertEqual(decode_result(command.split(' ', 1)[1]), expected)

    def test_answer_strings_and_command_boundaries_are_preserved(self):
        answer = 'Quoted "text", Unicode ₹, {text: unchanged}, slash \\ and\n(query)remember never execute'
        payload = '{text: ' + json.dumps(answer) + ', source_refs: ["note:1"]}'
        for raw in (payload, json.dumps(payload)):
            commands, kinds = restrict_reply('kiduna ' + raw + '\nremember separate note', NOTEBOOK, lessons=1)
            self.assertEqual(kinds, ['remember', 'result'])
            self.assertEqual(commands.splitlines()[0], 'remember separate note')
            self.assertEqual(decode_result(commands.splitlines()[-1].split(' ', 1)[1])['text'], answer)

    def test_invalid_values_sources_and_extra_fields_still_fail(self):
        for raw in (
            '{text: "x", source_refs: ["unknown"]}',
            '{text: "x", source_refs: [], send: "all"}',
            '{text: "x", source_refs: [], "send": "all"}',
            '{text: "x", text: "y", source_refs: []}',
            '{text: "x", source_refs: "note:1"}',
            '{text: 42, source_refs: []}',
            '{text: "x"}',
            '{text: "x", source_refs: [],}',
            "{text: 'x', source_refs: []}",
            '{text: "unterminated, source_refs: []}',
            '{text: "x", source_refs: ["note:1",]}',
            '{text: __import__("os"), source_refs: []}',
            '{text: {text: "x"}, source_refs: []}',
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                restrict_reply('kiduna ' + raw, NOTEBOOK)

    def test_unreadable_result_still_stops_following_commands(self):
        with self.assertRaisesRegex(ValueError, 'result_json'):
            restrict_reply('kiduna {text: "cut off\nremember must not execute', NOTEBOOK)

    def test_repair_does_not_bypass_weigh_requirement(self):
        raw = 'kiduna {text: "A supported conclusion.", source_refs: []}'
        with self.assertRaisesRegex(ValueError, 'weigh_first'):
            restrict_reply(raw, WEIGH)
        self.assertEqual(restrict_reply(raw, WEIGH, weighed=1)[1], ['result'])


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



class GluedAndOrdered(unittest.TestCase):
    def test_glued_commands_are_split(self):
        raw = 'weigh ' + NAL + 'weigh ' + PLN + 'kiduna {"text": "made up numbers", "source_refs": []}'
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

    def test_a_weigh_glued_to_words_still_starts(self):
        commands, kinds = restrict_reply('query earlier demo tests weigh ' + NAL, dict(WEIGH, notebook='a' * 64))
        self.assertEqual(commands, 'query earlier demo tests\nweigh ' + NAL)
        self.assertEqual(restrict_reply('We need one command.weigh ' + NAL, WEIGH)[0], 'weigh ' + NAL)
        self.assertEqual(restrict_reply('evidenceweigh "' + NAL + '"', WEIGH)[0], 'weigh ' + NAL)
        with self.assertRaises(ValueError):                 # "weigh" in a sentence is not a command
            restrict_reply('Please weigh the options carefully.', WEIGH)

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


class ParenthesizedCommands(unittest.TestCase):
    """Regression: the laptop chat failed on Omega's ((command ...)) replies."""
    def test_laptop_reply_reads_notes_before_returning_answer(self):
        raw = ('((query "laptop battery life price comparison"))\n'
               '((remember "Prefer longer battery life; state the price tradeoff."))\n'
               '((kiduna {"text":"Laptop A: 8 hours, Rs 50000.","source_refs":["note:1"]}))')
        commands, kinds = restrict_reply(raw, dict(NOTEBOOK, task='Compare laptops'))
        self.assertEqual(kinds, ['query', 'remember'])
        self.assertEqual(commands, 'query laptop battery life price comparison\n'
                         'remember Prefer longer battery life; state the price tradeoff.')

    def test_wrapped_result_keeps_json_as_data(self):
        value = {'text': 'Laptop A. ((remember this is answer text))', 'source_refs': ['note:1']}
        for wrap in (1, 2):
            command, kinds = restrict_reply('(' * wrap + 'kiduna ' + json.dumps(value) + ')' * wrap, JOB)
            self.assertEqual(kinds, ['result'])
            self.assertEqual(decode_result(command.split(' ', 1)[1]), value)

    def test_wrapped_weigh_still_checks_expression_and_mode(self):
        for wrap in (1, 2):
            raw = '(' * wrap + 'weigh ' + NAL + ')' * wrap
            self.assertEqual(restrict_reply(raw, WEIGH), ('weigh ' + NAL, ['weigh']))
            with self.assertRaises(ValueError):
                restrict_reply(raw, JOB)
        with self.assertRaises(ValueError):
            restrict_reply('((weigh (shell ls)))', WEIGH)

    def test_wrappers_do_not_enable_other_commands_or_sources(self):
        for raw in ('((shell ls))', '((send hello))', '((pin x))',
                    '((kiduna {"text":"A","source_refs":["unknown"]}))'):
            with self.assertRaises(ValueError, msg=raw):
                restrict_reply(raw, NOTEBOOK)


class ResultWithCommands(unittest.TestCase):
    """1 Dec: Omega wrote its answer and its weigh commands in one reply, then weighed the same pair again."""
    RESULT = 'kiduna {"text": "Ready, engine says 0.8", "source_refs": ["note:1"]}'

    def test_weigh_after_a_result_runs_and_the_result_waits(self):
        commands, kinds = restrict_reply(self.RESULT + '\nweigh ' + NAL, WEIGH, weighed=0)
        self.assertEqual((commands, kinds), ('weigh ' + NAL, ['weigh']))

    def test_prose_after_a_result_is_dropped(self):
        commands, kinds = restrict_reply(self.RESULT + '\nThe positive signals are mixed.', JOB)
        self.assertEqual(kinds, ['result'])
        self.assertNotIn('positive', commands)

    def test_words_inside_the_result_are_never_commands(self):
        raw = 'kiduna {"text": "we weighed (a)weigh ' + NAL + ' and (b)remember x", "source_refs": []}'
        self.assertEqual(restrict_reply(raw, dict(WEIGH, notebook='a' * 64), weighed=1, lessons=1)[1], ['result'])

    def test_an_unreadable_result_stops_the_reading(self):
        with self.assertRaises(ValueError) as caught:
            restrict_reply('kiduna {"text": "cut off\nremember x', NOTEBOOK)
        self.assertEqual(str(caught.exception), 'result_json')

    def test_an_expression_is_weighed_once(self):
        with self.assertRaises(ValueError) as caught:
            restrict_reply('weigh ' + NAL, WEIGH, weighed=1, seen=['  ' + NAL.replace(' ', '  ')])
        self.assertEqual(str(caught.exception), 'weigh_repeat')
        self.assertEqual(restrict_reply('weigh ' + NAL + '\nweigh ' + NAL, WEIGH)[1], ['weigh'])
        commands, kinds = restrict_reply('weigh ' + NAL + '\n' + self.RESULT, WEIGH, weighed=1, seen=[NAL])
        self.assertEqual(kinds, ['result'])                # the repeat is dropped; the result stands

    def test_an_engine_number_carried_forward_is_rounded(self):
        merged = '(|- ((--> a b) (stv 0.8000000000000002 0.5714285714285715)) ((--> a b) (stv 0.76 0.4)))'
        self.assertEqual(check_weigh(merged), '(|- ((--> a b) (stv 0.8 0.5714)) ((--> a b) (stv 0.76 0.4)))')
        self.assertEqual(check_weigh(merged.replace('0.8000000000000002', '1.0000000000000002')),
                         '(|- ((--> a b) (stv 1 0.5714)) ((--> a b) (stv 0.76 0.4)))')

    def test_the_host_says_when_the_last_call_comes(self):
        job = dict(WEIGH, max_calls=6)
        self.assertEqual(turn_note(job, 0, 0), '')
        self.assertIn('ENGINE_RESULTS_SO_FAR: 2', turn_note(job, 3, 2))
        self.assertIn('LAST_CALL', turn_note(job, 5, 2))
        self.assertIn('numbers the engine returned', turn_note(job, 5, 2))
        self.assertTrue(turn_note(dict(JOB, max_calls=4), 3, 0).startswith('LAST_CALL'))


if __name__ == '__main__':
    unittest.main()
