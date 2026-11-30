"""Job requests: only well-formed, bounded jobs start."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runner'))
import jobs  # noqa: E402

GOOD = {'run_id': 'omega:' + '0' * 32, 'task': 'Compare the two ideas.',
        'contexts': [{'ref': 'chat:1', 'revision': '1', 'text': 'Idea A ... Idea B ...'}]}


class Validate(unittest.TestCase):
    def test_defaults(self):
        job = jobs.validate(dict(GOOD))
        self.assertEqual((job['mode'], job['notebook'], job['max_calls'], job['timeout_seconds']), ('think', None, 4, 110))
        self.assertEqual(jobs.validate(dict(GOOD, mode='weigh'))['max_calls'], 6)
        self.assertEqual(job['max_output_tokens'], 4000)          # reasoning and reply share it
        with self.assertRaises(jobs.JobError):
            jobs.validate(dict(GOOD, max_output_tokens=4001))

    def test_refused(self):
        bad = [dict(GOOD, run_id='omega:xyz'), dict(GOOD, notebook='../../etc'), dict(GOOD, mode='shell'),
               dict(GOOD, task=''), dict(GOOD, max_calls=9), dict(GOOD, timeout_seconds=600),
               dict(GOOD, contexts=[{'ref': '../x', 'revision': '1', 'text': 't'}]),
               dict(GOOD, contexts=[{'ref': 'a', 'revision': '1', 'text': 't'}] * 2),
               dict(GOOD, command='ls'), dict(GOOD, contexts=[{'ref': 'a', 'revision': '1', 'text': 'x' * 16001}])]
        for body in bad:
            with self.assertRaises(jobs.JobError, msg=str(body)[:80]):
                jobs.validate(body)


if __name__ == '__main__':
    unittest.main()
