# SPDX-License-Identifier: Apache-2.0
"""Guard the distinction between builds, trials and coverage."""
from pathlib import Path
import unittest

from report_readiness import matched, records


class Paired(unittest.TestCase):
    """Require independent observations for both builds in every round."""

    def test_matched(self):
        """Reject malformed observations and incorrect build labels."""
        data = records(Path(__file__).resolve().parents[1]/'docs/alma-readiness/paired.jsonl')
        self.assertEqual(len(matched(data)), 30)
        for key, value in [('version', 'other'), ('repeat', 3), ('sleep_ns', -1),
                           ('bins', [1, 1]), ('size', 1), ('seconds', 5)]:
            with self.subTest(key=key), self.assertRaises(AssertionError):
                matched([dict(data[0], **{key: value})]+data[1:])
        with self.assertRaises(ValueError):
            matched(data[:-1])


if __name__ == '__main__':
    unittest.main()
