# SPDX-License-Identifier: Apache-2.0
"""Two duplex, geometry-controlled LTP/UDP links for the mixed twenty-node lab."""
from collections import deque
import heapq
import math
import os
from pathlib import Path
import select
import socket
import threading
import time

RADIUS = 1737.4
ORBIT = RADIUS + 100
MASK = math.radians(5)
LIMIT = math.acos(RADIUS/ORBIT*math.cos(MASK))-MASK
SPEED = 2*math.pi*80/7080
RATE = 256000
HOST = '127.0.0.1'


def slant(link, elapsed):
    """Return visible station range in km, or None when below the elevation mask."""
    angle = SPEED*(elapsed-.5)-LIMIT-link*math.radians(4)
    if math.cos(angle) < math.cos(LIMIT):
        return None
    return math.hypot(ORBIT*math.sin(angle), ORBIT*math.cos(angle)-RADIUS)


def offset(node):
    """Shift the two receive sockets behind the emulator without changing BP identities."""
    return 2400 if node >= 21 else 1200 if node == 20 else 0


def policies(folder):
    """Load only the explicitly supplied native C and Rust link selectors."""
    import ctypes
    choose = {}
    for name in ('C', 'Rust'):
        fn = ctypes.CDLL(str(folder/(name+'.so'))).next_packet
        fn.argtypes = [ctypes.c_uint32]*3
        fn.restype = ctypes.c_uint32
        choose[name] = fn
    return choose


class Lane:
    """One shared radio direction, including reports for the opposite BP route."""

    def __init__(self, node, peer, owner, choose):
        """Keep three FIFOs and one non-preemptible serialization clock."""
        self.queues = [deque(), deque(), deque()]
        self.choose = choose
        self.free = 0.
        self.urgent = self.controls = 0
        self.stats = dict(src=node, dst=peer, owner=owner, packets=[0]*3, wait_us=[0]*3,
                          worst_us=[0]*3, jumps=[0]*3, peak=0, ip_bytes=0)

    def enqueue(self, kind, packet):
        """Record class arrival order without sorting by untrusted BP contents."""
        self.queues[kind].append(packet)
        self.stats['peak'] = max(self.stats['peak'], sum(map(len, self.queues)))

    def dispatch(self):
        """Call the sender implementation only at the end of serialization."""
        ready = sum(1 << k for k, q in enumerate(self.queues) if q)
        oldest = min((q[0][:2], k) for k, q in enumerate(self.queues) if q)[1]
        k = self.choose(ready, self.urgent, self.controls) if self.choose else oldest
        if k not in range(3) or not self.queues[k]:
            raise RuntimeError('invalid native selection')
        self.urgent = min(8, self.urgent+1) if k else 0
        self.controls = min(4, self.controls+1) if k == 2 else 0
        arrival, serial, distance, sock, dest, data, direction = self.queues[k].popleft()
        start = max(arrival, self.free)
        wait = round((start-arrival)*1e6)
        stats = self.stats
        stats['packets'][k] += 1
        stats['wait_us'][k] += wait
        stats['worst_us'][k] = max(stats['worst_us'][k], wait)
        stats['jumps'][k] += k != oldest
        stats['ip_bytes'] += len(data)+28
        self.free = start+(len(data)+28)*8/RATE
        return self.free+distance/299792.458, serial, sock, dest, data, direction


def traffic(data, back, ancillary):
    """Verify the sender's DSCP against the dedicated route and LTP segment type."""
    tos = [v[0] for level, key, v in ancillary if level == socket.IPPROTO_IP and key == socket.IP_TOS]
    if not data or data[0] not in (0, 1, 3, 8, 9, 12, 13, 14, 15):
        raise RuntimeError('unexpected segment')
    kind = 2 if data[0] >= 8 else int(back)
    if len(tos) != 1 or tos[0] >> 2 != (0, 32, 40)[kind]:
        raise RuntimeError(f'wrong LTP traffic class {kind} {tos}')
    return kind


