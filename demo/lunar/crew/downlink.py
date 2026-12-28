# SPDX-License-Identifier: Apache-2.0
"""Bounded, low-priority BPv7 traffic in the lunar contact simulator only."""

import asyncio
import base64
import heapq
import os
import time
from collections import Counter, defaultdict, deque

import cbor2
import routing as rt

from contact import EID, LIGHT, SUITS, geometry

# The external station processes share an adapter EID in the video test.
# Assign distinct simulated reporting identities without changing those processes.
IDENTITIES = {**EID, 7: 70, 8: 80}
KINDS = ("report", "telemetry")


def checked(fields):
    """Append the CRC-16/X-25 used by the lab report archive."""
    block = cbor2.dumps([*fields, bytes(2)])
    crc = 65535
    for b in block:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (0x8408 if crc & 1 else 0)
    return block[:-2] + (crc ^ 65535).to_bytes(2, "big")


def bundle(node, serial, kind, body):
    """Construct an administrative reception report or a telemetry ADU."""
    service = 0 if kind == "report" else 2
    stamp = int(time.time() * 1000) - 946684800000
    primary = checked([7, 2 if not service else 0, 1, [2, [50, service]],
                       [2, [IDENTITIES[node], service]], [1, 0], [stamp, serial], 600000])
    return b"\x9f" + primary + checked([1, 1, 0, 1, body]) + b"\xff"


def unpack(wire, node, serial, kind):
    """Check both blocks and the destination before accepting a simulated hop."""
    primary, payload = cbor2.loads(wire)
    service = 0 if kind == "report" else 2
    if (wire != b"\x9f" + checked(primary[:-1]) + checked(payload[:-1]) + b"\xff"
            or primary[:6] != [7, 2 if not service else 0, 1, [2, [50, service]],
                               [2, [IDENTITIES[node], service]], [1, 0]]
            or primary[6][1] != serial or payload[:4] != [1, 1, 0, 1]):
        raise ValueError("damaged or misaddressed simulated bundle")
    body = cbor2.loads(payload[4])
    if kind == "report":
        if body[0] != 14 or set(body[1]) != {0}:
            raise ValueError("unexpected report")
    elif len(body) != 6 or body[0] != node:
        raise ValueError("unexpected telemetry")
    return payload[4], body


