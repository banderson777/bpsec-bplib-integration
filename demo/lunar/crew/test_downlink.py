# SPDX-License-Identifier: Apache-2.0
"""Offline checks for simulated reporting and telemetry on the shared links."""

import base64
import json
from pathlib import Path
import unittest
from types import SimpleNamespace

import cbor2

from crew.downlink import Downlink, bundle, unpack
from crew.tracker import reception


def network(mode="both", slots=128):
    """Provide two contact slots in which different orbiters can transmit."""
    switch = SimpleNamespace(t0=0, slot=4, calendar=[(0, 4, 7, 0), (100, 5, 8, 0)])
    return Downlink(switch, mode, 20, slots)


def reading(node):
    """Construct a process sample for the given node."""
    return cbor2.dumps([node, 1, 2, 3, 4, 5])


class Scheduler(unittest.TestCase):
    """Protect the high priority lane and reconcile every low priority transfer."""

    def test_reservations(self):
        """A waiting low priority item cannot delay queued native work."""
        d = network()
        self.assertAlmostEqual(d.reserve(2, 3, 5000, 0), .002)
        self.assertIsNone(d.reserve(2, 3, 100, .001, "report"))
        self.assertAlmostEqual(d.reserve(2, 3, 5000, .001), .003)
        self.assertAlmostEqual(d.reserve(3, 2, 100, .001, "telemetry"), .00004)
        self.assertAlmostEqual(d.reserve(2, 3, 100, .005, "report"), .00004)
        self.assertAlmostEqual(d.reserve(2, 3, 5000, .00501), .00203)
        self.assertAlmostEqual(d.blocked[-1], .03)

    def test_contact(self):
        """A queued orbiter waits for its own site, then propagates before delivery."""
        d = network()
        d.create(5, "telemetry", reading(5), .1)
        d.step(1)
        self.assertFalse(d.pending)
        d.step(4)
        self.assertEqual(d.pending[0][2:], (5, 8))
        d.step(5)
        self.assertFalse(d.latest)
        d.step(5.4)
        d.step(5.6)
        self.assertEqual(d.latest[5], cbor2.loads(reading(5)))
        self.assertEqual(d.snapshot()["moves"], [[5, 8, "telemetry", 1], [8, 11, "telemetry", 1]])
        self.assertFalse(d.snapshot()["moves"])

    def test_overflow(self):
        """One slot admits one item and accounts for every refusal."""
        d = network(slots=1)
        for _ in range(2):
            d.create(2, "telemetry", reading(2), 0)
        record = d.summary()["counts"]["telemetry"]
        self.assertEqual((record["generated"], record["queued"], record["dropped"]), (2, 1, 1))
        d.step(.1)
        self.assertEqual(d.summary()["counts"]["telemetry"]["in_flight"], 1)

    def test_payload(self):
        """Preserve type 14 bytes and reject CRC, identity and destination changes."""
        report = reception([((10, 0, 1), 0), ((10, 0, 4), 0)])
        d = network("report")
        d.sample(.1, {}, {}, [[1, 2, 2, True, report], [9, 11, 1, True, report]])
        wire = d.queues[2][0][-1]
        for offset in (4, -3):
            invalid = bytearray(wire)
            invalid[offset] ^= 1
            with self.assertRaises(ValueError):
                unpack(bytes(invalid), 2, 1, "report")
        with self.assertRaises(ValueError):
            unpack(wire, 3, 1, "report")
        for now in (.1, .2, .3, 1.7, 1.8):
            d.step(now)
        self.assertEqual(d.snapshot()["arrived"], [[2, report]])
        self.assertEqual(d.counts["report"]["generated"], 1)
        self.assertEqual(d.counts["report"]["delivered"], 1)
        wire = bundle(2, 2, "telemetry", base64.b64decode(report))
        with self.assertRaises(ValueError):
            unpack(wire, 2, 2, "telemetry")

    def test_modes(self):
        """Allow each traffic class to be isolated, and reject unbounded settings."""
        for mode in ("off", "both", "telemetry", "report"):
            d = network(mode)
            for kind in ("report", "telemetry"):
                d.create(3, kind, reading(3), .1)
                self.assertEqual(d.counts[kind]["generated"], int(mode in ("both", kind)))
        for mode, slots in (("typo", 1), ("both", 0), ("report", 2049)):
            with self.assertRaises(ValueError):
                network(mode, slots)

    def test_published_runs(self):
        """Ensure the paired trials and signed-in check reconcile at shutdown."""
        docs = Path(__file__).resolve().parents[3] / "docs"
        cases = json.loads((docs / "lunar-downlink.json").read_text())["runs"]
        live = json.loads((docs / "lunar-orbit.json").read_text())
        self.assertEqual(set(cases), {"both_1", "off_1", "off_2", "both_2"})
        for name, run in {**cases, "both_live": live}.items():
            self.assertEqual(run["storage_check"], "ok")
            self.assertTrue(run["distinct_sessions_and_keys"])
            self.assertFalse(any(run["final_pending"].values()))
            down = run["downlink"]
            self.assertEqual(down["mode"], name.split("_")[0])
            self.assertEqual(down["mbps"], 20)
            for record in down["counts"].values():
                total = sum(record[k] for k in ("delivered", "queued", "in_flight", "dropped"))
                self.assertEqual(total, record["generated"])
                self.assertEqual(bool(record["delivered"]), name.startswith("both"))
        self.assertTrue(any(s["reportsMoving"] and s["telemetryMoving"] and s["nodes"] == 12
                            for s in live["observations"]))
