"""Offline checks for the direct LTP sender measurement and its datasets."""
from contextlib import redirect_stdout
import csv
from io import StringIO
from pathlib import Path
import struct
import tempfile
import unittest

from compare_ltp import COUNT, PAYLOAD, compare, measurement, phases, report

DOCS = Path(__file__).resolve().parents[1] / "docs"


class SenderMeasurement(unittest.TestCase):
    """Check metric boundaries, trial coverage and consistency with the report."""

    def test_interval(self):
        """Count outgoing controls and a repeated checkpoint only inside the release window."""
        port = 23000
        rows = [(1, 64, 8, 41000)]
        for i in range(COUNT+1):
            rows.extend([(100+i, 700, 3, port+2), (500+i, 20, 9, port+2)])
        rows.extend([(900, 700, 3, port+2), (1000, 40, 8, 41000), (1100, 40, 8, 41000)])
        raw = b"".join(struct.pack("=QQQQ", *r) for r in rows)
        data = measurement(raw, port, 50, 1000, 0, "C", "c")
        self.assertEqual(data["data_checkpoints"], COUNT+2)
        self.assertEqual(data["reports"], 1)
        self.assertEqual(data["ack_next_ms"], "")
        self.assertEqual(data["udp_payload_bytes"], (COUNT+1)*720+740)
        self.assertAlmostEqual(data["file_through_drain_Mbps"], PAYLOAD*8e3/950)
        self.assertAlmostEqual(data["file_to_last_data_Mbps"], PAYLOAD*8e3/850)
        with self.assertRaises(RuntimeError):
            measurement(raw, port+20, 50, 1000, 0, "C", "c")
        with self.assertRaises(RuntimeError):
            measurement(raw, port, 50, 950, 0, "C", "c")

    def test_phases(self):
        """Keep reverse reports out of the split and omit ambiguous session boundaries."""
        rows = []
        for n in range(COUNT+1):
            for offset, kind in ((1, 0), (2, 3), (3, 8), (6, 9)):
                rows.append(((10*n+offset)*10**6, 64, kind, 1234))
        self.assertEqual(phases(rows, 0), dict(first_send_ms=1, checkpoint_ack_ms=4,
                                             ack_next_ms=5, ack_next_p95_ms=5, ack_next_max_ms=5))
        # Six long pauses leave rank 122 of 128 unchanged. Seven move it up.
        shifted = []
        for i, (stamp, length, kind, port) in enumerate(rows):
            shifted.append((stamp + min(i//4, 7)*10**6, length, kind, port))
        self.assertEqual(phases(shifted, 0)["ack_next_p95_ms"], 6)
        shifted = [(t - int(i//4 >= 7)*10**6, *other) for i, (t, *other) in enumerate(shifted)]
        self.assertEqual(phases(shifted, 0)["ack_next_p95_ms"], 5)
        self.assertEqual(phases(shifted, 0)["ack_next_max_ms"], 6)
        for kind in (0, 1, 3, 9):
            self.assertFalse(phases(rows[:2]+[(2500000, 64, kind, 1234)]+rows[2:], 0))
        self.assertFalse(phases(rows[:-1], 0))

    def check_paired(self, name, cases, message):
        """Match each table to its heading and reject malformed trial sets and timings."""
        with redirect_stdout(StringIO()) as rendered:
            before = report(DOCS / f"{name}-prior.csv")
            print()
            after = report(DOCS / f"{name}.csv")
            print()
            compare(before, after)
        doc = (DOCS / f"{name}.md").read_text()
        prior, updated, timing = rendered.getvalue().strip().split("\n\n")
        for heading, table in (("Prior Rust build", prior), ("Updated Rust build", updated),
                               ("Paired timing", timing)):
            self.assertIn(f"### {heading}\n\n{table}", doc)
        with self.assertRaisesRegex(RuntimeError, "trial order"):
            compare(before, after[::-1])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.csv"
            for changes in cases:
                with self.subTest(changes=changes):
                    with path.open("w", newline="") as stream:
                        writer = csv.DictWriter(stream, fieldnames=after[0])
                        writer.writeheader()
                        writer.writerows([dict(after[0], **changes), *after[1:]])
                    with self.assertRaisesRegex(RuntimeError, message):
                        report(path)

    def test_paired_tables(self):
        """Regenerate the earlier paired report without tail columns."""
        cases = (dict(ack_next_ms=""), dict(checkpoint_ack_ms=-1),
                 dict(first_send_ms=999999), dict(ack_next_ms="nan"))
        self.check_paired("wsl-rust-ltp", cases, "phase evidence")

    def test_source_tables(self):
        """Verify source timing tables and reject inconsistent or missing percentiles."""
        cases = (dict(ack_next_p95_ms=""), dict(ack_next_p95_ms=-1),
                 dict(ack_next_max_ms=999999), dict(ack_next_max_ms="nan"))
        self.check_paired("wsl-ltp-source", cases, "inter-session tail")

    def test_tables(self):
        """Recreate both tables and reject missing or inconsistent measurements."""
        doc = (DOCS / "wsl-ltp.md").read_text()
        for label in ("before", "after"):
            path = DOCS / f"wsl-ltp-{label}.csv"
            with redirect_stdout(StringIO()) as rendered:
                report(path)
            self.assertIn(rendered.getvalue().strip(), doc)
        with path.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        with tempfile.TemporaryDirectory() as folder:
            sample = Path(folder) / "rows.csv"
            for key in (None, "custody_ms", "udp_payload_bytes", "reports", "report_acks",
                        "data_checkpoints", "release_to_last_data_s", "file_through_drain_Mbps"):
                with self.subTest(key=key), sample.open("w", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=rows[0])
                    writer.writeheader()
                    writer.writerows(rows[:-1])
                    if key:
                        writer.writerow(dict(rows[-1], **{key: 0}))
                    stream.flush()
                    with self.assertRaises(RuntimeError):
                        report(sample)


if __name__ == "__main__":
    unittest.main()
