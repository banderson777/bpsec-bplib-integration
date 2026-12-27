# SPDX-License-Identifier: Apache-2.0
"""Check sustained goodput, side traffic and fail-closed time bins."""
import unittest

from report_stream_cla import metrics, plan


class StreamTest(unittest.TestCase):
    """Averages alone cannot establish a gigabit floor."""

    def setUp(self):
        """Two seconds each side of the threshold with a small trailing drain."""
        self.row = dict(src='C', dst='C', cla='stcp', size=4096, width=1, records=64004,
                        seconds=2, bins=[30000, 34000], elapsed_ns=2001000000, cpu_us=2001000,
                        forward=270000000, reverse=3000000, ready_kib=100, peak_kib=125,
                        repeats=0, load1=1., p50_us=1, p95_us=5)

    def test_goodput(self):
        """Separate payload, one-way IP totals and minimum one-second payload."""
        row = metrics(self.row, 2)
        self.assertGreater(row['payload_mbps'], 1000)
        self.assertEqual(row['min_mbps'], 983.04)
        self.assertEqual(row['gigabit_bins'], 1)
        self.assertEqual(row['cpu_pct'], 100)
        self.assertGreater(row['forward_ip_mbps'], row['payload_mbps'])
        self.assertEqual(row['useful_pct'], round(100*64004*4096/273000000, 3))

    def test_invalid(self):
        """Reject an impossible tail, short interval, missing bucket or impossible traffic."""
        for k, value in [('records', 64016), ('elapsed_ns', 1900000000), ('bins', [64000]),
                         ('forward', 0), ('reverse', -1), ('peak_kib', 80)]:
            with self.subTest(k=k), self.assertRaises(AssertionError):
                metrics(dict(self.row, **{k: value}), 2)

    def test_coverage(self):
        """Cover all C/Rust adapter directions and the second size for self-pairs."""
        self.assertEqual(len(set(plan())), 50)
        self.assertEqual(len([s for s in plan() if s[4] == 4096]), 33)
        self.assertIn(('Rust', 'C', 'ltp', 4, 4096), plan())
        self.assertNotIn(('C', 'C', 'tls', 1, 4096), plan())


if __name__ == '__main__':
    unittest.main()
