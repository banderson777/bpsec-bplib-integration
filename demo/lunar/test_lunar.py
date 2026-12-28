# SPDX-License-Identifier: Apache-2.0
"""Offline checks for the lunar contact switch and result consistency."""

import json
import unittest
from pathlib import Path

import cbor2
from test_ion import require

from contact import LIGHT, OrbitalCustody, Switch, geometry, header, passes, span


def offer(number, source=10):
    """Build just the primary and custody fields used by the trace."""
    primary = [7, 0, 0, None, [2, [source, 1]], None, [0, number]]
    block = [13, 2, 0, 0, cbor2.dumps([number, 1, [2, [30, 0]]])]
    return cbor2.dumps([primary, block, [1]])


def signal(start, runs, code=1):
    """Construct one consolidated custody disposition."""
    payload = cbor2.dumps([13, {code: [[1, start, runs]]}])
    return cbor2.dumps([[], [1, 1, 0, 0, payload]])


class CustodyTrace(unittest.TestCase):
    """Check identity across handovers, sparse CCS reports and invalid sequences."""

    def test_handover(self):
        """A late report must not erase or double-count a cross-orbiter retry."""
        trace = OrbitalCustody()
        for number in range(4):
            trace.offer(4, offer(number), 0)
        trace.signal(signal(0, [1, 2, 1]), 0.25)
        trace.offer(4, offer(0), 1)
        trace.offer(5, offer(1), 1.125)
        trace.signal(signal(0, [4]), 1.25)
        summary = trace.summary()
        self.assertEqual(summary["unique"], 4)
        self.assertEqual(summary["accepted"], 4)
        self.assertEqual(summary["same_orbiter"], 1)
        self.assertEqual(summary["different_orbiter"], 1)
        self.assertEqual(summary["after_report"], 1)
        self.assertEqual(summary["retry_ms"], [1000, 1062.5, 1125])
        self.assertEqual(summary["first_accept_ms"], [250, 750, 1250])
        self.assertEqual(summary["accept_at_least_1s"], 2)

    def test_invalid(self):
        """Never treat an unknown, ambiguous or refused record as accepted."""
        trace = OrbitalCustody()
        trace.offer(4, offer(0), 0)
        with self.assertRaises(AssertionError):
            trace.offer(4, offer(0, source=11), 0.1)
        for wire in [signal(1, [1]), signal(0, [0]), signal(0, [1, 1]), signal(0, [1], -1)]:
            with self.assertRaises(AssertionError):
                trace.signal(wire, 0.2)
        self.assertEqual(trace.summary()["accepted"], 0)


class Lunar(unittest.TestCase):
    """Exercise the handover constraints and protection gate."""

    def test_visibility(self):
        """Cover the days used by the run, including both slot edges."""
        for day in range(3):
            schedule = passes(day)
            self.assertEqual({p[1] for p in schedule}, {4, 5, 6})
            self.assertEqual({p[2] for p in schedule}, {7, 8, 9, 10})
            for epoch, orb, site, _ in schedule:
                for delta in (0, 12):
                    m, e, u, d, f = geometry(epoch + delta, orb, site)
                    self.assertTrue(m > 10 and e > 15 and 300 - 1e-6 <= u < 310)
                    self.assertTrue(1.24 < d / LIGHT < 1.3 and 0 < f / 200000 < 0.11)

    def test_switch(self):
        """Use the new route at the slot boundary with packets in flight."""
        sw = Switch(40000, 12, {})
        sw.t0 = 100
        for i in range(9):
            self.assertEqual(sw.contact(100 + 12 * i)[:2], sw.calendar[i][1:3])
            self.assertEqual(sw.contact(111.999 + 12 * i)[:2], sw.calendar[i][1:3])
            sw.pending += 1
        self.assertEqual([x["in_flight"] for x in sw.log], list(range(9)))

    def test_header(self):
        """Require both block types on media and administrative flags on replies."""
        p = [7, 0, 0, [2, [50, 1]]]
        body = [1, 1, 0, 0, bytes(43)]
        self.assertEqual(header(cbor2.dumps([p, [11], [12], body])), (50, "media", 3))
        self.assertEqual(
            header(cbor2.dumps([p, [1, 1, 0, 0, b"BPK1" + bytes(4481)]])), (50, "setup", 4485 - 40)
        )
        for parts in ([], [[11]], [[12]]):
            with self.assertRaises(AssertionError):
                header(cbor2.dumps([p, *parts, body]))
        p[3][1][1] = 0
        with self.assertRaises(AssertionError):
            header(cbor2.dumps([p, body]))
        p[1] = 2
        self.assertEqual(header(cbor2.dumps([p, body])), (50, "control", 0))
        self.assertEqual(span([3, 1, 2]), [1, 2, 3])


def verify(file):
    """Check a full run before publishing video or statistics."""
    m = json.loads(Path(file).read_text())
    require(
        m["cosmos"] and m["octets"] == 73764301 and m["drain_s"] >= m["delivery_s"] > 0, "completion"
    )
    require(
        m["sha256"] == "1a1eb8934cc072bdb14daa8f2bdb7390af56bdb722ac0e7cf38af1f478815e1e", "source"
    )
    require(len(m["usage"]) == 11 and m["peak_flight"] > 0, "node coverage")
    contacts = m["contacts"]
    require(
        {c["orbiter"] for c in contacts} == {4, 5, 6}
        and {c["station"] for c in contacts} == {7, 8, 9, 10},
        "route coverage",
    )
    require(any(c["in_flight"] for c in contacts[1:]), "no overlap")
    for k, d in m["links"].items():
        i, j = map(int, k.split("-"))
        require(d["packets"] and d["observed_ms"][1] >= d["delay_ms"][1], "delay")
        if i < j:
            require(
                0 < d["efficiency_pct"] <= 100 and m["links"][f"{j}-{i}"]["bp"] > 0, "link accounting"
            )
    require(
        sum(m["links"][f"{s}-11"]["useful_bytes"] for s in range(7, 11)) >= m["octets"],
        "incomplete paths",
    )


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        verify(sys.argv.pop(1))
    unittest.main()
