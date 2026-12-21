"""Offline regression checks for the repeated encrypted application comparison."""
import csv
import io
from pathlib import Path
import tempfile
import unittest

from compare_application import ARMS, SIZES, plan, read
from compare_recovery import read as read_controls
from report_segment_sweep import check_row
from secure_x25 import MIB, read_frames


class ApplicationComparison(unittest.TestCase):
    """Exercise the matrix, old fixture, parser bounds and rejection of bad evidence."""

    def test_rotation(self):
        """Every build visits each position exactly once in each five-round cell."""
        steps = list(plan())
        self.assertEqual(len(steps), 400)
        for segment in SIZES:
            for size in (2, 4):
                for mode in ("live", "gap"):
                    cell = [(arm, cap) for s, p, _, m, arm, cap in steps
                            if (s, p, m) == (segment, size, mode)]
                    for position in range(5):
                        self.assertCountEqual(cell[position::5], ARMS)

    def test_bounds(self):
        """Reject truncated and oversized framed bundles before starting the mission."""
        for size in (MIB, 2*MIB, 4*MIB):
            for data in (b"\0", size.to_bytes(4, "big"), (size+257).to_bytes(4, "big"),
                         (size+57).to_bytes(4, "big") + b"short"):
                with self.assertRaises(RuntimeError):
                    read_frames(io.BytesIO(data), 1, size)

    def test_legacy(self):
        """The original eight-bundle results still validate without new columns."""
        path = Path(__file__).resolve().parents[1] / "docs/wsl-gpu-pipeline-x25.csv"
        with path.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 40)
        for row in rows:
            check_row(row, True)

    def test_recovery_controls(self):
        """Check build labels, matching inputs, timing and audit evidence in GPU pairs."""
        docs = Path(__file__).resolve().parents[1] / "docs"
        controls = read_controls(docs / "wsl-gpu-recovery-pairs.csv")
        self.assertEqual(len(read(docs / "wsl-gpu-recovery.csv")), 400)
        self.assertEqual(len(controls), 32)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pair.csv"
            for field, value in (("updated", "0"), ("sha256", "00"*32), ("mode", "live"),
                                 ("recovery_s", "0"), ("offline_s", "5"), ("batch_size", "1"),
                                 ("audited", "0"), ("cuda_rx", "0"), ("streams", "1")):
                with self.subTest(field=field):
                    with path.open("w", newline="") as stream:
                        writer = csv.DictWriter(stream, fieldnames=controls[0])
                        writer.writeheader()
                        writer.writerows([controls[0], dict(controls[1], **{field: value})])
                    with self.assertRaises(RuntimeError):
                        read_controls(path, partial=True)

    def test_evidence(self):
        """Validate published trials and reject an incomplete or altered resume prefix."""
        path = Path(__file__).resolve().parents[1] / "docs/wsl-gpu-application.csv"
        rows = read(path)
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp) / "application.csv"

            def save(records):
                """Rewrite only the temporary copy of the trial prefix."""
                with prefix.open("w", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=rows[0])
                    writer.writeheader()
                    writer.writerows(records)

            save(rows[:2])
            self.assertEqual(read(prefix, partial=True), rows[:2])
            with self.assertRaises(RuntimeError):
                read(prefix)
            for field, value in (("payload_mib", "4"), ("bundles", "8"), ("trial", "2"),
                                 ("wire_bytes", "32"), ("cuda_tx", "0"), ("cuda_rx", "0"),
                                 ("audited", "0"), ("sha256", "00"*32), ("serial_s", "0.1"),
                                 ("app_tx_ms", "0"), ("pipeline_hops", "1"), ("gcm_rx", "0")):
                with self.subTest(field=field):
                    save([rows[0], dict(rows[1], **{field: value})])
                    with self.assertRaises(RuntimeError):
                        read(prefix, partial=True)


if __name__ == "__main__":
    unittest.main()
