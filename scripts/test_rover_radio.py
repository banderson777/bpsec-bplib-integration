# SPDX-License-Identifier: Apache-2.0
"""Validate constrained rover evidence and exercise real LTP gateway mappings."""
import json
import os
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import report_rover_radio as report


class Evidence(unittest.TestCase):
    """Verify each policy, load and published result independently."""

    def test_report(self):
        """Rebuild all tables including per-link latency and duplex overhead."""
        with redirect_stdout(StringIO()) as output:
            report.report()
        doc = report.RAW.with_suffix(".md").read_text()
        for table in output.getvalue().strip().split("\n\n"):
            self.assertIn(table, doc)

    def test_pipeline(self):
        """Reject missing sessions, spurious overlap and silent command starvation."""
        path = report.RAW.with_name("alma-rover-pipeline.jsonl")
        with redirect_stdout(StringIO()) as output:
            report.report(path, pipeline=True)
        for table in output.getvalue().strip().split("\n\n"):
            self.assertIn(table, path.with_suffix(".md").read_text())
        rows = [json.loads(s) for s in path.read_text().splitlines()]
        live = next(r for r in rows if r["mode"] == "live" and r["radio"]["tx_window"] == 3)
        link = live["flows"]["science"]["links"][0]
        for target, key, bad in [(link,"peak_sessions",1), (link,"peak_sessions",4),
                                 (link,"acked",0), (live["radio"],"cmd_contention",0),
                                 (live["radio"],"tx_window",2)]:
            with patch.dict(target,{key:bad}), self.assertRaises(ValueError):
                report.validate(rows, pipeline=True)
        with self.assertRaises(ValueError):
            report.validate(rows[:-1], pipeline=True)

    def test_signed_reply_matrix(self):
        """Rebuild all seven-metric tables and confirm fixed-timer custody behavior."""
        path = report.RAW.with_name("alma-rover-replies.jsonl")
        with redirect_stdout(StringIO()) as output:
            report.report(path, pipeline=True)
        doc = path.with_suffix(".md").read_text()
        for table in output.getvalue().strip().split("\n\n"):
            self.assertIn(table, doc)
        rows = [json.loads(s) for s in path.read_text().splitlines()]
        for row in rows:
            if row["build"] == "Rust" and row["mode"] != "negative":
                link = row["flows"]["science"]["links"][0]
                self.assertEqual((link["data"], link["acked"]), (13,13))
                if row["radio"]["tx_window"] > 1:
                    self.assertLess(link["replies"], 13)
        # Apply the same full timing, delivery and byte checks to the
        # previous three-session rows in place of the new live rows.
        previous = report.RAW.with_name("alma-rover-replies-before.jsonl")
        before = [json.loads(s) for s in previous.read_text().splitlines()]
        others = [r for r in rows if r["build"] != "Rust" or r["mode"] != "live"
                  or r["radio"]["tx_window"] != 3]
        report.validate(others+before, pipeline=True)
        for r in before:
            self.assertGreater(r["flows"]["science"]["links"][0]["data"], 13)

    def test_checkpoint_campaign(self):
        """The published paced source reaches the requested overlap with no science repeats."""
        path = report.RAW.with_name("alma-rover-checkpoints.jsonl")
        with redirect_stdout(StringIO()) as output:
            report.report(path, pipeline=True)
        doc = path.with_suffix(".md").read_text()
        for table in output.getvalue().strip().split("\n\n"):
            self.assertIn(table, doc)
        rows = [json.loads(s) for s in path.read_text().splitlines()]
        for row in rows:
            self.assertEqual(row["license"], "Apache-2.0")
            if row["mode"] == "negative":
                continue
            radio = row["radio"]
            rate = 64000 if row["build"] == "Rust" and radio["tx_window"] > 1 else 0
            self.assertEqual(radio.get("rust_science_bps",0), rate)
            if row["build"] == "Rust":
                link = row["flows"]["science"]["links"][0]
                self.assertEqual((link["data"], link["checkpoint_repeats"]), (13,0))
                self.assertLess(max(link["checkpoint_to_ack_ms"]),3600)
        before = [json.loads(s) for s in path.with_name("alma-rover-checkpoints-before.jsonl").read_text().splitlines()]
        rates = [json.loads(s) for s in path.with_name("alma-rover-checkpoints-rates.jsonl").read_text().splitlines()]
        self.assertEqual([r["radio"]["rust_science_bps"] for r in rates], [48000,56000,64000])
        others = [r for r in rows if r["build"] != "Rust" or r["mode"] != "live"
                  or r["radio"]["tx_window"] != 3]
        report.validate(others+before, pipeline=True)
        for row in before+rates:
            self.assertEqual(row["radio"]["timers"]["science"], [3600,8000])
            link = row["flows"]["science"]["links"][0]
            late = sum(t+1300 > 3600 for t in link["checkpoint_to_report_ms"])
            self.assertEqual(late, link["checkpoint_repeats"])
            self.assertEqual(bool(late), "rust_science_bps" not in row["radio"])
        with redirect_stdout(StringIO()), patch.dict(link,{"checkpoint_to_ack_ms":[]}), self.assertRaises(ValueError):
            report.checkpoint_table(rates)

    def test_checkpoint_control(self):
        """Keep packet repeats separate from whole-bundle repeat offers."""
        path = report.RAW.with_name("alma-rover-replies-packets.jsonl")
        rows = [json.loads(s) for s in path.read_text().splitlines()]
        self.assertEqual([r["revision"] for r in rows], ["previous","updated"])
        for row, expected in zip(rows, (21,13)):
            radio = row["radio"]
            self.assertEqual((row["build"],radio["tx_window"],radio["bps"]), ("Rust",3,128000))
            self.assertEqual(radio["timers"]["science"], [3600,8000])
            link = row["flows"]["science"]["links"][0]
            self.assertEqual((link["data"],link["acked"]), (expected,expected))
            self.assertEqual((link["checkpoint_repeats"],link["repair_checkpoints"]), (7,0))

    def test_longer_retry(self):
        """The diagnostic changes only the science custody timeout at width three."""
        path = report.RAW.with_name("alma-rover-pipeline-timer.jsonl")
        rows = [json.loads(s) for s in path.read_text().splitlines()]
        self.assertEqual([r["build"] for r in rows], ["C","Rust"])
        for r in rows:
            radio = r["radio"]
            self.assertEqual((r["mode"], radio["tx_window"], radio["bps"]), ("live",3,128000))
            self.assertEqual(radio["timers"], {"science":[3600,40000],
                                             "suit":[1000,1000], "command":[3600,8000]})
            self.assertEqual(radio["reserve"], 25)
            self.assertGreater(radio["cmd_contention"], 0)
            link = r["flows"]["science"]["links"][0]
            self.assertEqual((link["peak_sessions"],link["data"],link["acked"]), (3,13,13))

    def test_repeat(self):
        """Check the separate Rust FIFO diagnostic repeats without pooling trials."""
        path = report.RAW.with_name("alma-rover-contact-repeat.jsonl")
        rows = [json.loads(s) for s in path.read_text().splitlines()]
        report.validate(rows, repeats=True)
        with self.assertRaises(ValueError):
            report.validate(rows[:1], repeats=True)

    def test_controls(self):
        """Reject missing or repeated trials and altered contact parameters."""
        rows = [json.loads(s) for s in report.RAW.read_text().splitlines()]
        live = next(r for r in rows if r["mode"] == "live" and not r["radio"]["fifo"])
        gap = next(r for r in rows if r["mode"] == "restart")
        negative = next(r for r in rows if r["mode"] == "negative")
        for arr in (rows[:-1],rows+rows[:1]):
            with self.assertRaises(ValueError):
                report.validate(arr)
        for target,k,bad in [(live["radio"],"reserve",0), (live["radio"],"cmd_contention",0),
                             (live["radio"],"bps",512000), (live["radio"],"delay_ms",[0]*4),
                             (live["flows"]["command"]["links"][0],"p50_ms",40),
                             (gap,"retained",0), (negative,"bad_ccs_rejected",False)]:
            with patch.dict(target,{k: bad}), self.assertRaises(ValueError):
                report.validate(rows)


