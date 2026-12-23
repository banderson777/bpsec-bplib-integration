"""Offline coverage checks for the published two-node relay measurements."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from compare_relays import COUNT, cases, local_ltp, ltp_config, placement
from report_relays import (burst_rates, check_ltp, cpu_report, cpu_totals, ltp_counters,
                           concurrent_report, placement_report, read_attempts, report)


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

    def test_backlog(self):
        """Change only the receive queue, keeping LTP span, socket and sender intact."""
        sender = ltp_config(16, 36000, COUNT)
        self.assertNotIn("maxbacklog", sender)
        self.assertIn("a span 17 64 64 8192 1 1 'udplso 127.0.0.1:36034'", sender)
        receiver = ltp_config(17, 36000, COUNT)
        self.assertEqual(receiver.splitlines(), [
            "1 64", f"m maxbacklog {COUNT}",
            "a span 16 64 64 8192 1 1 'udplso 127.0.0.1:36033'",
            "s 'udplsi 127.0.0.1:36034'"])
        self.assertEqual(ltp_config(17, 36000, 10), receiver.replace(f"maxbacklog {COUNT}", "maxbacklog 10"))

    def test_counters(self):
        """Missing statistics, repeated snapshots and successful retries must not pass."""
        with tempfile.TemporaryDirectory() as folder:
            cell = Path(folder)
            (cell/"16").mkdir()
            (cell/"17").mkdir()
            hdtn = cell/"16/console.log"
            ion = cell/"17/ion.log"
            hdtn.write_text(" totalBundlesSent 49\n totalBundlesAcked 49\n"
                            " totalBundlesFailedToSend 0\n numCheckpointTimerExpiredCallbacks: 0\n")
            snapshot = "".join(f"[x] span 16 {name} from 00:00:00 to 00:00:03: {value} 0\n"
                               for name, value in (("ckpt_recv", 49), ("pos_rpt_xmit", 49),
                                                   ("import_complete", 49), ("in_seg_too_fast", 0)))
            ion.write_text(snapshot)
            counts = ltp_counters(cell)
            check_ltp(counts)
            for name in counts:
                with self.subTest(name=name), self.assertRaises(AssertionError):
                    check_ltp({**counts, name: counts[name]+1})
            for invalid in (snapshot*2, snapshot.replace("span 16", "span 17"), ""):
                ion.write_text(invalid)
                with self.assertRaises(AssertionError):
                    ltp_counters(cell)

    def test_paired_runs(self):
        """Match receiver drops to expirations in the interleaved controls."""
        rows = [json.loads(line) for line in (DOCS/"alma-ltp-backlog.jsonl").read_text().splitlines()]
        self.assertEqual([row['ion_backlog'] for row in rows], [10, 16, 16, 10, 16, 10, 10, 16])
        for row in rows:
            self.assertEqual(row['case'], ['ltp', 'HDTN', 'ION'])
            burst_rates(row['samples'])
            counts = row['counters']
            self.assertEqual(counts['numCheckpointTimerExpiredCallbacks'], counts['in_seg_too_fast'])
            self.assertEqual(counts['totalBundlesAcked'], 49)
            if row['ion_backlog'] == 16:
                check_ltp(counts)
            else:
                self.assertGreater(counts['in_seg_too_fast'], 0)
                with self.assertRaises(AssertionError):
                    check_ltp(counts)

    def test_rerun(self):
        """Check the new matrix, post-flush repeats and unchanged authentication failure."""
        data = DOCS/"alma-ltp-grid.jsonl"
        results, attempts = read_attempts(data)
        self.assertEqual(attempts, 85)
        self.assertEqual([key for key, value in results.items() if value is None],
                         [('tls', 'HDTN', 'Rust')])
        with redirect_stdout(StringIO()) as table:
            report(data)
        self.assertIn(table.getvalue().strip(), (DOCS/"alma-hdtn-ion-ltp.md").read_text())
        for path in (data, DOCS/"alma-ltp-checks.jsonl"):
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            inbound = [r for r in rows if r["case"][::2] == ["ltp", "ION"]]
            self.assertCountEqual([r["case"][1] for r in inbound], ["C", "Rust", "HDTN", "ION"])
            for row in inbound:
                self.assertEqual(row['ion_backlog'], COUNT)
                burst_rates(row['samples'])
                if row['case'][1] == 'HDTN':
                    check_ltp(row['counters'])
                if path != data:
                    self.assertEqual(row['counters']['import_complete'], 49)
                    self.assertEqual(row['counters']['in_seg_too_fast'], 0)

    def test_receiver_waits(self):
        """Keep the delay sweep separate from the within-burst sleep count experiment."""
        rows = [json.loads(line) for line in (DOCS/"alma-ltp-polling.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 40)
        for run, delay in enumerate([1000, 100, 100, 1000, 100, 1000, 1000, 100, 1000], 1):
            group = [r for r in rows if r['run'] == run]
            sources = ['C', 'Rust'] if run < 9 else ['C', 'Rust', 'HDTN', 'ION']
            self.assertCountEqual([r['case'] for r in group],
                                  [['ltp', a, b] for a in sources for b in ('C', 'Rust')])
            for row in group:
                burst_rates(row['samples'])
                self.assertEqual(row['wait_us'], delay)
                key = 'post_warmup_sleeps' if run < 9 else 'within_burst_sleeps'
                self.assertGreaterEqual(row[key], 0)

    def test_cpu_publication(self):
        """Regenerate the default, small-platform and paired CPU tables."""
        doc = (DOCS/"alma-ltp-events.md").read_text()
        for name in ('matrix', 'controls', 'single', 'affinity'):
            path = DOCS/f"alma-ltp-events-{name}.jsonl"
            with redirect_stdout(StringIO()) as table:
                cpu_report(path, controls=name == 'controls', single=name == 'single',
                           affinity=name == 'affinity')
            self.assertIn(table.getvalue().strip(), doc)
            if name in ('controls', 'affinity'):
                continue
            rows = list(map(json.loads, path.read_text().splitlines()))
            self.assertEqual([row['case'] for row in rows if 'error' in row],
                             [] if name == 'single' else [['tls', 'HDTN', 'Rust']])
            for row in rows:
                if row['case'] == ['ltp', 'HDTN', 'ION']:
                    check_ltp(row['counters'])
                if row['case'][0] in ('ltp', 'ltpepp') and row['case'][2] in ('C', 'Rust'):
                    self.assertEqual(row['rx'], [1, 1, 30000] if name == 'single' else [32, 2, 1000])

    def test_cpu_sampling(self):
        """Reject missing processes, short intervals, negative CPU and missing bursts."""
        row = json.loads((DOCS/"alma-ltp-events-matrix.jsonl").read_text().splitlines()[0])
        cpu = row['cpu_ns']
        self.assertEqual(cpu_totals(row), tuple(map(sum, zip(*cpu))))
        for change in (dict(processes=[0, 1]), dict(cpu_ns=cpu[:1]),
                       dict(cpu_ns=[[1, 1, 1], cpu[1]]),
                       dict(cpu_ns=[cpu[0], [cpu[1][0], 1, -1]])):
            with self.assertRaises(AssertionError):
                cpu_totals({**row, **change})

    def test_placement(self):
        """Resolve sparse masks, siblings and invalid input without assuming CPU zero."""
        topology = {2: '2-3', 3: '2-3', 7: '7'}
        self.assertEqual(placement('paired', topology, topology.get), (7, 7, 2))
        self.assertEqual(placement('paired', {2, 3}, topology.get), (3, 3, 2))
        self.assertEqual(placement('paired', {7}), (None, None, None))
        self.assertEqual(placement('inherit', topology), (None, None, None))
        self.assertEqual(placement('3,7,-', topology), (3, 7, None))
        self.assertEqual(placement('0,0,0', {0}), (0, 0, 0))
        for value in ('', '3,3', '0,3,7', '2,2,+3', '3,3,-1', '1024,3,2', '2,3, 7'):
            with self.subTest(value=value), self.assertRaises(AssertionError):
                placement(value, {2, 3, 7, 1024})
        self.assertEqual(sum(map(local_ltp, cases())), 8)

    def test_multicore_publication(self):
        """Recompute all three multicore tables and verify the scope of CPU placement."""
        doc = (DOCS/'alma-ltp-multicore.md').read_text()
        for label, summarize in [('grid', cpu_report), ('placements', placement_report),
                                 ('concurrent', concurrent_report)]:
            path = DOCS/f'alma-ltp-multicore-{label}.jsonl'
            with redirect_stdout(StringIO()) as table:
                summarize(path)
            self.assertIn(table.getvalue().strip(), doc)
        rows = list(map(json.loads, (DOCS/'alma-ltp-multicore-grid.jsonl').read_text().splitlines()))
        self.assertEqual([r['case'] for r in rows if 'error' in r], [['tls', 'HDTN', 'Rust']])
        for row in rows:
            if local_ltp(row['case']):
                self.assertEqual(row['plan'], [2, 2, 0])
                self.assertEqual(len(row['sched']), 2)
            else:
                self.assertNotIn('plan', row)
            if row['case'] == ['ltp', 'HDTN', 'ION']:
                check_ltp(row['counters'])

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
