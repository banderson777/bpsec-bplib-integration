# SPDX-License-Identifier: Apache-2.0
"""Measure adjacent CLA traffic and Linux resources only inside the isolated relay lab."""
import ctypes
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from test_ion import require
from bsl_reference_peer import block_crc

LOCAL = {'ipc', 'encap', 'ltpencap'}
TCP = {'stcp', 'tcp', 'v4', 'tls'}
COUNTER_TABLE = 'cla_lab'


def command(*argv):
    """Fail on an unavailable or rejected measurement, including an nft error."""
    return subprocess.check_output(argv, text=True, timeout=10)


def private_network():
    """Create an empty network namespace before enabling any loopback counters."""
    ns = Path('/proc/self/ns/net')
    original = ns.readlink()
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.unshare(0x40000000):  # CLONE_NEWNET
        raise OSError(ctypes.get_errno(), 'cannot isolate relay counters')
    require(ns.readlink() != original, 'missing private network')
    command('ip', 'link', 'set', 'lo', 'up')
    command('nft', 'add', 'table', 'ip', COUNTER_TABLE)
    return ns.readlink()


def memory(pids):
    """Sum live processes by private working directory, including ION helpers."""
    counters = dict(rss_kib=0, hwm_kib=0, pss_kib=0, threads=0, fds=0, writes=0, processes=len(pids))
    for pid in pids:
        root = Path('/proc')/str(pid)
        fields = dict(re.findall(r'^(VmRSS|VmHWM|Threads):\s+(\d+)', (root/'status').read_text(), re.M))
        counters['rss_kib'] += int(fields['VmRSS'])
        counters['hwm_kib'] += int(fields['VmHWM'])
        counters['threads'] += int(fields['Threads'])
        counters['fds'] += len(list((root/'fd').iterdir()))
        counters['pss_kib'] += int(re.search(r'^Pss:\s+(\d+)', (root/'smaps_rollup').read_text(), re.M)[1])
        counters['writes'] += int(re.search(r'^write_bytes:\s+(\d+)', (root/'io').read_text(), re.M)[1])
    return counters


def resources(clocks):
    """Reverse Linux MAKE_PROCESS_CPUCLOCK to use the same cohort as CPU sampling."""
    return [memory([~(clock >> 3) for clock in group]) for group in clocks]


def rules(mode, base, namespace):
    """Count both directions once, separate from harness UDP and management traffic."""
    require(namespace == Path('/proc/self/ns/net').readlink(), 'lost private network')
    chain = 'pair' + str(base)
    proto = 'tcp' if mode in TCP else 'udp'
    args = ('ip', COUNTER_TABLE, chain)
    command('nft', 'add', 'chain', *args, '{ type filter hook output priority 0; }')
    for field, port in [('dport', base+34), ('sport', base+34), ('dport', base+33)]:
        command('nft', 'add', 'rule', *args, proto, field, str(port), 'counter', 'return')
    return args


def accounting(mode, folder, chain):
    """Use measured IPv4 output lengths, or the profile's local frame boundary."""
    if mode == 'file':
        return (folder/'frames.bin').stat().st_size
    if mode == 'spp':
        log = (folder/'16/console.log').read_text()
        return sum(4 + int(n) for n in re.findall(r'spp_loopback: Sent (\d+) bytes', log))
    if mode in LOCAL:
        return sum(int.from_bytes((folder/node/'local.bytes').read_bytes(), sys.byteorder)
                   for node in ('16', '17'))
    records = json.loads(command('nft', '-j', 'list', 'chain', *chain))['nftables']
    counters = [part['counter']['bytes'] for row in records if 'rule' in row
                for part in row['rule']['expr'] if 'counter' in part]
    require(len(counters) == 3, 'missing network counters')
    return sum(counters)


def boundary(mode):
    """Label the denominator so local and network byte ratios remain distinct."""
    return dict(ipc='LTP records', encap='encap frames', ltpencap='encap frames',
                file='archive', spp='FIFO').get(mode, 'IPv4')


class Profile:
    """Collect observations outside delivery timing while both peers are alive."""

    def __init__(self, case, folder, base, namespace, row):
        """Install private byte counters before the processes start."""
        self.mode, _, _ = case
        self.folder = folder
        self.chain = None
        if self.mode in LOCAL:
            for node in ('16', '17'):
                (folder/node/'local.bytes').write_bytes(bytes(8))
        elif self.mode not in ('spp', 'file'):
            self.chain = rules(self.mode, base, namespace)
        self.data = row['profile'] = dict(boundary=boundary(self.mode), loaded=[], link_bytes=[],
                                          latencies_ns=[], crc_checked=0)

    def ready(self, clocks):
        """Capture memory after route readiness but before the first bundle."""
        self.data['ready'] = resources(clocks)

    def sample(self, clocks, first_ns=None):
        """Exclude startup and include deferred acknowledgments between bursts."""
        time.sleep(0.10)
        total = accounting(self.mode, self.folder, self.chain)
        snapshot = resources(clocks)
        if first_ns is not None:
            self.data.update(first_ns=first_ns, warm=snapshot)
        else:
            self.data['link_bytes'].append(total - self.last)
            self.data['loaded'].append(snapshot)
        self.last = total

    def delivery(self, payload, elapsed):
        """Match latency by creation tuple and independently verify any payload CRC."""
        require(elapsed > 0 and payload[3] in (0, 1, 2), 'bad latency or CRC type')
        self.data['latencies_ns'].append(elapsed)
        if payload[3]:
            require(len(payload) == 6 and block_crc(payload, payload[3]) == payload[5], 'payload CRC')
            self.data['crc_checked'] += 1

    def finish(self, case, count, size, rounds):
        """Record observed delivery checks separately from channel authentication."""
        require(len(self.data['link_bytes']) == rounds-1 and
                min(self.data['link_bytes']) >= count*size, 'incomplete adjacent byte count')
        require(len(self.data['latencies_ns']) == rounds*count, 'delivery count')
        self.data['verified'] = 1+rounds*count
        self.data['security'] = 'delivery'
        if self.mode == 'tls':
            if case[1] == 'HDTN':
                log = (self.folder/'16/console.log').read_text()
                require('preverified=true' in log and 'subjectAltName matches' in log
                        and 'using secure protocol: TLSv1.3' in log, 'missing TLS 1.3 evidence')
            self.data['security'] = 'mutual TLS' if case[2] == 'Rust' else 'server TLS'
