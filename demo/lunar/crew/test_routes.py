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
                               env=dict(os.environ,LUNAR_ROUTING=mode,LUNAR_RELAYS=str(count)))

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
