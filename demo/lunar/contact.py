# SPDX-License-Identifier: Apache-2.0
"""TCPCLv4 loopback contact switch for the concurrent lunar mission."""

import asyncio as aio
import math
import os
import struct
import time
from collections import Counter, defaultdict
from statistics import mean

import cbor2
import routing as rt
from test_ion import require

clock = time.monotonic
EID = {1: 10, 2: 20, 3: 30, **{i:rt.ALL_EIDS[i] for i in rt.RELAYS}, 9: 43, 10: 44, 11: 50}
INDEPENDENT = os.getenv("LUNAR_INDEPENDENT") == "1"
CUSTODY = os.getenv("LUNAR_CUSTODY", "1") == "1"
if not CUSTODY and (not INDEPENDENT or os.environ["LUNAR_CUSTODY"] != "0"):
    raise ValueError("LUNAR_CUSTODY=0 requires the three-suit comparison")
# The rover retains 120 s / 4096-transfer passive limits. Retire the
# active side early, after the last TCPCL confirmation and duplex CCS.
ROVER_RENEW_S = float(os.getenv("LUNAR_ROVER_RENEW_S", "95"))
if not 1 <= ROVER_RENEW_S <= 105:
    raise ValueError("invalid rollover interval")
if INDEPENDENT:
    EID.update({12: 11, 13: 12})
SUITS = (1, 12, 13) if INDEPENDENT else (1,)


def downstream(i, j):
    """The two additional sources retain the historic relay numbering."""
    def stage(node):
        """Additional relays follow the same topology as the first three."""
        return 1 if node in SUITS else 4 if node in rt.RELAYS else node
    return stage(i) < stage(j)


def channel(node, forward, peer):
    """Keep a separate rover ingress queue per negotiated peer."""
    if (node == 2 or node == 10 and rt.ACTIVE) and forward:
        return node, forward, peer
    return node, forward


SITES = {7: (32.54, -106.61), 8: (47.88, 11.08), 9: (40.43, -4.25), 10: (-35.4, 148.98)}
LIGHT = 299792.458
RADIUS = rt.RADIUS
OMEGA = math.sqrt(4902.8 / RADIUS**3) - 2 * math.pi / (27.32 * 86400)
SPACING = 2 * math.pi / 3 / OMEGA
DAY = 24.84 * 3600


def geometry(epoch, orb, site):
    """Return lunar elevation, terrestrial elevation and three slant lengths in km."""
    phi = epoch * OMEGA - rt.phase(orb)
    x, y = RADIUS * math.cos(phi), RADIUS * math.sin(phi)
    moon = math.degrees(math.atan2(x - 1737.4, abs(y)))
    lat, lon = map(math.radians, SITES[site])
    cosz = math.cos(lat) * math.cos(math.radians(-106 - 360 * epoch / DAY) - lon)
    earth = math.degrees(math.atan2(cosz - 6371 / 384400, math.sqrt(1 - cosz * cosz)))
    offset = math.sin(lat) * math.sin(math.radians(29.56)) + math.cos(lat) * math.cos(
        math.radians(29.56)
    ) * math.cos(lon - math.radians(-95.09))
    fiber = 6371 * math.acos(offset) * 1.35
    return moon, earth, math.hypot(x - 1737.4, y), math.hypot(384400 - x - 6371 * cosz, y), fiber


def passes(day=0):
    """Schedule four distinct contacts, requiring all three spacecraft each campaign."""
    if rt.ACTIVE:
        return list(rt.campaign(day))
    import itertools

    options = []
    for site in SITES:
        candidates = []
        for i in range(math.ceil(day * DAY / SPACING), math.ceil((day + 1) * DAY / SPACING)):
            orb = 4 + i % 3
            if site == 10 and orb != 6:
                continue
            t = i * SPACING
            el = geometry(t, orb, site)[1]
            if el >= 20:
                candidates.append((t, orb, site, el))
        options.append(candidates)
    return max(
        (
            r
            for x in itertools.product(*options)
            for r in [sorted(x)]
            if len({s[1] for s in x}) == 3
            and len({s[0] for s in x}) == 4
            and all(a[1] != b[1] for a, b in zip(r, r[1:]))
        ),
        key=lambda x: sum(v[-1] for v in x),
    )


