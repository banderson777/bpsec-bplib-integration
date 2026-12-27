# SPDX-License-Identifier: Apache-2.0
"""Check elapsed time, counter arithmetic and scheduling in duration reports."""
from pathlib import Path
import json
import tempfile
import unittest

from report_matched import profiles, timed, timeline
from stream_cla import plan


def example():
    """Include a tail record and unequal per-second counts and CPU deltas."""
    return dict(src='C', dst='C', cla='epp', size=4096, width=1, seconds=2,
                records=8, elapsed_ns=2_000_000_100, bins=[2, 5],
                forward=40_000, reverse=0, ready_kib=100, peak_kib=130,
                cpu_us=3_000_000, p50_us=3, p95_us=9, repeats=0, load1=1,
                lanes=2, cpus=[0, 1], vm_cpus=4, latency_ns=[[1000, 4000, 3000], [3000, 24000, 9000]],
                samples=[[0, 100, 10, 0, 100, 2, 5, 0],
                         [1, 1_000_000_100, 1_000_010, 10000, 120, 2, 5, 4096],
                         [2, 2_000_000_100, 3_000_010, 40000, 116, 2, 6, 4096]])


class ReportTests(unittest.TestCase):
    """Require complete intervals and independent CPU allocations."""

    def test_duration(self):
        """Use real record counts without smearing tail delivery over the last bin."""
        s, rows = timeline(example(), 'stream')
        self.assertEqual([r['records'] for r in rows], [2, 5])
        self.assertEqual([s[k+'_us'] for k in ('min', 'avg', 'max')], [1, 4, 9])
        self.assertEqual([s[k+'_cpu_pct'] for k in ('min', 'avg', 'max')], [100, 150, 200])
        self.assertEqual(s['avg_vm_pct'], 37.5)
        self.assertEqual(s['avg_rss_kib'], 118)
        self.assertEqual(s['rss_growth_kib'], 16)
        self.assertEqual(s['avg_write_bytes'], 2048)
        self.assertAlmostEqual(s['avg_mbps'], round(7*4096*8/2e6, 4))
        self.assertEqual(s['slowest_second'], 1)

    def test_bad_sampling(self):
        """Reject missing intervals, reversed clocks and inconsistent sums."""
        for i, v in [(0, 0), (1, 5), (2, 0), (3, 0), (4, 0), (7, 8192)]:
            r = example()
            r['samples'][1][i] = v
            with self.assertRaises(AssertionError):
                timeline(r, 'stream')
        r = example()
        r['samples'].pop(1)
        with self.assertRaises(AssertionError):
            timeline(r, 'stream')
        r = example()
        r['latency_ns'][0][1] = 7000
        with self.assertRaises(AssertionError):
            timeline(r, 'stream')

    def test_matrix(self):
        """Exercise the same validation for sequential and partitioned runs."""
        self.assertCountEqual(profiles()['stream'], plan())
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for lanes in (1, 2):
                for profile, cases in profiles().items():
                    with (folder/(profile+'.jsonl')).open('w') as f:
                        for i, (a, b, mode, width, size) in enumerate(cases):
                            r = example()
                            r.update(src=a, dst=b, cla=mode, width=width, size=size,
                                     lanes=lanes, forward=200000,
                                     cpus=[2, 3] if i % lanes else [0, 1])
                            print(json.dumps(r), file=f)
                self.assertEqual(len(timed(folder)), 6)
            path = folder/'soak.jsonl'
            data = path.read_text()
            path.write_text(data.replace('[2, 3]', '[1, 3]'))
            with self.assertRaises(AssertionError):
                timed(folder)
            path.write_text(data.splitlines()[0])
            with self.assertRaises(AssertionError):
                timed(folder)


if __name__ == '__main__':
    unittest.main()
