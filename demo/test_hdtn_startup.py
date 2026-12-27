# SPDX-License-Identifier: Apache-2.0
"""Check the archived evidence independently of the live HDTN and ION builds."""
import json
from pathlib import Path
import unittest

from report_hdtn_startup import verify, verify_trials


def read(suffix):
    """Load only the public measurements."""
    file = Path(__file__).resolve().parents[1]/'docs'/('alma-hdtn-'+suffix+'.jsonl')
    return [json.loads(line) for line in file.read_text().splitlines()]


class StartupTests(unittest.TestCase):
    """Require clean production startups and the independent forced-order trial."""

    def test_forced_and_repeated(self):
        """Reject a missing repeat, false baseline, unforced patch or failed acceptance."""
        trials = read('probe')
        self.assertEqual(len(verify_trials(trials)), 12)
        with self.assertRaises(AssertionError):
            verify_trials(trials[:-1])
        for index, change in [(0, dict(startup=[])), (1, dict(startup=trials[2]['startup'])),
                              (2, dict(cteb_checks=31)), (3, dict(wrong_ccs_rejected=False))]:
            modified = trials.copy()
            modified[index] = dict(trials[index], **change)
            with self.assertRaises(AssertionError):
                verify_trials(modified)

    def test_matrix(self):
        """Require evidence for both roles. No forced build belongs in timed results."""
        rows = read('startup')
        phases, cells = verify(rows)
        self.assertEqual(len(phases), 687)
        self.assertEqual(sum(c['direct_custody'] == 'pass' for c in cells), 85)
        pair = next(r for r in rows if r['case'] == ['udp', 'HDTN', 'HDTN'])
        for change in [pair['startup'][:1], [dict(e, forced=True) for e in pair['startup']]]:
            with self.assertRaisesRegex(AssertionError, 'startup evidence'):
                verify([dict(r, startup=change) if r is pair else r for r in rows])


if __name__ == '__main__':
    unittest.main()
