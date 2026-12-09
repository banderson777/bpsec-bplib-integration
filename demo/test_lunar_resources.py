"""Regression cases for the boundaries, identity matching, and units of the lunar resource charts."""
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

from lunar_resources import MIB, NS, count, measure_node, timelines


class TestLunarResources(unittest.TestCase):
    """Check independently observable rates and distinguish storage capacity from I/O volume."""

    def test_forwarding_and_repeats(self):
        """A repeated identity counts once per link and does not inflate a relay's useful output."""
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            for node in range(1, 11):
                (run / f'node{node}.log').touch()
            (run / 'node1.log').write_text('BPLOAD admit 10 0 0 8 1\n')
            (run / 'node5.log').write_text('BPLOAD rx 10 0 5 100 7\nBPLOAD rx 10 0 5 100 3\n')
            (run / 'node6.log').write_text('BPLOAD rx 10 0 5 100 9\nBPLOAD rx 13 0 5 110 8\n')
            (run / 'node7.log').write_text('BPLOAD rx 10 0 5 100 11\nBPLOAD deliver 10 0 0 8 12\n')
            t = timelines(run)
        self.assertEqual(t[1, 'input'], [1])
        self.assertEqual(t[1, 'output'], [3])
        self.assertEqual(t[5, 'repeat_input'], [7])
        self.assertEqual(t[5, 'output'], [9])
        self.assertEqual(t[6, 'input'], [8, 9])
        self.assertEqual(t[4, 'output'], [8])
        self.assertEqual(t[7, 'output'], [12])
        self.assertEqual(count([1, 2, 3, 4], 2, 4), 2)

    def test_resource_units_and_incident_contacts(self):
        """Use observation spacing for rates, retain intermediate peaks and exclude unrelated links."""
        times = defaultdict(list, {(1, 'output'): [NS, 2*NS, 3*NS]})
        samples = []
        for second, rss in [(1, 10), (2, 13), (3, 11)]:
            resource = dict(rss_bytes=rss*MIB, read_bytes=second*1024, write_bytes=second*MIB,
                            sqlite_bytes=2*MIB, custody_bytes=MIB, major_faults=second)
            samples.append(dict(ns=second*NS, cpu_ticks=[second*25], custody=[second], resources=[resource],
                                sockets=[[2048, 1024], *([[16384, 32768]]*8)]))
        result = measure_node(1, times, samples, NS, 3*NS, 100)
        self.assertEqual(result['output_bundles_s'], 1)
        self.assertEqual(result['cpu_pct'], 25)
        self.assertEqual(result['rss_peak_MiB'], 13)
        self.assertEqual(result['sqlite_peak_MiB'], 2)
        self.assertEqual(result['custody_peak_rows'], 3)
        self.assertEqual(result['write_KiB_s'], 1024)
        self.assertEqual(result['read_KiB_s'], 1)
        self.assertEqual(result['written_MiB'], 2)
        self.assertEqual(result['major_faults'], 2)
        self.assertEqual(result['contact_tx_peak_KiB'], 2)
        self.assertEqual(result['contact_rx_peak_KiB'], 1)


if __name__ == '__main__':
    unittest.main()
