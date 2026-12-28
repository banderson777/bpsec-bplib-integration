# SPDX-License-Identifier: Apache-2.0
"""Bridge cFE worker FIFOs to the shared lunar contact schedule."""

import base64
import heapq
import os
import shutil
import socket
import struct
import subprocess
import time
from collections import Counter, defaultdict
from pathlib import Path

import cbor2

from crew.downlink import Downlink, IDENTITIES
from crew.uhd_results import stats


def rpc(sock, request):
    """Exchange one bounded datagram. Never retry an ambiguous dequeue."""
    sock.sendall(request)
    data = sock.recv(16384)
    if not data:
        raise RuntimeError("native downlink worker closed its channel")
    return data


class Native(Downlink):
    """Keep scheduling metadata here. Payloads wait at each node in native memory."""

    def __init__(self, switch, mode, mbps, slots, stack):
        super().__init__(switch, mode, mbps, slots)
        self.key = os.urandom(32)
        self.sockets = {}
        self.companions = {}
        self.stack = stack
        self.hops = defaultdict(list)
        self.calls = Counter()
        self.receipts = Counter()
        self.root = Path(__file__).resolve().parent.parent

    def connect(self, i, node=None, env=None):
        """Pass only one private socket to a cFE library or external station companion."""
        local, peer = socket.socketpair(type=socket.SOCK_SEQPACKET)
        self.stack.callback(local.close)
        local.settimeout(3)
        self.sockets[i] = local
        if node is None:
            with peer:
                process = self.stack.enter_context(subprocess.Popen(
                    [self.root / "lunar_adapter"], stdin=peer))
                self.stack.callback(local.close)
                self.companions[i] = process
            return
        self.stack.callback(peer.close)
        language = "rust" if i in (2, 10) else "c"
        shutil.copy2(self.root / f"lunar_{language}.so", node / "cf/lunar_aux.so")
        startup = node / "cf/cfe_es_startup.scr"
        startup.write_text("CFE_LIB, lunar_aux, Lunar_Init, LUNAR_AUX, 0, 0, 0x0, 0;\n"
                           + startup.read_text())
        env["LUNAR_AUX_FD"] = str(peer.fileno())
        return peer

    def start(self):
        """Require positive readiness from all thirteen independent endpoints."""
        for i in (7, 8):
            self.connect(i)
        for i in IDENTITIES:
            expected = b"S" if i in (2, 10) else b"K"
            if rpc(self.sockets[i], struct.pack(">BH", i, self.slots) + self.key) != expected:
                raise RuntimeError(f"native worker mismatch at node {i}")
            self.sockets[i].settimeout(1)
        self.key = None

    def admit(self, i, request, item):
        """Verify native queue acceptance and track only the corresponding ticket."""
        serial, source, kind, created, length = item
        response = rpc(self.sockets[i], request)
        self.calls[i] += 1
        state, size = struct.unpack(">cH", response[:3])
        if not length:
            self.counts[kind]["generated"] += 1
            self.counts[kind]["bytes"] += size
        elif length != size:
            raise ValueError("forwarding changed frame length")
        if state == b"X" and i != 11:
            self.counts[kind]["dropped"] += 1
        elif state == b"Q" and i != 11:
            self.queues[i].append((serial, source, kind, created, size))
            self.peak[i] = max(self.peak[i], len(self.queues[i]))
        elif state == b"D" and i == 11:
            self.receipts[f"{source}-{kind}"] += 1
            self.counts[kind]["delivered"] += 1
            self.latency[kind].append(1000*(time.monotonic()-created))
            if kind == "telemetry":
                self.latest[source] = cbor2.loads(response[3:])
            else:
                self.arrived.append([source, base64.b64encode(response[3:]).decode("ascii")])
        else:
            raise ValueError("unexpected native queue result")
        return response[3:]

    def generate(self, i, kind, data, now):
        """Submit measurements to the observing node, never a Python-built bundle."""
        self.serial += 1
        return self.admit(i, (b"R" if kind == "report" else b"T") + data,
                          (self.serial, i, kind, now, 0))

    def reception(self, node, rows, now):
        """Use the native record for both the tracker and the reporting queue."""
        if node == 11 or not self.generating or self.mode not in ("report", "both"):
            from crew.tracker import reception
            return reception(rows)
        for start in range(0, len(rows), 512):
            data = bytearray()
            for (source, stamp, number), _ in rows[start:start+512]:
                if stamp != 0 or source not in (10, 11, 12):
                    raise ValueError("unexpected lunar sequence")
                data.extend(struct.pack(">BQ", source, number))
            body = self.generate(node, "report", data, now)
        # The local observer presents one record per link and scan.
        if len(rows) > 512:
            from crew.tracker import reception
            return reception(rows)
        return base64.b64encode(body).decode("ascii")

    def sample(self, now, current, queues, edges):
        """Supply raw elapsed time, CPU, RSS, thread count and pending custody."""
        if self.generating and self.mode in ("telemetry", "both"):
            for i in self.queues:
                cpu, rss, tasks = current[i]
                data = struct.pack(">5Q", round((now-self.sw.t0)*1000), round(cpu*1000),
                                   rss, tasks, queues.get(i, 2**64-1))
                self.generate(i, "telemetry", data, now)

    def step(self, now):
        """Only request a native dequeue when the directed serializer is idle."""
        while self.pending and self.pending[0][0] <= now:
            _, item, i, j = heapq.heappop(self.pending)
            ticket, wire, sent = item[0], item[1], item[3]
            self.admit(j, b"I"+wire, ticket)
            self.moves[i, j, ticket[2]] += 1
            self.hops[f"{i}-{j}"].append(1000*(time.monotonic()-sent))
        for i, queue in self.queues.items():
            if not queue or len(self.pending) >= 4096:
                continue
            now = time.monotonic()
            route = self.route(i, now)
            if route is None or self.free[i, route[0]] > now:
                continue
            j, delay = route
            ticket = queue.popleft()
            _, source, kind, _, size = ticket
            wire = rpc(self.sockets[i], b"P")
            if len(wire) != size or wire[:2] != bytes([source])+kind[0].upper().encode():
                raise ValueError("native FIFO mismatch")
            now = time.monotonic()
            wait = self.reserve(i, j, size, now, kind)
            heapq.heappush(self.pending, (now+wait+delay, (ticket, wire, kind, now), i, j))

    def summary(self):
        """Check the native backlogs and separate thread CPU from simulator CPU."""
        for i, sock in self.sockets.items():
            count, cpu = struct.unpack(">HQ", rpc(sock, b"U"))
            if count != len(self.queues.get(i, ())):
                raise ValueError("native FIFO accounting mismatch")
            self.cpu_ns[i] = cpu
        result = super().summary()
        result.update(engine="native", workers=len(self.sockets), receipts=self.receipts,
                      admissions=self.calls, hop_ms={k:stats(v) for k,v in self.hops.items()})
        return result
