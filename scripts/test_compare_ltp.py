"""Offline checks for the direct LTP sender measurement and its datasets."""
from contextlib import redirect_stdout
import csv
from io import StringIO
from pathlib import Path
from statistics import median
import struct
import tempfile
import unittest
from unittest.mock import patch

import compare_ltp_five as five
import compare_ltp_queues as queues
import ltp_stages
import ltp_drain
import ltp_syncs
from compare_ltp import cpu_plan, large_report, series_plan, start, validate_row
from compare_ltp import overlap_enabled, COUNT, PAYLOAD, compare, measurement, phases, report, reverse_checkpoints

from compare_ltp import complete_sessions
import report_ltp_groups as group_report
import report_ltp_sqlite as sqlite_report
import report_ltp_cost as costs
import profile_cla

DOCS = Path(__file__).resolve().parents[1] / "docs"


def live_summaries(doc, workers):
    """Compute the two-run means for the symmetric continuous-contact controls."""
    groups = [("prior", 4096, ("old1", "old2")), ("current", 4096, ("fixed1", "fixed2")),
              ("current", 2048, ("new1", "new2"))]
    print("| Rust | Page bytes | Mbit/s | CPU s | CPU % | Read MiB | Written MiB |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for build, size, tags in groups:
        pair = [r for r in doc if r["build"] == build and int(r["page_bytes"]) == size]
        assert len(pair) == 2
        means = [sum(float(r[k]) for r in pair)/2 for k in ("mbps", "cpu_s", "cpu_pct")]
        io = [sum(int(r[k]) for r in workers if r["run"] in tags)/2**21
              for k in ("read_bytes", "written_bytes")]
        print(f"| {build} | {size} | {means[0]:.3f} | {means[1]:.3f} | {means[2]:.1f} | "
              f"{io[0]:.2f} | {io[1]:.2f} |")


class SenderMeasurement(unittest.TestCase):
    """Check metric boundaries, trial coverage and consistency with the report."""

    def test_five_profiles(self):
        """Keep the new default unset, retaining separate neighbor and payload authority."""
        with patch("compare_ltp_five.node_command", return_value=([], {
                "RUST_BPNODE_LTP_REPLY_QUEUE": "8", "RUST_BPNODE_LTP_BCB_KEY_FILE": "wrong",
                "BPNODE_LTP_MAX_RETRIES": "99"})):
            for rust in (True, False):
                for i in range(1, 6):
                    _, env = five.profile(i, rust, 34500, Path("/private"), 1024, True)
                    self.assertNotIn("RUST_BPNODE_LTP_REPLY_QUEUE", env)
                    self.assertNotIn("BPNODE_LTP_MAX_RETRIES", env)
                    prefix = "RUST_BPNODE_LTP_" if rust else "BPNODE_DEMO_LTP_"
                    timers = prefix if rust else "BPNODE_LTP_"
                    for key in ("REPORT_TIMEOUT_MS", "CHECKPOINT_TIMEOUT_MS"):
                        self.assertEqual(env[timers+key], "1000")
                    self.assertEqual(env.get(prefix+"UPSTREAM_BIB_KEY_FILE"),
                                     f"/private/key{i-1}" if i > 1 else None)
                    self.assertEqual(env.get(prefix+"DOWNSTREAM_BIB_KEY_FILE"),
                                     f"/private/key{i}" if i < 5 else None)
                    if rust:
                        self.assertEqual(env["RUST_BPNODE_CUSTODY_RETRY_MS"], "1000")
                        self.assertEqual(prefix+"BCB_KEY_FILE" in env, i in (1, 5))
                        if i in (2, 3, 4):
                            self.assertEqual(env[prefix+"DOWNSTREAM_NODE"], str(10*(i+1)))
                            self.assertEqual(env[prefix+"UPSTREAM_NODE"], str(10*(i-1)))

    def test_source_groups(self):
        """Require the paired SQL sweep and reproduce published tables."""
        groups = group_report.verified()
        self.assertEqual(len(groups), 18)
        self.assertEqual({len(rows) for rows in groups.values()}, {3})
        for lang in ("C", "Rust"):
            for pair in ((1, 1), (1, 8), (8, 1), (8, 8)):
                self.assertIn((lang, *pair), groups)
        with redirect_stdout(StringIO()) as output:
            group_report.report()
        text = (DOCS/"alma-ltp-groups.md").read_text()
        for table in output.getvalue().strip().split("\n\n"):
            self.assertIn(table, text)

    def test_source_groups_five(self):
        """Check the matched source profile and separate instrumented links."""
        stem = "alma-ltp-groups"
        with redirect_stdout(StringIO()) as output:
            rows = five.report(DOCS/f"{stem}-five.csv", 1024, list(five.plan(3)))
        text = (DOCS/f"{stem}.md").read_text()
        for table in output.getvalue().strip().split("\n\n"):
            self.assertIn(table, text)
        for row in rows:
            self.assertEqual((row["admit"], row["release"]), ("64", "32"))
            if row["arm"] == "Rust":
                self.assertEqual((row["reply_batch"], row["reply_wait_ms"]), ("8", "25"))
        self.assertEqual(five.sql_groups("64,32"), (64, 32))
        for bad in ("65,1", "0,8", "1,33", "1,0", "8"):
            with self.assertRaises(ValueError):
                five.sql_groups(bad)
        for suffix, field, count in [(".io", "node", 5), ("", "edge", 4)]:
            with (DOCS/f"{stem}-hops{suffix}.csv").open() as stream:
                probes = list(csv.DictReader(stream))
            self.assertCountEqual([(r["build"], int(r[field])) for r in probes],
                                  [(b, n+1) for b in ("C", "Rust") for n in range(count)])
            for row in probes:
                if suffix:
                    self.assertTrue(all(int(row[k]) >= 0 for k in profile_cla.IO.split()[2:]))
                else:
                    self.assertGreaterEqual(int(row["data_sessions"]), 1025)
                    self.assertGreater(int(row["bytes"]), 4194304)
                    self.assertTrue(0 < float(row["p50_us"]) <= float(row["p95_us"]))

    def test_reject_invalid_groups(self):
        """Never report a partial grid, a swapped group or a missing sync trace."""
        with group_report.RAW.open() as stream:
            rows = list(csv.DictReader(stream))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.csv"
            for fault in ({"admit": 99}, {"rx_syncs": 0}, {"custody_ms": 3000}):
                with path.open("w", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=rows[0])
                    writer.writeheader()
                    writer.writerow(dict(rows[0], **fault))
                    writer.writerows(rows[1:])
                with self.assertRaises(RuntimeError):
                    group_report.verified(path)
            path.write_text("\n".join(group_report.RAW.read_text().splitlines()[:-1]))
            with self.assertRaises(ValueError):
                group_report.verified(path)

    def test_sqlite_report(self):
        """Rebuild all published tables, including the separate development series."""
        with redirect_stdout(StringIO()) as output:
            sqlite_report.report()
        report = (DOCS/"alma-ltp-sqlite.md").read_text()
        tables = output.getvalue().strip().split("\n\n")
        self.assertEqual(len(tables), 5)
        for table in tables:
            self.assertIn(table, report)
        for flag, build in enumerate(("base", "current")):
            cells = sqlite_report.native(DOCS/f"alma-ltp-sqlite-initial-{build}.csv", flag)
            self.assertEqual(len(cells), 4)
        self.assertEqual(len(sqlite_report.read_probes(DOCS/"alma-ltp-sqlite-initial-probes.csv")), 8)

    def test_sqlite_measurement_guards(self):
        """Fail on a missing final ACK, short trace or swapped page policy."""
        def trace(*kinds):
            """Make a short trace with the given LTP segment types."""
            return b"".join(struct.pack("=4Q", i, 42, kind, 1) for i, kind in enumerate(kinds))

        self.assertFalse(complete_sessions(trace(3, 9, 8, 3), 1))
        self.assertFalse(complete_sessions(trace(3, 9, 3, 9), 1))
        self.assertFalse(complete_sessions(trace(3, 9, 8, 3, 9) + b"x", 1))
        self.assertTrue(complete_sessions(trace(3, 9, 8, 3, 9), 1))
        with self.assertRaisesRegex(ValueError, "wrong native page size"):
            sqlite_report.native(DOCS/"alma-ltp-sqlite-base.csv", True)
        path = DOCS/"alma-ltp-sqlite-probes.csv"
        with tempfile.TemporaryDirectory() as tmp:
            partial = Path(tmp)/"partial.csv"
            partial.write_text("\n".join(path.read_text().splitlines()[:-1]))
            with self.assertRaises(ValueError):
                sqlite_report.read_probes(partial)

    def test_cost_report(self):
        """Rebuild each published table and require all repeated measurements."""
        cells = costs.component_rows(DOCS/"alma-ltp-isolation.csv")
        self.assertEqual(len(cells), 24)
        self.assertEqual({len(v) for v in cells.values()}, {3})
        with redirect_stdout(StringIO()) as output:
            costs.report(DOCS)
        report = (DOCS/"alma-ltp-isolation.md").read_text()
        tables = output.getvalue().strip().split("\n\n")
        self.assertEqual(len(tables), 4)
        for table in tables:
            self.assertIn(table, report)

    def test_cost_incomplete(self):
        """Reject missing rows, missing control traffic and mislabeled timing."""
        path = DOCS/"alma-ltp-isolation.csv"
        with path.open() as stream:
            first = next(csv.DictReader(stream))
        with self.assertRaisesRegex(ValueError, "missing datagrams"):
            costs.cost.validate(dict(first, rx_packets=0))
        with tempfile.TemporaryDirectory() as tmp:
            partial = Path(tmp)/"partial.csv"
            partial.write_text("\n".join(path.read_text().splitlines()[:-1]))
            with self.assertRaises(ValueError):
                costs.component_rows(partial)
        with self.assertRaisesRegex(ValueError, "wrong publication profile"):
            costs.file_rows(DOCS/"alma-ltp-isolation-native.csv", True)

    def test_aggregated_series(self):
        """Keep the one-hop control, C rows and selected Rust settings distinct."""
        stem = "alma-ltp-aggregation"
        doc = (DOCS/f"{stem}.md").read_text()
        with redirect_stdout(StringIO()) as output:
            rows = five.report(DOCS/f"{stem}.csv", 1024, list(five.plan(3)))
        self.assertIn(output.getvalue().strip(), doc)
        rust = [r for r in rows if r["arm"] == "Rust"]
        self.assertEqual([(r["reply_batch"], r["reply_wait_ms"]) for r in rust], [("8", "25")]*6)
        five.validated_rows(DOCS/f"{stem}-control.csv", 1024,
                            [(1, "Rust" if a == "R" else "C", "live") for a in "CRRCRCCR"])
        for name, settings in [("single", ("1", "0")), ("group", ("8", "25"))]:
            rows = five.validated_rows(DOCS/f"{stem}-{name}.csv", 1024, [(1, "Rust", "live")]*2)
            for row in rows:
                self.assertEqual((row["reply_batch"], row["reply_wait_ms"]), settings)
        direct = DOCS/f"{stem}-direct.csv"
        jobs = [(i, "Rust", "live") for i in range(1, 4)]
        with redirect_stdout(StringIO()):
            rows = five.direct_report(direct, 1024, jobs)
        self.assertTrue(all((r["reply_batch"], r["reply_wait_ms"]) == ("8", "25") for r in rows))
        with self.assertRaises(RuntimeError):
            five.validated_rows(direct, 1024, jobs)
        self.assertEqual(five.reply_policy("8,25"), (8, 25))
        self.assertEqual(five.reply_policy("32,100"), (32, 100))
        for bad in ("0,0", "33,1", "1,1", "8,101", "1", "-1,0", "1,0,1"):
            with self.assertRaises(ValueError):
                five.reply_policy(bad)

    def test_aggregation_probes(self):
        """Verify the adapter table, instrumented transfers and paired SQL experiment."""
        stem = "alma-ltp-aggregation"
        with redirect_stdout(StringIO()) as output:
            profile_cla.table(DOCS/f"{stem}-pairs.csv")
        self.assertIn(output.getvalue().strip(), (DOCS/f"{stem}.md").read_text())
        for name, field, count in [("io", "node", 5), ("hops", "edge", 4)]:
            with (DOCS/f"{stem}-{name}.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertCountEqual([(r["build"], int(r[field])) for r in rows],
                                  [(b, n+1) for b in ("C", "prev", "single", "Rust") for n in range(count)])
            for row in rows:
                if name == "io":
                    self.assertTrue(all(int(row[k]) >= 0 for k in profile_cla.IO.split()[2:]))
                else:
                    self.assertTrue(int(row["data_sessions"]) >= 1025 and int(row["bytes"]) > 4194304)
                    self.assertTrue(0 < float(row["p50_us"]) <= float(row["p95_us"]))
                    self.assertGreater(int(row["ccs_sessions"]), 0)
                    if row["build"] == "Rust":
                        self.assertTrue(129 <= int(row["ccs_sessions"]) < 1025)
        for name, field, count in [("io", "node", 5), ("hops", "edge", 4)]:
            with (DOCS/f"{stem}-{name}-repeat.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertCountEqual([(r["build"], int(r[field])) for r in rows],
                                  [(b, n+1) for b in ("C", "Rust") for n in range(count)])
            if name == "hops":
                reverse = sum(int(r["ccs_sessions"]) for r in rows if r["build"] == "Rust")
                self.assertEqual(reverse, 705)
        with (DOCS/f"{stem}-sql.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertCountEqual([(int(r["offers"]), int(r["limit"]), int(r["round"]), r["query"]) for r in rows],
                              [(n, k, i, q) for n in (8, 128, 1024) for k in (1, 32)
                               for i in range(1, 7) for q in ("old", "new")])
        for row in rows:
            self.assertTrue(int(row["reads"]) >= 0 and int(row["elapsed_ns"]) > 0)

    def test_cost_series(self):
        """Check both schedules, the bracketing controls, and isolated sender costs."""
        doc = (DOCS/"alma-ltp-cost.md").read_text()
        for suffix in ("", "-pinned"):
            with redirect_stdout(StringIO()) as output:
                rows = five.report(DOCS/f"alma-ltp-cost{suffix}.csv", 1024, list(five.plan(3)))
            self.assertEqual(len(rows), 12)
            self.assertIn(output.getvalue().strip(), doc)
        for suffix, order in [("control", "CRRCRCCR"), ("old", "RR"), ("new", "RR")]:
            cases = [(1, "Rust" if c == "R" else "C", "live") for c in order]
            five.validated_rows(DOCS/f"alma-ltp-cost-{suffix}.csv", 1024, cases)
        with (DOCS/"alma-ltp-cost-micro.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([r["reuse"] for r in rows], ["false", "true", "true", "false"]*3)
        for row in rows:
            self.assertEqual(int(row["sessions"]), 4096)
            self.assertTrue(0 < int(row["cpu_ns"]) <= int(row["elapsed_ns"]))

    def test_socket_profiles(self):
        """Check complete pair coverage, all four links and per-process I/O counters."""
        with redirect_stdout(StringIO()) as output:
            profile_cla.table(DOCS/"alma-ltp-cost-pairs.csv")
        self.assertIn(output.getvalue().strip(), (DOCS/"alma-ltp-cost.md").read_text())
        for suffix, column, count in [("hops", "edge", 4), ("io", "node", 5)]:
            with (DOCS/f"alma-ltp-cost-{suffix}.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertCountEqual([(r["build"], int(r[column])) for r in rows],
                                  [(b, i+1) for b in ("C", "prev", "Rust") for i in range(count)])
            for row in rows:
                if column == "edge":
                    self.assertGreaterEqual(int(row["data_sessions"]), 1025)
                    self.assertGreater(int(row["ccs_sessions"]), 0)
                    self.assertGreater(int(row["bytes"]), 4194304)
                    self.assertTrue(0 < float(row["p50_us"]) <= float(row["p95_us"]))
                else:
                    self.assertTrue(all(int(row[k]) >= 0 for k in profile_cla.IO.split()[2:]))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"broken.csv"
            path.write_text((DOCS/"alma-ltp-cost-pairs.csv").read_text().splitlines()[0]+"\n")
            with self.assertRaises(ValueError):
                profile_cla.table(path)

    def test_profile_bounds(self):
        """Reject missing reports, ambiguous CPU maps and nonpositive latency."""
        with patch.object(five.os, "sched_getaffinity", return_value={0, 2}, create=True):
            self.assertIsNone(five.placement(None))
            self.assertEqual(five.placement("0,2,2,0,2"), list("02202"))
            for bad in ("", "0,2", "0,0,0,0,1", "0,2,2,0,-1"):
                with self.assertRaises(ValueError):
                    five.placement(bad)
        self.assertEqual(profile_cla.timing(range(1000, 21000, 1000)), (10.5, 19))
        with self.assertRaises(ValueError):
            profile_cla.timing([0])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for i in range(1, 6):
                path = root/"run"/f"node{i}"/"socket.bin"
                path.parent.mkdir(parents=True)
                path.write_bytes(struct.pack("=6Q", 100, 42, 31000+i+1, 3, i, 1))
            with self.assertRaisesRegex(ValueError, "missing report"):
                list(profile_cla.hops(root, 31000, 1024))

    def test_five_series(self):
        """Regenerate the five-node tables with the complete-delivery checks."""
        for stem in ("alma-ltp-five", "alma-ltp-relay", "alma-ltp-commits",
                     "alma-ltp-paired", "alma-ltp-recovery", "alma-ltp-live"):
            with self.subTest(series=stem), redirect_stdout(StringIO()) as table:
                rows = five.report(DOCS/f"{stem}.csv", 1024, list(five.plan(3)))
                self.assertEqual(len(rows), 12)
                self.assertIn(table.getvalue().strip(), (DOCS/f"{stem}.md").read_text())

    def test_live_io_controls(self):
        """Verify the four bracketing controls and six separate page-size trials."""
        rows = five.validated_rows(DOCS/"alma-ltp-live-control.csv", 1024, [(1, "Rust", "live")]*10)
        prior, fixed, new = ("prior", 4096), ("current", 4096), ("current", 2048)
        self.assertEqual([(r["build"], int(r["page_bytes"])) for r in rows],
                         [prior]*4 + [new, prior, fixed, fixed, prior, new])
        with (DOCS/"alma-ltp-live-workers.csv").open() as stream:
            workers = list(csv.DictReader(stream))
        keys = {(r["run"], r["node"], r["worker"]) for r in workers}
        self.assertEqual(len(keys), len(workers))
        runs = {"old1", "old2", "new1", "new2", "fixed1", "fixed2"}
        self.assertEqual({r["run"] for r in workers}, runs)
        for tag in runs:
            for node in ("1", "5", "relay"):
                self.assertIn((tag, node, "bpnode-packet-i"), keys)
            self.assertIn((tag, "relay", "bpnode-packet-o"), keys)
        for r in workers:
            self.assertTrue(all(int(r[k]) >= 0 for k in ("cpu_ms", "system_ticks", "read_calls",
                                                         "write_calls", "read_bytes", "written_bytes")))
        with redirect_stdout(StringIO()) as table:
            live_summaries(rows[4:], workers)
        self.assertIn(table.getvalue().strip(), (DOCS/"alma-ltp-live.md").read_text())

    def test_recovery_controls(self):
        """Keep prior and opt-out controls separate and check worker CPU by phase."""
        doc = (DOCS/"alma-ltp-recovery.md").read_text()
        jobs = [(1, "Rust", mode) for mode in ("gap", "live", "gap", "live", "gap", "gap")]
        rows = five.validated_rows(DOCS/"alma-ltp-recovery-control.csv", 1024, jobs)
        self.assertEqual([r["build"] for r in rows], ["prior"]*5+["disabled"])
        with redirect_stdout(StringIO()) as table:
            five.recovery_report([("Prior Rust", rows[:-1]), ("Rust with 0 ms", rows[-1:])])
        self.assertIn(table.getvalue().strip(), doc)
        with (DOCS/"alma-ltp-recovery-workers.csv").open() as stream:
            profiles = list(csv.DictReader(stream))
        times = {(r["build"], r["phase"], r["node"], r["worker"]): int(r["cpu_ms"])
                 for r in profiles}
        self.assertEqual(len(times), len(profiles))
        self.assertTrue(all(t >= 0 for t in times.values()))
        for build in ("prior", "current"):
            costs = [times[build, phase, "3", worker] for phase in ("down", "recover")
                     for worker in ("bpnode-packet-o", "bpnode-signal")]
            self.assertIn(f"| {build} | " + " | ".join(f"{t:,}" for t in costs) + " |", doc)

    def test_recovery_live_controls(self):
        """Validate both directions of the separate live comparison."""
        rows = five.validated_rows(DOCS/"alma-ltp-recovery-live.csv", 1024,
                                   [(1, "Rust", "live")]*4)
        self.assertEqual([r["build"] for r in rows], ["current", "prior", "prior", "current"])
        doc = (DOCS/"alma-ltp-recovery.md").read_text()
        for build in ("prior", "current"):
            subset = [r for r in rows if r["build"] == build]
            values = [median(float(r[k]) for r in subset) for k in ("mbps", "cpu_s", "cpu_pct")]
            self.assertIn(f"| {build} | " + " | ".join(f"{t:.3f}" for t in values) + " |", doc)

    def test_recovery_cpu_evidence(self):
        """Reject recovery CPU on live trials, impossible totals and bad refusal counts."""
        with (DOCS/"alma-ltp-recovery.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"bad.csv"
            for i, key, value in [(1, "recovery_cpu_s", "0"), (2, "recovery_cpu_s", "0"),
                                  (2, "recovery_cpu_s", "100"), (2, "recovery_cpu_s", ""),
                                  (2, "refused", "-1")]:
                with self.subTest(row=i, key=key, value=value), self.assertRaises(RuntimeError):
                    with path.open("w") as stream:
                        out = csv.DictWriter(stream, fieldnames=rows[0])
                        out.writeheader()
                        out.writerows([dict(r, **{key: value}) if n == i else r
                                       for n, r in enumerate(rows)])
                    five.validated_rows(path, 1024, list(five.plan(3)))

    def test_paired_release_controls(self):
        """Separate pre/post matched subscribers from the single-delivery controls."""
        order = ("live", "gap", "live", "gap", "gap", "live", "live", "gap")
        rows = five.validated_rows(DOCS/"alma-ltp-paired-control.csv", 1024,
                                   [(1, "Rust", mode) for mode in order])
        self.assertEqual([(r["revision"], r["delivery_limit"]) for r in rows],
                         [("dc49c10", "1")]*2 + [("dc49c10", "8")]*4 + [("0fcc0b8", "1")]*2)
        with (DOCS/"alma-ltp-paired-workers.csv").open() as stream:
            profiles = list(csv.DictReader(stream))
        builds = [("dc49c10", "1"), ("dc49c10", "8"), ("0fcc0b8", "8")]
        self.assertEqual({(r["revision"], r["delivery_limit"]) for r in profiles}, set(builds))
        report = (DOCS/"alma-ltp-paired.md").read_text()
        for rev, limit in builds:
            subset = [r for r in profiles if r["revision"] == rev and r["delivery_limit"] == limit]
            self.assertEqual(len(subset), len({(r["node"], r["worker"]) for r in subset}))
            relay = {r["worker"]: int(r["syncs"]) for r in subset if r["node"] == "relay"}
            totals = [relay["bpnode-packet-o"], relay["bpnode-signal"], sum(relay.values()),
                      sum(int(r["syncs"]) for r in subset), sum(int(r["cpu_ms"]) for r in subset)]
            self.assertIn(f"| {rev} | {limit} | " + " | ".join(f"{v:,}" for v in totals) + " |", report)

    def test_commit_controls(self):
        """Validate the prior build controls and the separate thread profiles."""
        jobs = [(1, "Rust", mode) for mode in ("live", "gap")]
        five.validated_rows(DOCS/"alma-ltp-commits-control.csv", 1024, jobs)
        with (DOCS/"alma-ltp-commits-workers.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        keys = {(r["revision"], r["node"], r["worker"]) for r in rows}
        self.assertEqual(len(keys), len(rows))
        self.assertEqual({k[0] for k in keys}, {"1b28da1", "dc49c10"})
        for r in rows:
            self.assertTrue(all(int(r[k]) >= 0 for k in ("cpu_ms", "syncs", "sync_ms")))
        for rev in ("1b28da1", "dc49c10"):
            for node in ("1", "5", "relay"):
                self.assertIn((rev, node, "bpnode-packet-i"), keys)
            self.assertIn((rev, "relay", "bpnode-handoff"), keys)
            self.assertEqual((rev, "relay", "bpnode-signal") in keys, rev == "dc49c10")

        report = (DOCS/"alma-ltp-commits.md").read_text()
        for label, node, workers in (
            ("Source custody responses", "1", {"bpnode-packet-i"}),
            ("Relay handoff", "relay", {"bpnode-handoff"}),
            ("Relay receive and responses", "relay", {"bpnode-packet-i", "bpnode-signal"}),
            ("Relay transmit", "relay", {"bpnode-packet-o"}),
            ("All relay threads", "relay", None),
            ("All five nodes", None, None),
        ):
            selected = [r for r in rows if (node is None or r["node"] == node)
                        and (workers is None or r["worker"] in workers)]
            totals = [sum(int(r[field]) for r in selected if r["revision"] == rev)
                      for field in ("syncs", "cpu_ms") for rev in ("1b28da1", "dc49c10")]
            self.assertIn(f"| {label} | " + " | ".join(f"{v:,}" for v in totals) + " |", report)

    def test_relay_backlog(self):
        """Check the matched interruption controls separately from the main series."""
        path = DOCS/"alma-ltp-relay-backlog.csv"
        rows = five.validated_rows(path, 1024, [(1, "Rust", "gap")]*4)
        self.assertEqual([r["build"] for r in rows], ["base", "checked", "checked", "base"])
        for row in rows:
            self.assertLessEqual(int(row["retained"]), int(row["restore_backlog"]))
            self.assertLessEqual(int(row["restore_backlog"]), 1024)

    def test_five_diagnostic(self):
        """Keep the earlier marker rates out of the complete-delivery comparison."""
        with (DOCS/"alma-ltp-five-eof.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([(int(r["cycle"]), r["arm"], r["mode"]) for r in rows],
                         list(five.plan(3)))
        for row in rows:
            self.assertNotIn("complete_s", row)
            self.assertLessEqual(float(row["eof_s"]), float(row["drain_s"]))
            self.assertAlmostEqual(float(row["mbps"])*float(row["eof_s"]),
                                   8e-6*int(row["file_bytes"]))

    def test_five_evidence(self):
        """Detect missing default checks, custody loss, premature delivery and timing errors."""
        with (DOCS/"alma-ltp-five.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"bad.csv"
            for key, value in (("default_checks", 4), ("retained", 0), ("offline_s", 9.9),
                               ("recovery_s", 90), ("drain_s", 0), ("report_ms", 0),
                               ("cpu_s", 0), ("peak_kib", -1), ("mbps", 0), ("arm", "C"),
                               ("complete_s", 0), ("eof_s", 200), ("missing_at_eof", -1),
                               ("drain_mbps", 0), ("blocked", -1), ("db_busy", -1)):
                with self.subTest(column=key), self.assertRaises(RuntimeError):
                    with path.open("w") as stream:
                        out = csv.DictWriter(stream, fieldnames=rows[0])
                        out.writeheader()
                        out.writerows(rows[:2])
                        out.writerow({**rows[2], key: value})
                        out.writerows(rows[3:])
                    five.report(path, 1024, list(five.plan(3)))

    def test_queue_series(self):
        """Regenerate the two queue tables from the complete ordered set of trials."""
        with redirect_stdout(StringIO()) as table:
            queues.report(DOCS / "alma-ltp-queues.csv", [8, 16, 32, 64, 128, 256], 3, "2,2,0")
        self.assertIn(table.getvalue().strip(), (DOCS / "alma-ltp-queues.md").read_text())

    def test_queue_limits(self):
        """Limit new sweeps and ensure both directions and controls appear each round."""
        for slots in ([], [0], [-1], [1025], [8, 8], list(range(1, 18))):
            with self.assertRaises(RuntimeError):
                list(queues.plan(slots, 3))
        jobs = list(queues.plan([1, 1024], 3))
        self.assertCountEqual(jobs, [(i, q, n, sender) for i in range(1, 4)
                                     for q in (0, 1, 1024) for n in (250, 500)
                                     for sender in ("rust", "c")])

    def test_queue_launch(self):
        """Keep inherited queue settings off sources and preserve the legacy wide control."""
        key = "RUST_BPNODE_LTP_REPLY_QUEUE"
        with tempfile.TemporaryDirectory() as tmp, patch("compare_ltp.node_command") as command, \
                patch("compare_ltp.subprocess.Popen") as launch:
            command.return_value = (["demo"], {key: "999"})
            root = Path(tmp)
            (root/"node1").mkdir()
            (root/"node5").mkdir()
            (root/"rust-host").touch()
            (root/"rust-wide").symlink_to("rust-host")
            for node, receiver, slots, expected in [
                (1, "Rust CPU", None, None),
                (5, "C", None, None),
                (5, "Rust CPU", None, None),
                (5, "Rust CPU", 64, "64"),
                (5, "Rust CPU enlarged reply queue", None, "256"),
            ]:
                start(root, root, node, receiver, 23000, root/"hop", reply_slots=slots)
                self.assertEqual(launch.call_args.kwargs["env"].get(key), expected)
            for node, kind, slots in [(1, "Rust CPU", 8), (5, "C", 8), (5, "Rust CPU", 0),
                                      (5, "Rust CPU", 1025)]:
                with self.assertRaises(RuntimeError):
                    start(root, root, node, kind, 23000, root/"hop", reply_slots=slots)

    def test_queue_compatibility(self):
        """Verify the original default and wide driver against the single runtime binary."""
        with redirect_stdout(StringIO()):
            rows = large_report(DOCS / "alma-ltp-queues-compat.csv", ["2,2,0"], 1, 64, 8000)
        self.assertEqual(len(rows), 6)

    def test_queue_evidence(self):
        """Reject inconsistent memory, trial identity, sample counts and timers."""
        with (DOCS / "alma-ltp-queues.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"bad.csv"
            for key, value in (("slots", "8"), ("sender_idle_pss_kib", "0"),
                               ("receiver_peak_rss_kib", "1"), ("samples", "0"),
                               ("report_ms", "900"), ("cycle", "2")):
                with self.subTest(column=key), self.assertRaises(RuntimeError):
                    with path.open("w") as stream:
                        out = csv.DictWriter(stream, fieldnames=rows[0])
                        out.writeheader()
                        out.writerow({**rows[0], key: value})
                        out.writerows(rows[1:])
                    queues.report(path, [8, 16, 32, 64, 128, 256], 3, "2,2,0")

    def test_queue_memory(self):
        """Exclude baseline and verification from each role's sampled peak."""
        sampler = queues.Memory()
        with patch("pathlib.Path.read_text", side_effect=[
                f"Pss: {p} kB\nRss: {p+10} kB\n" for p in [50, 55, 40, 60, 45, 57]]), patch(
                "compare_ltp_queues.time.monotonic", side_effect=[0, .005, .012, .013, .024, .025]):
            sampler.poll()
            sampler.ready([123, 234])
            for _ in range(3):
                sampler.poll()
            sampler.stop()
            sampler.poll()
        self.assertEqual(sampler.row["samples"], 2)
        self.assertEqual(sampler.row["sender_idle_pss_kib"], 50)
        self.assertEqual(sampler.row["sender_peak_pss_kib"], 45)
        self.assertEqual(sampler.row["receiver_peak_pss_kib"], 60)
        self.assertEqual(sampler.row["receiver_peak_rss_kib"], 70)

    def test_large_series(self):
        """Regenerate the two large series and the below-128 verification series."""
        text = (DOCS / "alma-ltp-secure.md").read_text()
        for stem, count, layouts, trials in (("main", 500, ["inherit", "2,2,0", "2,1,0"], 3),
                                             ("balanced", 250, ["inherit", "2,2,0", "2,1,0"], 3),
                                             ("short", 64, ["2,2,0"], 1)):
            path = DOCS / f"alma-ltp-secure-{stem}.csv"
            with redirect_stdout(StringIO()) as table:
                rows = large_report(path, layouts, trials, count, 8000)
            self.assertEqual(len(rows), 6*trials*len(layouts))
            self.assertIn(table.getvalue().strip(), text)
            self.assertTrue(all(int(r["data_checkpoints"]) >= count+1 for r in rows))
            if stem == "balanced":
                self.assertEqual([(int(r["cycle"]), r["receiver"], r["sender"], r["layout"])
                                  for r in rows], list(series_plan(layouts, trials)))
        with (DOCS / "alma-ltp-secure-pilot.csv").open() as stream:
            pilot = list(csv.DictReader(stream))
        self.assertEqual(len(pilot), 5)
        for row in pilot:
            validate_row(row, 500, 8000)

    def test_large_evidence(self):
        """Reject incorrect file sizes, timers, CPU, missing sessions and wrong layouts."""
        with (DOCS / "alma-ltp-secure-main.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"bad.csv"
            for key, value in (("file_bytes", "524288"), ("record_bytes", "4096"),
                               ("checkpoint_ms", "30000"), ("report_ms", "0"),
                               ("custody_ms", "1001"), ("data_checkpoints", "500"),
                               ("sender_cpu_pct", "-1"), ("receiver_cpu_ms", "0"),
                               ("file_through_drain_Mbps", "0"), ("layout", "wrong")):
                with self.subTest(column=key), self.assertRaises(RuntimeError):
                    with path.open("w") as stream:
                        out = csv.DictWriter(stream, fieldnames=rows[0])
                        out.writeheader()
                        out.writerow({**rows[0], key: value})
                        out.writerows(rows[1:])
                    large_report(path, ["inherit", "2,2,0", "2,1,0"], 3, 500, 8000)

    def test_large_placement(self):
        """Every link takes each position once and disallowed CPUs are rejected."""
        layouts = ["inherit", "2,2,0", "2,1,0"]
        jobs = list(series_plan(layouts, 3))
        self.assertEqual(len(jobs), 54)
        for receiver, sender in set((r, s) for _, r, s, _ in jobs):
            group = [layout for _, r, s, layout in jobs if (r, s) == (receiver, sender)]
            for i in range(3):
                self.assertCountEqual(group[i::3], layouts)
        with patch("os.sched_getaffinity", return_value={0, 2, 3}):
            self.assertEqual(cpu_plan("inherit"), (None, None, None))
            self.assertEqual(cpu_plan("2,2,0"), (2, 2, 0))
            for bad in ("", "1,2,0", "2,2,-1", "0,0", "0,2,3,4", "2,+2,0"):
                with self.subTest(layout=bad), self.assertRaises(RuntimeError):
                    cpu_plan(bad)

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

    def check_paired(self, name, cases, message, focus=False):
        """Match each table to its heading and reject malformed trial sets and timings."""
        with redirect_stdout(StringIO()) as rendered:
            before = report(DOCS / f"{name}-prior.csv", focus)
            print()
            after = report(DOCS / f"{name}.csv", focus)
            print()
            compare(before, after, focus)
        base = name
        for suffix in ("-last", "-repeat", "-confirm", "-focus", "-cc", "-check"):
            base = base.removesuffix(suffix)
        doc = (DOCS / f"{base}.md").read_text()
        tables = rendered.getvalue().strip().split("\n\n")
        headings = ["Prior Rust build", "Updated Rust build", "Paired timing"]
        if "sync_gaps" in after[0]:
            headings.append("Sender sync timing")
        prefix = "Focused trials"
        if "reverse_checkpoints" in after[0]:
            headings[:2] = ["Prior C build", "Updated C build"]
            headings.append("Reverse custody timing")
            prefix = "C to C" if focus == "c" else "Rust to C"
        if name.endswith("-confirm"):
            prefix += " confirmation"
        if name.endswith("-repeat"):
            prefix += " repeat"
        if name.endswith("-last"):
            prefix += " final"
        if focus:
            headings = [prefix + ", " + title.lower() for title in headings]
        self.assertEqual(len(headings), len(tables))
        for heading, table in zip(headings, tables):
            self.assertIn(f"### {heading}\n\n{table}", doc)
        with self.assertRaisesRegex(RuntimeError, "trial order"):
            compare(before, after[:-1] if focus else after[::-1], focus)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.csv"
            for changes in cases:
                with self.subTest(changes=changes):
                    with path.open("w", newline="") as stream:
                        writer = csv.DictWriter(stream, fieldnames=after[0])
                        writer.writeheader()
                        writer.writerows([dict(after[0], **changes), *after[1:]])
                    with self.assertRaisesRegex(RuntimeError, message):
                        report(path, focus)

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

    def test_gap_tables(self):
        """Check archived sync measurements and consistency with interval bounds."""
        cases = (dict(sync_gaps=COUNT+1), dict(sync_calls=-1), dict(sync_total_ms="nan"),
                 dict(longest_gap_sync_ms=999999), dict(sync_calls=""))
        self.check_paired("wsl-ltp-gaps", cases, "sync timing")
        self.check_paired("wsl-ltp-gaps-focus", cases, "sync timing", True)

    def test_reverse_path(self):
        """Exclude control sends, unrelated destinations and late traffic from the reverse clock."""
        rows = [(4, 3, 1012), (8, 3, 1002), (9, 8, 1012), (10, 3, 1012),
                (11, 9, 1012), (12, 3, 1012), (13, 3, 1012)]
        raw = b"".join(struct.pack("=QQQQ", stamp, 24, kind, port) for stamp, kind, port in rows)
        self.assertEqual(reverse_checkpoints(raw, 1000, 5, 12), [10, 12])
        with self.assertRaisesRegex(RuntimeError, "missing reverse"):
            reverse_checkpoints(raw, 1000, 5, 9)

    def test_ccs_tables(self):
        """Check the receiver series, both sender controls and the earlier source-only traces."""
        cases = (dict(reverse_checkpoints=0), dict(release_to_last_ccs_s="nan"),
                 dict(release_to_last_ccs_s=121))
        for suffix, focus in (("", False), ("-focus", True), ("-cc", "c")):
            name = "wsl-ltp-ccs" + suffix
            self.check_paired(name, cases, "reverse evidence", focus)
            folder = DOCS / "ltp-ccs-initial"
            with redirect_stdout(StringIO()):
                compare(report(folder / f"{name}-prior.csv", focus),
                        report(folder / f"{name}.csv", focus), focus)

    def test_wakeup_tables(self):
        """Validate both matrices and the focused trials against the published timing tables."""
        cases = (dict(reverse_checkpoints=0), dict(release_to_last_ccs_s="nan"))
        for suffix, focus in (("", False), ("-focus", True), ("-cc", "c"), ("-check", False)):
            self.check_paired("wsl-ltp-wakeup" + suffix, cases, "reverse evidence", focus)

    def test_admission_tables(self):
        """Check both matrices, focused series and the separate burst traces."""
        cases = (dict(reverse_checkpoints=0), dict(release_to_last_ccs_s="nan"))
        for suffix, focus in (("", False), ("-focus", True), ("-cc", "c"), ("-check", False)):
            self.check_paired("wsl-ltp-admission" + suffix, cases, "reverse evidence", focus)
        self.check_paired("wsl-ltp-admission-confirm", cases, "reverse evidence", "c")
        with redirect_stdout(StringIO()) as rendered:
            ltp_stages.report(DOCS / "wsl-ltp-admission-stages.csv")
        self.assertIn(rendered.getvalue().strip(), (DOCS / "wsl-ltp-admission.md").read_text())

    def test_barrier_tables(self):
        """Rebuild both matrices, focused trials, confirmation and sync medians."""
        cases = (dict(reverse_checkpoints=0), dict(release_to_last_ccs_s="nan"))
        for suffix, focus in (("", False), ("-focus", True), ("-cc", "c"),
                              ("-check", False), ("-confirm", "c")):
            self.check_paired("wsl-ltp-barriers" + suffix, cases, "reverse evidence", focus)
        with redirect_stdout(StringIO()) as rendered:
            ltp_syncs.pooled(DOCS)
        self.assertIn(rendered.getvalue().strip(), (DOCS / "wsl-ltp-barriers.md").read_text())
        for series in ("disk", "syncs"):
            path = DOCS / f"wsl-ltp-barriers-{series}.csv"
            with redirect_stdout(StringIO()) as rendered:
                ltp_syncs.report(path)
            self.assertIn(rendered.getvalue().strip(), (DOCS / "wsl-ltp-barriers.md").read_text())
        rows = path.read_text().splitlines()
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "bad.csv"
            for field, value in ((1, "other"), (3, "255"), (6, "nan"), (9, "0"), (12, "1")):
                cells = rows[1].split(",")
                cells[field] = value
                bad.write_text("\n".join([rows[0], ",".join(cells), *rows[2:]]))
                with self.assertRaisesRegex(RuntimeError, "bad sync"):
                    ltp_syncs.report(bad)

    def test_sink_sync_order(self):
        """Check descriptor ordering, exact counts, interval boundaries and EOF exclusion."""
        edges = b"".join(struct.pack("=QQQQ", 100*i + t, 1, kind, 1002)
                         for i in range(COUNT+1) for t, kind in ((1, 3), (91, 9)))
        prior = bytearray()
        updated = bytearray()
        for i in range(COUNT):
            for j, (a, b) in enumerate(zip((1, 2, 1, 2), (1, 1, 2, 2))):
                start = i*100 + 10 + j*15
                prior.extend(struct.pack("=QQQ", a, start, start+j+1))
                updated.extend(struct.pack("=QQQ", b, start, start+j+1))
        expected = [COUNT*v/1e6 for v in (1, 2, 3, 4, 90)]
        self.assertEqual(ltp_syncs.measure(edges, prior, "prior"), expected)
        expected[1], expected[2] = expected[2], expected[1]
        self.assertEqual(ltp_syncs.measure(edges, updated, "updated"), expected)
        for bad in (prior, updated[:-24], struct.pack("=QQQ", 1, 0, 11) + updated,
                    updated + struct.pack("=QQQ", 1, COUNT*100-20, COUNT*100-15)):
            with self.assertRaisesRegex(RuntimeError, "sync"):
                ltp_syncs.measure(edges, bad, "updated")
        with self.assertRaisesRegex(RuntimeError, "checkpoint"):
            ltp_syncs.measure(edges[:-32], updated, "updated")

    def test_mixed_sync_overlap(self):
        """Count concurrent file and directory calls once, even if completed out of order."""
        edges = b"".join(struct.pack("=QQQQ", 100*i + t, 1, kind, 1002)
                         for i in range(COUNT+1) for t, kind in ((1, 3), (91, 9)))

        def trace(records):
            """Encode the same synthetic receiver sync pattern for each data session."""
            return b"".join(struct.pack("=QQQ", tag, 100*i+a, 100*i+b)
                            for i in range(COUNT) for tag, a, b in records)

        calls = [(1, 10, 40), (2, 45, 52), (1, 15, 55), (2, 65, 73)]
        self.assertEqual(ltp_syncs.measure(edges, trace(calls), "updated", True),
                         [COUNT*v/1e6 for v in (70, 15, 32, 53, 90)])
        with self.assertRaisesRegex(RuntimeError, "overlap"):
            ltp_syncs.measure(edges, trace(calls), "prior", True)
        for bad in (calls[:-1], calls[:-1]+[(2, 54, 73)], calls+[(1, 75, 79)]):
            with self.assertRaisesRegex(RuntimeError, "sync"):
                ltp_syncs.measure(edges, trace(bad), "updated", True)
        serial = [(1, 10, 40), (2, 45, 52), (1, 53, 55), (2, 65, 73)]
        self.assertEqual(ltp_syncs.measure(edges, trace(serial), "updated", True)[2], 0)

    def test_mixed_tables(self):
        """Rebuild the Rust-to-C experiments, both matrices and the receiver profiles."""
        for root in (DOCS, DOCS / "ltp-mixed-initial"):
            prefix = (root / "wsl-ltp-mixed").relative_to(DOCS).as_posix()
            for suffix, focus in (("", False), ("-focus", True), ("-cc", "c"),
                                  ("-check", False), ("-confirm", "c"), ("-focus-confirm", True)):
                self.check_paired(prefix + suffix, (dict(receiver_cpu_pct=0),), "bad CPU evidence", focus)
            doc = (root / "wsl-ltp-mixed.md").read_text()
            with redirect_stdout(StringIO()) as rendered:
                ltp_drain.pooled(root, "mixed")
            self.assertIn(rendered.getvalue().strip(), doc)
            with redirect_stdout(StringIO()) as rendered:
                ltp_syncs.mixed_pairs(root)
            self.assertIn(rendered.getvalue().strip(), doc)
            for suffix in ("a", "b"):
                path = root / f"wsl-ltp-mixed-sync-{suffix}.csv"
                with redirect_stdout(StringIO()) as rendered:
                    ltp_syncs.report(path, True)
                self.assertIn(rendered.getvalue().strip(), doc)
            rows = path.read_text().splitlines()
            with tempfile.TemporaryDirectory() as folder:
                bad = Path(folder) / "bad.csv"
                cells = rows[1].split(",")
                cells[7] = "1.2"
                bad.write_text("\n".join([rows[0], ",".join(cells), *rows[2:]]))
                with self.assertRaisesRegex(RuntimeError, "bad mixed sync"):
                    ltp_syncs.report(bad, True)

    def test_alma_xfs(self):
        """Check the shared-host trials and three-build profile against the tables."""
        cases = (dict(receiver_cpu_pct=0),)
        for suffix, focus in (("", False), ("-focus", True), ("-cc", "c"),
                              ("-check", False), ("-confirm", "c"), ("-focus-confirm", True)):
            self.check_paired("alma-ltp-mixed" + suffix, cases, "bad CPU evidence", focus)
        doc = (DOCS / "alma-ltp-mixed.md").read_text()
        with redirect_stdout(StringIO()) as rendered:
            ltp_drain.pooled(DOCS, "mixed", "alma")
        self.assertIn(rendered.getvalue().strip(), doc)
        path = DOCS / "alma-ltp-mixed-sync.csv"
        with redirect_stdout(StringIO()) as rendered:
            ltp_syncs.report(path, True, True)
        self.assertIn(rendered.getvalue().strip(), doc)
        with self.assertRaisesRegex(RuntimeError, "bad mixed sync"):
            ltp_syncs.read_groups(path, True)
        for run in ("pilot", "worker"):
            with redirect_stdout(StringIO()) as rendered:
                old = report(DOCS / f"alma-ltp-mixed-{run}-prior.csv", True)
                print()
                new = report(DOCS / f"alma-ltp-mixed-{run}.csv", True)
                print()
                compare(old, new, True)
            self.assertIn(rendered.getvalue().strip(), doc)

    def test_overlap_flags(self):
        """Reject stale CMake cache settings inconsistent with BPNode compilation."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "native/cfs/native/default"
            target = path / "apps/bpnode/CMakeFiles/bpnode.dir"
            target.mkdir(parents=True)
            option = "BPNODE_LTP_OVERLAP_SYNC"
            (path / "CMakeCache.txt").write_text(f"{option}:BOOL=OFF\n")
            (target / "flags.make").write_text("")
            self.assertFalse(overlap_enabled(root))
            (path / "CMakeCache.txt").write_text(f"{option}:BOOL=ON\n")
            with self.assertRaisesRegex(RuntimeError, "inconsistent receiver"):
                overlap_enabled(root)
            (target / "flags.make").write_text(f"C_DEFINES = -D{option}\n")
            self.assertTrue(overlap_enabled(root))

    def test_tail_rank(self):
        """Protect the 36/30 split, nearest rank, paired CPU sums and response checks."""
        group = [dict(release_to_custody_drain_s=n/1000, release_to_last_ccs_s=0,
                      ccs_to_report_ms="0.500", reverse_checkpoints=1, reports=1,
                      sender_cpu_ms=n, receiver_cpu_ms=67-n, sender_cpu_pct=4, receiver_cpu_pct=3)
                 for n in range(1, 67)]
        with redirect_stdout(StringIO()) as text:
            ltp_drain.drain_tail([group, group])
        for cohort, count, p95 in (("Main", 36, 35), ("Extra", 30, 65), ("All", 66, 63)):
            self.assertIn(f"| {cohort} | updated | {count} | 0.500 | {p95-.5:.3f} | {p95:.3f} |",
                          text.getvalue())
        self.assertEqual(text.getvalue().count("| 67.00 | 4.00 | 3.00 |"), 6)
        with redirect_stdout(StringIO()):
            with self.assertRaisesRegex(RuntimeError, "bad C tail count"):
                ltp_drain.drain_tail([group[:-1], group])
            for change in (dict(reports=0), dict(ccs_to_report_ms=""), dict(ccs_to_report_ms="2.0")):
                with self.assertRaisesRegex(RuntimeError, "C response"):
                    ltp_drain.drain_tail([[dict(group[0], **change), *group[1:]], group])

    def test_tail_tables(self):
        """Verify all seven paired timing sets and the C drain cohorts."""
        for root in (DOCS, DOCS / "ltp-tail-initial"):
            with self.subTest(root=root):
                self.check_tail_series(root)

    def check_tail_series(self, root):
        """Check both the first scheduling change and the complete fix."""
        prefix = "" if root == DOCS else "ltp-tail-initial/"
        cases = (dict(sender_cpu_ms="nan"), dict(receiver_cpu_pct=0))
        for suffix, focus in (("", False), ("-focus", True), ("-cc", "c"),
                              ("-check", False), ("-confirm", "c"),
                              ("-repeat", "c"), ("-last", "c")):
            self.check_paired(prefix + "wsl-ltp-tail" + suffix, cases, "bad CPU evidence", focus)
        self.check_paired(prefix + "wsl-ltp-tail-cc", (dict(ccs_to_report_ms=-1),), "bad report timing", "c")
        doc = (root / "wsl-ltp-tail.md").read_text()
        with redirect_stdout(StringIO()) as rendered:
            ltp_drain.pooled(root, "tail")
        self.assertIn(rendered.getvalue().strip(), doc)
        for name in ("stages", "late", "workers"):
            with redirect_stdout(StringIO()) as rendered:
                func = ltp_drain.worker_report if name == "workers" else ltp_drain.report
                func(root / f"wsl-ltp-tail-{name}.csv")
            self.assertIn(rendered.getvalue().strip(), doc)

    def test_cpu_tables(self):
        """Rebuild both endpoint CPU tables, timing distributions and diagnostics."""
        cases = (dict(sender_cpu_ms="nan"), dict(receiver_cpu_pct=0))
        for suffix, focus in (("", False), ("-focus", True), ("-cc", "c"),
                              ("-check", False), ("-confirm", "c")):
            self.check_paired("wsl-ltp-cpu" + suffix, cases, "bad CPU evidence", focus)
        self.check_paired("wsl-ltp-cpu-cc", (dict(ccs_to_report_ms=-1),), "bad report timing", "c")
        doc = (DOCS / "wsl-ltp-cpu.md").read_text()
        with redirect_stdout(StringIO()) as rendered:
            ltp_drain.pooled(DOCS, "cpu")
        self.assertIn(rendered.getvalue().strip(), doc)
        for name in ("stages", "late", "workers"):
            with redirect_stdout(StringIO()) as rendered:
                func = ltp_drain.worker_report if name == "workers" else ltp_drain.report
                func(DOCS / f"wsl-ltp-cpu-{name}.csv")
            self.assertIn(rendered.getvalue().strip(), doc)

    def test_drain_tables(self):
        """Regenerate source timing, pooled rates, both matrices and focused runs."""
        cases = (dict(reverse_checkpoints=0), dict(release_to_last_ccs_s="nan"))
        for suffix, focus in (("", False), ("-focus", True), ("-cc", "c"),
                              ("-check", False), ("-confirm", "c")):
            self.check_paired("wsl-ltp-drain" + suffix, cases, "reverse evidence", focus)
        doc = (DOCS / "wsl-ltp-drain.md").read_text()
        path = DOCS / "wsl-ltp-drain-stages.csv"
        for func, arg in ((ltp_drain.pooled, DOCS), (ltp_drain.report, path)):
            with redirect_stdout(StringIO()) as rendered:
                func(arg)
            self.assertIn(rendered.getvalue().strip(), doc)
        rows = path.read_text().splitlines()
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "bad.csv"
            for field, value in ((1, "unknown"), (3, "0"), (4, "nan"), (7, "0"), (8, "999")):
                cells = rows[1].split(",")
                cells[field] = value
                bad.write_text("\n".join([rows[0], ",".join(cells), *rows[2:]]))
                with self.assertRaisesRegex(RuntimeError, "bad drain"):
                    ltp_drain.report(bad)

    def test_drain_identity(self):
        """A correct count cannot stand in for a matching sequence and bundle identity."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src, sink = root / "node1", root / "node5"
            src.mkdir()
            sink.mkdir()
            (sink / "tx.bin").write_bytes(struct.pack("=QQQQ", 100, 44, 3, 3012))
            (src / "tx.bin").write_bytes(struct.pack("=QQQQ", 120, 12, 8, 3002))
            row = dict(reverse_checkpoints=1, release_to_last_ccs_s=1, release_to_custody_drain_s=1.0000002)
            events = [f"BPTRACE {t} {event} id={i} sid=1 seq={i}" for i in range(COUNT+1)
                      for t, event in ((130, "signal_received"), (210, "release_committed"))]
            (src / "log").write_text("\n".join(events))
            values = ltp_drain.split(root, 3000, row)
            self.assertEqual(values, [1, COUNT+1, *[n/1e6 for n in (30, 80, 90, 200, 20)]])
            events[-1] = events[-1].replace("sid=1", "sid=2")
            (src / "log").write_text("\n".join(events))
            with self.assertRaisesRegex(RuntimeError, "unmatched release"):
                ltp_drain.split(root, 3000, row)

    def test_stage_tables(self):
        """Reproduce the measured stage medians and reject inconsistent trace data."""
        path = DOCS / "wsl-ltp-wakeup-stages.csv"
        with redirect_stdout(StringIO()) as rendered:
            ltp_stages.report(path)
        self.assertIn(rendered.getvalue().strip(), (DOCS / "wsl-ltp-wakeup.md").read_text())
        rows = path.read_text().splitlines()
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "trace.csv"
            for field, value in ((2, "other"), (3, "0"), (5, "nan"), (9, "1")):
                cells = rows[1].split(",")
                cells[field] = value
                bad.write_text("\n".join([rows[0], ",".join(cells), *rows[2:]]))
                with self.assertRaisesRegex(RuntimeError, "bad trace"):
                    ltp_stages.report(bad)

    def test_stage_correlation(self):
        """Reject a mismatched egress identity even when packet counts and times agree."""
        with tempfile.TemporaryDirectory() as folder:
            runtime = Path(folder)
            src, sink = runtime / "node1", runtime / "node5"
            src.mkdir()
            sink.mkdir()
            (src / "tx.bin").write_bytes(b"".join(
                struct.pack("=QQQQ", i, 24, 3, 1202) for i in range(COUNT+1)))
            (sink / "tx.bin").write_bytes(struct.pack("=QQQQ", 200, 24, 3, 1212))
            events = [f"BPTRACE {i+2} signal_queue id={i} contact=0 seq={i} status=0"
                      for i in range(COUNT+1)]
            events.extend(["BPTRACE 140 signal_submit contact=0 status=0",
                           "BPTRACE 150 orb_enqueue id=1 src=50 seq=2 admin=1 depth=1",
                           "BPTRACE 160 orb_dequeue id=1 src=50 seq=2 admin=1 depth=0"])
            row = dict(reverse_checkpoints=1, release_to_last_ccs_s=200e-9,
                       release_to_last_data_s=COUNT*1e-9)
            (sink / "log").write_text("\n".join(events))
            self.assertEqual(ltp_stages.split(runtime, 1200, row)[1:],
                             [v/1e6 for v in (2, 10, 10, 10, 40, 72)])
            events[-1] = events[-1].replace("id=1 ", "id=3 ")
            (sink / "log").write_text("\n".join(events))
            with self.assertRaisesRegex(RuntimeError, "unmatched CCS"):
                ltp_stages.split(runtime, 1200, row)

    def test_sync_attribution(self):
        """Correlate by ACK timestamp and count only complete calls inside each gap."""
        rows = []
        for n in range(COUNT+1):
            rows.extend([(n*20+1, 80, 3, 14), (n*20+5, 41, 9, 14)])
        rows[0] = (0, 80, 3, 14)
        rows[1] = (1, 41, 9, 14)
        calls = [(1, 2, 5), (1, 6, 11), (25, 26, 30), (1, 19, 22),
                 (55, 56, 57), (rows[-1][0], 3000, 3001)]
        metrics = phases(rows, 0, b"".join(struct.pack("=QQQ", *r) for r in calls))
        self.assertEqual((metrics["sync_gaps"], metrics["sync_calls"]), (2, 3))
        self.assertEqual(metrics["sync_total_ms"], 12/1e6)
        self.assertEqual(metrics["longest_gap_sync_ms"], 8/1e6)
        with self.assertRaisesRegex(RuntimeError, "sync interval"):
            phases(rows, 0, struct.pack("=QQQ", 1, 5, 2))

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
