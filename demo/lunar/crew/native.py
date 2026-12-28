# SPDX-License-Identifier: Apache-2.0
"""Bridge cFE worker FIFOs to the shared lunar contact schedule."""

import asyncio
import copy
import threading
import array
import base64
import heapq
import itertools
import os
import shutil
import socket
import struct
import subprocess
import time
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import NamedTuple

import cbor2
import routing as rt

from crew.downlink import Downlink, IDENTITIES
from crew.uhd_results import stats


def rpc(sock, request):
    """Exchange one bounded datagram. Never retry an ambiguous dequeue."""
    sock.sendall(request)
    data = sock.recv(16384)
    if not data:
        raise RuntimeError("native downlink worker closed its channel")
    return data


class Ticket(NamedTuple):
    """Local scheduling metadata, without any application or TCPCL payload."""

    meta: bytes
    source: int
    kind: str
    created: float
    size: int
    peer: int = 0

    @property
    def identity(self):
        """Unique persistent creation sequence, including the origin namespace."""
        return self.meta[9:17]


def provision_keys(folder):
    """Keep per-origin data keys and pairwise signal keys private to a single mission."""
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / "mission.keys"
    if not path.exists():
        if any(folder.glob("*.db*")):
            raise RuntimeError("missing custody keys")
        tmp = folder / "mission.tmp"
        with tmp.open("xb") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(os.urandom(32*(17+17*17)))
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    keys = path.read_bytes()
    if len(keys) != 32*(17+17*17) or path.stat().st_mode & 0o077:
        raise RuntimeError("invalid custody keys or permissions")
    return [keys[i:i+32] for i in range(0, len(keys), 32)]


def initialize(local, folder, keys, node, slots):
    """Provision the local worker. Only Houston receives all the origin keys."""
    data = [keys[i] if i == node or node == 11 else bytes(32)
            for i in range(17)]
    signals = [keys[17+17*min(i,node)+max(i,node)] for i in range(17)]
    return rpc(local, struct.pack(">BH", node, slots)+b"".join(data+signals)
               + os.fsencode(folder / f"aux{node}.db"))


def pair(sockets, i, j):
    """Hand connected TCP descriptors to the workers for their native TCPCL handshake."""
    with socket.socket() as listener, socket.socket() as active:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        active.connect(listener.getsockname())
        passive, _ = listener.accept()
        with passive:
            for a,b,stream in ((i,j,active), (j,i,passive)):
                stream.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sockets[a].sendall(bytes([ord("H"),b]))
                sockets[a].sendmsg([b"F"], [(socket.SOL_SOCKET, socket.SCM_RIGHTS,
                                             array.array("i", [stream.fileno()]))])
        if any(sockets[a].recv(8) != b"K" for a in (i,j)):
            raise RuntimeError(f"TCPCL startup failed {i} {j}")


def transfers(sockets, jobs, width):
    """Pipeline independent worker pairs, draining in order before either endpoint is reused."""
    active = deque()
    busy = set()

    def finish():
        """Consume both replies before reusing a node's private command socket."""
        i, j = active.popleft()
        if sockets[i].recv(16384) != b"K":
            raise RuntimeError("TCPCL sender failure")
        response = sockets[j].recv(16384)
        if not response:
            raise RuntimeError("TCPCL receiver rejected the transfer")
        busy.remove(i)
        busy.remove(j)
        return response

    if not 1 <= width <= 8:
        raise ValueError("invalid auxiliary pair limit")
    for i, j, ticket, digest in jobs:
        if i == j:
            raise ValueError("invalid self transfer")
        while len(active) >= width or i in busy or j in busy:
            yield finish()
        send, receive = (b"F", b"I") if digest is not None else (b"A", b"V")
        payload = ticket.meta + digest if digest is not None else ticket.identity
        sockets[j].sendall(receive + bytes([i]) + payload)
        sockets[i].sendall(send + bytes([j]) + ticket.identity)
        active.append((i, j))
        busy.update((i, j))
    while active:
        yield finish()


def exchange(sockets, i, j, ticket, digest=None):
    """Run a single data or reverse CCS transfer synchronously."""
    return next(transfers(sockets, [(i, j, ticket, digest)], 1))