def header(data):
    """Decode IPN destination and reject missing payloads or unprotected media."""
    blocks = cbor2.loads(data)
    primary = blocks[0]
    require(primary[3][0] == 2 and blocks[-1][0] == 1, "IPN payload expected")
    dest = primary[3][1][-2]
    if dest == 50 and primary[3][1][-1] == 1:
        kinds = {b[0] for b in blocks[1:]}
        payload = blocks[-1][4]
        setup = len(payload) == 4485 and payload.startswith(b"BPK1")
        require(setup or {11, 12} <= kinds, "missing protected media blocks")
        return dest, "setup" if setup else "media", max(0, len(payload) - 40)
    require(primary[3][1][-1] == 0 and primary[1] & 2, "expected administrative traffic")
    return dest, "control", 0


def span(v):
    """Compact min, arithmetic mean, max."""
    return [round(x, 6) for x in (min(v), mean(v), max(v))] if v else []


class OrbitalCustody:
    """Observe the crew profile's Moonbase CTEs and native CCS ranges across handovers."""

    def __init__(self):
        """Track the first offer and positive report independently of the current route."""
        self.offers = {}
        self.accepted = set()
        self.report_ms = []
        self.retry_ms = []
        self.same_orbiter = self.after_report = self.reports = 0

    def offer(self, orbiter, wire, now):
        """A retry keeps the custody sequence even if another orbiter takes over."""
        blocks = cbor2.loads(wire)
        (cte,) = [b[4] for b in blocks[1:] if b[0] == 13]
        number, sequence, admin = cbor2.loads(cte)
        require(admin == [2, [30, 0]] and sequence > 0, "unexpected Moonbase custodian")
        key = sequence, number
        identity = blocks[0][4][1][-2], *blocks[0][6]
        if key in self.offers:
            original, first, last, previous = self.offers[key]
            require(identity == original, "Moonbase sequence collision")
            self.retry_ms.append(1000 * (now - last))
            self.same_orbiter += orbiter == previous
            self.after_report += key in self.accepted
        else:
            first = now
        self.offers[key] = identity, first, now, orbiter

    def signal(self, wire, now):
        """Time the first acceptance from the first offer, counting runs and skipping gaps."""
        blocks = cbor2.loads(wire)
        kind, dispositions = cbor2.loads(blocks[-1][4])
        require(kind == 13 and set(dispositions) == {1}, "expected positive orbital CCS")
        self.reports += 1
        for sequence, start, runs in dispositions[1]:
            require(len(runs) % 2 == 1, "bad CCS runs")
            for index, length in enumerate(runs):
                require(0 < length <= len(self.offers), "bad CCS run length")
                if index % 2 == 0:
                    for number in range(start, start + length):
                        key = sequence, number
                        require(key in self.offers, "unknown orbital custody sequence")
                        if key not in self.accepted:
                            self.accepted.add(key)
                            self.report_ms.append(1000 * (now - self.offers[key][1]))
                start += length

    def summary(self):
        """Summarize wire observations only. Database drain is checked separately."""
        return dict(
            unique=len(self.offers),
            accepted=len(self.accepted),
            reports=self.reports,
            first_accept_ms=span(self.report_ms),
            accept_at_least_1s=sum(ms >= 1000 for ms in self.report_ms),
            repeats=len(self.retry_ms),
            same_orbiter=self.same_orbiter,
            different_orbiter=len(self.retry_ms) - self.same_orbiter,
            after_report=self.after_report,
            retry_ms=span(self.retry_ms),
        )


class FinalOrder:
    """Reorder only a possible end marker in the independent 4K crew profile."""

    def __init__(self):
        self.next = 1  # sequence zero carries the key package
        self.ahead = set()
        self.progress = aio.Event()

    def admit(self, number):
        """Advance across contiguous arrivals without retaining the whole pass."""
        if self.next <= number < self.next + 4096:
            self.ahead.add(number)
            while self.next in self.ahead:
                self.ahead.remove(self.next)
                self.next += 1
            self.progress.set()

    async def wait(self, number):
        """Bound resequencing. A true gap still reaches the receiver for normal handling."""
        while self.next < number:
            self.progress.clear()
            await self.progress.wait()


