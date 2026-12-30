# SPDX-License-Identifier: Apache-2.0
"""Rebuild the tables and ensure reruns cannot hide omissions or custody failures."""
import gzip
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from report_four_peers import encode, replace_ion, verify


DATA = Path(__file__).resolve().parents[1]/'docs'/'alma-four-peer-regression'


class FourPeers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        for name in ('original.jsonl', 'expanded.jsonl', 'protected.jsonl.gz'):
            shutil.copyfile(DATA/name, self.path/name)

    def test_public_tables(self):
        verify(self.path)
        for name in ('metrics.csv', 'protected.csv'):
            self.assertEqual((DATA/name).read_bytes(), (self.path/name).read_bytes())

    def test_ion_replacement_requires_exact_set(self):
        old = [{'case': ['udp', 'C', 'ION']}, {'case': ['udp', 'C', 'Rust']}]
        fixed = dict(old[0], pinned=True)
        self.assertEqual(replace_ion(old, [fixed]), [fixed, old[1]])
        for invalid in ([], [fixed, fixed], old, [old[1]]):
            with self.assertRaises(AssertionError):
                replace_ion(old, invalid)

    def test_protected_rejections(self):
        path = self.path/'protected.jsonl.gz'
        with gzip.open(path, 'rt') as stream:
            rows = list(map(json.loads, stream))
        for change in (dict(cteb_checks=31), dict(wrong_ccs_rejected=False),
                       dict(tamper=False), dict(verified_ccs=31), dict(window=1)):
            with self.subTest(change=change), self.assertRaises(AssertionError):
                path.write_bytes(gzip.compress(encode([dict(rows[0], **change)] + rows[1:])))
                verify(self.path)
        for invalid in (rows[:-1], rows + [rows[0]]):
            with self.assertRaises(AssertionError):
                path.write_bytes(gzip.compress(encode(invalid)))
                verify(self.path)
