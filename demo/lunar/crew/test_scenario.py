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


class Interfaces(unittest.TestCase):
    """Contact negotiation, rate accounting and visibility-independent failures."""

    def test_slow_receiver(self):
        """Faster Ka transmission cannot bypass the receiver's S-band ceiling."""
        from crew.radio import DEFAULT, Radio
        src = dict(DEFAULT,tx={"Ka-band":500,"S-band":10},rx={"X-band":50})
        dst = dict(DEFAULT,tx={"X-band":80},rx={"S-band":5})
        radio = Radio({4:dict(radio=src), 7:dict(radio=dst)})
        self.assertTrue(radio.duplex(4,7))
        slot = radio.quote(4,7,625000,0)
        self.assertEqual(slot,(1,0,"S-band"))
        self.assertEqual(radio.book(4,7,625000,slot),1)
        self.assertEqual(radio.quote(7,4,625000,0),(.1,0,"X-band"))

    def test_share(self):
        """Serialize common interfaces but permit genuinely different bands in parallel."""
        from crew.radio import DEFAULT, Radio
        radio = Radio({n:dict(radio=dict(DEFAULT,tx={"S-band":10,"X-band":5},
                                                 rx={"S-band":10,"X-band":5}))
                       for n in (4,5,7,8)})
        radio.book(4,7,1250000,radio.quote(4,7,1250000,0))
        for pair in ((4,8),(5,7)):
            self.assertEqual(radio.quote(*pair,62500,0),(.1,0,"X-band"))
        self.assertEqual(radio.quote(5,8,62500,0),(.05,0,"S-band"))

    def test_invalid(self):
        """Reject incompatible mandatory paths, invalid quotas and nonfinite rates."""
        from crew.radio import DEFAULT
        for bad in [dict(storage_mib=0),dict(storage_mib=True),dict(storage_mib=1.2),
                    dict(tx={}),dict(rx={"S-band":.0001}),dict(send=["bad"]),
                    dict(rx={"S-band":float("nan")}),dict(send=["UDPCL"]),
                    dict(tx={"Ka-band":500}),dict(receive=["SPP"])]:
            c=default()
            c["nodes"]["2"]["radio"]=dict(DEFAULT,**bad)
            with self.assertRaises(ValueError):
                validate(c)

    def test_directional(self):
        """Sender preference can select a different CLA from the custody direction."""
        from crew.radio import DEFAULT, Radio
        r = Radio({2:dict(radio=dict(DEFAULT,send=["EPP","SPP"],receive=["MTCP"])),
                   3:dict(radio=dict(DEFAULT,send=["MTCP"],receive=["SPP"]))})
        self.assertEqual(r.links[2,3][0],"SPP")
        self.assertEqual(r.links[3,2][0],"MTCP")
