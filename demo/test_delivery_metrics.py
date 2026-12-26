# SPDX-License-Identifier: Apache-2.0
"""Offline negative cases for delivery measurements and the lunar contact model."""
import csv
import json
from pathlib import Path
import unittest

from orbital_links import LIMIT, SPEED, slant
from report_delivery import checked, mapping


class DeliveryTests(unittest.TestCase):
    """Exercise timing, directional coverage and visibility independently of the VM."""

    def test_pass(self):
        """The first link rises alone, passes overhead and sets before the second."""
        self.assertIsNone(slant(0, 0))
        self.assertIsNotNone(slant(0, 1))
        self.assertIsNone(slant(1, 1))
        self.assertIsNotNone(slant(1, 2))
        self.assertAlmostEqual(slant(0, .5+LIMIT/SPEED), 100.)
        end = .5+2*LIMIT/SPEED+.01
        self.assertIsNone(slant(0, end))
        self.assertIsNotNone(slant(1, end))

    def test_coverage(self):
        """Reject a missing barrier measurement even if all group counts still agree."""
        path = Path(__file__).resolve().parents[1]/'docs/alma-delivery.jsonl'
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        cases = list(mapping(checked(rows)))
        self.assertEqual(len(cases), 240)
        self.assertEqual(sum(bool(c['encrypted']) for c in cases), 85)
        self.assertEqual(sum(c['custody_pass'] == 'direct' for c in cases), 52)
        self.assertEqual(sum(bool(c['link_loss_pass']) for c in cases), 80)
        phase = next(p for row in rows for p in row['phases'] if 'publish_ns' in p)
        del phase['publish_ns']
        with self.assertRaisesRegex(AssertionError, 'publication clock'):
            checked(rows)

    def test_native(self):
        """Every native profile must have three full-size trials and one-second timers."""
        path = Path(__file__).resolve().parents[1]/'docs/alma-delivery-native.csv'
        with path.open() as stream:
            rows = list(csv.DictReader(stream))
        expected = {(r, lang, str(cap), str(n)) for n in range(1, 4)
                    for r, lang, cap in [('old', 'c', 0), ('opt', 'c', 0), ('old', 'rust', 0),
                                         ('opt', 'rust', 1), ('opt', 'rust', 8)]}
        for row in rows:
            expected.remove(tuple(row[k] for k in ('revision', 'sender', 'file_group', 'cycle')))
            self.assertEqual(row['license'], 'Apache-2.0')
            for timer in ('custody_ms', 'checkpoint_ms', 'report_ms'):
                self.assertEqual(int(row[timer]), 1000)
            self.assertEqual(int(row['file_bytes']), 4194304)
            self.assertGreaterEqual(float(row['through_both_s']), float(row['publication_s']))
        self.assertFalse(expected)

    def test_orbit(self):
        """Each pass must recover after losing traffic on both moving hops."""
        path = Path(__file__).resolve().parents[1]/'docs/alma-delivery-orbit.json'
        data = json.loads(path.read_text())
        self.assertEqual((data['nodes'], data['links'], data['delivered']), (20, 19, 48))
        passes = {(lang, mode) for lang in ('C', 'Rust') for mode in ('bib', 'bcb')}
        for run in data['passes']:
            passes.remove((run['source'], run['profile']))
            self.assertEqual(len(run['nodes']), 20)
            self.assertEqual(run['delivered'], 12)
            self.assertEqual([c['hop'] for c in run['contacts']], [[19, 20], [20, 21]])
            for c in run['contacts']:
                self.assertGreater(c['outage'][0], 0)
                self.assertGreater(min(c['delivered']), 0)
                self.assertLess(c['min_km'], c['max_km'])
        self.assertFalse(passes)


if __name__ == '__main__':
    unittest.main()
