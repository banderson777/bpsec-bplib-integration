# SPDX-License-Identifier: Apache-2.0
"""Add native BPv7 relays to the original two-router lab without translating their shared link."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import secrets
import select
import socket
import struct
import subprocess
import sys
import threading
import time

import cbor2
from compare_relays import (HOST, COUNT, SIZE, ROUNDS, MODES, batch, cpu_snapshot,
                            hdtn_node, ion_node, relay_clocks)
from relay_metrics import Profile, private_network
from test_ion import isolated, require, udp
from test_mixed_cla import launch

NEW = ('Hardy', 'Unibo', 'ud3tn')
ADDED = dict(v4=('Hardy', 'Unibo'), tcp=('ud3tn', 'Unibo'), mtcp=('ud3tn',))


def additions(reference=False):
    """Generate both directions and same-stack controls, excluding existing cases."""
    for mode, extra in ADDED.items():
        peers = MODES.get(mode, ()) + extra
        for a in peers:
            for b in peers:
                if reference or a in extra or b in extra:
                    yield mode, a, b


def read(sock, size):
    """Read a bounded field from a private test endpoint."""
    require(0 <= size <= 65536, 'field size')
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size-len(data))
        require(part, 'early EOF')
        data.extend(part)
    return bytes(data)


def handshake(sock, active):
    """Negotiate the lab TCPCLv4 access link. No TLS or extension is requested."""
    sock.settimeout(6)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    contact = b'dtn!\x04\x00'
    eid = b'ipn:10.0' if active else b'ipn:50.0'
    init = struct.pack('!BHQQH', 7, 0, 65536, 65536, len(eid))+eid+bytes(4)
    for packet in (contact, init):
        if active:
            sock.sendall(packet)
        if packet == contact:
            require(read(sock, 6) == contact, 'contact')
        else:
            kind, _, segment, transfer, n = struct.unpack('!BHQQH', read(sock, 21))
            require(kind == 7 and segment >= 4096 and transfer >= 8192, 'session parameters')
            identity = read(sock, n)
            expected = 16 if active else 17
            require(identity in (f'ipn:{expected}.0'.encode(), f'ipn:0.{expected}.0'.encode()),
                    f'peer identity {identity!r}')
            require(read(sock, 4) == bytes(4), 'session extensions')
        if not active:
            sock.sendall(packet)


def collect(conn, stream):
    """Read one complete bundle from a TCPCLv4 or MTCP collection session."""
    if stream:
        prefix = read(conn, 1)[0]
        require(prefix in (0x59, 0x5a), 'MTCP byte string')
        return read(conn, int.from_bytes(read(conn, 2 if prefix == 0x59 else 4), 'big'))
    data = bytearray()
    while True:
        kind = read(conn, 1)
        if kind == b'\x04':
            continue
        require(kind == b'\x01', f'segment type {kind!r}')
        flags, tag = struct.unpack('!BQ', read(conn, 9))
        require(flags <= 3 and bool(flags & 2) == (not data), 'segment boundary')
        if flags & 2:
            first = tag
            ext = read(conn, int.from_bytes(read(conn, 4), 'big'))
            require(not ext or (len(ext) == 13 and ext[0] <= 1 and ext[1:5] == b'\0\1\0\10'),
                    'unexpected extension')
            declared = int.from_bytes(ext[5:], 'big') if ext else None
            require(declared is None or 0 < declared <= 65536, 'transfer length')
        size = int.from_bytes(read(conn, 8), 'big')
        require(tag == first and 0 < size <= 65536-len(data), 'segment length or id')
        if declared is not None:
            total = len(data)+size
            require(total <= declared and bool(flags & 1) == (total == declared),
                    'inconsistent transfer length')
        data.extend(read(conn, size))
        conn.sendall(struct.pack('!BBQQ', 2, flags, tag, len(data)))
        if flags & 1:
            return bytes(data)


class Access:
    """Use native ingress and egress only at the two outside edges of a trial."""

    def __init__(self, stack, base, source, sink, via=False, rounds=ROUNDS):
        """Arm the collector before any outduct is created."""
        self.bridge_in = via and sink == 'ud3tn'
        end = 36 if sink in ('C', 'Rust') else 100
        self.sock = stack.enter_context(udp(base+(102 if via and not self.bridge_in else end)))
        self.source = source
        self.tag = 0
        self.delivered = 0
        self.error = None
        if sink in NEW:
            listener = stack.enter_context(socket.socket())
            listener.bind((HOST, base+100))
            listener.listen()
            listener.settimeout(0.2)
            stop = threading.Event()

            def receive():
                """Acknowledge collector traffic independently while injection continues."""
                with ExitStack() as sessions, udp() as out:
                    sockets = [listener]
                    left = 1+COUNT*rounds
                    try:
                        while left and not stop.is_set():
                            for ready in select.select(sockets, [], [], .1)[0]:
                                if ready is listener:
                                    require(len(sockets) <= 32, 'access socket budget')
                                    conn = sessions.enter_context(listener.accept()[0])
                                    conn.settimeout(6)
                                    if sink != 'ud3tn':
                                        handshake(conn, False)
                                    sockets.append(conn)
                                elif not ready.recv(1, socket.MSG_PEEK):
                                    sockets.remove(ready)
                                    ready.close()
                                else:
                                    out.sendto(collect(ready, sink == 'ud3tn'), (HOST, base+100))
                                    left -= 1
                                    if not left:
                                        return
                    except (OSError, AssertionError) as error:
                        self.error = error

            worker = threading.Thread(target=receive, daemon=True)
            worker.start()
            stack.callback(worker.join, 9)
            stack.callback(stop.set)

    def check_tail(self):
        """Reject extra datagrams at native UDP egress after the last timed burst."""
        require(not select.select([self.sock], [], [], 0.2)[0], 'extra delivery after final burst')

    def connect(self, stack, base):
        """Connect directly to the first router after its induct starts."""
        if self.source in NEW:
            self.conn = stack.enter_context(socket.create_connection((HOST, base+32), timeout=6))
            if self.source != 'ud3tn':
                handshake(self.conn, True)

    def sendto(self, data, address):
        """Pass the original serialized frame to the first node."""
        if self.source not in NEW:
            return self.sock.sendto(data, (HOST, address[1]-2) if self.bridge_in else address)
        if self.source == 'ud3tn':
            self.conn.sendall(cbor2.dumps(data))
        else:
            self.tag += 1
            for start in range(0, len(data), 4096):
                part = data[start:start+4096]
                end = start+len(part)
                flags = (2 if not start else 0) | int(end == len(data))
                packet = struct.pack('!BBQ', 1, flags, self.tag)
                if not start:
                    packet += bytes(4)
                self.conn.sendall(packet+struct.pack('!Q', len(part))+part)
                require(read(self.conn, 18) == struct.pack('!BBQQ', 2, flags, self.tag, end),
                        'access ACK')
        return len(data)

    def recv(self, limit):
        """Propagate collector failures instead of silently counting a timeout."""
        try:
            data = self.sock.recv(limit)
            self.delivered += 1
            return data
        except socket.timeout:
            if self.error:
                raise self.error
            raise TimeoutError(f'after {self.delivered} deliveries')


def start(stack, path, log, env, command):
    """Own the process until the case has finished, including setup failure."""
    proc = subprocess.Popen(command, cwd=path, env=env, stdout=log, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL)

    def stop():
        """Reap only the foreground child created by this case."""
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    stack.callback(stop)
    time.sleep(.2)
    require(proc.poll() is None, f'{command[0]} startup')


def external(stack, path, name, node, base, mode, sink):
    """Use each project's routing controls and a distinct work directory."""
    peer = 17 if node == 16 else 50
    port, target = base+node*2, base+peer*2
    env = dict(os.environ, UNIBO_BP=str(path), TOKIO_WORKER_THREADS='2')
    log = stack.enter_context((path/'console.log').open('wb'))

    def run(*args):
        """Start a service with the per-node environment."""
        start(stack, path, log, env, list(args))

    if name == 'Hardy':
        # Keep one session and one transfer in flight for single-session peers.
        limits = ('  max-idle-connections: 1\n  max-outstanding-transfers: 1\n'
                  if node == 16 and sink in ('C', 'Rust', 'Unibo') else '')
        grpc = base+60+node
        routes = path/'routes'
        routes.write_text('ipn:50.* via ipn:17.0\n' if node == 16 else '')
        (path/'bpa.toml').write_text(f'''log-level = "info"
admin-endpoints = ["ipn:{node}.0"]
[grpc]
address = "{HOST}:{grpc}"
services = ["cla"]
[static-routes]
routes-file = "{routes}"
watch = "none"
[storage.metadata]
type = "memory"
[storage.bundle]
type = "memory"
''')
        (path/'cla.yaml').write_text(f'''log-level: info
bpa-address: "http://{HOST}:{grpc}"
cla-name: "tcp-{node}"
peers: ["{HOST}:{target}"]
cla:
  listeners: ["{HOST}:{port}"]
  segment-mru: 16384
{limits}''')
        run('hardy-bpa-server', '-c', 'bpa.toml')
        run('hardy-tcpclv4-server', '-c', 'cla.yaml')
    elif name == 'Unibo':
        here, there = f'ipn:{node}.0', f'ipn:{peer}.0'
        run('unibo-bp', 'start', '--set-storage-size', '16000000', '--ipn-admin', here,
            '--dtn-admin', f'dtn://node{node}.dtn/')
        run('unibo-bp-tcpcl')
        for cmd in [f'tcpcl induct add --port {port}', f'region home --register-node {here}',
                    f'region home --register-node {there}',
                    f'contact add --start-time +0 --end-time +600 --sender {here} --receiver {there} '
                    '--xmit-rate 100000000',
                    f'routing static add --destination ipn:50.0 --gateway {there}',
                    f'tcpcl outduct add --peer {there} --hostname {HOST} --port {target} '
                    f'--tcpcl-version {3 if node == 16 and mode == "tcp" else 4}']:
            subprocess.run(['unibo-bp-admin', *cmd.split()], cwd=path, env=env, stdout=log,
                           stderr=subprocess.STDOUT, check=True, timeout=5)
    else:
        require(name == 'ud3tn', 'unknown relay')
        env.pop('UD3TN_TCPCLV3_RX_ONLY', None)
        if mode == 'tcp' and node == 17:
            env['UD3TN_TCPCLV3_RX_ONLY'] = '1'
        env['LAB_SECRET'] = secrets.token_hex(24)
        proto = 'tcpclv3' if mode == 'tcp' else 'mtcp'
        inc, out = ('mtcp', proto) if node == 16 else (proto, 'mtcp')
        opts = f'{inc}:{HOST},{port}'
        if inc != out:
            opts += f';{out}:{HOST},{port+10}'
        run('ud3tn', '-e', f'ipn:{node}.0', '-b', '7', '-c', opts, '-x', 'LAB_SECRET',
            '-s', 'aap.sock', '-S', 'aap2.sock')
        cmd = [sys.executable, '-m', 'ud3tn_utils.aap2.bin.aap2_config', '--socket', 'aap2.sock',
               '--secret-var', 'LAB_SECRET', '-s', '0', '600', '100000000']
        if peer != 50:
            cmd.extend(['-r', 'ipn:50.0'])
        subprocess.run([*cmd, f'ipn:{peer}.0', f'{out}:{HOST}:{target}'], cwd=path, env=env,
                       stdout=log, stderr=subprocess.STDOUT, check=True, timeout=6)


