# SPDX-License-Identifier: Apache-2.0
"""Exercise the actual cFE libraries over private datagrams on Linux."""

import base64
import ctypes
import hashlib
import hmac
import os
import socket
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from crew.downlink import unpack
from crew.native import rpc
from crew.tracker import reception


class Workers(unittest.TestCase):
    """Run the same wire and queue tests against both native implementations."""

    @classmethod
    def setUpClass(cls):
        """Build only in scratch space."""
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        subprocess.run(["bash", Path(__file__).with_name("build_aux.sh"), tmp.name], check=True)
        cls.libs = {k: ctypes.CDLL(str(Path(tmp.name) / f"lunar_{k}.so")) for k in ("c","rust")}
        cls.key = os.urandom(32)

    def start(self, language, node, slots=1, key=None):
        """Give the worker its own descriptor, as the cFE loader does."""
        local, peer = socket.socketpair(type=socket.SOCK_SEQPACKET)
        self.addCleanup(local.close)
        local.settimeout(2)
        with patch.dict(os.environ, LUNAR_AUX_FD=str(peer.detach())):
            self.assertEqual(self.libs[language].Lunar_Init(), 0)
        ready = rpc(local, struct.pack(">BH", node, slots) + (key or self.key))
        self.assertEqual(ready, b"S" if language == "rust" else b"K")
        return local

    def test_invalid_init(self):
        """Fail closed before loading an invalid node, queue bound or incomplete key."""
        for lang in self.libs:
            for init in (b"short", bytes(35), struct.pack(">BH", 2, 2049)+self.key):
                with self.subTest(language=lang, size=len(init)):
                    local, peer = socket.socketpair(type=socket.SOCK_SEQPACKET)
                    with local, patch.dict(os.environ, LUNAR_AUX_FD=str(peer.detach())):
                        local.settimeout(1)
                        self.assertEqual(self.libs[lang].Lunar_Init(), 0)
                        with self.assertRaises(RuntimeError):
                            rpc(local, init)

    def test_reports(self):
        """Compare compressed gaps, duplicates, ordering and uint64 extremes to the observer."""
        for lang in self.libs:
            node = self.start(lang, 2)
            for serial, pairs in enumerate((
                [(12, 5), (10, 4), (10, 2), (10, 4), (10, 1), (11, 2**64-1), (11, 0)],
                [(10, 2*i) for i in range(512)],
            ), 1):
                obs = [((s,0,n), 99) for s,n in pairs]
                data = b"".join(struct.pack(">BQ", s,n) for s,n in pairs)
                expected = base64.b64decode(reception(obs))
                self.assertEqual(rpc(node, b"R"+data)[3:], expected)
                frame = rpc(node, b"P")
                self.assertEqual(hmac.digest(self.key, frame[:-32], hashlib.sha256), frame[-32:])
                self.assertEqual(unpack(frame[20:-32], 2, serial, "report")[0], expected)

    def test_mixed(self):
        """One-slot backpressure, mixed forwarding, exact preservation and Houston delivery."""
        for a,b in (("c","rust"), ("rust","c")):
            src, relay, sink = self.start(a,2), self.start(b,3), self.start(a,11)
            data = b"T"+struct.pack(">5Q", 300,10,120000,4,2**64-1)
            first = rpc(src, data)
            self.assertEqual(first[:1], b"Q")
            self.assertEqual(rpc(src, data)[:1], b"X")
            self.assertEqual(struct.unpack(">HQ", rpc(src, b"U"))[0], 1)
            packet = rpc(src, b"P")
            self.assertEqual(unpack(packet[20:-32], 2, 1, "telemetry")[1],
                             [2,300,10,120000,4,None])
            self.assertEqual(rpc(relay, b"I"+packet), first)
            self.assertEqual(rpc(relay, b"P"), packet)
            self.assertEqual(rpc(sink, b"I"+packet), b"D"+first[1:])
            self.assertEqual(struct.unpack(">HQ", rpc(src, b"U"))[0], 0)

    def test_invalid(self):
        """Reject malformed requests, wrong keys and altered BP data, CRCs and tags."""
        src = self.start("rust", 2)
        rpc(src, b"T"+bytes(40))
        wire = rpc(src, b"P")
        for lang in self.libs:
            for request in (b"R", b"R"+bytes(9), b"R"+bytes(9*513), b"T"+bytes(41), b"I"+wire[:-1]):
                with self.assertRaises(RuntimeError):
                    rpc(self.start(lang, 3), request)
            with self.assertRaises(RuntimeError):
                rpc(self.start(lang, 11, key=os.urandom(32)), b"I"+wire)
            for index in (0, 1, 19, 22, -37, -34, -1):
                changed = bytearray(wire)
                changed[index] ^= 1
                if index in (22, -34):
                    changed[-32:] = hmac.digest(self.key, changed[:-32], hashlib.sha256)
                with self.assertRaises(RuntimeError):
                    rpc(self.start(lang, 11), b"I"+changed)


if __name__ == "__main__":
    unittest.main()