@unittest.skipUnless(os.environ.get("RADIO_DIR"), "set RADIO_DIR to exercise both native radios")
class Gateway(unittest.TestCase):
    """Exercise routing only, with minimal LTP headers and no payload crypto."""

    def test_repair(self):
        """Forward repairs only on an established engine, session and source port."""
        for backend in ("C","Rust"):
            with self.subTest(backend=backend), tempfile.TemporaryDirectory() as tmp:
                self.exchange(Path(tmp), backend)

    def exchange(self, root, backend):
        """Use local sockets to observe each return mapping and reject cross-session input."""
        exe = Path(os.environ["RADIO_DIR"])/f"contact-{backend}"
        addr = "127.0.0.1"
        gateway = (addr,36102)
        cmd = [exe,"36000","36100","128000","8","1","1","4","25","1","1","1","1","0"]
        with (socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as source,
              socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sink,
              socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as other,
              (root/"log").open("w") as log):
            sink.bind((addr,36002))
            source.settimeout(1)
            sink.settimeout(1)
            proc = subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=log,text=True)
            try:
                self.assertEqual(proc.stdout.readline(),"ready\n")
                # Engine 2100000, session 7, no extensions.
                fields = bytes([129,128,150,32,7,0])
                source.sendto(bytes([1])+fields,gateway)
                source.sendto(bytes([0])+fields,gateway)
                self.assertEqual(sink.recvfrom(64),(bytes([0])+fields,gateway))
                other.sendto(bytes([1])+fields,gateway)
                source.sendto(bytes([1])+fields+b"repair",gateway)
                self.assertEqual(sink.recvfrom(64),(bytes([1])+fields+b"repair",gateway))
                sink.sendto(bytes([8])+fields,gateway)
                self.assertEqual(source.recvfrom(64),(bytes([8])+fields,gateway))
            finally:
                proc.terminate()
                proc.wait(5)
                proc.stdout.close()


if __name__ == "__main__":
    unittest.main()
