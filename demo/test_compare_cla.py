"""Offline coverage and report checks for the two-node loopback measurements."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest

from compare_cla import plan, report

DOCS = Path(__file__).resolve().parents[1] / "docs"
DATA = DOCS / "alma-cla-pairs.csv"


class TwoNodeTests(unittest.TestCase):
    """Protect the archived adapter comparison against missing and mislabeled cases."""

    def test_matrix(self):
        """Cover every valid ordered pair once per round and no fictitious off links."""
        counts = Counter(case[1:] for case in plan())
        self.assertEqual(len(counts), 182)
        self.assertEqual(set(counts.values()), {3})
        self.assertEqual(sum(key[-1] == "off" for key in counts), 25)
        for source, sink, data, ack in counts:
            if "tls" in (data, ack):
                self.assertEqual((source, sink), ("Rust", "Rust"))
            if ack != "off":
                self.assertIn((source, sink, ack, data), counts)

    def test_tables(self):
        """Recompute every displayed median using the archived nanosecond measurements."""
        with redirect_stdout(StringIO()) as tables:
            report(DATA)
        self.assertIn(tables.getvalue().strip(), (DOCS / "alma-cla-pairs.md").read_text())

    def test_invalid(self):
        """Reject incomplete, duplicated, reordered or malformed measurements."""
        rows = DATA.read_text().splitlines()
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "trials.csv"
            for broken in [rows[:-1], rows + rows[1:2], [rows[0], rows[2], *rows[2:]],
                           [rows[0], rows[1].replace(",65536,", ",1,"), *rows[2:]],
                           [rows[0], rows[1].rsplit(",", 1)[0] + ",0", *rows[2:]]]:
                path.write_text("\n".join(broken))
                with self.assertRaises(ValueError):
                    report(path)


if __name__ == "__main__":
    unittest.main()
