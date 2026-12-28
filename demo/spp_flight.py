# SPDX-License-Identifier: Apache-2.0
"""Run an isolated five-node SPP transfer with the live COSMOS interface."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import secrets
import select
import shutil
import socket
import struct
import subprocess
import sys
import time

import cbor2
import five_node
from check_spp import check, frame, record, transfer
from compare_relays import ion_node
from test_five_node import custody_count
from test_ion import isolated

ROOT = Path(__file__).resolve().parents[1]


def providers(args, folder, stack):
    """Keep the real ION provider and redirect only its FIFO name."""
    source = (args.ion_source/'bpv7/spp/stub/spp_loopback_provider.c').read_text()
    check(source.count('"/tmp/spp_loopback_fifo"') == 1, 'unexpected ION provider')
    ends = {}
    for side, own, peer in [('left', 3, 13), ('right', 14, 4)]:
        sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        sock.bind(('127.0.0.1', args.base + own))
        sock.connect(('127.0.0.1', args.base + peer))
        for direction in ('in', 'out'):
            name = side + direction
            os.mkfifo(folder/name, 0o600)
            code = source.replace('"/tmp/spp_loopback_fifo"', f'"{name}"')
            subprocess.run(['cc', '-shared', '-fPIC', '-pthread', '-x', 'c', '-',
                            '-o', folder/(name+'.so')], input=code, text=True, check=True)
            fd = os.open(folder/name, os.O_RDWR | os.O_NONBLOCK)
            stack.callback(os.close, fd)
            ends[sock if direction == 'in' else fd] = (sock, fd, own)
    return ends


def pump(ends, events, timeout, refusals):
    """Carry complete unmodified packets between connected UDP and ION."""
    for key in select.select(list(ends), [], [], timeout)[0]:
        sock, fd, port = ends[key]
        tx = key != sock
        if tx:
            n, = struct.unpack('>I', transfer(fd, 4))
            check(6 < n <= 17006, 'bad FIFO length')
            packet = transfer(fd, n)
        else:
            packet = sock.recv(65535)
        stamp = time.monotonic_ns()
        seq = int.from_bytes(packet[2:4], 'big') & 16383
        check(6 < len(packet) <= 17006 and packet == frame(packet[6:], seq), 'bad SPP header')
        blocks = cbor2.loads(packet[6:])
        types = [b[0] for b in blocks[1:]]
        data = (port == 14) == tx
        if data:
            check(types.count(12) == types.count(13) == 1, 'missing BCB or CTEB')
        elif 11 not in types:
            check(tx and blocks[0][3:5] == [[2,[20,0]], [2,[30,0]]] and 193 in types,
                  'unexpected unsigned traffic')
            refusals.append(stamp)
        events.append((stamp, port, int(tx), seq, len(packet)))
        if tx:
            check(sock.send(packet) == len(packet), 'short write')
        else:
            wire = record(packet)
            transfer(fd, len(wire), wire)


def processes(children, ion):
    """Identify only our cFE cores and processes with the private ION working directory."""
    group = {i: [Path('/proc')/str(p.pid)] for i, p in children.items()}
    group[3] = []
    for path in Path('/proc').glob('[0-9]*'):
        try:
            if (path/'cwd').readlink() == ion:
                group[3].append(path)
        except OSError:
            continue
    check(len(group[3]) >= 6, 'ION process discovery failed')
    return group


def snapshot(groups):
    """Sum CPU ticks and resident pages over the same live process set."""
    rows = {}
    for i, paths in groups.items():
        ticks = rss = threads = 0
        for path in paths:
            fields = (path/'stat').read_text().rsplit(')', 1)[1].split()
            ticks += int(fields[11]) + int(fields[12])
            threads += int(fields[17])
            rss += int(fields[21])
        rows[i] = (ticks, rss * os.sysconf('SC_PAGE_SIZE'), threads)
    return time.monotonic_ns(), rows


def summary(values):
    """Keep extremes and arithmetic mean for the supplied observations."""
    check(bool(values), 'no observations')
    return [round(v, 5) for v in (min(values), sum(values)/len(values), max(values))]


def packet_sockets(base):
    """Read Linux UDP queue bytes, socket identity and lifetime drops in this namespace."""
    rows = {}
    for line in Path('/proc/net/udp').read_text().splitlines()[1:]:
        fields = line.split()
        local, remote = fields[1:3]
        port = int(local.split(':')[1], 16) - base
        if port not in (2, 3, 4, 5, 12, 13, 14, 15):
            continue
        peer = port - 10 if port >= 12 else port + 10
        if local != f'0100007F:{base+port:04X}' or remote != f'0100007F:{base+peer:04X}':
            continue
        check(port not in rows, 'ambiguous SPP socket')
        rows[port] = (int(fields[9]), int(fields[-1]), int(fields[4].split(':')[1], 16))
    check(len(rows) == 8, 'expected eight connected UDP provider sockets')
    return rows


def account_sockets(result, before, after, strict):
    """Detect socket replacement and keep transport drops distinct from trace gaps."""
    for hop, link in result['links'].items():
        for direction, port in [('forward', hop+1), ('reverse', hop+11)]:
            inode, drops, pending = after[port]
            check(inode == before[port][0] and drops >= before[port][1], 'socket changed')
            link[direction+'_udp_drops'] = drops - before[port][1]
            link[direction+'_pending_bytes'] = pending
            if strict:
                check(not (drops - before[port][1] or pending or link['unmatched_'+direction]),
                      f'loss or backlog on hop {hop} {direction}')


def metrics(events, samples, size, count, started, delivered, finished, groups, runtime):
    """Pair one send with one receive using direction, sequence and SPP length."""
    result = dict(application_bytes=size, records=count, seconds=(delivered-started)/1e9,
                  custody_tail_ms=(finished-delivered)/1e6, mbps=size*8000/(delivered-started),
                  intervals=len(samples)-1, nodes={}, links={})
    for i in range(1, 6):
        cpu = [100e9*(b[i][0]-a[i][0])/os.sysconf('SC_CLK_TCK')/(end-start)
               for (start,a),(end,b) in zip(samples, samples[1:])]
        rows = [s[i] for _,s in samples]
        db = sum(p.stat().st_size for p in (runtime/f'node{i}').glob('*.db*'))
        result['nodes'][i] = dict(processes=len(groups[i]), threads=summary([r[2] for r in rows]),
            cpu_pct=summary(cpu), cpu_seconds=(rows[-1][0]-rows[0][0])/os.sysconf('SC_CLK_TCK'),
            rss_bytes=summary([r[1] for r in rows]), idle_rss=rows[0][1], sqlite_files_bytes=db)
    for i in range(1,5):
        forward, reverse = [], []
        lost = []
        for src, dst, times in [(11+i,1+i,forward), (1+i,11+i,reverse)]:
            txs = [(t,s,n) for t,p,tx,s,n in events if tx and p == src]
            rxs = [(t,s,n) for t,p,tx,s,n in events if not tx and p == dst]
            check(txs and rxs and len(txs)<16384, 'empty link or sequence wrap')
            sent = {s: (a,n) for a,s,n in txs}
            check(list(sent)==list(range(len(txs))), 'duplicate or missing TX observation')
            for b,r,m in rxs:
                check(r in sent, f'unexpected receive at {dst}')
                a,n = sent.pop(r)
                check(n == m and b >= a, 'packet pairing mismatch')
                times.append((a,b,n))
            lost.append(len(sent))
            times.extend((a,None,n) for a,n in sent.values())
            times.sort()
        check(len(forward)>=count, 'missing offers')
        data = sum(n for a,b,n in forward)
        control = sum(n for a,b,n in reverse)
        result['links'][i] = dict(data_packets=len(forward), reply_packets=len(reverse),
            unmatched_forward=lost[0], unmatched_reverse=lost[1],
            data_bytes=data, reply_bytes=control, efficiency_pct=100*size/(data+control),
            forward_ms=summary([(b-a)/1e6 for a,b,n in forward if b is not None]),
            reply_ms=summary([(b-a)/1e6 for a,b,n in reverse if b is not None]),
            data_mbps=data*8000/(max(b or a for a,b,n in forward)-forward[0][0]))
    return result


def trial(args):
    """Launch downstream first and gate the source until the operator probe passes."""
    sys.path.insert(0, str(args.rust/'examples'))
    from check_cfs_epp import drained
    root = args.work
    runtime = root/'run'
    nodes = {i: runtime/f'node{i}' for i in range(1, 6)}
    parts = root/'parts'
    parts.mkdir()
    (parts/'segment-000000.ts').write_bytes(os.urandom(args.size))
    five_node.prepare(runtime, args.native, parts, 4096)
    manifest = json.loads((runtime/'manifest.json').read_text())
    count = manifest['records']
    gate = nodes[1]/'input/release'
    gate.unlink()
    for key in ('12', '24', '45'):
        (root/key).write_bytes(secrets.token_bytes(64))
    for i in (2, 3, 4):
        check(not (nodes[i]/'video.key').exists(), 'relay payload key')
    shutil.copy2(args.module, nodes[4]/'cf/rust_bpnode_app.so')
    shutil.copy2(args.rust/'examples/cfs_bpnode_app.scr', nodes[4]/'cf/cfe_es_startup.scr')
    shutil.copy2(args.monitor, nodes[5]/'cf/moc.so')
    with (nodes[5]/'cf/cfe_es_startup.scr').open('a') as out:
        out.write('CFE_APP, moc, Moc_Main, MOC, 65, 65536, 0x0, 0;\n')
    args.spp_transit = args.uncapped = True
    args.c_peer = root/'locator'
    args.ion_root = args.ion_root.resolve()
    events, children = [], {}

    def addr(offset):
        """Loopback address in the operator network namespace."""
        return f'127.0.0.1:{args.base + offset}'

    def text(i):
        """Read the private, line-buffered log."""
        return (root/f'node{i}.log').read_text(errors='replace')

    samples, refusals = [], []

    def wait(predicate, limit=20):
        """Avoid blocking the FIFO bridge on startup or a failed process."""
        end = time.monotonic() + limit
        while not predicate():
            check(time.monotonic() < end and all(p.poll() is None for p in children.values()),
                  f'node exit or timeout at {list(children)}, {len(events)} ION events')
            pump(ends, events, .002, refusals)
            if samples and time.monotonic_ns() - samples[-1][0] >= 100_000_000:
                samples.append(snapshot(groups))

    def stop(p):
        """Reap only the cFS instance launched by this run."""
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()

    def empty():
        """Require durable release at all four custodians."""
        return all(custody_count(runtime, i) == 0 for i in (1, 2, 5)) and all(
            drained(nodes[4]/name, count) for name in ('rust-bpnode.db', 'rust-bpnode-in.db'))

    with ExitStack() as stack:
        ends = providers(args, nodes[3], stack)
        stack.enter_context(ion_node(args, nodes[3], 30, 'spp', 'spp', args.base))
        for i in (5, 4, 2, 1):
            cmd, env = five_node.node_command(runtime, i, args.base)
            env = {k: v for k, v in env.items() if not k.startswith(('BPNODE_DEMO_', 'RUST_BPNODE_'))}
            env.update(LD_PRELOAD=str(args.meter))
            if i == 4:
                table = nodes[4]/'spp.contacts'
                table.write_text(f'0 {addr(15)} {addr(5)} 123 0\n1 {addr(4)} {addr(14)} 123 0 ion\n')
                env.update(RUST_BPNODE_SPP_CONTACTS=str(table), RUST_BPNODE_EPP_ROLE='relay',
                           RUST_BPNODE_EPP_RELAY_NODE='40', RUST_BPNODE_EPP_UPSTREAM_NODE='20',
                           RUST_BPNODE_LISTEN=addr(15), RUST_BPNODE_PEER=addr(5),
                           RUST_BPNODE_EPP_UPSTREAM_LISTEN=addr(4), RUST_BPNODE_EPP_UPSTREAM_PEER=addr(14),
                           RUST_BPNODE_CUSTODY_RETRY_MS='1000',
                           RUST_BPNODE_EPP_UPSTREAM_BIB_KEY_FILE=str(root/'24'),
                           RUST_BPNODE_EPP_DOWNSTREAM_BIB_KEY_FILE=str(root/'45'))
            else:
                env.update(BPNODE_DEMO_NODE=str(i), BPNODE_DEMO_PORT_BASE=str(args.base),
                           BPNODE_DEMO_SPP='123', BPNODE_DEMO_SPP_TYPE='0')
                if i == 1:
                    env.update(BPNODE_DEMO_FEED_GATE='1', BPNODE_DEMO_FEED_BATCH=str(args.batch),
                               BPNODE_DEMO_SOURCE_CUSTODY_WINDOW=str(args.window))
                if i == 2:
                    env['BPNODE_DEMO_SPP_NEXT_CUSTODIAN'] = '40'
                if i > 1:
                    env['BPNODE_DEMO_SPP_UPSTREAM_BIB_KEY_FILE'] = str(root/('12' if i == 2 else '45'))
                if i < 5:
                    env['BPNODE_DEMO_SPP_DOWNSTREAM_BIB_KEY_FILE'] = str(root/('12' if i == 1 else '24'))
            with (root/f'node{i}.log').open('wb') as log:
                children[i] = subprocess.Popen(['unshare', '--user', '--map-user=1001', '--map-group=1001',
                    '--', 'stdbuf', '-oL', '-eL', *cmd], cwd=nodes[i], env=env, stdout=log, stderr=log)
            stack.callback(stop, children[i])
            ready = 'RUST_BPNODE: command pipe ready' if i == 4 else f'DEMO node={i} recovered '
            wait(lambda: ready in text(i))
        (root/'ready').touch()
        wait(lambda: (root/'probed').exists() and 'No-op command.' in text(5))
        groups = processes(children, nodes[3])
        sockets = packet_sockets(args.base)
        samples.append(snapshot(groups))
        observer_start = time.process_time()
        started = time.monotonic_ns()
        gate.touch()
        wait(lambda: (nodes[5]/'output/complete').exists(), 60)
        delivered = time.monotonic_ns()
        wait(empty, 30)
        finished = time.monotonic_ns()
        samples.append(snapshot(groups))
        observer_cpu = time.process_time() - observer_start
        (root/'delivered').touch()
        samples_done = samples
        samples = []
        wait(lambda: (root/'confirmed').exists())
        samples = samples_done
        five_node.verify_outputs(nodes[5]/'output', manifest)
        for i, p in children.items():
            raw = (nodes[i]/'spp.trace').read_bytes()
            events.extend((t, port-args.base, tx, seq, n) for t, port, tx, seq, n in struct.iter_unpack('=5Q',raw))
        (root/'timing.json').write_text(json.dumps(dict(started=started, delivered=delivered,
            finished=finished, events=sorted(events), size=args.size, records=count)))
        result = metrics(sorted(events), samples, args.size, count, started, delivered, finished, groups, runtime)
        account_sockets(result, sockets, packet_sockets(args.base), args.require_clean)
        result['receiver'] = {}
        for i in (1, 2, 5):
            for contact, budget, slots, rcvbuf in re.findall(
                    r'SPP receive contact=(\d+) budget=(\d+) slots=(\d+) rcvbuf=(\d+)', text(i)):
                result['receiver'][f'{i}.{contact}'] = dict(
                    budget=int(budget), slots=int(slots), rcvbuf=int(rcvbuf))
        if args.require_clean:
            check(set(result['receiver']) == {'1.0', '2.0', '2.1', '5.0'}, 'missing C receive settings')
        verified = text(2).count('DEMO SPP verified CCS')
        rejected = text(2).count('DEMO SPP rejected inbound CCS')
        check(verified >= count and rejected == len(refusals) and
              verified + rejected == result['links'][2]['reply_packets'], 'custody authentication mismatch')
        check('DEMO SPP verified CCS' in text(1) and 'DEMO SPP signed CCS' in text(5), 'endpoint CCS')
        result['security'] = dict(verified_transit_ccs=verified, rejected_ion_reports=rejected,
                                  sha256_match=True, custody_drained=True, fresh_cosmos=True)
        result.update(batch=args.batch, window=args.window)
        result['load_average'] = os.getloadavg()
        result['observer_cpu_s'] = observer_cpu
        (root/'metrics.json').write_text(json.dumps(result, indent=2)+'\n')
        print('PASS SPP to COSMOS, custody drained', len(events), 'events')
    return 0


def main():
    """Require the staged flight artifacts and fresh working directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('ion-root','ion-source','native','rust','module','monitor','meter','work'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--require-clean', action='store_true', help='reject any packet gaps, queue backlog or UDP drops')
    parser.add_argument('--size', type=int, default=65536)
    parser.add_argument('--batch', type=int, default=4)
    parser.add_argument('--window', type=int, default=32)
    parser.add_argument('--base', type=int, default=36100)
    parser.add_argument('--ion-libs', default='')
    args = parser.parse_args()
    check(1024 <= args.base <= 65520 and 1 <= args.size <= 16777216 and 1 <= args.batch <= 256 and 0 <= args.window <= 4096 and args.work.is_absolute(), 'lab bounds')
    return isolated(trial, args)


if __name__ == '__main__':
    raise SystemExit(main())
