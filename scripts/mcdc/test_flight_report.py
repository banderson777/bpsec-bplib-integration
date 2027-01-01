# SPDX-License-Identifier: Apache-2.0
"""Negative controls for per-object, per-test flight coverage evidence."""
import unittest
import mission_cases
import deltas
import security_report
from run import SRC


class Evidence(unittest.TestCase):
    """Mutate only in-memory copies of the recorded acquisition."""

    def setUp(self):
        """Read the measured cases separately from the production object inventory."""
        folder = SRC/'docs/assurance/flight-mcdc-97'
        self.data = deltas.read(folder/'mission_cases/bsl.json.gz')
        self.base = deltas.read(folder/'data/bsl-security.json.gz')

    def reject(self):
        """Require rejection before any new outcomes are scored."""
        with self.assertRaises(ValueError):
            security_report.collect(self.data,self.base,mission_cases.GROUPS)

    def test_dropped(self):
        """Missing tests cannot hide inside a successful acquisition."""
        del self.data['tests']['op_targets']
        self.reject()

    def test_other_image(self):
        """A different binary invalidates the entire caller."""
        self.data['images'].clear()
        self.reject()

    def test_wrong_operand(self):
        """Bits beyond the recorded decision width must never count."""
        rows = self.data['tests']['op_ranges']['effects']
        masks = next(entry['masks'] for entry in rows.values() if entry['masks'])
        masks[0][1] = 1 << 512
        self.reject()


if __name__=='__main__':
    unittest.main()
