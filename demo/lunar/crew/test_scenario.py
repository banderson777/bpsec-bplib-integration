# SPDX-License-Identifier: Apache-2.0
"""Topology, contact recovery and bounded receiver regression tests."""

import asyncio
from collections import defaultdict
import unittest

from crew.scenario import default, validate, MOC, RELAYS, SUITS
from contact import FinalOrder, Switch


class Configuration(unittest.TestCase):
    """Reject impossible roles and destinations before starting workers."""

    def test_sizes(self):
        """All enabled nodes must have a native worker and telemetry destination."""
        for count in range(4):
            for orbits in range(1, 7):
                c = default()
                c["nodes"] = {str(i): dict(implementation="c", owner="ESA", telemetry=["ESA"],
                                          science=[], video=[])
                              for i in (*SUITS[:count], 2, 3, *RELAYS[:orbits], 10, MOC["ESA"])}
                self.assertEqual(len(validate(c)), count + orbits + 4)
        self.assertTrue(all(v["implementation"] == "c" for v in validate(default()).values()))

    def test_rejections(self):
        """Prevent arbitrary executables, empty telemetry, disabled MOCs and invalid roles."""
        for node, key, value in [(2,"implementation","/bin/sh"), (11,"implementation","ion"),
                                 (4,"science",["NASA"]), (2,"video",["NASA"]),
                                 (1,"science",["ESA"]), (1,"telemetry",[]),
                                 (3,"telemetry",["NASA","NASA"]), (11,"owner","ESA")]:
            c = default()
            c["nodes"][str(node)][key] = value
            with self.assertRaises(ValueError):
                validate(c)
        for ids in [(7,8,9,10), (11,), (4,), (1,), (3,)]:
            c = default()
            for i in ids:
                del c["nodes"][str(i)]
            with self.assertRaises(ValueError):
                validate(c)


class Receiver(unittest.IsolatedAsyncioTestCase):
    """Only data consumes receive slots. End markers cannot wait forever."""

    async def test_window(self):
        """Two stations compete for a single shared Houston credit."""
        sw = Switch(0, 4, {})
        sw.downlink = type("Serializer", (), {"free": defaultdict(float)})()
        sw.credits = 1
        await sw.local_ready(9, 11)
        pending = asyncio.create_task(sw.local_ready(10, 11))
        await asyncio.sleep(0)
        self.assertFalse(pending.done())
        await sw.local_ready(2, 3)
        sw.windows[11].release()
        await asyncio.wait_for(pending, 1)

    async def test_end_marker(self):
        """Handle out-of-order receipts, duplicates and a permanent gap."""
        sw = Switch(0, 4, {})
        order = FinalOrder()
        q = asyncio.Queue()
        order.admit(2)
        order.admit(2)
        order.admit(100000)
        task = asyncio.create_task(sw.finish_offer(order, 3, q, "end"))
        await asyncio.sleep(.01)
        self.assertTrue(q.empty())
        order.admit(1)
        await task
        self.assertEqual(q.get_nowait(), "end")
        self.assertFalse(order.ahead)
        self.assertEqual(sw.events["marker_timeouts"], 0)
        await asyncio.wait_for(sw.finish_offer(order, 5, q, "gap"), 1)
        self.assertEqual(q.get_nowait(), "gap")
        self.assertEqual(sw.events["marker_timeouts"], 1)
