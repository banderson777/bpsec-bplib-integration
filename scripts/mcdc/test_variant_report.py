# SPDX-License-Identifier: Apache-2.0
"""Reject plausible accounting errors without changing a single live counter."""
import gzip
import unittest

from variant_report import component
from run import SRC


class Attribution(unittest.TestCase):
    """Use only private copies of the published ledger files."""

    def setUp(self):
        """Require the intact ledger to pass before a negative check."""
        root = SRC/'docs/assurance/flight-mcdc-98'
        self.data = {f.name:f.read_bytes() for f in root.iterdir()
                     if f.name in ('variant-gains.csv','flight-effects.csv.gz','variant-effects.csv.gz')}
        self.assertEqual(component(self.data),(root/'case-effects.csv').read_bytes())

    def alter(self,field,value):
        """Change one credited operand without changing the published baseline."""
        name = 'variant-effects.csv.gz'
        lines = gzip.decompress(self.data[name]).decode().splitlines()
        for i,line in enumerate(lines[1:],1):
            cells = line.split(',')
            if cells[-1]:
                cells[field] = value
                lines[i] = ','.join(cells)
                break
        else:
            self.fail('no new outcome')
        self.data[name] = gzip.compress(('\n'.join(lines)+'\n').encode())
        with self.assertRaises(ValueError):
            component(self.data)

    def test_object(self):
        """Disallow witnesses from another object with an identical location."""
        self.alter(0,'different.o')

    def test_missing_bits(self):
        """Removing all contributors must invalidate the reported gain."""
        self.alter(-1,'')

    def test_unknown_case(self):
        """Do not credit a case outside the executed inventory."""
        self.alter(-1,'other:1')


if __name__=='__main__':
    unittest.main()
