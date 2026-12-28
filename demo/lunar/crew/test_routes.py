# SPDX-License-Identifier: Apache-2.0
"""Regression checks for the campaign configuration, IPC and native dispatch."""

import ctypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import mission
from crew.server import parse_profile, publication_stats


class Paths(unittest.TestCase):
    """Check both policy implementations and all configuration choices."""

    def test_publication(self):
        """Measure adjacent publications independently of Firefox sampling."""
        timing = dict(size=[3840,2160], fps=30, published=[1,1.0625,1.1875])
        summary = publication_stats(timing)
        self.assertEqual(summary["interval_ms"], [62.5,93.75,125])
        self.assertEqual((summary["published"], summary["over_100ms"]), (3,1))
        self.assertNotIn(1.1875, summary.values())
        timing["published"].reverse()
        with self.assertRaises(ValueError):
            publication_stats(timing)

    def test_selection(self):
        """Reject malformed inputs, duplicate parameters and untrusted modes."""
        self.assertEqual(parse_profile("/wall"),("3","hybrid","c"))
        for count in range(1,7):
            for mode in ("single","multi","hybrid"):
                for engine in ("c","rust"):
                    self.assertEqual(parse_profile(f"/wall?relays={count}&routing={mode}&engine={engine}"),
                                     (str(count),mode,engine))
        for bad in ("relays=0","relays=7","relays=01","relays=2&relays=3","engine=python",
                    "routing=unknown","routing=","arbitrary=1"):
            with self.assertRaises(ValueError):
                parse_profile("/wall?"+bad)

    def test_geometry(self):
        """Require genuine visibility throughout the four-second reserved windows."""
        code = """
import contact as c, routing as rt
seen=set()
for i in range(36):
    epoch,primary,site,_ = c.passes(i//4)[i%4]
    paths = rt.visible(i)
    assert paths[0] == primary and len(paths) == len(set(paths))
    seen.update(paths)
    for offset in (0,4):
        for n in paths:
            m,e,*_ = c.geometry(epoch+offset,n,site)
            assert m>10 and e>15
            assert c.downstream(3,n) and c.downstream(n,site)
            assert not c.downstream(site,n) and not c.downstream(n,3)
        assert 1.2<rt.direct_delay(epoch+offset,site)<1.4
assert seen==set(rt.RELAYS)
"""
        for count in range(1,7):
            for mode in ("single","multi","hybrid"):
                subprocess.run([sys.executable,"-B","-c",code],check=True,
                               env=dict(os.environ,LUNAR_CONTINUOUS="0",LUNAR_ROUTING=mode,LUNAR_RELAYS=str(count)))

    def test_continuous(self):
        """Cover real rise/set transitions and empty-path handling across one lunar day."""
        code = """
import math
import contact as c, routing as rt
from crew.downlink import Downlink
sw = c.Switch(0, 4, {})
sw.t0 = 0
aux = Downlink(sw, 'both', 20, 256)
seen, sites, gaps = set(), set(), []
for k in range(256):
    start, paths, site, elevation = rt.window(k)
    assert math.isclose(start, k*rt.TICK*rt.SCALE)
    assert len(set(paths)) == len(paths) <= (1 if rt.MODE == 'single' else 2)
    sites.add(site)
    seen.update(paths)
    at = (k+.5)*rt.TICK
    assert sw.advance(at) == k
    assert sw.closed(at) == (not paths and not rt.DIRECT)
    assert sw.log[k]['slot'] == k
    if not paths:
        gaps.append(k)
        if not rt.DIRECT:
            assert aux.route(3,at) is None
    for frac in (0,.5,1):
        for n in paths:
            t = start + frac*rt.TICK*rt.SCALE
            m,e,*_ = c.geometry(t,n,site)
            assert m >= 10 and e >= 10 and rt.earth_clear(t,n)
assert sites == set(c.SITES) and seen == set(rt.RELAYS)
assert bool(gaps) == (rt.COUNT <= 2)
assert not rt.earth_clear(math.pi/rt.OMEGA, 4)
"""
        for count in range(1,7):
            for mode in ("single","multi","hybrid"):
                with self.subTest(count=count, mode=mode):
                    env = dict(os.environ, LUNAR_CONTINUOUS="1", LUNAR_ROUTING=mode,
                               LUNAR_RELAYS=str(count), LUNAR_TIME_SCALE="3600")
                    subprocess.run([sys.executable, "-B", "-c", code], check=True, env=env)

    def test_native(self):
        """Both selectors prefer the same stream path and offload a congested link."""
        here = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as tmp:
            for engine, compiler in (("c",["cc","-shared","-fPIC"]),
                                     ("rs",["rustc","--crate-type=cdylib","--edition=2021"])):
                out = Path(tmp)/f"selector_{engine}.so"
                subprocess.run([*compiler,here/f"route.{engine}","-o",out],check=True)
                fn = ctypes.CDLL(str(out)).lunar_route
                fn.argtypes = [ctypes.POINTER(ctypes.c_uint64),ctypes.c_uint32,
                               ctypes.c_uint32,ctypes.c_uint64]
                fn.restype = ctypes.c_uint32
                for n in range(1,8):
                    delays = (ctypes.c_uint64*n)(*range(n))
                    for stream in range(12):
                        self.assertEqual(fn(delays,n,stream,100),stream%n)
                        self.assertEqual(fn(delays,n,stream,0),0)
                self.assertEqual(fn(None,0,0,0),2**32-1)
                self.assertEqual(fn(delays,8,0,0),2**32-1)

    def test_ipc(self):
        """Simulate the colliding ftok inputs that stopped the first 16-node launch."""
        with tempfile.TemporaryDirectory() as tmp:
            nodes = {n: Path(tmp)/str(n) for n in range(16)}
            for p in nodes.values():
                p.mkdir()
            first = nodes[0]/".cdskeyfile"
            first.touch()
            os.link(first,nodes[9]/".resetkeyfile")
            mission.reserve_ipc(nodes)
            keys = {f.stat().st_ino & 65535 for n in nodes.values() for f in n.glob(".*keyfile")}
            self.assertEqual(len(keys),48)

