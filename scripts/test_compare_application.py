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

    def test_pipeline_generations(self):
        """A truncated diagnostic before a restart must not hide the next exact marker."""
        from compare_secure import check_pipeline
        marker = b"STCP_PIPELINE=16\n"
        first = marker + b"forward to 127."
        check_pipeline(first + marker, [0, len(first)], 2, True, 3)
        check_pipeline(b"", [0], 1, False, 3)
        for a, b in ((marker*2, b""), (marker, b""), (marker, b"x"+marker),
                     (b"", marker*2), (marker, marker*2)):
            with self.assertRaises(RuntimeError):
                check_pipeline(a+b, [0, len(a)], 2, True, 3)
        with self.assertRaises(RuntimeError):
            check_pipeline(marker, [0], 2, True, 3)

    def test_delayed_completions(self):
        """Reproduce the paired and application results and reject inconsistent clock data."""
        from contextlib import redirect_stdout
        from compare_application import report
        from compare_recovery import matrix_report, tail_report
        docs = Path(__file__).resolve().parents[1] / "docs"
        current = docs / "wsl-gpu-delay.csv"
        published = (docs / "wsl-gpu-delay.md").read_text()
        controls = read_controls(docs / "wsl-gpu-delay-pairs.csv", tail=True)
        self.assertEqual(len(controls), 48)
        self.assertEqual(len(read_controls(docs / "wsl-gpu-delay-early.csv", tail=True)), 48)
        with redirect_stdout(io.StringIO()) as output:
            tail_report(controls)
            matrix_report(docs / "wsl-gpu-host-cost.csv", current, controls, host_cost=True)
        for table in output.getvalue().strip().split("\n\n"):
            self.assertIn(table, published)
        with redirect_stdout(io.StringIO()) as output:
            report(read(current))
        self.assertIn(output.getvalue().strip(), published)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pair.csv"
            for key, value in (("batch_size", "16"), ("mode", "live"), ("updated", "0"),
                               ("sink_open_s", ""), ("sink_sync_s", "42"), ("sink_main_s", "-1")):
                with self.subTest(key=key), path.open("w", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=controls[0])
                    writer.writeheader()
                    writer.writerows([controls[0], dict(controls[1], **{key: value})])
                    stream.flush()
                    with self.assertRaises(RuntimeError):
                        read_controls(path, partial=True, tail=True)

    def test_publication_order(self):
        """Balance every position and every directed within-round transition."""
        from itertools import permutations
        from compare_recovery import publication_plan
        arms = [(arm, updated) for arm in ("cpu", "gpu") for updated in (0, 1)]
        for size in SIZES:
            sequence = [(arm, updated) for s, _, updated, _, _, _, arm in publication_plan()
                        if s == size]
            for position in range(4):
                self.assertCountEqual(sequence[position::4], arms)
            adjacent = [(a, b) for i, (a, b) in enumerate(zip(sequence, sequence[1:])) if i % 4 != 3]
            self.assertCountEqual(adjacent, permutations(arms, 2))

    def test_publication(self):
        """Rebuild the publication tables and check worker evidence against the build."""
        from contextlib import redirect_stdout
        from compare_application import report
        from compare_recovery import matrix_report, publication_report
        docs = Path(__file__).resolve().parents[1] / "docs"
        current = docs / "wsl-gpu-publication.csv"
        published = current.with_suffix(".md").read_text()
        controls = read_controls(docs / "wsl-gpu-publication-pairs.csv", publication=True)
        self.assertEqual(len(controls), 64)
        self.assertEqual(len(read_controls(docs / "wsl-gpu-publication-fixed-pairs.csv",
                                           publication=True)), 64)
        self.assertEqual(len(read(docs / "wsl-gpu-publication-fixed-prefix.csv", partial=True)), 106)
        with redirect_stdout(io.StringIO()) as output:
            publication_report(controls)
            matrix_report(docs / "wsl-gpu-delay.csv", current, controls, host_cost=True)
        for table in output.getvalue().strip().split("\n\n"):
            self.assertIn(table, published)
        rows = read(current)
        self.assertEqual(len(rows), 400)
        for row in rows:
            self.assertEqual(bool(row["sink_stage_s"]), row["arm"] != "c")
            self.assertEqual(bool(row["sync_backoff"]), row["arm"] != "c")
        with redirect_stdout(io.StringIO()) as output:
            report(rows)
        self.assertIn(output.getvalue().strip(), published)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "controls.csv"
            for index, key, value in ((0, "sink_stage_s", "0"), (0, "sync_backoff", "1"),
                                      (1, "batch_size", "4"), (2, "updated", "0"),
                                      (2, "sink_stage_s", ""), (2, "sink_stage_s", "99"),
                                      (2, "sync_backoff", "3"), (2, "sync_backoff", "")):
                with self.subTest(index=index, key=key, value=value):
                    with path.open("w", newline="") as stream:
                        writer = csv.DictWriter(stream, fieldnames=controls[0])
                        writer.writeheader()
                        writer.writerows(controls[:index])
                        writer.writerow(dict(controls[index], **{key: value}))
                    with self.assertRaises(RuntimeError):
                        read_controls(path, partial=True, publication=True)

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
                                 ("audited", "0"), ("cuda_rx", "0"), ("streams", "1"),
                                 ("cpu5_s", "99"), ("cpu_pct", "nan"), ("cpu_s_mib", "0")):
                with self.subTest(field=field):
                    with path.open("w", newline="") as stream:
                        writer = csv.DictWriter(stream, fieldnames=controls[0])
                        writer.writeheader()
                        writer.writerows([controls[0], dict(controls[1], **{field: value})])
                    with self.assertRaises(RuntimeError):
                        read_controls(path, partial=True)

    def test_host_cost_study(self):
        """Validate the published sweeps and reproduce all four comparison tables."""
        from compare_recovery import host_report, matrix_report, report
        from contextlib import redirect_stdout
        docs = Path(__file__).resolve().parents[1] / "docs"
        controls = read_controls(docs / "wsl-gpu-host-cost-pairs.csv")
        out = io.StringIO()
        with redirect_stdout(out):
            report(controls)
            print()
            host_report(controls)
            matrix_report(docs / "wsl-gpu-recovery.csv", docs / "wsl-gpu-host-cost.csv",
                          controls, host_cost=True)
        tables = out.getvalue().strip().split("\n\n")
        self.assertEqual(len(tables), 4)
        published = (docs / "wsl-gpu-host-cost.md").read_text()
        for table in tables:
            self.assertIn(table, published)

    def test_host_cost(self):
        """Check pair orientation, strict wins and separation of elapsed and CPU time."""
        from compare_recovery import host_report
        from contextlib import redirect_stdout
        docs = Path(__file__).resolve().parents[1] / "docs"
        controls = read_controls(docs / "wsl-gpu-recovery-pairs.csv")
        for row in controls:
            updated = int(row["updated"])
            row.update(cpu_pct=20+updated, cpu_s_mib=2-updated, recovery_s=2)
            if int(row["trial"]) <= 2:
                row["recovery_s"] -= updated
        out = io.StringIO()
        with redirect_stdout(out):
            host_report(controls)
        for size in SIZES:
            self.assertIn(f"| {size} | 20.00 | 21.00 | -50.0% | 0/4 | 4/4 | 2/4 |", out.getvalue())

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