def measure(args, row, folder, base):
    """Require successful delivery through the actual two-node convergence layer."""
    rounds = args.rounds
    mode, source, sink = case = row['case']
    via = mode == 'via'
    if via:
        mode = 'tcp'
        edge = sink if source == 'ud3tn' else source
        if source == 'ud3tn':
            sink = 'ION'
        else:
            source = 'ION'
    for node in ('16', '17'):
        (folder/node).mkdir()
    profile = Profile(('tcp' if mode == 'mtcp' else mode, source, sink), folder, base,
                      private_network(), row)
    with ExitStack() as stack:
        access = Access(stack, base, source, sink, via, rounds)
        if via:
            first = source == 'ION'
            path = folder/'adapter'
            path.mkdir()
            exe = args.c_peer if edge == 'C' else args.rust_peer
            extra = launch(stack, path, [exe, '15' if first else '18', 'udp', 'udp',
                                         str(base if first else base+64), str(1+COUNT*rounds),
                                         'relay'], [b'ready\n'])
        for node, name, incoming, outgoing in [(17, sink, mode, 'udp'), (16, source, 'udp', mode)]:
            path = folder/str(node)
            if name in NEW:
                external(stack, path, name, node, base, mode, sink)
            elif name == 'ION':
                stack.enter_context(ion_node(args, path, node, incoming, outgoing, base))
            elif name == 'HDTN':
                hdtn_node(args, stack, path, node, incoming, outgoing, base)
            else:
                exe = args.c_peer if name == 'C' else args.rust_peer
                launch(stack, path, [exe, str(node), incoming, outgoing, str(base),
                                     str(1+COUNT*rounds), 'relay'], [b'ready\n'],
                       dict(os.environ, LAB_HDTN_V4='1') if args.wide_c or
                       (incoming == 'v4' and source == 'HDTN' and name == 'C') else None)
        time.sleep(.6)
        access.connect(stack, base)
        clocks = relay_clocks(folder)
        if via:
            clocks[0 if first else 1].append((~extra.pid << 3) | 2)
        profile.ready(clocks)
        warm = batch(access, base, 1)
        profile.sample(clocks, warm[0])
        cpu, samples = [], []
        for i in range(rounds):
            active = i < rounds-1
            samples.append(batch(access, base, COUNT, clocks if active else None, cpu, profile=profile))
            if active:
                profile.sample(clocks)
        profile.finish(case, COUNT, SIZE, rounds)
        require(profile.data['crc_checked'] == COUNT*rounds, 'missing payload CRC')
        if sink not in NEW:
            # The final ACK race can cause a retry after the last expected frame.
            # Observe this outside the timers and only on direct UDP collectors.
            access.check_tail()
        row.update(cpu_ns=cpu, processes=list(map(len, clocks)), samples=samples)


