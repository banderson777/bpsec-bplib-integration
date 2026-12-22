"""Offline checks for the direct LTP sender measurement and its two datasets."""
from contextlib import redirect_stdout
import csv
from io import StringIO
from pathlib import Path
import struct
import tempfile
import unittest

from compare_ltp import COUNT, PAYLOAD, measurement, report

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
        self.assertEqual(data["udp_payload_bytes"], (COUNT+1)*720+740)
        self.assertAlmostEqual(data["file_through_drain_Mbps"], PAYLOAD*8e3/950)
        self.assertAlmostEqual(data["file_to_last_data_Mbps"], PAYLOAD*8e3/850)
        with self.assertRaises(RuntimeError):
            measurement(raw, port+20, 50, 1000, 0, "C", "c")
        with self.assertRaises(RuntimeError):
            measurement(raw, port, 50, 950, 0, "C", "c")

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
