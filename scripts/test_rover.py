"""Regression tests for the rover profile, measured results and key boundaries."""
from contextlib import redirect_stdout
import ctypes
from io import StringIO
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import report_rover as report
import rover


class RoverTests(unittest.TestCase):
    """Check the public measurement artifact and both launch profiles."""

    def test_published(self):
        """Require all generated tables to match the report."""
        with redirect_stdout(StringIO()) as output:
            report.report()
        text = report.RAW.with_suffix(".md").read_text()
        for table in output.getvalue().strip().split("\n\n"):
            self.assertIn(table, text)

    def test_bad_evidence(self):
        """Reject incomplete series, idle roles and invalid restart/security evidence."""
        rows = [json.loads(s) for s in report.RAW.read_text().splitlines()]
        with self.assertRaises(ValueError):
            report.verified(rows[:6], True)
        for sample in [rows[:-1], rows[::-1]]:
            with self.assertRaises(ValueError):
                report.verified(sample)
        for target, field, value in (
            (rows[0], "bad_ccs_rejected", False),
            (rows[1], "timers_ms", [1000, 1000, 3000]),
            (rows[2], "retained", 0),
            (rows[1]["flows"]["suit"]["links"][1], "overlapping", 0),
            (rows[1]["flows"]["command"], "bytes", 0),
        ):
            with patch.dict(target, {field: value}), self.assertRaises(ValueError):
                report.verified(rows)

    def test_routes(self):
        """Check that both stacks agree on every engine, hop key and local role."""
        root = Path("/mission")
        for rust in [False, True]:
            identities = []
            for f, slots in rover.SLOTS.items():
                envs = {}
                for i in slots:
                    with patch("compare_ltp_five.node_command", return_value=([], {})):
                        _, env = rover.configure(root/f, root, root/"meter", rust, f, i, 33000, 1024)
                    envs[i] = env
                    prefix = "RUST_BPNODE_" if rust else "BPNODE_"
                    self.assertEqual(env[prefix+"ROVER_FLOW"], f)
                    if rust:
                        self.assertEqual("RUST_BPNODE_LTP_BCB_KEY_FILE" in env, i != 2)
                    identities.append(env[prefix+"LTP_ENGINE_ID"])
                for a, b in zip(slots, slots[1:]):
                    key = "RUST_BPNODE_LTP_" if rust else "BPNODE_DEMO_LTP_"
                    self.assertEqual(envs[a][key+"DOWNSTREAM_BIB_KEY_FILE"],
                                     envs[b][key+"UPSTREAM_BIB_KEY_FILE"])
                    engine = prefix+"LTP_ENGINE_ID"
                    forward = "RUST_BPNODE_LTP_PEER_ID" if rust else "BPNODE_LTP_PEER_"+str(int(a == 2))
                    reverse = ("RUST_BPNODE_LTP_"+("UPSTREAM_" if b == 2 else "")+"PEER_ID"
                               if rust else "BPNODE_LTP_PEER_0")
                    self.assertEqual(envs[a][forward], envs[b][engine])
                    self.assertEqual(envs[b][reverse], envs[a][engine])
            self.assertEqual(len(set(identities)), 7)
        self.assertEqual(rover.ROVER, {"science": 1, "command": 5, "suit": 2})


@unittest.skipUnless(os.environ.get("ROVER_BSL"), "set ROVER_BSL to the built native bridge")
class NativePolicy(unittest.TestCase):
    """Test the real C key loader when the native library is available."""

    def test_bad_keys(self):
        """Fail closed before loading a key under a disallowed slot or role."""
        lib = ctypes.CDLL(os.environ["ROVER_BSL"])
        init = lib.BPLib_BSL_RoverInit
        init.argtypes = [ctypes.c_char_p, ctypes.c_uint] + [ctypes.c_char_p]*3
        aes, up, down = os.urandom(32), os.urandom(64), os.urandom(64)
        for bad in [(b"unknown", 1, aes, None, down), (b"command", 2, None, up, down),
                    (b"suit", 2, aes, up, down), (b"suit", 2, None, up, up),
                    (b"science", 1, None, None, down), (b"command", 5, aes, None, down)]:
            self.assertNotEqual(init(*bad), 0)
        for good in [(b"science", 1, aes, None, down), (b"command", 5, aes, up, None),
                     (b"suit", 2, None, up, down)]:
            self.assertEqual(init(*good), 0)
            lib.BPLib_BSL_SecurityClose()


if __name__ == "__main__":
    unittest.main()
