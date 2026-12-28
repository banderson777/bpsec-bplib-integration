# SPDX-License-Identifier: Apache-2.0
"""Offline consistency tests for the published transport and browser evidence."""

import json
import unittest
from pathlib import Path

PASS = json.loads((Path(__file__).resolve().parents[3] / "docs/lunar13.json").read_text())


class Independent(unittest.TestCase):
    """Check identities, both directions, per-source delivery and early display."""

    def test_custody_budget(self):
        """Reconcile offer counts across orbiters and verify retry after the forced loss."""
        record = Path(__file__).resolve().parents[3] / "docs/lunar13-custody.json"
        full = json.loads(record.read_text())
        short = full["tests"]
        self.assertEqual(len({run["sha256"] for run in short.values()}), 1)
        for run in [*short.values(), full, full["browser_pass"]]:
            audit = run["orbital_custody"]
            self.assertEqual(audit["unique"], run["records"])
            self.assertEqual(audit["unique"], audit["accepted"])
            self.assertEqual(audit["same_orbiter"] + audit["different_orbiter"], audit["repeats"])
            sent = sum(run["links"][f"3-{n}"]["packets"] for n in (4, 5, 6))
            self.assertEqual(sent, audit["unique"] + audit["repeats"])
            self.assertEqual(set(run["final_pending"].values()), {0})
            self.assertEqual(run["storage_check"], "ok")
            self.assertTrue(run["distinct_sessions_and_keys"])
            self.assertEqual(len(run["usage"]), 13)
            self.assertEqual(run["crew"]["sha256"], run["sha256"])
            self.assertEqual(len(run["crew"]["views"]), 3)
            self.assertTrue(all(v["first_picture_s"] < v["source_end_s"] for v in run["crew"]["views"]))
        self.assertGreater(short["control"]["orbital_custody"]["accept_at_least_1s"], 0)
        self.assertGreater(short["control"]["orbital_custody"]["repeats"], 0)
        self.assertTrue(short["loss"]["drop_first_orbital_ccs"])
        self.assertGreater(short["loss"]["orbital_custody"]["repeats"], 0)
        for run in (short["corrected"], full, full["browser_pass"]):
            self.assertFalse(run["drop_first_orbital_ccs"])
            self.assertEqual(run["orbital_custody"]["repeats"], 0)
        self.assertEqual(full["sha256"], PASS["sha256"])
        self.assertEqual([v["frames"] for v in full["crew"]["views"]], [3600] * 3)

    def test_live_wall(self):
        """Verify the installed wall's two browser epochs and whole-pass security results."""
        docs = Path(__file__).resolve().parents[3] / "docs"
        wall = json.loads((docs / "lunar-wall.json").read_text())
        self.assertEqual((wall["fips"], wall["selinux"]), (1, "Enforcing"))
        self.assertEqual(len(wall["passes"]), 2)
        for index, run in enumerate(wall["passes"], 1):
            self.assertEqual(len(run["usage"]), 13)
            self.assertTrue(run["custody"] and run["distinct_sessions_and_keys"])
            self.assertEqual(run["storage_check"], "ok")
            self.assertEqual(set(run["final_pending"].values()), {0})
            self.assertEqual(run["orbital_custody"]["accepted"], run["records"])
            self.assertEqual(len(run["video"]), 3)
            for view in run["video"]:
                self.assertEqual((view["size"], view["fps"]), ([3840, 2160], 30))
                self.assertGreater(view["published"], 0)
            samples = [s for s in wall["browser"] if s["pass"] == index]
            self.assertTrue(any(s["status"] == "3 / 3 LIVE" and s["lines"] and s["count"]
                                for s in samples))
            self.assertTrue(all(0 <= a < b for a, b in zip(samples[0]["frames"], samples[-1]["frames"])))
            self.assertGreater(run["reports"], 0)
        paths = {s["route"] for s in wall["browser"] if " → " in s["route"]}
        self.assertEqual({p.split(" → ")[0] for p in paths}, {"Orbiter 1", "Orbiter 2", "Orbiter 3"})
        self.assertEqual({p.split(" → ")[1] for p in paths}, {"Germany", "Spain", "Canberra", "White Sands"})

    def test_three_uhd(self):
        """Reconcile the two matched runs and retain the high-rate failure separately."""
        docs = Path(__file__).resolve().parents[3] / "docs"
        report = json.loads((docs / "lunar13-triple.json").read_text())
        self.assertEqual((report["fips"], report["selinux"]), (1, "Enforcing"))
        a, b = report["with_ct"], report["no_ct"]
        self.assertEqual(a["ivf_sha256"], b["ivf_sha256"])
        stress = report["standard"]
        self.assertEqual(stress["on"]["status"], "failed")
        self.assertEqual(stress["on"]["reason"], "asyncio.queues.QueueFull")
        self.assertEqual(stress["off"]["status"], "passed")
        high = stress["off"]["result"]
        self.assertEqual(high["ivf_sha256"], stress["on"]["ivf_sha256"])
        for run in (a, b, high):
            self.assertEqual(run["modules"], a["modules"])
            self.assertEqual(len(set(run["ivf_sha256"].values())), 6)
            self.assertEqual(run["custody"], run is a)
            self.assertEqual(bool(run["reverse_bp_packets"]), run is a)
            self.assertEqual(run["storage_check"], "ok")
            self.assertTrue(run["distinct_sessions_and_keys"])
            self.assertEqual(set(run["final_pending"].values()), {0})
            self.assertEqual(len(run["usage"]), 13)
            self.assertEqual(run["timing"]["matched"], run["records"] - 3)
            views = run["crew"]["views"]
            self.assertEqual([v["source"] for v in views], ["ipn:10.1", "ipn:11.1", "ipn:12.1"])
            self.assertEqual(len({v["sha256"] for v in views}), 3)
            for v in views:
                m = v["measurements"]
                self.assertEqual((m["dimensions"], m["fps"], v["frames"]), ([3840, 2160], 30, 5400))
                self.assertEqual(m["over_server_limit"], 0)
                self.assertLessEqual(m["playback"]["peak_frames"], 32)
                self.assertLess(v["first_picture_s"], v["source_end_s"])
                q = m["adaptation"]
                self.assertEqual((q["verified_frames"], q["fallback_seconds"]), (5400, 0))
                self.assertEqual(len(q["kbps_by_second"]), 180)
                rates = {3200, 5000} if run is high else {1600, 2400}
                self.assertTrue(set(q["kbps_by_second"]) <= rates)

    def test_fps(self):
        """Match the same modules, view clocks, full duration and secure delivery gates."""
        docs = Path(__file__).resolve().parents[3] / "docs"
        report = json.loads((docs / "lunar13-fps.json").read_text())
        self.assertEqual(report["fips"], 1)
        self.assertEqual(report["selinux"], "Enforcing")
        for series in ("before_fifo", "runs"):
            self.check_fps_series(report[series])

    def check_fps_series(self, runs):
        """Check each native module set against its own matching pair."""
        self.assertEqual(set(runs), {"hz20_on", "hz20_off", "hz30_on", "hz30_off"})
        for hz in (20, 30):
            self.assertEqual(runs[f"hz{hz}_on"]["ivf_sha256"], runs[f"hz{hz}_off"]["ivf_sha256"])
        for i in (1, 2):
            self.assertEqual(len({m["crew"]["views"][i]["sha256"] for m in runs.values()}), 1)
        for name, case in runs.items():
            self.assertEqual(case["modules"], runs["hz20_on"]["modules"])
            self.assertEqual(case["custody"], name.endswith("_on"))
            self.assertEqual(bool(case["reverse_bp_packets"]), case["custody"])
            self.assertEqual(case["cte_mode"], "required" if case["custody"] else "forbidden")
            self.assertEqual(len(case["usage"]), 13)
            self.assertEqual(case["timing"]["matched"], case["records"] - 3)
            self.assertTrue(case["feedback_config"]["all_views"])
            self.assertTrue(case["distinct_sessions_and_keys"])
            self.assertEqual(case["storage_check"], "ok")
            self.assertEqual(set(case["final_pending"].values()), {0})
            self.assertEqual(case["sha256"], case["crew"]["sha256"])
            if case["custody"]:
                self.assertEqual(case["orbital_custody"]["accepted"], case["records"])
            for i, view in enumerate(case["crew"]["views"]):
                fps = 30 if not i and name.startswith("hz30") else 20
                m = view["measurements"]
                self.assertEqual(view["frames"], 180 * fps)
                self.assertEqual(m["fps"], fps)
                self.assertLess(view["first_picture_s"], view["source_end_s"])
                self.assertEqual(m["over_server_limit"], 0)
                self.assertEqual(m["playback"]["target_ms"], 2250)
                self.assertEqual(m["playback"]["reserve_ms"], 550)
                self.assertLessEqual(m["playback"]["peak_frames"], 32)
                self.assertEqual(len(m["one_second_means_ms"]), 180)
                self.assertEqual(len(m["ten_second_means_ms"]), 18)
                timing = view["timing"]
                self.assertEqual(len(timing["max_interval_per_second_ms"]), 180)
                self.assertAlmostEqual(max(timing["max_interval_per_second_ms"]),
                                       m["publication_interval_ms"]["maximum"], delta=.001)
                self.assertAlmostEqual(timing["worst_arrival"]["intervals_ms"]["ready"],
                                       m["playback"]["ready_interval_ms"]["maximum"], delta=.001)
                if i == 0:
                    self.assertEqual(m["adaptation"]["verified_frames"], view["frames"])
                    self.assertEqual(m["adaptation"]["fallback_seconds"], 0)
                    self.assertEqual(len(m["adaptation"]["kbps_by_second"]), 180)

    def test_stalls(self):
        """Require full frame, identity, custody, timing and queue evidence."""
        path = Path(__file__).resolve().parents[3] / "docs/lunar13-stalls.json"
        data = json.loads(path.read_text())
        for trace in data["canberra_trace"].values():
            self.assertGreater(trace["offers"], 0)
        for name in ("control", "guard_on", "guard_off", "retry_on", "retry_off", "with_ct", "no_ct"):
            case = data[name]
            self.assertEqual(case["custody"], name not in ("guard_off", "retry_off", "no_ct"))
            self.assertEqual(len(case["rust_module_sha256"]), 64)
            self.assertEqual(len(case["timing"]["fixed_replay"]), 3)
            self.assertEqual(case["cte_mode"], "required" if case["custody"] else "forbidden")
            self.assertEqual({c["station"] for c in case["contacts"]}, {7, 8, 9, 10})
            self.assertEqual({c["orbiter"] for c in case["contacts"]}, {4, 5, 6})
            stretch = 400 if name in ("with_ct", "no_ct") else 0
            for v in case["crew"]["views"]:
                self.assertEqual(v["measurements"]["playback"]["stretch_ms"], stretch)
            self.assertEqual(bool(case["reverse_bp_packets"]), case["custody"])
            self.assertEqual(len(case["usage"]), 13)
            self.assertEqual(case["timing"]["matched"], case["records"] - 3)
            self.assertEqual(set(case["timing"]["stations"]), {"7", "8", "9", "10"})
            self.assertEqual(set(case["final_pending"].values()), {0})
            self.assertTrue(case["distinct_sessions_and_keys"])
            self.assertEqual(case["storage_check"], "ok")
            self.assertEqual(len(case["crew"]["views"]), 3)
            for v in case["crew"]["views"]:
                m = v["measurements"]
                self.assertEqual(v["frames"], 3600)
                self.assertEqual(m["playback"]["target_ms"], 2250)
                self.assertLessEqual(m["playback"]["peak_frames"], 32)
                self.assertEqual(m["over_server_limit"], 0)
                self.assertLess(v["first_picture_s"], v["source_end_s"])
            first = case["crew"]["views"][0]["measurements"]
            self.assertEqual(first["adaptation"]["verified_frames"], 3600)
            self.assertAlmostEqual(
                case["timing"]["largest_publication_gaps_ms"][0]["published"],
                first["publication_interval_ms"]["maximum"], delta=.001,
            )
            if name != "control":
                self.assertEqual(case["feedback_config"]["reserve_ms"], 400)
                self.assertTrue(case["timing"]["preview_age_ms"])

    def test_adaptive(self):
        """Require matched inputs and complete, paced, bit-exact representation changes."""
        path = Path(__file__).resolve().parents[3] / "docs/lunar13-adaptive.json"
        data = json.loads(path.read_text())
        on, off = data["with_ct"], data["no_ct"]
        self.assertTrue(on["custody"])
        self.assertFalse(off["custody"])
        for a, b in zip(on["crew"]["views"][1:], off["crew"]["views"][1:]):
            self.assertEqual(a["sha256"], b["sha256"])
        for case in (on, off, data["pilot"]):
            n = 400 if case is data["pilot"] else 3600
            self.assertEqual(len(case["usage"]), 13)
            self.assertEqual(set(case["final_pending"].values()), {0})
            self.assertEqual(case["storage_check"], "ok")
            self.assertEqual(bool(case["reverse_bp_packets"]), case["custody"])
            self.assertEqual(len(case["crew"]["views"]), 3)
            for v in case["crew"]["views"]:
                m = v["measurements"]
                p = m["playback"]
                self.assertEqual(v["frames"], n)
                self.assertLess(v["first_picture_s"], v["source_end_s"])
                self.assertEqual(m["over_server_limit"], 0)
                self.assertEqual(p["target_ms"], 2250)
                self.assertLessEqual(p["peak_frames"], 32)
                self.assertGreaterEqual(p["publication_lateness_ms"]["minimum"], 0)
                self.assertAlmostEqual(m["source_to_preview_ms"]["mean"],
                                       p["source_to_ready_ms"]["mean"] +
                                       p["ready_to_publication_ms"]["mean"])
            q = case["crew"]["views"][0]["measurements"]["adaptation"]
            self.assertEqual(q["verified_frames"], n)
            self.assertEqual(q["fallback_seconds"], 0)
            self.assertEqual(q["high_seconds"] + q["low_seconds"], n // 20)
            self.assertEqual(q["kbps_by_second"].count(5000), q["high_seconds"])
        self.assertGreater(on["crew"]["views"][0]["measurements"]["adaptation"]["switches"], 0)

    def test_uhd(self):
        """Check matched full-length delivery, dimensions, timing and channel bounds."""
        evidence = Path(__file__).resolve().parents[3] / "docs/lunar13-uhd.json"
        data = json.loads(evidence.read_text())
        self.assertEqual(data["with_ct"]["sha256"], data["no_ct"]["sha256"])
        for name in ("with_ct", "no_ct", "lower_rate"):
            case = data[name]
            self.assertEqual(case["custody"], name != "no_ct")
            self.assertEqual(bool(case["reverse_bp_packets"]), case["custody"])
            self.assertEqual(len(case["usage"]), 13)
            self.assertEqual(set(case["final_pending"].values()), {0})
            self.assertTrue(case["distinct_sessions_and_keys"])
            self.assertEqual(case["storage_check"], "ok")
            self.assertEqual(len(case["crew"]["views"]), 3)
            for index, v in enumerate(case["crew"]["views"]):
                m = v["measurements"]
                self.assertEqual(v["frames"], 3600)
                self.assertEqual(m["dimensions"], [512, 384] if index else [3840, 2160])
                self.assertEqual(m["over_server_limit"], 0)
                self.assertLess(m["preview_record_bytes"]["maximum"], 524288)
                self.assertEqual(len(m["one_second_means_ms"]), 180)
                self.assertEqual(len(m["ten_second_means_ms"]), 18)
                self.assertAlmostEqual(
                    m["source_to_preview_ms"]["mean"],
                    m["rtp_complete_ms"]["mean"] + m["decode_after_marker_ms"]["mean"]
                    + m["preview_after_decode_ms"]["mean"],
                )
                self.assertLess(v["first_picture_s"], v["source_end_s"])

    def test_modes(self):
        """Compare both network passes, the injected loss and the live viewer."""
        record = Path(__file__).resolve().parents[3] / "docs/lunar13-comparison.json"
        data = json.loads(record.read_text())
        enabled, disabled = data["with_ct"], data["no_ct"]
        self.assertTrue(enabled["custody"])
        self.assertFalse(disabled["custody"])
        self.assertEqual(enabled["sha256"], disabled["sha256"])
        self.assertEqual(enabled["sha256"], PASS["sha256"])
        self.assertEqual(enabled["octets"], disabled["octets"])
        self.assertGreater(enabled["reverse_bp_packets"], 0)
        self.assertEqual(disabled["reverse_bp_packets"], 0)
        self.assertEqual(enabled["orbital_custody"]["repeats"], 0)
        self.assertNotIn("orbital_custody", disabled)
        for run in (enabled, disabled):
            self.assertEqual(run["cte_mode"], "required" if run["custody"] else "forbidden")
            self.assertEqual(len(run["usage"]), 13)
            self.assertTrue(run["distinct_sessions_and_keys"])
            self.assertEqual(run["storage_check"], "ok")
            self.assertEqual(set(run["final_pending"].values()), {0})
            self.assertFalse(run["events"].get("unconfirmed_local"))
            self.assertEqual({c["station"] for c in run["contacts"]}, {7, 8, 9, 10})
            self.assertEqual({c["orbiter"] for c in run["contacts"]}, {4, 5, 6})
            views = run["crew"]["views"]
            self.assertEqual(len(views), 3)
            for i, view in enumerate(views, 10):
                self.assertEqual(view["frames"], 3600)
                self.assertLess(view["first_picture_s"], view["source_end_s"])
                self.assertGreaterEqual(run["events"][f"renewed_{i}"], 1)
                link = run["links"][f'{view["node"]}-2']
                self.assertEqual(link["repeated_media"], 0)
                self.assertEqual(link["useful_bytes"], view["octets"])
                self.assertEqual(link["packets"], view["records"] + 2)
            self.assertEqual(run["links"]["2-3"]["packets"], run["records"])
        self.assertEqual(data["short"]["loss"]["suit_repeats"], [0, 0, 1])
        self.assertEqual(data["short"]["loss"]["rover_sent"], data["short"]["loss"]["records"])
        self.assertTrue(data["browser_pass"]["custody"])
        for view in data["browser_pass"]["crew"]["views"]:
            self.assertLess(view["first_draw_s"], view["source_end_s"])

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
