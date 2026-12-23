"""Offline coverage checks for the published two-node relay measurements."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from report_relays import cases, read_attempts, report


DOCS = Path(__file__).resolve().parents[1] / "docs"
DATA = DOCS / "alma-relays.jsonl"


class RelayResults(unittest.TestCase):
    """Keep all ordered cells and distinguish failed handshakes from zero rates."""

    def test_publication(self):
        """Recompute all medians and ranges and the expected mutual TLS failure."""
        rows, attempts = read_attempts(DATA)
        self.assertEqual(len(set(cases())), 85)
        self.assertEqual(attempts, 100)
        self.assertEqual([key for key, value in rows.items() if value is None],
                         [('tls', 'HDTN', 'Rust')])
        with redirect_stdout(StringIO()) as table:
            report(DATA)
        self.assertIn(table.getvalue().strip(), (DOCS / "alma-relays.md").read_text())

    def test_bad_rows(self):
        """Reject incomplete coverage, duplicate passes and unusable durations."""
        lines = DATA.read_text().splitlines()
        corrupt = json.loads(lines[0])
        corrupt['samples'][0][0] = 0
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "attempts"
            for changed in (lines[1:], lines + [lines[0]], [json.dumps(corrupt)] + lines[1:]):
                path.write_text("\n".join(changed))
                with self.assertRaises(AssertionError):
                    read_attempts(path)


if __name__ == "__main__":
    unittest.main()
