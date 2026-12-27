# SPDX-License-Identifier: Apache-2.0
"""Negative controls for signed return, confinement and cumulative rate evidence."""
import json
from pathlib import Path
import unittest

from report_return import validate


class ReturnEvidence(unittest.TestCase):
    """Reject evidence that could overstate verified delivery or invent a speed."""

    def setUp(self):
        """Use a fresh copy of the public record for each mutation."""
        path = Path(__file__).resolve().parents[1]/'docs/alma-return-16.json'
        self.row = json.loads(path.read_text())[0]

    def test_reverse(self):
        """A missing reverse induct invalidates end-to-end acceptance."""
        self.row['links'][13]['ccs_tx_ip'] = 0
        with self.assertRaisesRegex(AssertionError, 'route accounting'):
            validate(self.row, 16)

    def test_domain(self):
        """A confined forwarder alone cannot qualify a bidirectional node."""
        self.row['confined']['20'][1] = 0
        with self.assertRaisesRegex(AssertionError, 'cohort'):
            validate(self.row, 16)

    def test_signed(self):
        """Require the protected acceptance at the source and each observable relay."""
        self.row['bib_checks'] -= 1
        with self.assertRaisesRegex(AssertionError, 'custody'):
            validate(self.row, 16)

    def test_rate(self):
        """A local edge rate cannot be reported as cumulative throughput."""
        self.row['links'][-1]['prefix_kbps'] *= 1.1
        with self.assertRaisesRegex(AssertionError, 'cumulative rate'):
            validate(self.row, 16)

    def test_timing(self):
        """Reject clock inversion even when the last bundle still arrives on time."""
        self.row['links'][4]['arrival_ns'][1] = 0
        with self.assertRaisesRegex(AssertionError, 'arrival order'):
            validate(self.row, 16)

    def test_visibility(self):
        """A missing acquisition outage is not a completed orbit."""
        self.row['contacts'][0]['outage'][0] = 0
        with self.assertRaisesRegex(AssertionError, 'visibility'):
            validate(self.row, 16)

    def test_reverse_native(self):
        """A forward TCPCL count cannot stand in for reverse UDP delivery."""
        self.row['return_hdtn']['totalBundlesAcked'] = 15
        with self.assertRaisesRegex(AssertionError, 'HDTN'):
            validate(self.row, 16)


if __name__ == '__main__':
    unittest.main()
