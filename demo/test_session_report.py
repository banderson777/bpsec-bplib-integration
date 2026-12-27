# SPDX-License-Identifier: Apache-2.0
"""Negative checks for session concurrency and TCP measurement boundaries."""
import json
from pathlib import Path
import unittest

from orbit_meter import TcpObservation
from report_session_windows import validate_sessions


class SessionTest(unittest.TestCase):
    """Guard against duplicate accounting and incomplete windows."""

    def test_overlap(self):
        """Recognize retransmitted octets even across TCP sequence wrap."""
        flow = TcpObservation(90, 2**32-2)
        self.assertEqual(flow.append(90, 2**32-2, b'abcd'), b'abcd')
        self.assertEqual(flow.append(90, 0, b'cdef'), b'ef')
        self.assertEqual(flow.append(90, 0, b'cdef'), b'')
        self.assertEqual(flow.append(90, 4, b'cdef'), b'cdef')

    def test_conflicts(self):
        """Reject altered TCP bytes, gaps and another stream on the same induct."""
        flow = TcpObservation(10, 100)
        flow.append(10, 100, b'abc')
        for port, seq in [(10, 102), (10, 104), (11, 103)]:
            with self.assertRaises(AssertionError):
                flow.append(port, seq, b'bad')

    def test_sessions(self):
        """Do not award a concurrency result for missing or serial sessions."""
        file = Path(__file__).resolve().parents[1]/'docs/alma-session-s4w16.json'
        for sizes in [[1]*16, [1, 4], [1, 5, 5, 5]]:
            row = json.loads(file.read_text())[0]
            validate_sessions(row, 4, 16)
            row['queues']['data']['19'].update(windows=sizes, repeats=[0]*len(sizes))
            with self.assertRaises(AssertionError):
                validate_sessions(row, 4, 16)


if __name__ == '__main__':
    unittest.main()
