# SPDX-License-Identifier: Apache-2.0
"""Native C/Rust TCPCL, BCB and persistent custody tests on Linux loopback."""

import base64
import ctypes
import os
import socket
import sqlite3
import struct
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import cbor2

from crew.audit_custody import unseal
from crew.native import Native, exchange, initialize, pair, provision_keys, rpc, transfers
from crew.tracker import reception


class Workers(unittest.TestCase):
    """Load each real shared library and exercise both directions on TCP."""

    @classmethod
    def setUpClass(cls):
        """Build both transports against the integration and Rust sources."""
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        subprocess.run(["bash", Path(__file__).with_name("build_aux.sh"), tmp.name], check=True)
        cls.libs = {k:ctypes.CDLL(str(Path(tmp.name)/f"lunar_{k}.so")) for k in ("c","rust")}

    def setUp(self):
        """Use independent credentials and SQLite files in each test."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.keys = provision_keys(self.root)
        self.sockets = {}

    def start(self, lang, node, slots=8, keys=None):
        """Initialize an isolated native worker as the cFE host would."""
        local, peer = socket.socketpair(type=socket.SOCK_SEQPACKET)
        self.addCleanup(local.close)
        local.settimeout(4)
        with patch.dict(os.environ, LUNAR_AUX_FD=str(peer.detach())):
            self.assertEqual(self.libs[lang].Lunar_Init(), 0)
        ready = initialize(local,self.root,keys or self.keys,node,slots)
        self.assertEqual(ready, b"S" if lang == "rust" else b"K")
        self.sockets[node] = local
        return local

    def db(self, node, sql, *args):
        """Inspect committed records from an independent database connection."""
        with closing(sqlite3.connect(self.root/f"aux{node}.db", isolation_level=None)) as db:
            return db.execute(sql, args).fetchall()

    def stop(self):
        """Wait for each private descriptor to close before reopening its database."""
        for sock in self.sockets.values():
            sock.shutdown(socket.SHUT_WR)
            self.assertEqual(sock.recv(1), b"")
            sock.close()
        self.sockets.clear()

    def test_identity(self):
        """Reject invalid bounds and refuse to restart a store with changed credentials."""
        for slots in (0,2049):
            with self.assertRaises(RuntimeError):
                self.start("rust",2,slots)
        self.start("c",2)
        self.stop()
        changed = self.keys.copy()
        changed[2] = os.urandom(32)
        with self.assertRaises(RuntimeError):
            self.start("c",2,keys=changed)

    def test_worker_niceness(self):
        """Only a bounded positive reduction in worker priority is accepted."""
        for value in ("", "0", "-1", "2 ", "20", "100"):
            with self.subTest(value=value), patch.dict(os.environ, LUNAR_AUX_NICE=value):
                with self.assertRaises(RuntimeError):
                    self.start("rust", 2)
        for value in ("1", "2", "10", "19"):
            with patch.dict(os.environ, LUNAR_AUX_NICE=value):
                self.start("c", 3)
                self.stop()

    def test_mixed_pairs(self):
        """Two independent admissions followed by a shared receiver retain custody order."""
        for node, lang in ((1, "c"), (2, "rust"), (3, "c"), (10, "rust")):
            self.start(lang, node)
        jobs = []
        for i, j in ((1, 2), (10, 3), (2, 3)):
            pair(self.sockets, i, j)
            row = rpc(self.sockets[i], b"T" + bytes(40))
            ticket = Native.ticket(row[3:22], 0, 0)
            digest = rpc(self.sockets[i], b"P" + bytes([j]) + ticket.identity)
            jobs.append((i, j, ticket, digest))
        results = list(transfers(self.sockets, jobs, 2))
        self.assertEqual([r[:1] for r in results], [b"Q"] * 3)
        reverse = [(j, i, t, None) for i, j, t, _ in jobs]
        for i, j, ticket, _ in jobs:
            key = (int.from_bytes(ticket.identity, "big"),)
            self.assertEqual(self.db(i, "SELECT state FROM bundles WHERE id=?", *key), [(0,)])
            self.assertEqual(self.db(j, "SELECT upstream FROM bundles WHERE id=?", *key), [(i,)])
        self.assertEqual(list(transfers(self.sockets, reverse, 2)), [b"K"] * 3)
        for i, j, ticket, _ in jobs:
            key = int.from_bytes(ticket.identity, "big")
            self.assertEqual(self.db(i, "SELECT state FROM bundles WHERE id=?", key), [(2,)])

    def test_pair_bound(self):
        """Check actual overlap, the serial setting and endpoint exclusivity."""
        busy = set()
        peak = []

        class Endpoint:
            """Reject a second command before reading the previous reply."""

            def sendall(self, request):
                """Simulate a worker with exactly one outstanding command."""
                if self in busy:
                    raise AssertionError("socket reused before reply")
                busy.add(self)
                peak.append(len(busy))

            def recv(self, limit):
                """Mark one command as complete."""
                busy.remove(self)
                return b"K"

        sockets = [Endpoint() for _ in range(7)]
        ticket = Native.ticket(b"T" + bytes(18), 0, 0)
        jobs = [(i, j, ticket, None) for i, j in ((1, 2), (3, 4), (5, 6), (2, 3))]
        for width in (1, 2, 3, 8):
            peak.clear()
            self.assertEqual(list(transfers(sockets, jobs, width)), [b"K"] * len(jobs))
            self.assertEqual(max(peak), 2 * min(width, 3))
            self.assertFalse(busy)
        for width in (0, 9):
            with self.assertRaises(ValueError):
                list(transfers(sockets, jobs, width))

    def test_reports(self):
        """Check sequence gaps, repeats, full queues and ciphertext against independent codecs."""
        for node,lang in ((2,"rust"),(3,"c")):
            sock = self.start(lang,node,2)
            for pairs in ([(12,5),(10,4),(10,2),(10,4),(10,1),(11,2**64-1),(11,0)],
                          [(10,2*i) for i in range(512)]):
                obs = [((s,0,n),99) for s,n in pairs]
                data = b"".join(struct.pack(">BQ",s,n) for s,n in pairs)
                expected = base64.b64decode(reception(obs))
                self.assertEqual(rpc(sock,b"R"+data)[22:],expected)
                wire = self.db(node,"SELECT wire FROM bundles ORDER BY id DESC LIMIT 1")[0][0]
                self.assertEqual(unseal(wire,self.keys[node]),expected)
                self.assertNotEqual(cbor2.loads(wire)[-1][4],expected)
            self.assertEqual(rpc(sock,b"T"+bytes(40))[:1],b"X")
            self.assertEqual(self.db(node,"SELECT count(*) FROM bundles WHERE state=0"),[(2,)])

    def test_restart_lost_signal(self):
        """Reboot before CCS, retry over a fresh session, suppress duplicates and drain."""
        for a,b in (("rust","c"),("c","rust")):
            for node,lang in ((2,a),(3,b),(11,a)):
                self.start(lang,node)
            pair(self.sockets,2,3)
            initial = rpc(self.sockets[2],b"T"+struct.pack(">5Q",300,10,120000,4,2**64-1))
            ticket = Native.ticket(initial[3:22],0,int.from_bytes(initial[1:3],"big"))
            digest = rpc(self.sockets[2],b"P\x03"+ticket.identity)
            self.assertEqual(exchange(self.sockets,2,3,ticket,digest)[:1],b"Q")
            self.assertEqual(self.db(2,"SELECT count(*) FROM bundles WHERE state=0"),[(1,)])
            self.stop()
            for node,lang in ((2,a),(3,b),(11,a)):
                self.start(lang,node)
            restored = rpc(self.sockets[2],b"L"+bytes(8))
            self.assertEqual(restored[:19],ticket.meta)
            self.assertEqual(restored[-1],3)
            pair(self.sockets,2,3)
            self.assertEqual(exchange(self.sockets,2,3,ticket,digest)[:1],b"B")
            self.assertEqual(exchange(self.sockets,3,2,ticket),b"K")
            self.assertEqual(rpc(self.sockets[2],b"L"+bytes(8)),b"E")
            wire,ack = self.db(3,"SELECT wire,ack FROM bundles ORDER BY id DESC LIMIT 1")[0]
            cte = cbor2.loads(cbor2.loads(wire)[1][4])
            self.assertEqual(cte,[int.from_bytes(ticket.identity,"big"),20,[2,[30,0]]])
            self.assertEqual(cbor2.loads(unseal(ack,self.keys[17+17*2+3])),
                             [13,{1:[[20,cte[0],[1]]]}])
            pair(self.sockets,3,11)
            digest = rpc(self.sockets[3],b"P\x0b"+ticket.identity)
            delivered = exchange(self.sockets,3,11,ticket,digest)
            self.assertEqual(cbor2.loads(delivered[5:]),[2,300,10,120000,4,None])
            self.assertEqual(exchange(self.sockets,3,11,ticket,digest)[:1],b"B")
            self.assertEqual(exchange(self.sockets,11,3,ticket),b"K")
            self.assertEqual(self.db(3,"SELECT count(*) FROM bundles WHERE state=0"),[(0,)])
            self.stop()
        self.assertEqual(self.db(11,"SELECT count(*) FROM bundles WHERE state=1"),[(2,)])

    def test_bad_data(self):
        """Even with a fresh transfer digest a damaged GCM tag cannot reach Houston."""
        src = self.start("rust",2)
        self.start("c",11)
        pair(self.sockets,2,11)
        initial = rpc(src,b"T"+bytes(40))
        ticket = Native.ticket(initial[3:22],0,0)
        wire = cbor2.loads(self.db(2,"SELECT wire FROM bundles")[0][0])
        wire[2][4] = wire[2][4][:-1]+bytes([wire[2][4][-1]^1])
        self.db(2,"UPDATE bundles SET wire=?",b"\x9f"+b"".join(map(cbor2.dumps,wire))+b"\xff")
        digest = rpc(src,b"P\x0b"+ticket.identity)
        with self.assertRaises(RuntimeError):
            exchange(self.sockets,2,11,ticket,digest)
        self.assertEqual(self.db(11,"SELECT count(*) FROM bundles"),[(0,)])
        self.assertEqual(self.db(2,"SELECT state FROM bundles"),[(0,)])

    def test_bad_signal(self):
        """A corrupted reverse acceptance cannot retire a durable sender copy."""
        src = self.start("c",3)
        self.start("rust",11)
        pair(self.sockets,3,11)
        initial = rpc(src,b"R"+struct.pack(">BQ",10,9))
        ticket = Native.ticket(initial[3:22],0,0)
        digest = rpc(src,b"P\x0b"+ticket.identity)
        self.assertEqual(exchange(self.sockets,3,11,ticket,digest)[:1],b"D")
        ack = bytearray(self.db(11,"SELECT ack FROM bundles")[0][0])
        ack[-2] ^= 1
        self.db(11,"UPDATE bundles SET ack=?",ack)
        with self.assertRaises(RuntimeError):
            exchange(self.sockets,11,3,ticket)
        self.assertEqual(self.db(3,"SELECT state FROM bundles"),[(0,)])

    def test_invalid(self):
        """Malformed record requests fail closed."""
        for node,request in enumerate((b"R",b"R"+bytes(9),b"R"+bytes(9*513),b"T"+bytes(41)),1):
            with self.assertRaises(RuntimeError):
                rpc(self.start("rust" if node%2 else "c",node),request)


if __name__ == "__main__":
    unittest.main()