class Reconnect(unittest.IsolatedAsyncioTestCase):
    """Reproduce a close while the Canberra induct owes a transfer ACK."""

    async def test_canberra(self):
        import asyncio
        import struct
        from unittest.mock import patch
        import contact as c

        sw = c.Switch(0, 4, {})
        key = (10, True, 40)
        sw.out[key].put_nowait((b"flight", 4, c.clock()))
        sw.out[key].put_nowait((b"next", 4, c.clock()))

        class Writer:
            def __init__(self):
                self.sent = asyncio.Queue()

            def write(self, data):
                if data[0] == 1:
                    self.sent.put_nowait(data[22:])

            async def drain(self):
                pass

        async def connect():
            r, w = asyncio.StreamReader(), Writer()
            eid = f"ipn:{c.EID[10]}.0".encode()
            r.feed_data(b"dtn!\x04\x00" + struct.pack("!BHQQH", 7,0,16384,17000,len(eid))
                        + eid + bytes(4))
            session = asyncio.create_task(sw.session(10,True,40,r,w))
            self.assertEqual(await asyncio.wait_for(w.sent.get(), 1), b"flight")
            return r,w,session

        with patch.object(c.rt, "ACTIVE", True), patch.object(c.rt, "CONTINUOUS", True):
            r,w,task = await connect()
            r.feed_data(bytes([5,0,0]))
            await asyncio.wait_for(task, 2)
            self.assertEqual(sw.unconfirmed[key][0], b"flight")
            r,w,task = await connect()
            r.feed_data(struct.pack("!BBQQ",2,3,0,6))
            self.assertEqual(await asyncio.wait_for(w.sent.get(), 1), b"next")
            r.feed_data(struct.pack("!BBQQ",2,3,1,4) + bytes([5,0,0]))
            await asyncio.wait_for(task, 2)
            self.assertEqual(sw.events["tcpcl_replayed"], 1)
            self.assertFalse(sw.unconfirmed)
            self.assertFalse(sw.errors)
