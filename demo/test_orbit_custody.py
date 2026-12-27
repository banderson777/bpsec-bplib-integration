# SPDX-License-Identifier: Apache-2.0
"""Exercise durable, encrypted endpoint custody on the mixed 20-node orbital route."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import signal
import struct
import sys
import tempfile
import time

from confined_orbit import check_domain, prepare
from orbit_evidence import audit, domains, progression, queues
from cla_certs import certificates
from orbit_meter import RouteMeter
from orbital_links import Contact, offset, policies
from relay_metrics import private_network
from secure_relays import Endpoint, check_cteb
from test_ion import check_security, damage, ion, isolated, require
from test_mixed_cla import LINKS, NODES, hdtn, identity, launch, layout, relay_counts

COUNT = 16
SIZE = 4096
CLOCK = time.monotonic_ns


def verify_frame(original, wire, checks):
    """Compare the immutable security targets and the complete custody block."""
    seq = identity(original)[1]
    body = bytes((i+seq) % 256 for i in range(SIZE))
    require(check_security(original, 'bcb', body) == check_security(wire, 'bcb', body),
            'changed primary, BCB or encrypted target')
    check_cteb(original, wire, checks)


def verify_relays(work, peers, frames, result):
    """Check transit policy and unique creation tuples at every observable boundary."""
    result['hdtn'], result['ion'] = relay_counts(work, COUNT)
    refused = {}
    for node in NODES[1:-1]:
        folder = work/str(node)
        if peers[node] == 'ION':
            log = (folder/'ion.log').read_bytes()
            # forwardBundle runs the policy once on arrival and again for the static exit.
            refused[node] = log.count(b'CTEB: Custody refused by policy, custodian: ipn:10.0')
            require(refused[node] == log.count(b'CTEB: Custody refused') == 2*COUNT and
                    b'CTEB: Accepting custody' not in log, f'ION {node} policy {refused}')
        elif peers[node] == 'HDTN':
            log = (folder/'console.log').read_bytes()
            require(b'out of bounds' not in log.lower(), 'HDTN startup order')
        else:
            expected = {identity(frame): frame for frame in frames}
            for i in range(COUNT):
                wire = (folder/f'wire-{i}').read_bytes()
                verify_frame(expected.pop(identity(wire)), wire, result)
            require(not expected, f'incomplete relay {node}')
    result['refusals'] = refused


def transport(args, stack, work, peers, base, node, back=False):
    """Launch one fixed-route relay, enabling only endpoint custody."""
    incoming, outgoing = LINKS[node-1], LINKS[node]
    prefix = getattr(args, 'prefix', ())
    peer = node-1 if back else node+1
    if back:
        incoming, outgoing = outgoing, incoming
    folder = work/str(node)
    if peers[node] == 'ION':
        return stack.enter_context(ion(args, folder, node, peer, base+2*peer,
                                       induct=(incoming, base+2*node), outduct=outgoing,
                                       relay=True, transit=True, reverse=back, prefix=prefix))
    if peers[node] == 'HDTN':
        return hdtn(stack, args.hdtn_root, folder, base, transit=True, reverse=back, prefix=prefix)
    exe = args.c_peer if peers[node] == 'C' else args.rust_peer
    mode = ('reverse' if back else 'timed') if args.routed else 'bcb'
    return launch(stack, folder, [*prefix, exe, str(node), incoming, outgoing, str(base+offset(node)),
                                  str(COUNT), mode], [b'ready\n'])


def endpoints(args, stack, work, base):
    """Bind the sink before starting relays. Keep BCB and BIB keys at the ends."""
    epoch = time.time_ns()//1000000 - 946684800000
    for role, node in [('source', 10), ('sink', 50)]:
        (work/role).symlink_to(str(node), target_is_directory=True)
    for name, size in [('bib', 64), ('bcb', 32)]:
        material = os.urandom(size)
        for role in ('source', 'sink'):
            (work/role/name).write_bytes(material)
    sink = Endpoint(stack, args.secure_endpoint, work, 'sink', epoch, base,
                    prefix=getattr(args, 'prefix', ()), reverse=args.reverse)
    sink.call(b'N', base+offset(50)+100)
    return sink, epoch


def exercise(args, stack, work, peers, base, processes, result):
    """Recover one refused connection then gate each release on an authenticated CCS."""
    sink, epoch = endpoints(args, stack, work, base)
    for n in reversed(NODES[2:-1]):
        processes[n] = transport(args, stack, work, peers, base, n)

    if args.routed:
        for n in NODES[3:-1]:
            processes[-n] = transport(args, stack, work/'back', peers, args.reverse, n, True)

    def start():
        """Use the same epoch, port, keys and store on both source launches."""
        return Endpoint(stack, args.secure_endpoint, work, 'source', epoch, base,
                    prefix=getattr(args, 'prefix', ()), reverse=args.reverse)

    source = start()
    if args.routed:
        check_domain(source.proc.pid, args.level)
    lost = CLOCK()
    first = source.call(b'S', 17)
    require(source.call(b'C', base+22) == b'closed', 'expected unavailable first hop')
    sink.call(b'X', 17, damage(first))
    source.stop()
    require(source.proc.returncode == -signal.SIGKILL, 'source did not die')
    processes[11] = transport(args, stack, work, peers, base, 11)
    source = start()
    require(not source.call(b'C', base+22), 'first hop still down')
    if args.routed:
        for n in (11, 12):
            processes[-n] = transport(args, stack, work/'back', peers, args.reverse, n, True)
    meter = RouteMeter(stack, args.network, base, work, args.reverse)
    if args.routed:
        result['confined'] = domains(meter, work, args.level, peers)
        result.update(domain='container_t', denied_other_label=True, restart_confined=True,
                      enforcing=True, fips=True, window=args.window)
    require(source.call(b'R', 17) == first, 'restart lost exact ciphertext')
    result['retry_ns'] = CLOCK()-lost
    require(result['retry_ns'] >= 999000000, 'early restart retry')
    frames, starts, elapsed, release = [], {}, [], []
    initial = meter.cpu()
    begin = CLOCK()
    sent = time.time_ns()
    signed_bytes = 0
    responses = []
    for group in range(17, 17+COUNT, args.window):
        for seq in range(group, group+args.window):
            starts[seq] = CLOCK()
            frame = first if seq == 17 else source.call(b'S', seq)
            frames.append(frame)
            source.call(b'T', seq, frame)
        for seq in range(group, group+args.window):
            wire = sink.call(b'W', seq)
            elapsed.append(CLOCK()-starts[seq])
            verify_frame(frames[seq-17], wire, result)
            received = CLOCK()
            ack, = struct.unpack('!I', sink.call(b'D', seq, wire))
            require(ack > 0, 'missing custody signal')
            signed_bytes += ack
            source.call(b'A', seq)
            release.append(CLOCK()-starts[seq])
            responses.append(CLOCK()-received)
    finished = CLOCK()
    cpu = {n: (ns-initial[n])/1e9 for n, ns in meter.cpu().items()}
    source.call(b'V', 0)
    sink.call(b'V', COUNT)
    publish, = struct.unpack('!Q', sink.call(b'P', 0))
    commits, accept = struct.unpack('!QQ', sink.call(b'M', 0))
    require(commits == COUNT and publish > 0, 'missing durable publication')
    require(len(list((work/'50').glob('record-*.adu'))) == COUNT, 'file count')
    time.sleep(.15)
    hops = meter.report(SIZE*COUNT, sent)
    if args.routed:
        progression(work, meter, frames, sent, hops)
        result.update(ccs_bytes=signed_bytes, response_ns=responses)
    else:
        result['ccs_ip'] = signed_bytes+28*COUNT
    result.update(links=hops, ready=meter.samples.ready, peak=meter.samples.peak,
                  cpu_s=cpu, cpu_pct=sum(cpu.values())*1e11/(finished-begin),
                  exchange_ns=finished-begin, recovery_ns=finished-lost,
                  latency_ns=elapsed, release_ns=release, publish_ns=publish, accept_ns=accept,
                  delivered=COUNT, size=SIZE, source_pending=0, reopened=COUNT,
                  tamper_rejected=['BCB', 'CCS'], exact_retry=True)
    return frames


def trial(args, work, base, variant):
    """Start twenty fresh nodes and refuse partial evidence."""
    peers = layout(variant)
    peers[10] = peers[50] = 'Rust'
    result = dict(nodes=peers, layout=variant, license='Apache-2.0', timer_ms=1000)
    for n in NODES:
        if peers[n] != 'ION':
            (work/str(n)).mkdir()
    certificates(work)
    args.reverse = base+4000 if args.routed else None
    if args.routed:
        back = work/'back'
        back.mkdir()
        for n in NODES[1:-1]:
            if peers[n] != 'ION':
                (back/str(n)).mkdir()
        certificates(back)
    processes = {}
    with ExitStack() as stack:
        contact = Contact(stack, base, args.reverse, peers, args.link_policy, args.selectors)
        try:
            frames = exercise(args, stack, work, peers, base, processes, result)
            for node, proc in processes.items():
                if peers[abs(node)] in ('C', 'Rust'):
                    require(proc.wait(timeout=8) == 0, f'failed {node}')
            require(processes[14].poll() is None, 'HDTN exited')
            if args.routed:
                require(processes[-14].poll() is None, 'reverse HDTN exited')
            time.sleep(1.5)
        except Exception:
            for path in sorted(work.glob('**/[0-9]*/*')):
                if path.name in ('events', 'console.log'):
                    print(path.parent.relative_to(work), path.read_text(errors='replace')[-300:], file=sys.stderr)
            raise
    result['contacts'] = contact.report()
    if args.link_policy != 'off':
        result['policy'] = args.link_policy
        result['lanes'] = [lane.stats for lane in contact.lanes.values()]
    verify_relays(work, peers, frames, result)
    if args.routed:
        audit(work, peers, COUNT, result)
        result['forward_slots'] = args.forward_slots
        if args.forward_slots:
            result['queues'] = queues(work, args.forward_slots, COUNT, args.tx_sessions)
            result['tx_sessions'] = args.tx_sessions
            result['rx_sessions'] = args.rx_sessions
    return result


def run(args):
    """Run the two alternating relay layouts on an isolated loopback device."""
    os.environ['LAB_PUBLISH'] = '1'
    os.environ['BPLTP_FORWARD_SLOTS'] = str(args.forward_slots)
    os.environ['BPLTP_TX_SESSIONS'] = str(args.tx_sessions)
    os.environ['BPLTP_RX_SESSIONS'] = str(args.rx_sessions)
    os.environ['BPLTP_PRIORITY'] = '0' if args.link_policy == 'off' else '1'
    args.selectors = policies(args.priority_libs) if args.link_policy == 'priority' else None
    args.network = private_network()
    rows = []
    with tempfile.TemporaryDirectory(prefix='orbit20-') as tmp:
        root = Path(tmp)
        if args.routed:
            prepare(args, root)
        for i, variant in enumerate(('C', 'Rust', 'Rust', 'C', 'C', 'Rust')[:args.rounds*2]):
            with tempfile.TemporaryDirectory(dir=root) as folder:
                print('layout', variant, i, args.window, file=sys.stderr, flush=True)
                rows.append(dict(trial(args, Path(folder), 21000+200*i, variant), round=i//2+1))
    print(json.dumps(rows, indent=2))
    return 0


def main():
    """Resolve test binaries before changing into private working directories."""
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('ion-root', 'hdtn-root', 'c-peer', 'rust-peer', 'secure-endpoint'):
        parser.add_argument('--'+option, type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument('--ion-libs', default='')
    parser.add_argument('--routed', action='store_true', help='confine all workers and return CCS over 19 links')
    parser.add_argument('--rounds', type=int, choices=(1, 2, 3), default=3)
    parser.add_argument('--window', type=int, choices=(4, 16), default=4)
    parser.add_argument('--forward-slots', type=int, default=0, metavar='0..64',
                        help='bound frames including active send per LTP relay, zero for serial')
    parser.add_argument('--tx-sessions', type=int, default=1, help='concurrent single-segment sessions per outduct')
    parser.add_argument('--rx-sessions', type=int, default=2, help='receiver slots per LTP induct')
    parser.add_argument('--link-policy', choices=('off', 'fifo', 'priority'), default='off',
                        help='use marked FIFO or native priority at packet boundaries')
    parser.add_argument('--priority-libs', type=lambda p: Path(p).resolve(),
                        help='trusted selector directory from scripts/build_priority.sh')
    args = parser.parse_args()
    if args.link_policy != 'off' and not args.routed:
        parser.error('marked traffic needs the dedicated --routed reverse path')
    if (args.link_policy == 'priority') != bool(args.priority_libs):
        parser.error('only priority mode requires --priority-libs')
    if not 1 <= args.tx_sessions <= args.rx_sessions <= 16 or args.tx_sessions > max(1, args.forward_slots):
        parser.error('use 1 <= tx <= rx <= 16 and reserve at least one forward slot per concurrent session')
    if not 0 <= args.forward_slots <= 64 or (args.forward_slots and not args.routed):
        parser.error('use 0 for serial or 1..64 with --routed')
    return isolated(run, args)


if __name__ == '__main__':
    sys.exit(main())
