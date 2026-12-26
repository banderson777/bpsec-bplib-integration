# SPDX-License-Identifier: Apache-2.0
"""Check the published serial, grouped and rotating custody experiments."""
from copy import deepcopy
import csv
import json
from pathlib import Path
import unittest

from report_custody_windows import alternating, matrix

DOCS = Path(__file__).resolve().parents[1]/'docs'


class Evidence(unittest.TestCase):
    """Require independent commit counts, complete peer trials and durable negative outcomes."""

    @classmethod
    def setUpClass(cls):
        """Load observations from this checkout."""
        cls.main = list(map(json.loads, (DOCS/'alma-custody-windows.jsonl').read_text().splitlines()))
        cls.alt = list(map(json.loads, (DOCS/'alma-custody-alternating.jsonl').read_text().splitlines()))

    def test_coverage(self):
        """Require every supported direction and the complete alternating arm set."""
        self.assertEqual(len(matrix(self.main)), 816)
        self.assertEqual(len(alternating(self.alt)), 108)
        for validate, rows in ((matrix, self.main), (alternating, self.alt)):
            with self.assertRaises(AssertionError):
                validate(rows[1:])
            with self.assertRaises(AssertionError):
                validate([rows[0], rows[0]])

    def test_commit_and_authority(self):
        """Reject missing retry evidence, a silent release and inconsistent group accounting."""
        for run, fields in [('native', ('phases', 1, 'commits', 0)),
                            ('native', ('phases', 2, 'store_ns', 1)),
                            ('iondirect', ('pending', 1))]:
            row = deepcopy(next(r for r in self.main if r['arm'] == 'newgrid' and r['run'] == run))
            item = row
            for field in fields[:-1]:
                item = item[field]
            item[fields[-1]] = 0
            with self.subTest(fields=fields), self.assertRaises(AssertionError):
                matrix([row]+[r for r in self.main if (r['run'], r['case'], r['arm']) !=
                              (row['run'], row['case'], row['arm'])])

    def test_native(self):
        """Check both native paired sweeps including timers and resource probes."""
        for file in ('alma-custody-native.csv', 'alma-custody-native-repeat.csv'):
            with (DOCS/file).open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 18)
            expected = {(lang, rev, cap, cycle) for lang in ('c', 'rust')
                        for rev, cap in [('old', '1'), ('old', '8'), ('opt', '8')]
                        for cycle in ('1', '2', '3')}
            for r in rows:
                expected.remove((r['sender'], r['revision'], r['admit'], r['cycle']))
                self.assertEqual(r['release'], r['admit'])
                self.assertEqual(r['license'], 'Apache-2.0')
                self.assertEqual(int(r['file_bytes']), 4194304)
                for name in ('custody_ms', 'checkpoint_ms', 'report_ms'):
                    self.assertEqual(int(r[name]), 1000)
                for name in ('tx_syncs', 'rx_syncs', 'sender_cpu_ms', 'receiver_cpu_ms',
                             'source_bytes', 'sink_bytes', 'sender_peak_pss_kib',
                             'receiver_peak_pss_kib', 'through_both_s'):
                    self.assertGreater(float(r[name]), 0)
            self.assertFalse(expected)


if __name__ == '__main__':
    unittest.main()