class Switch:
    """Bridge native links without ever generating custody signals."""

    def __init__(self, base, slot, external):
        """Set up private queues, sockets and counters for this campaign."""
        self.base, self.slot, self.external = base, rt.TICK if rt.CONTINUOUS else slot, external
        self.coverage = Counter()
        self.min_elevation = {}
        self.max_queue_ms = 0.0
        self.local_ms = int(os.getenv("LUNAR_LOCAL_QUEUE_MS", "15"))
        if not 1 <= self.local_ms <= 250:
            raise ValueError("invalid local serializer budget")
        self.credits = int(os.getenv("LUNAR_LOCAL_WINDOW", "48"))
        if not 1 <= self.credits <= 512:
            raise ValueError("invalid local transfer window")
        self.windows = defaultdict(lambda: aio.BoundedSemaphore(self.credits))
        self.local_peak = Counter()
        self.offered = {}
        self.final_order = defaultdict(FinalOrder)
        self.repeat_ms = defaultdict(list)
        self.local_wait = Counter()
        self.drop_suit_reply = os.getenv("LUNAR_DROP_SUIT_CCS") == "1"
        self.orbital = OrbitalCustody() if INDEPENDENT and CUSTODY else None
        self.calendar = passes()
        self.handled = defaultdict(list)
        self.readings = defaultdict(list)
        self.ack_times = defaultdict(list)
        self.t0 = None
        self.downlink = None
        self.log = []
        self.links = defaultdict(list)
        self.tasks = set()
        self.out = defaultdict(lambda: aio.Queue(4096))
        self.live = set()
        self.unconfirmed = {}  # At most one outstanding TCPCL transfer per channel.
        self.errors = []
        self.events = Counter()
        self.pending = 0
        self.peak = 0
        self.last = clock()
        self.paths = {}
        self.legs = {}
        self.forwarding = {}
        self.reverse = {}
        self.path_counts = Counter()
        self.services = []
        self.ground = {k: aio.Queue(2048) for k in [7, 8]}

    def task(self, coro):
        """Propagate asynchronous exceptions to the experiment supervisor."""
        t = aio.create_task(coro)
        self.tasks.add(t)

        def finished(done):
            """Keep completed tasks from hiding their exceptions."""
            self.tasks.discard(done)
            if not done.cancelled() and done.exception():
                self.errors.append(done.exception())

        t.add_done_callback(finished)
        return t

    def advance(self, now):
        """Record continuous coverage even in a complete blackout with no offers."""
        k = int(max(0, now-self.t0)/self.slot)
        while k >= len(self.calendar):
            self.calendar += passes(len(self.calendar) // 4)
        while len(self.log) <= k:
            index = len(self.log)
            start, paths, site, elevation = rt.window(index)
            self.coverage[len(paths)] += 1
            self.log.append(dict(slot=index, wall_s=round(index*self.slot, 3), epoch_s=start,
                                 relays=paths, direct=rt.DIRECT, station=site,
                                 earth_min_deg=round(elevation, 3)))
        return k

    async def dispatch(self):
        """Keep outage samples even when no offers enter the contact switch."""
        while True:
            self.advance(clock())
            await aio.sleep(.05)

    def closed(self, now):
        """An unavailable path cannot accept Moonbase data or complete an outduct handshake."""
        return (self.t0 is not None and rt.CONTINUOUS and not rt.DIRECT
                and not rt.visible(self.advance(now)))

    async def local_ready(self, i, j):
        """Propagate serializer pressure through TCPCL before acknowledging a burst."""
        if self.downlink:
            start = clock()
            if j in (3, 11):
                await self.windows[j].acquire()
            budget = self.local_ms / 1000
            while (ahead := self.downlink.free[i,j] - clock()) > budget:
                await aio.sleep(ahead - budget * .5)
            self.local_wait[f"{i}-{j}"] += (clock() - start) * 1000
        return clock()

    async def space_ready(self, i, wire):
        """Pace at the real sender so a queued burst cannot continue through a set."""
        if not rt.CONTINUOUS or header(wire)[1] == "control":
            return clock()
        if i != 3 and i not in rt.RELAYS:
            target = 2 if i in SUITS else 3 if i == 2 else 11
            return await self.local_ready(i, target)
        source = cbor2.loads(wire)[0][4][1][-2]
        while True:
            now = clock()
            k = self.advance(now)
            start, paths, site, _ = rt.window(k)
            epoch = rt.epoch_at(start, (now-self.t0) % self.slot)
            if i == 3:
                if not paths and not rt.DIRECT:
                    return None
                target = rt.choose(k, site, source-10, now, self.downlink.free if self.downlink else {})
            else:
                if not all(rt.earth_clear(t, i) for t in (epoch, epoch + .030*rt.SCALE)):
                    return None
                target = site
            if not self.downlink:
                return now
            ahead = self.downlink.free[i,target] - now
            if ahead <= .015:
                return now
            await aio.sleep(ahead - .010)

    def contact(self, when):
        """Select the currently visible reserved pair using the mission clock."""
        elapsed = max(0, when - self.t0)
        k = int(elapsed / self.slot)
        while k >= len(self.calendar):
            self.calendar += passes(len(self.calendar) // 4)
        t, orb, site, _ = self.calendar[k]
        epoch = t + elapsed % self.slot
        m, e, u, d, f = geometry(epoch, orb, site)
        require(m > 10 and e > 15, "outside visibility")
        if not self.log or self.log[-1]["slot"] != k:
            self.log.append(
                dict(
                    slot=k,
                    wall_s=round(elapsed, 4),
                    epoch_s=round(epoch, 4),
                    orbiter=orb,
                    relays=list(rt.visible(k)) if rt.ACTIVE else [orb],
                    direct=rt.DIRECT,
                    station=site,
                    moon_deg=round(m, 2),
                    earth_deg=round(e, 2),
                    in_flight=self.pending,
                )
            )
            print("contact", self.log[-1], flush=True)
        return orb, site, u / LIGHT, d / LIGHT, f / 200000

    async def finish_offer(self, order, number, queue, item):
        """Let earlier records enter the same FIFO before a small terminal offer."""
        try:
            await aio.wait_for(order.wait(number), .25)
        except aio.TimeoutError:
            self.events["marker_timeouts"] += 1
        queue.put_nowait(item)

    def link(self, i, j, data, kind, sz, delay):
        """Schedule one-way propagation independently of subsequent packets."""
        require(self.pending < 8192, "flight queue exceeded")
        self.pending += 1
        self.peak = max(self.pending, self.peak)
        ts = clock()
        if self.downlink:
            serialization = self.downlink.reserve(i, j, len(data), ts)
            delay += serialization
            edge = f"{i}-{j}"
            if kind == "media" and rt.CONTINUOUS:
                primary = cbor2.loads(data)[0]
                key = (edge, primary[4][1][-2], *primary[6])
                if key in self.offered:
                    self.repeat_ms[edge].append(1000*(ts-self.offered[key]))
                self.offered[key] = ts
            self.local_peak[edge] = max(self.local_peak[edge], serialization * 1000)
            if rt.CONTINUOUS and kind != "control" and (i == 3 or i in rt.RELAYS):
                self.max_queue_ms = max(self.max_queue_ms, serialization*1000)
                for wall in (ts, ts+serialization):
                    epoch = (wall-self.t0)*rt.SCALE
                    if j in rt.RELAYS:
                        angle, mask = geometry(epoch,j,7)[0], "lunar"
                    else:
                        angle, mask = geometry(epoch,rt.RELAYS[0],j)[1], "earth"
                        require(i == 3 or rt.earth_clear(epoch,i), "occulted orbiter")
                    require(angle >= 10, "transmission past horizon mask")
                    self.min_elevation[mask] = min(angle, self.min_elevation.get(mask,90))

        def arrive():
            """Account for flight time and enqueue at the selected receiver."""
            self.pending -= 1
            emitted = clock()
            self.last = emitted
            if kind == "media":
                primary = cbor2.loads(data)[0]
                self.readings[i, j].append(((primary[4][1][-2], *primary[6]), sz))
            self.links[i, j].append([kind, sz, len(data), delay, emitted - ts, ts - self.t0])
            try:
                if j in self.ground and kind == "media" and INDEPENDENT and rt.CONTINUOUS:
                    # All stations share one inbound sequence space across handovers.
                    if primary[6][0] == 0:
                        self.final_order[False, primary[4][1][-2]].admit(primary[6][1])
                if j in self.ground and i != 11:
                    self.ground[j].put_nowait((i, data, kind, sz))
                elif j in self.ground:
                    dst, _, _ = header(data)
                    orb = next(n for n in EID if EID[n] == dst)
                    self.link(j, orb, data, kind, sz, self.legs[orb,j][0])
                else:
                    q = self.out[channel(j, downstream(i, j), EID.get(i))]
                    if (j in (9, 10, 11) and kind == "media" and INDEPENDENT and rt.CONTINUOUS):
                        order = self.final_order[j == 11, primary[4][1][-2]]
                        stamp, number = primary[6]
                        if stamp == 0 and sz == 0 and number > order.next:
                            self.events[f"early_markers_{j}"] += 1
                            self.task(self.finish_offer(order, number, q, (data,i,ts)))
                            return
                        if stamp == 0:
                            order.admit(number)
                    q.put_nowait((data, i, ts))
            except Exception as e:  # noqa: BLE001 - report callbacks to supervisor
                self.errors.append(e)

        aio.get_running_loop().call_later(delay, arrive)

    async def station(self, j):
        """Require the external relay's actual output and preserve immutable BP blocks."""
        while True:
            i, data, kind, sz = await self.ground[j].get()
            start = clock()
            result = await aio.to_thread(self.external[j], data)
            a, b = map(cbor2.loads, (data, result))
            require(
                a[0] == b[0]
                and [x for x in a[1:] if x[0] not in (6, 7, 10)]
                == [x for x in b[1:] if x[0] not in (6, 7, 10)],
                "ground changed immutable blocks",
            )
            self.handled[j].append(1000 * (clock() - start))
            if rt.CONTINUOUS:
                await self.local_ready(j, 11)
            self.link(j, 11, result, kind, sz, self.legs[i,j][1])

    def remember(self, i, j, wire):
        """Remember the station that carried each custody offer through a transparent bridge."""
        if not CUSTODY or j not in self.ground:
            return
        cte, = [b[4] for b in cbor2.loads(wire)[1:] if b[0] == 13]
        number, sequence, _ = cbor2.loads(cte)
        self.reverse[i,sequence,number] = j

    def route(self, i, wire, dispatch_time=None):
        """Route by validated destination, retaining reverse paths across handovers."""
        dest, kind, sz = header(wire)
        if INDEPENDENT:
            if kind == "control":
                require(CUSTODY, "unexpected BP custody signal")
            else:
                ctes = sum(block[0] == 13 for block in cbor2.loads(wire)[1:])
                require(ctes == int(CUSTODY), "custody profile mismatch")
        require(self.t0 is not None, "unexpected traffic before release")
        now = clock() if dispatch_time is None else dispatch_time
        if kind == "control":
            j = next(n for n in EID if EID[n] == dest)
            if self.orbital and j == 3 and (i in rt.RELAYS or rt.DIRECT and i in (9,10,11)):
                self.orbital.signal(wire, now)
            if i == 11 and (j in rt.RELAYS or j == 3):
                _, disposition = cbor2.loads(cbor2.loads(wire)[-1][4])
                sequence, number, _ = disposition[1][0]
                site = self.reverse[j,sequence,number]
                f = self.legs[j,site][1]
                require(site in (7, 8), "wrong return route")
                self.link(i, site, wire, kind, sz, f)
                return
            if i == 11:
                delay = self.earth[j]
            elif i in (9, 10):
                delay = self.legs[j,i][0]
            elif i in rt.RELAYS:
                delay = self.paths[i][3]
            else:
                delay = (1 if i == 2 else 18) / LIGHT
        elif i in SUITS:
            require(cbor2.loads(wire)[0][4] == [2, [EID[i], 1]], "wrong source on suit link")
            j, delay = 2, 1 / LIGHT
        elif i == 2:
            j, delay = 3, 18 / LIGHT
        elif i == 3:
            if rt.CONTINUOUS:
                slot = self.advance(now)
                start, paths, site, _ = rt.window(slot)
                require(paths or rt.DIRECT, "closed Moonbase contact")
                epoch = rt.epoch_at(start, (now-self.t0) % self.slot)
                fiber = geometry(epoch, rt.RELAYS[0], site)[4]/200000
            else:
                j, site, delay, space, fiber = self.contact(now)
            primary = cbor2.loads(wire)[0]
            source = primary[4][1][-2]
            if rt.ACTIVE:
                slot = int((now-self.t0)/self.slot)
                if not rt.CONTINUOUS:
                    epoch = self.calendar[slot][0] + (now-self.t0)%self.slot
                j = rt.choose(slot,site,source-10,now,self.downlink.free if self.downlink else {})
                if j == site:
                    delay = space = rt.direct_delay(epoch,site)
                else:
                    m,e,up,dist,_ = geometry(epoch,j,site)
                    require(m >= 10 and e >= (10 if rt.CONTINUOUS else 15), "unavailable relay")
                    delay,space = up/LIGHT,dist/LIGHT
                self.path_counts[slot,source,j,site] += len(wire)
            if j != site:
                self.paths[j] = site, space, fiber, delay
                self.forwarding[(j,source,*primary[6])] = site,space
            self.legs[3 if j == site else j,site] = space,fiber
            self.earth[site] = fiber
            if self.orbital:
                self.orbital.offer(j, wire, now)
        elif i in rt.RELAYS:
            primary = cbor2.loads(wire)[0]
            j, delay = self.forwarding[(i,primary[4][1][-2],*primary[6])]
            if rt.CONTINUOUS:
                epoch = (now-self.t0)*rt.SCALE
                j = rt.window(self.advance(now))[2]
                _, _, _, dist, ground = geometry(epoch, i, j)
                delay = dist / LIGHT
                self.earth[j] = ground / 200000
                self.legs[i,j] = delay, self.earth[j]
        elif i in (9, 10):
            j, delay = 11, self.earth[i]
        else:
            raise ValueError("unrouted node")
        if kind != "control" and j in self.ground:
            self.remember(i,j,wire)
        self.link(i, j, wire, kind, sz, delay)

    async def session(self, i, forward, peer, r, w):
        """Terminate local TCPCL framing only. The BP custodian remains the remote node."""
        read = r.readexactly
        eid = f"ipn:{peer}.0".encode()
        hello = b"dtn!\x04\x00"
        init = struct.pack("!BHQQH", 7, 0, 16384, 17000, len(eid)) + eid + bytes(4)
        if forward:
            w.write(hello)
        require(await read(6) == hello, "contact header")
        if not forward:
            w.write(hello)
        if forward:
            w.write(init)
        typ, _, segment, transfer, n = struct.unpack("!BHQQH", await read(21))
        require(typ == 7 and min(segment, transfer) >= 8192 and n <= 64, "session parameters")
        identity = await read(n)
        require(
            identity == f"ipn:{EID[i]}.0".encode() and await read(4) == bytes(4),
            f"contact identity {i} {identity!r}",
        )
        if not forward:
            w.write(init)
        key = channel(i, forward, peer)
        require(key not in self.live, "overlapping TCPCL sessions")
        self.live.add(key)
        q = self.out[key]
        ack = None
        rover = INDEPENDENT and i == 2 and forward
        renew = clock() + ROVER_RENEW_S
        returns = 0
        terminating = False
        progress = aio.Event()

        async def send():
            """Wait for local TCPCL transfer confirmation before reusing the slot."""
            tag = 0
            nonlocal ack, terminating
            while not terminating:
                if key in self.unconfirmed:
                    self.events["tcpcl_replayed"] += 1
                    packet, origin, sent = self.unconfirmed[key]
                else:
                    packet, origin, sent = await q.get()
                    if rt.CONTINUOUS and i in (3, 10, 11) and forward:
                        # The Rust induct rotates peer sessions. Keep the exact offer
                        # across a close until a matching transfer ACK arrives.
                        self.unconfirmed[key] = packet, origin, sent
                ack = (tag, len(packet), aio.Event())
                w.write(struct.pack("!BBQIQ", 1, 3, tag, 0, len(packet)) + packet)
                await w.drain()
                await aio.wait_for(ack[2].wait(), 10)
                self.ack_times[origin, i].append(1000 * (clock() - sent))
                tag += 1
                if rover and (tag >= 3500 or clock() >= renew):
                    # The rover returns one CCS per suit offer. Do not pull a
                    # packet from the persistent link queue while closing.
                    while CUSTODY and returns < tag:
                        progress.clear()
                        await aio.wait_for(progress.wait(), 2)
                    terminating = True
                    w.write(bytes([5, 0, 0]))
                    await w.drain()
                    return

        sender = self.task(send())
        try:
            while True:
                frame = (await read(1))[0]
                if frame == 4:
                    continue
                if frame == 5:
                    term = await read(2)
                    if terminating:
                        require(term == bytes([1, 0]), "invalid termination reply")
                        self.events[f"renewed_{peer}"] += 1
                    return
                if frame == 2:
                    flags, tag, n = struct.unpack("!BQQ", await read(17))
                    require(
                        ack and flags == 3 and (tag, n) == ack[:2],
                        "transfer acknowledgment mismatch",
                    )
                    if rt.CONTINUOUS and self.downlink and forward and i in (3, 11):
                        require(not ack[2].is_set(), "duplicate transfer ACK")
                        self.windows[i].release()
                    self.unconfirmed.pop(key, None)
                    ack[2].set()
                elif frame == 1:
                    flags, tag, ext = struct.unpack("!BQI", await read(13))
                    require(flags == 3 and ext in (0, 13), "unexpected segment")
                    extra = await read(ext)
                    n = int.from_bytes(await read(8), "big")
                    require(
                        0 < n <= 16384
                        and (
                            not extra
                            or (
                                extra[1:5] == b"\0\1\0\10" and int.from_bytes(extra[5:], "big") == n
                            )
                        ),
                        "invalid transfer",
                    )
                    wire = await read(n)
                    if i == 2 and forward:
                        require(header(wire)[:2] == (peer, "control"), "cross-suit acknowledgment")
                    # Fault test only. Acknowledge the TCPCL transfer but
                    # discard one media CCS after the rover committed it.
                    if rover and peer == 12 and returns == 20 and self.drop_suit_reply:
                        self.drop_suit_reply = False
                        self.events["dropped_suit_ccs"] += 1
                    else:
                        instant = await self.space_ready(i, wire)
                        if instant is None:
                            self.events["blocked_offers"] += 1
                            return
                        self.route(i, wire, instant)
                    if rover:
                        returns += 1
                        progress.set()
                    w.write(struct.pack("!BBQQ", 2, 3, tag, n))
                    await w.drain()
                else:
                    raise ValueError((i, "TCPCL message", frame))
                if sender.done():
                    sender.result()
        finally:
            terminating = True
            self.live.discard(key)
            if ack and not ack[2].is_set():
                self.events["unconfirmed_local"] += 1
                self.events[f"unconfirmed_{i}_peer_{peer}"] += 1
            sender.cancel()
            await aio.gather(sender, return_exceptions=True)

    async def serve(self, i, forward, peer, r, w):
        """Record orderly closes and permit the flight stacks to reconnect."""
        try:
            if i == 3 and not forward and self.closed(clock()):
                self.events["closed_handshakes"] += 1
                await aio.sleep(.08)
                return
            await self.session(i, forward, peer, r, w)
        except (aio.IncompleteReadError, ConnectionError, TimeoutError):
            self.events[f"closed_{i}"] += 1
        finally:
            w.close()
            await aio.gather(w.wait_closed(), return_exceptions=True)

    async def dial(self, i, peer, port):
        """Wait for a native induct and reconnect on session limits."""
        while True:
            try:
                r, w = await aio.open_connection("127.0.0.1", port)
            except OSError:
                await aio.sleep(0.08)
                continue
            await self.serve(i, True, peer, r, w)
            await aio.sleep(0.04)

    async def start(self):
        """Connect each node on dedicated loopback ports."""
        self.earth = {}
        for i, peer in [
            *((s, 20) for s in SUITS),
            (2, 30),
            (3, 40),
            *((n, 50) for n in rt.RELAYS),
            (9, 50),
            (10, 50),
        ]:
            self.services.append(
                await aio.start_server(
                    lambda r, w, i=i, p=peer: self.task(self.serve(i, False, p, r, w)) and None,
                    "127.0.0.1",
                    self.base + 10 * i + 1,
                )
            )
        for i, peer in [
            *((2, EID[s]) for s in SUITS),
            (3, 20),
            *((n, 30) for n in rt.RELAYS),
            (9, 40),
            *([(10, EID[n]) for n in rt.INGRESS] if rt.ACTIVE else [(10,42)]),
            (11, 40),
        ]:
            self.task(self.dial(i, peer, self.base + 10 * i))
        for j in self.ground:
            self.task(self.station(j))

    async def close(self):
        """Close the lab sockets before reaping native children."""
        for server in self.services:
            server.close()
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        await aio.gather(*tasks, return_exceptions=True)