def run(args):
    """Retain failures as explicit results with private logs outside the export."""
    args.uncapped = True
    for key in ('LAB_HDTN_V4', 'LAB_TCPCL_SEGMENT'):
        os.environ.pop(key, None)
    args.out.mkdir(mode=0o700)
    cases = list(additions(args.reference))
    if args.skip_hdtn_unibo:
        cases = [case for case in cases if case[0] != 'v4' or set(case[1:]) != {'HDTN', 'Unibo'}]
    if args.via:
        cases = [('via', a, b) for peer in ('C', 'Rust')
                 for a, b in ((peer, 'ud3tn'), ('ud3tn', peer))]
    require(args.rounds == ROUNDS or args.select, 'extra rounds only in focused tests')
    if args.select:
        cases = [case for case in cases if '-'.join(case) in args.select]
        require(len(cases) == len(args.select), 'unknown or duplicate case')
    require(not args.wide_c or cases == [('v4', 'Unibo', 'C')], 'wide control only')
    failed = 0
    with (args.out/'results.jsonl').open('x') as out:
        for i, case in enumerate(cases):
            root = args.out/'-'.join(case)
            root.mkdir()
            row = dict(case=case, load1=os.getloadavg()[0])
            try:
                measure(args, row, root, 24500+i*120)
            except (AssertionError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                failed += 1
                print(case, type(error).__name__, str(error)[:220], flush=True)
                row = dict(case=case, error=type(error).__name__)
            else:
                print(case, 'PASS', flush=True)
            print(json.dumps(row), file=out, flush=True)
    return int(bool(failed))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ['out', 'ion-root', 'hdtn-root', 'c-peer', 'rust-peer']:
        parser.add_argument('--'+field, type=Path, required=True)
    parser.add_argument('--ion-libs', default='')
    parser.add_argument('--rounds', type=int, default=ROUNDS, choices=range(ROUNDS, 7),
                        help='bursts per selected diagnostic case, up to 97 total deliveries')
    parser.add_argument('--select', nargs='+')
    parser.add_argument('--reference', action='store_true', help='include existing v3 and v4 cases')
    parser.add_argument('--skip-hdtn-unibo', action='store_true', help='reserve this v4 pair for bounded Unibo')
    parser.add_argument('--wide-c', action='store_true', help='8192-byte C segment control')
    parser.add_argument('--via', action='store_true', help='separate C/Rust to µD3TN paths using ION')
    sys.exit(isolated(run, parser.parse_args()))
