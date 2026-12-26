# SPDX-License-Identifier: Apache-2.0
"""Regression checks for relay resource coverage and accounting."""
from contextlib import redirect_stdout
import copy
from io import StringIO
import tempfile
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from compare_relays import cases
from relay_metrics import Profile, boundary, private_network
from report_relay_metrics import PAYLOAD, main, matrix, summarize


class RelayResources(unittest.TestCase):
    """Replay published measurements and reject incomplete evidence."""

    @classmethod
    def setUpClass(cls):
        """Read only the published counter data, never private logs."""
        path = Path(__file__).resolve().parents[1]/'docs/alma-cla-resources.jsonl'
        cls.rows = [json.loads(x) for x in path.read_text().splitlines()]

    def test_complete(self):
        """Cover all directed pairs and all timed CRCs."""
        data = matrix(self.rows)
        self.assertEqual(len(data), 85)
        self.assertEqual(sum(r['delivered'] for r in data), 4165)
        self.assertEqual(sum(r['payload_crc'] for r in data), 4080)
        self.assertEqual(sum(r['security'] == 'mutual TLS' for r in data), 2)
        self.assertEqual(sum(r['security'] == 'server TLS' for r in data), 2)
        self.assertEqual(len(set(r['cla'] for r in data)), 15)

    def test_cli(self):
        """Generate both result formats end to end."""
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/'input.jsonl'
            csv = Path(folder)/'output.csv'
            source.write_text(''.join(json.dumps(r)+'\n' for r in self.rows))
            stream = StringIO()
            with patch('sys.argv', ['report', str(source), str(csv)]), redirect_stdout(stream):
                main()
            self.assertEqual(len(csv.read_text().splitlines()), 86)
            self.assertEqual(stream.getvalue().count(' → '), 85)
            self.assertIn('Deployment resources by role', stream.getvalue())

    def test_order(self):
        """Prevent a missing, repeated or failed direction from yielding a report."""
        bad = [*self.rows[:-1], self.rows[0]]
        for rows in (bad, self.rows[:-1], [dict(self.rows[0], error='failure'), *self.rows[1:]]):
            with self.assertRaises(AssertionError):
                matrix(rows)

    def test_accounting(self):
        """Verify the denominator counts only paired, measured live bursts."""
        row = copy.deepcopy(self.rows[0])
        row['profile']['link_bytes'] = [PAYLOAD*2, PAYLOAD*3]
        self.assertEqual(summarize(row)['useful_pct'], 40)
        for field, value in dict(link_bytes=[0, PAYLOAD], loaded=[], ready=[], crc_checked=47,
                                 latencies_ns=[0]*48, verified=48, security='mutual TLS',
                                 boundary='FIFO', first_ns=0).items():
            with self.subTest(field=field), self.assertRaises(AssertionError):
                summarize(dict(row, profile=dict(row['profile'], **{field: value})))

    def test_cpu_and_memory(self):
        """Refuse absent clocks and impossible or incomplete readings."""
        row = copy.deepcopy(self.rows[0])
        with self.assertRaises(AssertionError):
            summarize(dict(row, cpu_ns=[]))
        row['profile']['loaded'][0][0]['hwm_kib'] = 0
        with self.assertRaises(AssertionError):
            summarize(row)

    def test_crc_tamper(self):
        """Equal length alone cannot satisfy the payload CRC check."""
        probe = Profile.__new__(Profile)
        probe.data = dict(latencies_ns=[], crc_checked=0)
        with self.assertRaises(AssertionError):
            probe.delivery([1, 1, 0, 2, b'abc', bytes(4)], 42)
        self.assertEqual(probe.data['crc_checked'], 0)

    def test_namespace_failure(self):
        """Never install a network counter unless namespace creation succeeded."""
        with patch('relay_metrics.ctypes.CDLL') as libc, patch('relay_metrics.command') as command:
            libc.return_value.unshare.return_value = -1
            with self.assertRaises(OSError):
                private_network()
            command.assert_not_called()

    def test_local(self):
        """Separate the five local transports from the IPv4 cases."""
        self.assertEqual({m for m, _, _ in cases() if boundary(m) != 'IPv4'},
                         {'ipc', 'encap', 'ltpencap', 'spp', 'file'})


if __name__ == '__main__':
    unittest.main()
