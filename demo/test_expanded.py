# SPDX-License-Identifier: Apache-2.0
"""Check new directed case coverage, missing observations and session boundaries."""
import socket
import struct
import unittest

from compare_relays import cases
from expanded_relays import Access, additions, collect, read
from report_expanded import index, result


class Expanded(unittest.TestCase):
    """Check the independent link, collector and reporting contracts."""

    def test_grid(self):
        """Count only new edges, including the new same-implementation controls."""
        keys = set(additions())
        self.assertEqual(len(keys), 29)
        self.assertFalse(keys.intersection(cases()))
        self.assertEqual(len(set(additions(True))), 42)
        self.assertTrue(all((m, b, a) in keys for m, a, b in keys))

    def test_failures(self):
        """Never use missing, partial or duplicate results for performance."""
        key = next(additions())
        row = dict(case=key, error='TimeoutError')
        self.assertNotIn('avg_mbps', result(row, 'current'))
        for rows in ([], [row, row], [dict(row, samples=[])]):
            with self.assertRaises(AssertionError):
                index(rows, [key])

    def test_segmented(self):
        """Require transfer continuity and cumulative acknowledgements."""
        first = struct.pack('!BBQIQ', 1, 2, 1, 0, 3)+b'abc'
        for next_id in (1, 2):
            with self.subTest(next_id=next_id):
                a, b = socket.socketpair()
                with a, b:
                    b.settimeout(1)
                    a.sendall(first+struct.pack('!BBQQ', 1, 1, next_id, 2)+b'de')
                    if next_id == 1:
                        self.assertEqual(collect(b, False), b'abcde')
                        self.assertEqual(read(a, 36), struct.pack('!BBQQ', 2, 2, 1, 3)
                                         +struct.pack('!BBQQ', 2, 1, 1, 5))
                    else:
                        with self.assertRaises(AssertionError):
                            collect(b, False)

    def test_tail(self):
        """A retry after the last expected bundle still fails qualification."""
        edge = Access.__new__(Access)
        a, b = socket.socketpair(type=socket.SOCK_DGRAM)
        with a, b:
            edge.sock = a
            edge.check_tail()
            b.send(b'late retry')
            with self.assertRaisesRegex(AssertionError, 'extra delivery'):
                edge.check_tail()

    def test_injection(self):
        """Honor the 4096-byte access MRU and reject a false acknowledgment."""
        stream = Access.__new__(Access)
        stream.tag = 0
        stream.source = 'Unibo'
        a, b = socket.socketpair()
        with a, b:
            stream.conn = a
            a.settimeout(1)
            b.sendall(struct.pack('!BBQQ', 2, 2, 1, 4096)+struct.pack('!BBQQ', 2, 1, 1, 4097))
            self.assertEqual(stream.sendto(bytes(4097), None), 4097)
            b.sendall(struct.pack('!BBQQ', 2, 3, 1, 4))
            with self.assertRaises(AssertionError):
                stream.sendto(bytes(4), None)


if __name__ == '__main__':
    unittest.main()