class Contact:
    """Delay, serialize or drop datagrams. Never generate reports or inspect bundle contents."""

    def __init__(self, stack, base, reverse=None, peers=None, policy='off', selectors=None):
        """Bind the two original peer ports and restrict both ends to the test's loopback peers."""
        self.stop = threading.Event()
        self.pending = []
        self.sockets = {}
        self.lanes = {}
        self.queued = 0
        self.marked = policy != 'off'
        for i in range(2):
            for d in (0, 1):
                node = 19+i+d
                owner = peers[node] if peers else None
                choose = selectors[owner] if policy == 'priority' else None
                self.lanes[i, d] = Lane(node, 20+i-d, owner, choose)
        self.first = None
        self.error = None
        self.stats = []
        self.serial = 0
        for link in range(2 if reverse is None else 4):
            # The second pair carries signed bundles over the same moving links.
            back = link >= 2
            index = link % 2
            port = reverse+1238+1202*index if back else base+40+1202*index
            sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            if self.marked:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_RECVTOS, 1)
            sock.bind((HOST, port))
            self.sockets[sock] = link, (HOST, port-1), (HOST, port+(-1200 if back else 1200))
            self.stats.append(dict(hop=([20+index, 19+index] if back else [19+index, 20+index]),
                                   outage=[0, 0], delivered=[0, 0],
                                   udp_bytes=[0, 0], min_km=ORBIT, max_km=0., last_s=0.))
        self.worker = threading.Thread(target=self.run)
        self.worker.start()
        stack.callback(self.finish)

    def finish(self):
        """Join before closing sockets. Surface failures even on background exceptions."""
        self.stop.set()
        self.worker.join()
        if self.error:
            raise self.error

    def schedule(self, now):
        """Move only dispatchable packets from queues into propagation."""
        wake = now+.02
        for lane in self.lanes.values():
            while any(lane.queues) and lane.free <= now:
                heapq.heappush(self.pending, lane.dispatch())
                self.queued -= 1
            if any(lane.queues):
                wake = min(wake, lane.free)
        return wake

    def run(self):
        """Service a bounded queue in delay order, using wall time for serialization."""
        try:
            while not self.stop.is_set():
                now = time.monotonic()
                wake = self.schedule(now)
                while self.pending and self.pending[0][0] <= now:
                    _, _, sock, dest, data, direction = heapq.heappop(self.pending)
                    link = self.sockets[sock][0]
                    stats = self.stats[link]
                    elapsed = now-self.first
                    if slant(link % 2, elapsed) is None:
                        stats['outage'][direction] += 1
                        continue
                    if sock.sendto(data, dest) != len(data):
                        raise RuntimeError('partial datagram')
                    stats['delivered'][direction] += 1
                    stats['udp_bytes'][direction] += len(data)
                    stats['last_s'] = elapsed
                if self.pending:
                    wake = min(wake, self.pending[0][0])
                delay = max(0, wake-time.monotonic())
                for sock in select.select(list(self.sockets), [], [], delay)[0]:
                    self.receive(sock)
        except Exception as exc:
            self.error = exc

    def receive(self, sock):
        """Apply independent directional queues and light time at the current orbital phase."""
        data, ancillary, flags, addr = sock.recvmsg(65535, 128)
        if flags:
            raise RuntimeError('truncated LTP packet')
        link, src, dst = self.sockets[sock]
        if addr not in (src, dst):
            raise RuntimeError(f'unexpected LTP port {addr}, expected {src} or {dst}')
        direction = int(addr == dst)
        kind = traffic(data, link >= 2, ancillary) if self.marked else 0
        now = time.monotonic()
        # Never let a later arrival preempt a packet already in service.
        self.schedule(now)
        if self.first is None:
            self.first = now
        elapsed = now-self.first
        distance = slant(link % 2, elapsed)
        stats = self.stats[link]
        if distance is None:
            stats['outage'][direction] += 1
            return
        stats.setdefault('first_visible_packet_s', elapsed)
        stats['min_km'] = min(distance, stats['min_km'])
        stats['max_km'] = max(distance, stats['max_km'])
        if self.queued+len(self.pending) >= 256:
            raise RuntimeError('orbital link queue exceeded')
        key = link % 2, direction ^ int(link >= 2)
        self.serial += 1
        self.lanes[key].enqueue(kind, (now, self.serial, distance, sock, src if direction else dst,
                                       data, direction))
        self.queued += 1

    def report(self):
        """Require a real blackout, acquisition, reverse reports and range variation."""
        for s in self.stats:
            if not ((s['hop'][0] > s['hop'][1] or s['outage'][0]) and
                    min(s['delivered']) and s['min_km'] < s['max_km']):
                raise RuntimeError(f'incomplete orbital exercise {s}')
        if self.queued or self.pending:
            raise RuntimeError('undrained contact')
        return self.stats


class Samples:
    """Measure processes in the disposable node directories, excluding this proxy."""

    def __init__(self, work, reverse=None):
        """Record ready peers, including ION processes with a shared working directory."""
        self.work = work.resolve()
        roots = {self.work}
        if reverse is not None:
            roots.add(reverse.resolve())
        self.targets = {}
        for path in Path('/proc').glob('[0-9]*/cwd'):
            try:
                folder = Path(os.readlink(path))
            except OSError:
                continue
            if folder.parent in roots and folder.name.isdigit():
                self.targets[int(path.parent.name)] = folder
        self.peak = {}
        self.ready = self.poll()

    def poll(self):
        """Ignore a process that exited mid-sample and update simultaneous high readings."""
        from relay_metrics import memory
        total = {}
        for pid, folder in self.targets.items():
            try:
                if Path(os.readlink(f'/proc/{pid}/cwd')) != folder:
                    continue
                sample = memory([pid])
            except (OSError, KeyError, TypeError):
                continue
            for key, val in sample.items():
                total[key] = total.get(key, 0)+val
        for key, val in total.items():
            self.peak[key] = max(self.peak.get(key, 0), val)
        return total
