# SPDX-License-Identifier: Apache-2.0
"""Exercise the combined qualification gates and extension validation."""
from pathlib import Path
import socket
import struct
import unittest

from expanded_relays import collect
from report_qualification import qualify
from report_stream_cla import records

DATA = Path(__file__).resolve().parents[1]/'docs'/'alma-qualification'


class Evidence(unittest.TestCase):
    """The merged report must not hide a failure or a missing check."""

    def setUp(self):
        """Read a fresh copy before changing a single observation."""
        self.original = records(DATA/'original.jsonl')
        self.extra = records(DATA/'expanded.jsonl')

    def test_complete(self):
        """All measured cells must have full coverage."""
        self.assertEqual(len(qualify(self.original, self.extra)), 114)

    def test_missing(self):
        """Reject missing directions and duplicate rows."""
        for rows in [self.extra[:-1], self.extra[1:]+self.extra[1:2]]:
            with self.assertRaises(AssertionError):
                qualify(self.original, rows)

    def test_failed(self):
        """A recorded timeout is never a qualifying sample."""
        self.extra[0] = dict(case=self.extra[0]['case'], error='TimeoutError')
        with self.assertRaises(AssertionError):
            qualify(self.original, self.extra)

    def test_crc(self):
        """Require every measured CRC check."""
        self.extra[-1]['profile']['crc_checked'] -= 1
        with self.assertRaises(AssertionError):
            qualify(self.original, self.extra)

    def test_tls(self):
        """Reject weaker labels on previously authenticated links."""
        row = next(r for r in self.original if r['profile']['security'] == 'mutual TLS')
        row['profile']['security'] = 'server TLS'
        with self.assertRaises(AssertionError):
            qualify(self.original, self.extra)

    def test_length(self):
        """Only acknowledge matching declared and received lengths."""
        for n in [0, 1, 2, 3, 65537]:
            a, b = socket.socketpair()
            with a, b:
                b.settimeout(1)
                a.sendall(struct.pack('!BBQIBHHQQ', 1, 3, 1, 13, 1, 1, 8, n, 2) + b'ab')
                if n == 2:
                    self.assertEqual(collect(b, False), b'ab')
                else:
                    with self.assertRaises(AssertionError):
                        collect(b, False)
                    a.setblocking(False)
                    with self.assertRaises(BlockingIOError):
                        a.recv(1)


if __name__ == '__main__':
    unittest.main()
