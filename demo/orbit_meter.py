# SPDX-License-Identifier: Apache-2.0
"""Measure the isolated orbital route at the IPv4 layer without exporting packets."""
from pathlib import Path
import socket
import struct
import threading
import time

from orbital_links import Samples, offset
from relay_metrics import TCP
from test_ion import require
from test_mixed_cla import LINKS, NODES


class RouteMeter:
    """Observe loopback once per packet, separating attempts from proxy deliveries."""

    def __init__(self, stack, namespace, base, work, reverse=None):
        """Map both directions by the fixed induct ports in a private net namespace."""
        require(namespace == Path('/proc/self/ns/net').readlink(), 'network isolation')
        sock = stack.enter_context(socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(0x800)))
        sock.bind(('lo', 0x800))
        sock.setsockopt(socket.SOL_SOCKET, 35, 1)  # Linux SO_TIMESTAMPNS, 64-bit guest
        sock.settimeout(.04)
        self.ports = {}
        self.rows = {}
        self.observed = {} if reverse is None else {n: [] for n in (13, 14, 15, 16, 50)}
        for src, dst in zip(NODES, NODES[1:]):
            proto = 6 if LINKS[src] in TCP else 17
            # Count the original directional sender once, excluding proxy copies.
            self.ports[proto, base+offset(src)+2*dst] = src, False, False
            self.ports[proto, base+offset(dst)+2*dst] = src, True, False
            self.rows[src] = dict(src=src, dst=dst, cla=LINKS[src], tx_ip=0, rx_ip=0,
                                  payload=0, first_4k_ns=None)
            if reverse is not None:
                self.ports[proto, reverse+offset(dst)+2*src] = src, False, True
                self.ports[proto, reverse+offset(src)+2*src] = src, True, True
                self.rows[src].update(ccs_tx_ip=0, ccs_rx_ip=0)
        self.samples = Samples(work, work/'back' if reverse else None)
        self.start = time.time_ns()
        self.error = None
        self.end = threading.Event()
        self.reader = threading.Thread(target=self.read, args=(sock,))
        self.sampler = threading.Thread(target=self.sample)
        self.reader.start()
        self.sampler.start()
        stack.callback(self.stop)
        self.sock = sock

    def cpu(self):
        """Sum high-resolution process clocks, including exited, unreaped peers."""
        values = {}
        for pid, folder in self.samples.targets.items():
            node = int(folder.name)
            values[node] = values.get(node, 0)+time.clock_gettime_ns((~pid << 3) | 2)
        require(set(values) == set(NODES), 'incomplete CPU cohort')
        return values

    def stop(self):
        """Join both workers before closing the packet socket."""
        self.end.set()
        self.reader.join()
        self.sampler.join()

    def sample(self):
        """Sample simultaneous working sets while the controller waits on delivery."""
        try:
            while not self.end.wait(.075):
                self.samples.poll()
        except Exception as exc:
            self.error = exc

    def read(self, sock):
        """Use kernel receive times and count even empty transport ACKs in IP totals."""
        try:
            while not self.end.is_set():
                try:
                    data, meta, flags, addr = sock.recvmsg(65535, 128)
                except TimeoutError:
                    continue
                if addr[2] != socket.PACKET_HOST or data[9] not in (6, 17):
                    continue
                require(not flags, 'truncated packet')
                sec, ns = struct.unpack('@ll', meta[0][2])
                stamp = sec*10**9+ns-self.start
                if stamp < 0:
                    continue
                ip = (data[0] & 15)*4
                size = int.from_bytes(data[2:4], 'big')
                proto = data[9]
                source, dest = struct.unpack_from('!HH', data, ip)
                if (proto, dest) in self.ports:
                    hop, arrived, back = self.ports[proto, dest]
                    shift = -1200 if back else 1200
                    prefix = 'ccs_' if back else ''
                    if source == dest-shift and hop in (19, 20):
                        require(arrived, 'proxy copy')
                    elif hop in (19, 20) and source == dest+shift:
                        self.rows[hop][prefix+'rx_ip'] += size
                        continue
                    else:
                        self.rows[hop][prefix+'tx_ip'] += size
                    if arrived and not back:
                        row = self.rows[hop]
                        header = 8 if proto == 17 else (data[ip+12] >> 4)*4
                        row['payload'] += size-ip-header
                        if row['dst'] in self.observed and size > ip+header:
                            require(row['payload'] <= 512*1024, 'observation bound')
                            self.observed[row['dst']].append((stamp+self.start, data[ip+header:size]))
                        if row['first_4k_ns'] is None and row['payload'] >= 4096:
                            row['first_4k_ns'] = stamp
                elif (proto, source) in self.ports:
                    hop, _, back = self.ports[proto, source]
                    if hop not in (19, 20):
                        self.rows[hop]['ccs_rx_ip' if back else 'rx_ip'] += size
        except Exception as exc:
            self.error = exc

    def report(self, useful, sent):
        """Require an intact capture and a bulk-data marker on every hop."""
        self.stop()
        if self.error:
            raise self.error
        _, drops = struct.unpack('II', self.sock.getsockopt(263, 6, 8))  # PACKET_STATISTICS
        require(drops == 0, 'capture loss')
        previous = 0
        for row in self.rows.values():
            total = row['tx_ip']+row['rx_ip']
            require(row['tx_ip'] >= useful and row['first_4k_ns'] is not None, str(row))
            row['efficiency'] = useful/total
            row['first_4k_ns'] -= sent-self.start
            row['step_ns'] = row['first_4k_ns'] - previous
            previous += row['step_ns']
        return list(self.rows.values())
