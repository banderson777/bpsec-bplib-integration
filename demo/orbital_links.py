# SPDX-License-Identifier: Apache-2.0
"""Two duplex, geometry-controlled LTP/UDP links for the mixed twenty-node lab."""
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


class Contact:
    """Delay, serialize or drop datagrams. Never generate reports or inspect bundle contents."""

    def __init__(self, stack, base, reverse=None):
        """Bind the two original peer ports and restrict both ends to the test's loopback peers."""
        self.stop = threading.Event()
        self.pending = []
        self.sockets = {}
        self.available = {}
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

    def run(self):
        """Service a bounded queue in delay order, using wall time for serialization."""
        try:
            while not self.stop.is_set():
                now = time.monotonic()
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
                delay = min(.02, max(0, self.pending[0][0]-now)) if self.pending else .02
                for sock in select.select(list(self.sockets), [], [], delay)[0]:
                    self.receive(sock)
        except Exception as exc:
            self.error = exc

    def receive(self, sock):
        """Apply independent directional queues and light time at the current orbital phase."""
        data, addr = sock.recvfrom(65535)
        link, src, dst = self.sockets[sock]
        if addr not in (src, dst):
            raise RuntimeError(f'unexpected LTP port {addr}, expected {src} or {dst}')
        direction = int(addr == dst)
        now = time.monotonic()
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
        if len(self.pending) >= 256:
            raise RuntimeError('orbital link queue exceeded')
        key = link % 2, direction ^ int(link >= 2)
        finish = max(self.available.get(key, now), now)+(len(data)+28)*8/RATE
        self.available[key] = finish
        self.serial += 1
        heapq.heappush(self.pending, (finish+distance/299792.458, self.serial, sock,
                                      src if direction else dst, data, direction))

    def report(self):
        """Require a real blackout, acquisition, reverse reports and range variation."""
        for s in self.stats:
            if not ((s['hop'][0] > s['hop'][1] or s['outage'][0]) and
                    min(s['delivered']) and s['min_km'] < s['max_km']):
                raise RuntimeError(f'incomplete orbital exercise {s}')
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
