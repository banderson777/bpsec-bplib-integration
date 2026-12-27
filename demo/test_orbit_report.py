# SPDX-License-Identifier: Apache-2.0
"""Offline negative controls for the orbital custody report."""
import json
from pathlib import Path
import unittest

from report_orbit import validate


class OrbitEvidence(unittest.TestCase):
    """Prevent a partial or internally inconsistent run from being published as a pass."""

    def setUp(self):
        """Reload both public records before each independent mutation."""
        folder = Path(__file__).resolve().parents[1]/'docs'
        self.native = json.loads((folder/'alma-orbit-native.json').read_text())
        self.rows = json.loads((folder/'alma-orbit-custody.json').read_text())

    def test_coverage(self):
        """Reject one absent trial even when every remaining trial passed."""
        with self.assertRaisesRegex(AssertionError, 'layout coverage'):
            validate(self.native, self.rows[:-1])

    def test_early(self):
        """A 900 ms retry cannot satisfy a stored one-second deadline."""
        self.rows[0]['retry_ns'] = 900000000
        with self.assertRaisesRegex(AssertionError, 'retry deadline'):
            validate(self.native, self.rows)

    def test_release(self):
        """A positive receipt must drain the matching offer."""
        self.rows[-1]['source_pending'] = 1
        with self.assertRaisesRegex(AssertionError, 'custody'):
            validate(self.native, self.rows)

    def test_bytes(self):
        """An omitted reverse path must change the reported utilization."""
        self.rows[1]['links'][9]['rx_ip'] = 0
        with self.assertRaisesRegex(AssertionError, 'IP bytes'):
            validate(self.native, self.rows)

    def test_policy(self):
        """Require both static-exit policy decisions on each ION path."""
        self.rows[0]['refusals']['15'] = 16
        with self.assertRaisesRegex(AssertionError, 'custody'):
            validate(self.native, self.rows)

    def test_native(self):
        """Keep the transport baseline subject to its own native counters."""
        self.native['passes'][0]['hdtn_counts']['totalBundlesSentAndAcked'] -= 1
        with self.assertRaisesRegex(AssertionError, 'HDTN'):
            validate(self.native, self.rows)


if __name__ == '__main__':
    unittest.main()
