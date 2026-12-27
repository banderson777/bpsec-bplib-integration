# SPDX-License-Identifier: Apache-2.0
"""Negative replay controls for the shared link and uncapped tests."""
import json
from pathlib import Path
import unittest

from report_priority import verify
from report_stream_diagnosis import audit


class Evidence(unittest.TestCase):
    """Require real lane accounting and measured intervals."""

    def test_lanes(self):
        """Reject missing control, inflated byte totals and unobserved priority."""
        path = Path(__file__).resolve().parents[1]/'docs/alma-priority-priority4w16.json'
        for field, value in [('owner', 'ION'), ('jumps', [0, 0, 0]), ('packets', [16, 1, 31]),
                             ('ip_bytes', 1), ('peak', 257), ('worst_us', [0, 0, 0])]:
            row = json.loads(path.read_text())[0]
            verify(row, 'priority', 4, 16)
            row['lanes'][2][field] = value
            with self.assertRaises(AssertionError):
                verify(row, 'priority', 4, 16)

    def test_profile(self):
        """Reject impossible sleep totals or sleep attributed to an active poll."""
        path = Path(__file__).resolve().parents[1]/'docs/alma-stream-diagnosis.jsonl'
        row = next(r for r in map(json.loads, path.read_text().splitlines()) if r['setting'] == 'active')
        audit(row)
        for key, value in [('sleep_ns', 1), ('empty', -1), ('elapsed_ns', 1), ('bins', [5])]:
            with self.assertRaises(AssertionError):
                audit(dict(row, **{key: value}))


if __name__ == '__main__':
    unittest.main()
