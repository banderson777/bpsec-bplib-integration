# SPDX-License-Identifier: Apache-2.0
"""Offline consistency tests for the published transport and browser evidence."""

import json
import unittest
from pathlib import Path

PASS = json.loads((Path(__file__).resolve().parents[3] / "docs/lunar13.json").read_text())


class Independent(unittest.TestCase):
    """Check identities, both directions, per-source delivery and early display."""

    def test_passes(self):
        """Repeat the evidence gates for the long run and the separate browser run."""
        for run in [PASS, PASS["browser_pass"]]:
            self.assertEqual(set(map(int, run["usage"])), set(range(1, 14)))
            self.assertEqual({row["station"] for row in run["contacts"]}, {7, 8, 9, 10})
            self.assertEqual({row["orbiter"] for row in run["contacts"]}, {4, 5, 6})
            self.assertEqual(run["storage_check"], "ok")
            self.assertEqual(len(run["final_pending"]), 11)
            self.assertEqual(set(run["final_pending"].values()), {0})
            self.assertTrue(run["distinct_sessions_and_keys"])
            self.assertEqual(run["independent_sources"], 3)
            views = run["crew"]["views"]
            self.assertEqual([v["node"] for v in views], [1, 12, 13])
            self.assertEqual(len({v["sha256"] for v in views}), 3)
            self.assertEqual(run["records"], sum(v["records"] + 2 for v in views))
            self.assertEqual(run["octets"], sum(v["octets"] for v in views))
            self.assertEqual(run["sha256"], run["crew"]["sha256"])
            self.assertGreaterEqual(run["drain_s"], run["delivery_s"])
            for i, view in enumerate(views, 10):
                n = view["node"]
                self.assertEqual(view["source"], f"ipn:{i}.1")
                forward = run["links"][f"{n}-2"]
                self.assertEqual(forward["useful_bytes"], view["octets"])
                self.assertGreaterEqual(forward["setup"], 1)
                self.assertGreater(run["links"][f"2-{n}"]["packets"], 0)
                self.assertLess(view["first_picture_s"], view["source_end_s"])
                if run is PASS:
                    self.assertEqual(view["frames"], 3600)
                else:
                    self.assertLess(view["first_draw_s"], view["source_end_s"])
                    self.assertGreater(view["paint_count_at_sample"], 1)


if __name__ == "__main__":
    unittest.main()
