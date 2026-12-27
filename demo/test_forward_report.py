# SPDX-License-Identifier: Apache-2.0
"""Reject invalid queue timelines and incomplete orbital worker evidence."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from orbit_evidence import queue_stats
from report_forward_queues import check

LOG = """arrival 0 10
arrival 1 13
forward 0 12 18
arrival 2 20
forward 1 19 23
forward 2 24 27
queue 2 1
"""


class ForwardTest(unittest.TestCase):
    """Exercise the log reader separately from the summary audit."""

    def parse(self, text):
        """Supply only the public log format."""
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'console.log'
            path.write_text(text)
            return queue_stats(path, 2, 3)

    def test_overlap(self):
        """Accept two outstanding records and a reused slot."""
        self.assertEqual(self.parse(LOG), dict(peak=2, stalls=1, wait_ns=[2, 6, 4], send_ns=[6, 4, 3]))

    def test_bad_events(self):
        """Catch early reuse, overlapping sends, missing records and invalid credits."""
        for old, new in [('2 20', '2 17'), ('1 19', '1 17'), ('0 12', '0 9'),
                         ('forward 1', 'forward 0'), ('arrival 1', ''), ('queue 2', 'queue 3'),
                         ('queue 2 1', 'queue 2 2'), ('queue 2 1', '')]:
            with self.subTest(old=old, new=new), self.assertRaises(AssertionError):
                self.parse(LOG.replace(old, new))

    def test_evidence(self):
        """Fail closed on an incomplete direction or an impossible peak."""
        path = Path(__file__).resolve().parents[1]/'docs/alma-forward-q16w16.json'
        r = json.loads(path.read_text())[0]
        check(r, 16, 16)
        with self.assertRaises(AssertionError):
            check(r, 0, 16)
        q = r['queues']['return']['20']
        q['peak'] = 17
        with self.assertRaises(AssertionError):
            check(r, 16, 16)
        del r['queues']['return']['20']
        with self.assertRaises(AssertionError):
            check(r, 16, 16)


if __name__ == '__main__':
    unittest.main()
