# SPDX-License-Identifier: Apache-2.0
"""Offline checks for the local COSMOS bundle reception observer."""

import base64
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cbor2

from crew.tracker import Tracker, reception, sequence


def decode(report):
    """Decode the same administrative record bytes offered by the viewer."""
    return cbor2.loads(base64.b64decode(report, validate=True))


class Reports(unittest.TestCase):
    """Check ranges, per-suit identities, handover and suppression of stale traffic."""

    def test_gaps(self):
        """Out-of-order arrivals, gaps and repeats stay compact."""
        self.assertEqual(sequence({21, 2, 3, 7, 8, 20}), (2, [2, 3, 2, 11, 2]))
        rows = [((10, 0, i), 120) for i in (0, 3, 3, 2)] + [((12, 0, 2), 80)]
        self.assertEqual(decode(reception(rows)), [14, {0: [
            [[2, [10, 0]], 0, [1, 1, 2]], [[2, [12, 0]], 2, [1]]
        ]}])

    def test_wrong_stream(self):
        """Refuse identities and clocks outside this lab's three-suit profile."""
        for key in ((11, 1, 0), (9, 0, 1), (10, 0, -1), (12, 0, 2**64)):
            with self.assertRaises(ValueError):
                reception([(key, 12)])

    def test_switch(self):
        """Keep custody separate from media and advance the cursor across epochs."""
        switch = SimpleNamespace(t0=12, slot=4, pending=5,
                                 calendar=[(30, 4, 7, 0), (65, 5, 9, 0)],
                                 links={(12, 2): [1], (2, 12): [1]},
                                 readings={(12, 2): [((11, 0, 9), 3)]})
        observer = Tracker()
        contact = SimpleNamespace(OMEGA=.001, SITES={}, downstream=lambda a, b: a == 12)
        with tempfile.TemporaryDirectory() as tmp, patch.dict("sys.modules", contact=contact):
            def sample(now):
                """Re-read the snapshot offered to all clients."""
                observer.sample(Path(tmp), switch, now, {2: 2}, 1600)
                return json.loads((Path(tmp) / "network.json").read_text())

            first = sample(12.5)
            self.assertEqual(first["edges"][1], [2, 12, 1, False, None])
            self.assertEqual(first["reports"], 1)
            self.assertEqual(sample(13)["edges"], [])
            switch.links[12, 2].append(1)
            switch.readings[12, 2].append(((11, 0, 10), 2))
            last = sample(16.25)
            self.assertEqual((last["orbiter"], last["station"], last["epoch"]), (5, 9, 65.25))
            self.assertEqual(last["reports"], 2)
            self.assertEqual(decode(last["edges"][0][-1])[1][0][0][1], 10)
