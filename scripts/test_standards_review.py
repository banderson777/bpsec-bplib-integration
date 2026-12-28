# SPDX-License-Identifier: Apache-2.0
"""Verify standards evidence handling and guard against overstated coverage."""
import csv
from pathlib import Path
import tempfile
import unittest

from dig_review import source, TRACE
from standards_gates import GATES, checks, components, verify

HERE = Path(__file__).resolve().parents[1]/'docs'/'standards-review'


def load(name):
    """Read an exported summary including its header."""
    with (HERE/name).open() as f:
        return list(csv.reader(f))


class StandardsReview(unittest.TestCase):
    """Exercise evidence errors separately from protocol implementation results."""

    def test_trace(self):
        """Require exact inventory, page and hierarchy references with no inherited pass."""
        with TRACE.open() as f:
            original = {r[0]: r[1].split('–')[0] for r in list(csv.reader(f))[1:]}
        data = load('dig.csv')[1:]
        self.assertEqual(len(data), 964)
        self.assertEqual({r[0]:r[1] for r in data}, original)
        named = {key for key, *_ in GATES}
        for row in data:
            ident = row[0]
            with self.subTest(ident=ident):
                self.assertTrue(row[2] and row[3] and row[-1])
                self.assertTrue(set(row[4].split()) <= set(original))
                self.assertEqual(bool(row[4]), ident[4] != '3')
                self.assertTrue(set(row[10].split()) <= named)
                self.assertIn(row[11], {'open', 'related checks only', 'check profile applicability'})
                self.assertEqual(bool(row[10]), row[11] == 'related checks only')

    def test_scope(self):
        """Every listed pair requires actual test selectors on both sides."""
        rows = load('tests.csv')[1:]
        c = {name for side, _, name in rows if side == 'C'}
        rust = {name for side, _, name in rows if side == 'Rust'}
        verify(c, rust)
        self.assertEqual(load('standards.csv')[1:], list(map(list, GATES)))
        for key, _, _, cn, rn, *_ in GATES:
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    verify(c-{cn.split(';')[0]}, rust)
                with self.assertRaises(ValueError):
                    verify(c, rust-{rn.split(';')[0]})

    def test_missing_suite(self):
        """A success-looking footer without the expected tests must fail."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'short'
            path.write_text('100% tests passed, 0 tests failed out of 39\n')
            with self.assertRaises(ValueError):
                components(path)
            with self.assertRaises(ValueError):
                checks(path, path)

    def test_dig_continuation(self):
        """Do not confuse an index entry with a requirement or truncate a page-spanning list."""
        first = '3.3.2 \nBundle Create and Store\nDTN.6.00001 \nBPA shall do both\n'
        last = 'and retain this continuation.\nRationale: example\nParent: DTN.5.00007\nVerification Method: Test'
        pages = ['DTN.6.00001\n']*12+[first,last]
        row = source(pages, 6)['DTN.6.00001']
        self.assertEqual(row[0], 13)
        self.assertIn('retain this continuation', row[-1])
        self.assertNotIn('Rationale', row[-1])
        self.assertEqual(row[3:5], (['DTN.5.00007'], 'Test'))
        with self.assertRaises(ValueError):
            source(pages+[first], 6)


if __name__ == '__main__':
    unittest.main()
