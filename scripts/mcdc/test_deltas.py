# SPDX-License-Identifier: Apache-2.0
"""Negative controls for the exact-object and cross-host checks."""
from collections import defaultdict
from pathlib import Path
import tempfile
import unittest

from deltas import compare_hosts, merge, tally


class Accounting(unittest.TestCase):
    """Use small synthetic accounting inputs without assigning them flight credit."""

    @staticmethod
    def fixture():
        """Represent two registered objects with two independent single-operand records."""
        return dict(compiler='gcc',gcov='gcov',profile='one',images={'bplib.so':'same'},
                    objects=[dict(object=name,sha256=name) for name in ('x','y')],
                    tests={'case':dict(effects={'0':dict(masks=[[0,1]]),'1':dict(masks=[[0,2]])})})

    def test_never_join_different_objects(self):
        """Opposite outcomes in separate objects cannot form one MC/DC pair."""
        data = self.fixture()
        bits = defaultdict(int)
        merge(data,bits,data)
        self.assertEqual([tally(m,1)[0] for m in bits.values()],[0,0])
        data['tests']['case']['effects']['0']['masks'][0][1] = 2
        merge(data,bits,data)
        self.assertEqual(tally(bits['x','x',0],1)[0],1)

    def test_identity(self):
        """A changed binary, compiler, counter inventory or profile invalidates the merge."""
        for key in ('images','compiler','objects','profile','gcov'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                merge({**self.fixture(),key:None},defaultdict(int),self.fixture())

    def test_different_replay(self):
        """Reject a changed WSL return value before opening any other evidence."""
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'alma.csv').write_text('exit\n0\n')
            (root/'parity.csv').write_text('exit\n1\n')
            with self.assertRaisesRegex(ValueError,'different host results'):
                compare_hosts(root)


if __name__=='__main__':
    unittest.main()