class Downlink:
    """Use the same directed serializers for native traffic and simulated bundles."""

    def __init__(self, switch, mode, mbps, slots):
        """Bound each sender's backlog and the total simulated flight queue."""
        if mode not in ("off", "report", "telemetry", "both") or not 1 <= mbps <= 10000 or not 1 <= slots <= 2048:
            raise ValueError("invalid link configuration")
        self.sw, self.mode, self.mbps, self.slots = switch, mode, mbps, slots
        self.queues = {n: deque() for n in IDENTITIES if n != 11}
        self.pending = []
        self.free = defaultdict(float)
        self.low_until = defaultdict(float)
        self.blocked = []
        self.moves = Counter()
        self.link_bytes = defaultdict(Counter)
        self.serial = 0
        self.latest = {}
        self.arrived = []
        self.counts = {k: Counter(generated=0, delivered=0, dropped=0, bytes=0) for k in KINDS}
        self.latency = {k: [] for k in KINDS}
        self.peak = Counter()
        self.cpu_ns = Counter()
        self.started = time.process_time()
        self.generating = True

    def reserve(self, i, j, size, now, kind="native"):
        """Native traffic immediately reserves space. Low priority only starts on idle links."""
        key = (i, j)
        if kind != "native" and self.free[key] > now:
            return None
        if kind == "native" and self.low_until[key] > now:
            self.blocked.append((self.low_until[key] - now) * 1000)
        end = self.free[key] = max(self.free[key], now) + size * 8e-6 / self.mbps
        self.link_bytes[f"{i}-{j}"][kind] += size
        if kind != "native":
            self.low_until[key] = end
        return end - now

    def enqueue(self, node, item):
        """Drop excess low-priority work without affecting video or custody."""
        queue = self.queues[node]
        if len(queue) >= self.slots:
            self.counts[item[2]]["dropped"] += 1
            return
        queue.append(item)
        self.peak[node] = max(self.peak[node], len(queue))

    def create(self, node, kind, body, now):
        """Keep source identity and emission time through each simulated transfer."""
        if not self.generating or self.mode not in (kind, "both") or node == 11:
            return
        start = time.thread_time_ns()
        self.serial += 1
        wire = bundle(node, self.serial, kind, body)
        self.counts[kind]["generated"] += 1
        self.counts[kind]["bytes"] += len(wire)
        self.enqueue(node, (self.serial, node, kind, now, wire))
        self.cpu_ns[node] += time.thread_time_ns() - start

    def sample(self, now, current, queues, edges):
        """Collect monitored process data and type-14 records at their observing nodes."""
        if self.mode in ("both", "telemetry"):
            for i in self.queues:
                cpu, rss, tasks = current[i]
                self.create(i, "telemetry", cbor2.dumps([i, round((now-self.sw.t0)*1000),
                            round(cpu*1000), rss, tasks, queues.get(i)]), now)
        if self.mode in ("both", "report"):
            for i, j, _, _, report in edges:
                if report and j != 11:
                    self.create(j, "report", base64.b64decode(report, validate=True), now)

    def route(self, node, now, ticket=None):
        """Hold inactive spacecraft traffic until the next reserved Earth contact."""
        if node in SUITS:
            return 2, 1 / LIGHT
        if node == 2:
            return 3, 18 / LIGHT
        elapsed = now - self.sw.t0
        slot = int(elapsed / self.sw.slot)
        if slot >= len(self.sw.calendar):
            return None
        t, orb, site, _ = self.sw.calendar[slot]
        epoch = rt.epoch_at(t, elapsed % self.sw.slot)
        if rt.ACTIVE:
            choices = rt.visible(slot)
            if node in rt.RELAYS:
                if (not rt.earth_clear(epoch, node) if rt.CONTINUOUS else node not in choices):
                    return None
                orb = node
            elif node == 3:
                preferred = ticket.peer if ticket else 0
                stream = ticket.source if ticket else 0
                orb = preferred or rt.choose(slot,site,stream,now,self.free)
                if orb == site and rt.DIRECT:
                    return site, rt.direct_delay(epoch,site)
                if orb not in choices:
                    return None
        if node in rt.RELAYS and node != orb:
            return None
        _, _, up, space, ground = geometry(epoch, orb or rt.RELAYS[0], node if 7 <= node <= 10 else site)
        if node == 3:
            return orb, up / LIGHT
        if node == orb:
            return site, space / LIGHT
        return 11, ground / 200000

    def step(self, now):
        """Receive due datagrams and serve at most one waiting item per node per tick."""
        while self.pending and self.pending[0][0] <= now:
            _, item, i, j = heapq.heappop(self.pending)
            serial, source, kind, created, wire = item
            start = time.thread_time_ns()
            raw, body = unpack(wire, source, serial, kind)
            self.moves[i, j, kind] += 1
            if j == 11:
                self.counts[kind]["delivered"] += 1
                self.latency[kind].append(1000*(now-created))
                if kind == "telemetry":
                    self.latest[source] = body
                else:
                    self.arrived.append([source, base64.b64encode(raw).decode("ascii")])
            else:
                self.enqueue(j, item)
            self.cpu_ns[j] += time.thread_time_ns() - start
        for i, queue in self.queues.items():
            if not queue or len(self.pending) >= 4096:
                continue
            route = self.route(i, now)
            if route:
                j, delay = route
                item = queue[0]
                wait = self.reserve(i, j, len(item[-1]), now, item[2])
                if wait is not None:
                    heapq.heappush(self.pending, (now+wait+delay, queue.popleft(), i, j))

    async def run(self):
        """Yield between service rounds even with a full queue."""
        while True:
            self.step(time.monotonic())
            await asyncio.sleep(.01)

    def snapshot(self):
        """Show recent arrivals separately from confirmed Houston delivery."""
        result = dict(mode=self.mode, moves=[[*edge, n] for edge,n in self.moves.items()],
                      counts=self.counts, latest=self.latest, arrived=self.arrived,
                      waiting=sum(map(len,self.queues.values())), flight=len(self.pending))
        self.moves.clear()
        self.arrived = []
        return result

    def summary(self):
        """Account for work still waiting at the end of this finite simulation."""
        from crew.uhd_results import stats

        for kind in KINDS:
            record = self.counts[kind]
            record["queued"] = sum(item[2]==kind for q in self.queues.values() for item in q)
            record["in_flight"] = sum(item[2]==kind for _,item,_,_ in self.pending)
            if record["generated"] != sum(record[k] for k in ("queued","in_flight","delivered","dropped")):
                raise ValueError("simulated traffic accounting mismatch")
            record["latency_ms"] = stats(self.latency[kind]) if self.latency[kind] else None
        return dict(mode=self.mode, mbps=self.mbps, slots=self.slots, counts=self.counts,
                    links=self.link_bytes, queue_peak=self.peak, codec_cpu_ms={n:t/1e6 for n,t in self.cpu_ns.items()},
                    switch_cpu_s=time.process_time()-self.started, native_overlap=len(self.blocked),
                    overlap_ms=stats(self.blocked) if self.blocked else None)
