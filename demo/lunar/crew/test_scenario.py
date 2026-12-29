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

class Downlinks(unittest.TestCase):
    """Prevent avoidable head-of-line stalls with independent receiving antennas."""

    def setUp(self):
        """Two visible sites, two relay senders and a shared MOC."""
        from collections import Counter
        from types import SimpleNamespace
        from crew.scenario import Network
        from crew.radio import DEFAULT, Radio
        n = self.net = Network.__new__(Network)
        n.rt = SimpleNamespace(SCALE=3600,earth_clear=lambda e,i:True)
        n.start = 0
        n.used = Counter()
        n.sites = [7,8]
        n.geometry = lambda e,i,j:(0,40 if j==7 else 15)
        n.radio = Radio({i:dict(radio=dict(DEFAULT,rx={"S-band":5}))
                         for i in (4,5,7,8,11)})

    def test_free_receiver(self):
        """Prefer high elevation on ties, then use the idle visible receiver."""
        n = self.net
        self.assertEqual(n.station(0,4,11,6250),7)
        self.assertAlmostEqual(n.radio.book(4,7,6250,n.radio.quote(4,7,6250,0)),.01)
        self.assertEqual(n.station(0,5,11,6250),8)
        self.assertEqual(n.station(.01,5,11,6250),7)
        n.used[8]=2000
        self.assertEqual(n.station(0,5,11,6250),7)
        n.used[7]=2000
        self.assertIsNone(n.station(0,5,11,6250))

    def test_setting_station(self):
        """Skip contacts that close during serialization or lack a return path."""
        n = self.net
        n.geometry = lambda e,i,j:(0,8 if e>=30 and j==7 else 30)
        self.assertEqual(n.station(0,4,11,6250),8)
        del n.radio.links[8,4]
        self.assertIsNone(n.station(0,4,11,6250))
        self.assertEqual(n.station(0,4,11,1250),7)
        n.rt.earth_clear = lambda e,i:False
        self.assertIsNone(n.station(0,4,11,1250))

    def test_target(self):
        """Account for each copy of the same video and validate the optional override."""
        from crew.scenario import playback_target
        c = default()
        for value in (0,1499,5501,False,1700.25,"2250"):
            with self.assertRaises(ValueError):
                validate(dict(c,playout_ms=value))
        for value in (1500,5500):
            validate(dict(c,playout_ms=value))
        videos = {1:[bytes(7000)]}
        nodes = {1:dict(video=["NASA"])}
        options = (videos,nodes,self.net.radio)
        self.assertEqual(playback_target(c,*options),2250)
        nodes[1]["video"] += ["ESA","JAXA"]
        self.assertEqual(playback_target(c,*options),2500)
        self.assertEqual(playback_target(dict(c,playout_ms=3100),*options),3100)

    def test_clocked_publication(self):
        """Never publish early and retain exact bytes and sequence on late frames."""
        import struct
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from crew.agency_video import publish
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"camera.frame"
            with patch("crew.agency_video.time.monotonic",side_effect=[10,13.5,14,14]), \
                    patch("crew.agency_video.time.sleep") as wait:
                self.assertEqual(publish(path,30,b"first",10,2.5),(3.5,2500))
                wait.assert_called_once_with(3.5)
                self.assertEqual(path.read_bytes(),struct.pack(">I",31)+b"first")
                publish(path,31,b"late",10,2.5)
                wait.assert_called_with(0)
                self.assertEqual(path.read_bytes(),struct.pack(">I",32)+b"late")
                self.assertFalse(path.with_suffix(".tmp").exists())

class ChainTests(unittest.TestCase):
    """Only application responses can advance a route and its reverse release counts."""

    def setUp(self):
        """One data bundle, a rover and a receiving MOC."""
        from crew.scenario import Receipts
        from crew.native import Ticket
        self.audit=Receipts()
        self.packet=Ticket(bytes(19)+bytes([11]),1,"V",0,128)
        self.edges={k:{"count":1} for k in ("1-2","2-11","2-1","11-2")}

    def test_receiver_chain(self):
        """Reconcile hops even if the first custody reply is the last to return."""
        a=self.audit
        a.accept(self.packet,1,2,False)
        self.assertFalse(a.latest)
        a.accept(self.packet,2,11,True)
        a.release(11,2)
        with self.assertRaises(RuntimeError):
            a.check(self.edges,1)
        a.release(2,1)
        a.check(self.edges,1)
        self.assertEqual(a.latest["1-11"],(1,2,11))
        self.assertEqual(a.routes,{"video/1-2-11":1})
        self.assertEqual(a.links["11-2"],{"custody":1})

    def test_discontinuity(self):
        """Reject a skipped hop, a loop or delivery at the wrong destination."""
        for i,j,done in [(1,11,True),(2,1,False),(2,3,True),(2,11,False)]:
            self.audit.accept(self.packet,1,2,False)
            with self.assertRaises(RuntimeError):
                self.audit.accept(self.packet,i,j,done)
