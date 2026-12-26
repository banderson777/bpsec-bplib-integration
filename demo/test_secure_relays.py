# SPDX-License-Identifier: Apache-2.0
"""Regression checks for the published encrypted relay evidence and its negative cases."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from report_secure_relays import coverage, protected, validate


class Matrix(unittest.TestCase):
    """Prevent missing cases, protection failures or unmeasured loss from being counted."""

    @classmethod
    def setUpClass(cls):
        """Load the published run once."""
        path = Path(__file__).resolve().parents[1]/'docs/alma-secure-relays.jsonl'
        cls.rows = list(map(json.loads, path.read_text().splitlines()))
        cls.direct = next(r for r in cls.rows if r['run'] == 'native')
        cls.gap = next(r for r in cls.rows if r['run'] == 'iondirect')

    def test_complete(self):
        """Count the Cartesian grid separately from supported directions and repeated trials."""
        secure, plain = validate(self.rows)
        self.assertEqual((len(self.rows), len(secure), len(plain)), (316, 582, 100))
        grid = list(coverage())
        self.assertEqual(len(grid), 240)
        self.assertEqual(sum(bool(r['encrypted']) for r in grid), 85)
        self.assertEqual(sum(bool(r['link_loss_pass']) for r in grid), 80)
        self.assertEqual(sum(r['direct_custody'] == 'changed CTEB' for r in grid), 33)

    def test_missing_duplicate(self):
        """Reject incomplete and duplicate evidence."""
        for rows in (self.rows[:-1], [self.direct, self.direct]):
            with self.assertRaises(AssertionError):
                validate(rows)

    def test_guards(self):
        """A bypassed check, early release, missing sample or zero loss must fail."""
        for original, path, value in (
            (self.gap, ('pending', 0), 0),
            (self.direct, ('tamper',), False),
            (self.direct, ('wrong_ccs_rejected',), False),
            (self.direct, ('phases', 1, 'retained'), 0),
            (self.direct, ('phases', 2, 'dropped', 'packets'), 0),
            (self.direct, ('phases', 2, 'retry_ns'), 0),
            (self.direct, ('phases', 0, 'lat_ns'), []),
            (self.direct, ('phases', 0, 'adjacent_bytes'), 0),
        ):
            with self.subTest(path=path):
                row = deepcopy(original)
                obj = row
                for part in path[:-1]:
                    obj = obj[part]
                obj[path[-1]] = value
                with self.assertRaises(AssertionError):
                    list(protected(row))


if __name__ == '__main__':
    unittest.main()