class Native(Downlink):
    """Keep scheduling metadata here. Payloads wait at each node in native memory."""

    def __init__(self, switch, mode, mbps, slots, stack, work):
        super().__init__(switch, mode, mbps, slots)
        self.folder = work.resolve() / "aux"
        self.returns = []
        self.sessions = set()
        self.order = itertools.count()
        self.burst = int(os.getenv("LUNAR_AUX_BURST", "4"))
        if not 1 <= self.burst <= 16:
            raise ValueError("invalid auxiliary burst limit")
        self.width = int(os.getenv("LUNAR_AUX_PAIRS", "4"))
        if not 1 <= self.width <= 8:
            raise ValueError("invalid auxiliary pair limit")
        self.timings = defaultdict(list)
        self.batches = Counter()
        self.deferred = Counter()
        self.held_peak = Counter()
        self.retries = self.duplicates = self.confirmed = self.recovered = 0
        self.drop = os.getenv("LUNAR_AUX_LOSE_CCS") == "1"
        self.lock = asyncio.Lock()
        self.budget = threading.Lock()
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
        """Restore committed backlog before releasing media or starting new traffic."""
        for i in (7, 8):
            self.connect(i)
        keys = provision_keys(self.folder)
        for i in IDENTITIES:
            expected = b"S" if i in (2, 10) else b"K"
            if initialize(self.sockets[i], self.folder, keys, i, self.slots) != expected:
                raise RuntimeError(f"native worker mismatch at node {i}")
            last = bytes(8)
            while (row := rpc(self.sockets[i], b"L"+last)) != b"E":
                ticket = self.ticket(row[:19], time.monotonic(), int.from_bytes(row[19:21],"big"), row[21])
                self.enqueue(i, ticket)
                self.counts[ticket.kind]["generated"] += 1
                self.recovered += 1
                last = ticket.identity

    @staticmethod
    def ticket(meta, now, size, peer=0):
        """Recover source and class from the durable ticket."""
        return Ticket(meta, meta[10], {82:"report",84:"telemetry"}[meta[0]], now, size, peer)

    def generate(self, i, kind, data, now):
        """Generate, seal and durably admit at the native source."""
        reply = rpc(self.sockets[i], (b"R" if kind == "report" else b"T")+data)
        self.calls[i] += 1
        self.counts[kind]["generated"] += 1
        if reply[:1] == b"X":
            self.counts[kind]["dropped"] += 1
        elif reply[:1] == b"Q":
            size = int.from_bytes(reply[1:3], "big")
            self.counts[kind]["bytes"] += size
            self.enqueue(i, self.ticket(reply[3:22], now, size))
        else:
            raise ValueError("worker failed to seal auxiliary bundle")
        return reply[22:]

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

    def session(self, i, j):
        """Negotiate each physical TCPCL pair once, even across handovers."""
        if (i,j) not in self.sessions:
            pair(self.sockets, i, j)
            self.sessions.add((i,j))

    def receive(self, i, j, item, result):
        """Commit the next copy before scheduling its authenticated reverse acceptance."""
        ticket, digest, kind, sent, delay = item
        self.calls[j] += 1
        now = time.monotonic()
        if result == b"X":
            heapq.heappush(self.returns, (now+delay+1, next(self.order), i,j,ticket,True))
            return
        state, size, ack = struct.unpack(">cHH", result[:5])
        self.moves[i,j,kind] += 1
        self.hops[f"{i}-{j}"].append(1000*(now-sent))
        if state == b"D" and j == 11:
            self.receipts[f"{ticket.source}-{kind}"] += 1
            self.counts[kind]["delivered"] += 1
            self.latency[kind].append(1000*(now-ticket.created))
            if kind == "telemetry":
                self.latest[ticket.source] = cbor2.loads(result[5:])
            else:
                self.arrived.append([ticket.source, base64.b64encode(result[5:]).decode("ascii")])
        elif state == b"Q" and j != 11:
            self.enqueue(j, ticket._replace(size=size, peer=0))
        elif state == b"B":
            self.duplicates += 1
        else:
            raise ValueError("invalid native admission")
        # The reverse leg models the TCPCL ACK and the following BP acceptance.
        # A missing CCS expires one second after modeled transport confirmation.
        key = j,i
        self.reserve(j, i, ack, max(now, self.free[key]), "aux_ccs")
        lost, self.drop = self.drop, False
        due = self.free[key]+delay+int(lost)
        heapq.heappush(self.returns, (due, next(self.order), i,j,ticket,lost))

    def reserve(self, i, j, size, now, kind="native"):
        """Only lock the link accounting, never the filesystem or TCP exchange."""
        with self.budget:
            if kind == "aux_ccs":
                now = max(now, self.free[i,j])
            return super().reserve(i, j, size, now, kind)

    async def run(self):
        """Keep disk sync and transport waits off the video event loop."""
        from contact import passes

        while True:
            async with self.lock:
                now = time.monotonic()
                while int((now-self.sw.t0)/self.sw.slot) >= len(self.sw.calendar):
                    self.sw.calendar += passes(len(self.sw.calendar)//4)
                if not self.generating and self.drained():
                    return
                await asyncio.to_thread(self.step, now)
            # Yield to video and sampling between bounded rounds. A full queue of
            # already-due work must not pay an extra five milliseconds each round.
            now = time.monotonic()
            backlog = any(heap and heap[0][0] <= now for heap in (self.returns, self.pending))
            await asyncio.sleep(0 if backlog else .005)

    async def observe(self, tracker, work, queues, rate, current):
        """Freeze counters and sequence windows before asynchronous durable generation."""
        async with self.lock:
            view = copy.copy(self.sw)
            view.path_counts = self.sw.path_counts.copy()
            view.links = {k:range(len(v)) for k,v in self.sw.links.items()}
            view.readings = {k:list(v) for k,v in self.sw.readings.items()}
            await asyncio.to_thread(tracker.sample, work, view, time.monotonic(), queues, rate, current)

    def step(self, now):
        """Bound work per pass and retain the sending copy through the return leg."""
        due = []
        for _ in range(16):
            if not self.returns or self.returns[0][0] > now:
                break
            deadline, _, i, j, ticket, lost = heapq.heappop(self.returns)
            if lost:
                self.retries += 1
                self.queues[i].appendleft(ticket._replace(peer=j))
            else:
                due.append((j, i, ticket, None))
                self.timings["ccs_lag"].append(1000 * (now - deadline))
        for response in transfers(self.sockets, due, self.width):
            if response != b"K":
                raise ValueError("missing authenticated acceptance")
            self.confirmed += 1

        now = time.monotonic()
        arrivals = []
        for _ in range(16):
            if not self.pending or self.pending[0][0] > now:
                break
            arrivals.append(heapq.heappop(self.pending))
        self.batches["full_arrival_rounds"] += len(arrivals) == 16
        jobs = ((i, j, item[0], item[1]) for _, item, i, j in arrivals)
        responses = transfers(self.sockets, jobs, self.width)
        for (deadline, item, i, j), result in zip(arrivals, responses, strict=True):
            self.timings["arrival_lag"].append(1000 * (now - deadline))
            self.timings["arrival_round_elapsed"].append(1000 * (time.monotonic() - now))
            self.receive(i, j, item, result)
        # A sender still owns its copy until the reverse CCS arrives. Reserve
        # an admission credit at the next hop as well while data is in flight.
        used = Counter({i:len(q) for i,q in self.queues.items()})
        for _,_,i,j in self.pending:
            used[i] += 1
            used[j] += 1
        for _,_,i,_,_,_ in self.returns:
            used[i] += 1
        self.held_peak |= used
        allowance = self.slots - min(self.slots//4, 16)
        for _ in range(self.burst):
            for i, queue in self.queues.items():
                if not queue or len(self.pending)+len(self.returns) >= 4096:
                    continue
                now = time.monotonic()
                route = self.route(i, now, queue[0])
                if route is None or self.free[i, route[0]] > now:
                    continue
                j, delay = route
                if queue[0].peer and j != queue[0].peer:
                    continue
                if j != 11 and used[j] >= allowance:
                    self.deferred[j] += 1
                    continue
                self.session(i,j)
                ticket = queue[0]
                now = time.monotonic()
                wait = self.reserve(i, j, ticket.size, now, ticket.kind)
                if wait is None:
                    continue
                digest = rpc(self.sockets[i], b"P"+bytes([j])+ticket.identity)
                queue.popleft()
                used[j] += 1
                item = (ticket,digest,ticket.kind,now,delay)
                heapq.heappush(self.pending, (now+wait+delay,item,i,j))

    def drained(self):
        """Require both data and custody signals to finish before the mission exits."""
        return not (self.pending or self.returns or any(self.queues.values()))

    def summary(self):
        """Cross-check SQLite release and delivery counts against observed traffic."""
        held, released, delivered = {}, {}, {}
        for i,sock in self.sockets.items():
            held[i], self.cpu_ns[i], released[i], delivered[i] = struct.unpack(">HQQQ", rpc(sock,b"U"))
        if (not self.drained() or any(held.values()) or sum(released.values()) != self.confirmed
                or delivered[11] != sum(self.receipts.values())):
            raise ValueError("auxiliary custody accounting mismatch")
        result = super().summary()
        result.update(engine="native", workers=len(self.sockets), receipts=self.receipts,
                      admissions=self.calls, hop_ms={k:stats(v) for k,v in self.hops.items()},
                      tcpcl_sessions=sorted(self.sessions), confirmations=self.confirmed,
                      pair_limit=self.width, nice_increment=int(os.getenv("LUNAR_AUX_NICE", "2")),
                      scheduler_ms={k: stats(v) for k, v in self.timings.items()},
                      full_arrival_rounds=self.batches["full_arrival_rounds"],
                      burst=self.burst, credit_deferrals=self.deferred, credit_peak=self.held_peak,
                      held=held, released=released, deliveries=delivered,
                      duplicates=self.duplicates, retries=self.retries, recovered=self.recovered,
                      database_bytes=sum(f.stat().st_size for f in self.folder.glob("*.db*")),
                      drained_s=time.monotonic()-self.sw.t0)
        return result
