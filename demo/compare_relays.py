"""Measure delivery through two actual BP relays with a common UDP test interface."""
import argparse
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import re
import socket
import subprocess
import sys
import tempfile
import time

import cbor2
from cla_certs import certificates
from test_hdtn_ground import configure_route
from test_ion import bundle, isolated, require, udp
from test_mixed_cla import launch

HOST = '127.0.0.1'
NAMES = ('C', 'Rust', 'HDTN', 'ION')
MODES = dict(udp=NAMES, stcp=NAMES, v4=NAMES[:3], tcp=NAMES[2:],
             ltp=NAMES, tls=('Rust', 'HDTN'), epp=('C', 'Rust', 'ION'), ltpepp=NAMES[:2],
             ipc=('HDTN',), encap=('HDTN',), ltpencap=('HDTN',), dgr=('ION',), spp=('ION',), file=('ION',), bibe=('ION',))
COUNT = 16
ROUNDS = 3
SIZE = 4096


def cases():
    """Enumerate ordered, same-adapter pairs including self pairs."""
    return [(cla, a, b) for cla, peers in MODES.items() for a in peers for b in peers]


def ltp_config(node, base, backlog):
    """Reserve one burst of pending blocks on the receiving ION engine."""
    local, remote = (base+33, base+34) if node == 16 else (base+34, base+33)
    # ION drops red segments before reporting them when deliverables fills.
    # Each burst drains at the UDP collector before we start the next.
    queue = f"m maxbacklog {backlog}\n" if node == 17 else ""
    return (f"1 64\n{queue}a span {33-node} 64 64 8192 1 1 'udplso {HOST}:{remote}'\n"
            f"s 'udplsi {HOST}:{local}'\n")


@contextmanager
def ion_node(args, folder, node, incoming, outgoing, base):
    """Isolate this ION node's spool, LTP engine, link tasks and administration."""
    env = dict(os.environ, ION_NODE_LIST_DIR=str(folder), ION_NODE_WDNAME=str(folder))
    env['PATH'] = f'{args.ion_root}/bin:' + env['PATH']
    env['LD_LIBRARY_PATH'] = ':'.join(filter(None, [
        str(args.ion_root/'lib'), str(args.ion_root/'lib64'), args.ion_libs,
        os.getenv('LD_LIBRARY_PATH')]))
    key = secrets.randbelow(2**29) + 2**28
    peer = 17 if node == 16 else 50
    port = base + node*2
    target = base + peer*2
    (folder/'ionconfig').write_text(
        f'wmKey {key}\nsdrName i{key}\nwmSize 10000000\nconfigFlags 1\nheapWords 1000000\n')
    contacts = {(16, 17), (17, 16), (17, 50)}
    (folder/'ionrc').write_text(f'1 {node} ionconfig\ns\n' + ''.join(
        f'a contact +0 +3600 {a} {b} 100000000\na range +0 +3600 {a} {b} 1\n'
        for a, b in sorted(contacts)) + 'm horizon +0\n')
    (folder/'secrc').write_text('1\n')
    bibe = 'bibe' in (incoming, outgoing)
    if bibe:
        incoming = outgoing = 'udp'
    protocols = ''.join(f'a protocol {name} 1400 100\n' for name in sorted({incoming, outgoing}))
    dest = str(peer) if outgoing == 'ltp' else f'{HOST}:{target}'
    local = str(node) if incoming == 'ltp' else f'{HOST}:{port}'
    ltp = 'ltp' in (incoming, outgoing)
    if ltp:
        (folder/'ltprc').write_text(ltp_config(node, base, args.ion_backlog))
    cli, clo = incoming+'cli', outgoing+'clo'
    env['PAIR_EPP_PORT'] = str(base+34)
    provider = args.c_peer.parent/'ion_epp.so'
    if incoming == 'epp':
        local, cli = 'pair', f"'eppcli pair {provider}'"
    if outgoing == 'epp':
        dest, clo = 'pair', f"'eppclo pair {provider} 1'"
    if 'file' in (incoming, outgoing):
        archive = folder.parent/'frames.bin'
        plugin = provider.parent/'file.so'
        if incoming == 'file':
            local, cli = 'pair', f"'filecli pair {plugin} {archive} 1'"
        else:
            dest, clo = 'pair', f"'fileclo pair {plugin} {archive}'"
    if 'spp' in (incoming, outgoing):
        plugin = provider.parent/'spp.so'
        if incoming == 'spp':
            local, cli = 'pair', f"'sppcli pair {plugin}'"
        else:
            dest, clo = 'pair', f"'sppclo pair {plugin} 123,0,0,0'"
    extra = ''
    if outgoing == 'tcp':
        extra = f'a induct tcp {HOST}:{base+31} tcpcli\n'
        clo = "''"
    if bibe:
        (folder/'biberc').write_text(f"a bcla ipn:{33-node}.0 1 1 '' 0 60 1 0 0 0\nw 1\n")
        extra = "r 'bibeadmin biberc'\na protocol bibe 1400 100\na induct bibe * ''\n"
        if node == 16:
            extra += (f"a outduct bibe ipn:17.0 bibeclo\na plan ipn:17.0 1000000000\n"
                      f"a planduct ipn:17.0 udp {dest}\na planduct ipn:17.0 bibe ipn:17.0\n")
    (folder/'bprc').write_text(
        f"1\na scheme ipn 'ipnfw' 'ipnadminep'\na endpoint ipn:{node}.0 x\n"
        f"a endpoint ipn:{node}.1 q\n{protocols}"
        f"a induct {incoming} {local} {cli}\n"
        f"a outduct {outgoing} {dest} {clo}\n{extra}s\n")
    route = 'a exit 50 50 ipn:17.0\n' if node == 16 else ''
    setting = f'a plan {peer} {outgoing}/{dest}\n{route}'
    if bibe and node == 16:
        setting = 'a rtovrd 0 50 0 17 bibe/ipn:17.0\n'
    (folder/'ipnrc').write_text(setting)
    with (folder/'console.log').open('wb') as log:
        def admin(command, filename):
            """Wait for the node-scoped administration command."""
            subprocess.run([command, filename], cwd=folder, env=env, check=True,
                           stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=25)
        try:
            admin('ionadmin', 'ionrc')
            admin('ionsecadmin', 'secrc')
            if ltp:
                admin('ltpadmin', 'ltprc')
            admin('bpadmin', 'bprc')
            admin('ipnadmin', 'ipnrc')
            time.sleep(2.5 if outgoing == 'tcp' else 1.2)
            require(b'Invalid command' not in (folder/'console.log').read_bytes(), 'ION command')
            yield
            if incoming == 'ltp' and (args.ion_root/'bin/ltpstats').is_file():
                # ltpclock flushes shared counters to the SDR once per second.
                time.sleep(1.2)
                admin('ltpstats', '-a')
        finally:
            if (folder/'ion_nodes').exists():
                try:
                    admin('bpadmin', '.')
                finally:
                    try:
                        if ltp:
                            admin('ltpadmin', '.')
                    finally:
                        admin('ionadmin', '.')


def hdtn_node(args, stack, folder, node, incoming, outgoing, base):
    """Start one independent HDTN router with a single induct and outduct."""
    root = args.hdtn_root
    configure_route(root, folder, node)
    path = folder/'hdtn.json'
    config = json.loads(path.read_text())
    peer = 17 if node == 16 else 50
    config.update(zmqBoundRouterPubSubPortPath=base+node,
                  zmqBoundTelemApiPortPath=base+node+2)

    def duct(mode, side):
        """Read the native profile for the requested convergence layer."""
        name = dict(tcp='tcpcl', v4='tcpclv4', tls='tcpclv4tls', ipc='ltpipc').get(mode, mode)
        pattern = f'hdtn_ingress1{name}_port4556_egress1{name}_port4558flowid2*.json'
        if mode in ('encap', 'ltpencap'):
            if side == 'induct':
                return duct('ltp', side) if mode == 'ltpencap' else dict(name='encap_rx')
            prefix = 'bpencap' if mode == 'encap' else mode
            pattern = f'*egress1{prefix}_unixsocket*'
        template = min((root/'config_files/hdtn').glob(pattern), key=lambda p: len(p.name))
        return json.loads(template.read_text())[side+'sConfig'][side+'Vector'][0]

    rx, tx = duct(incoming, 'induct'), duct(outgoing, 'outduct')
    rx.update(boundPort=base+node*2)
    tx.update(nextHopNodeId=peer, remoteHostname=HOST, remotePort=base+peer*2)
    if incoming in ('ltp', 'ipc'):
        rx.update(thisLtpEngineId=node, remoteLtpEngineId=16, ltpRemoteUdpHostname=HOST,
                  ltpRemoteUdpPort=base+33, delaySendingOfReportSegmentsTimeMsOrZeroToDisable=0)
    if outgoing in ('ltp', 'ipc'):
        tx.update(thisLtpEngineId=node, remoteLtpEngineId=17, ltpSenderBoundPort=base+33,
                  ltpSenderPingSecondsOrZeroToDisable=0, ltpDataSegmentMtu=8192,
                  delaySendingOfDataSegmentsTimeMsOrZeroToDisable=0)
    if outgoing == 'ltp' and (folder.parent/'17/ionrc').exists():
        tx['ltpRandomNumberSizeBits'] = 32
    if incoming == 'ipc':
        rx['numRxCircularBufferElements'] = 32
    if outgoing == 'ipc':
        tx['numRxCircularBufferElements'] = 32
    local = str(folder.parent/'ep.sock')
    if incoming in ('encap', 'ltpencap'):
        for key in ('boundPort', 'numRxCircularBufferElements', 'ltpRemoteUdpHostname', 'ltpRemoteUdpPort'):
            rx.pop(key, None)
        if incoming == 'encap':
            rx.update(remoteNodeId=16, convergenceLayer='bp_over_encap_local_stream', bpEncapLocalSocketOrPipePath=local)
        else:
            rx.update(convergenceLayer='ltp_over_encap_local_stream', ltpEncapLocalSocketOrPipePath=local,
                      thisLtpEngineId=17, remoteLtpEngineId=16)
    if outgoing in ('encap', 'ltpencap'):
        tx.pop('remoteHostname')
        tx.pop('remotePort')
        if outgoing == 'encap':
            tx.update(bpEncapLocalSocketOrPipePath=local)
        else:
            tx.update(ltpEncapLocalSocketOrPipePath=local, thisLtpEngineId=16, remoteLtpEngineId=17)
    if incoming == 'tls':
        rx.update(certificatePemFile=str(folder/'peer.pem'), privateKeyPemFile=str(folder/'peer.key'),
                  diffieHellmanParametersPemFile=str(folder.parent/'dh.pem'))
    if outgoing == 'tls':
        tx.update(certificationAuthorityPemFileForVerification=str(folder/'ca.pem'))
    config['inductsConfig']['inductVector'] = [rx]
    config['outductsConfig']['outductVector'] = [tx]
    path.write_text(json.dumps(config))
    contacts = [dict(contact=i, source=a, dest=b, startTime=0, endTime=600,
                     rateBitsPerSec=1000000000, owlt=1)
                for i, (a, b) in enumerate([(16, 17), (17, 50)], 1)]
    (folder/'plan.json').write_text(json.dumps(dict(contacts=contacts)))
    return launch(stack, folder, [root/'build/module/hdtn_one_process/hdtn-one-process',
                  '--hdtn-config-file=hdtn.json', '--contact-plan-file=plan.json'],
                  [f'New Outduct Next Hop is {peer}'.encode(),
                   b'Ingress sending bundles to egress for outductArrayIndex=0'],
                  dict(os.environ, HDTN_SOURCE_ROOT=str(root)))


def relay_clocks(folder):
    """Find Linux process CPU clocks for both private working directories."""
    nodes = [folder/'16', folder/'17']
    clocks = [[], []]
    for entry in Path('/proc').iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            cwd = (entry/'cwd').readlink()
        except OSError:
            continue
        if cwd in nodes:
            # Linux MAKE_PROCESS_CPUCLOCK(pid, CPUCLOCK_SCHED) includes all threads.
            clocks[nodes.index(cwd)].append((~int(entry.name) << 3) | 2)
    require(all(clocks), 'missing node CPU clocks')
    return clocks


def cpu_snapshot(clocks):
    """Use midpoint timestamps to bound the effect of multi-process sampling."""
    start = time.monotonic_ns()
    totals = [sum(time.clock_gettime_ns(clock) for clock in group) for group in clocks]
    return [(start + time.monotonic_ns()) // 2, *totals]


def batch(sock, base, count, clocks=None, cpu=None):
    """Time a bounded burst and verify every creation tuple and original payload."""
    frames = [bundle(os.urandom(SIZE), crc=True) for _ in range(count)]
    expected = {tuple(b[0][6]): b[-1][4] for b in map(cbor2.loads, frames)}
    require(len(expected) == count, 'duplicate input')
    if clocks:
        before = cpu_snapshot(clocks)
    start = time.monotonic_ns()
    for frame in frames:
        require(sock.sendto(frame, (HOST, base+32)) == len(frame), 'short send')
    received = [sock.recv(65535) for _ in frames]
    elapsed = time.monotonic_ns() - start
    if clocks:
        delta = [b-a for a, b in zip(before, cpu_snapshot(clocks))]
        require(delta[0] >= elapsed and min(delta[1:]) >= 0, 'invalid CPU sample')
        cpu.append(delta)
    for frame in received:
        data = cbor2.loads(frame)
        require(data[0][3] == [2, [50, 1]] and data[0][4] == [2, [10, 1]]
                and data[-1][0] == 1 and data[-1][4] == expected.pop(tuple(data[0][6]), None),
                'unexpected or duplicate delivery')
    require(not expected, 'missing delivery')
    return [elapsed, hashlib.sha256(b''.join(frames)).hexdigest()]


def trial(args, case, folder, base, row):
    """Start the receiver first, warm up the route and collect three bursts."""
    mode, source, sink = case
    for node in (16, 17):
        (folder/str(node)).mkdir()
    if mode == 'tls':
        certificates(folder, (16, 17))
        if source == 'HDTN':
            # This HDTN build verifies the peer EID at every certificate
            # depth. Trust only the freshly generated server leaf.
            leaf = folder/'17/peer.pem'
            subprocess.run(['openssl', 'req', '-x509', '-new', '-days', '1',
                            '-key', str(folder/'17/peer.key'), '-out', str(leaf),
                            '-subj', '/CN=Node17', '-addext', 'basicConstraints=critical,CA:FALSE',
                            '-addext', 'keyUsage=critical,digitalSignature',
                            '-addext', 'extendedKeyUsage=serverAuth,1.3.6.1.5.5.7.3.35',
                            '-addext', 'subjectAltName=otherName:1.3.6.1.5.5.7.8.11;IA5:ipn:17.0'],
                           check=True, timeout=10)
            (folder/'16/ca.pem').write_bytes(leaf.read_bytes())
        subprocess.run(['openssl', 'genpkey', '-genparam', '-algorithm', 'DH', '-pkeyopt',
                        'group:ffdhe2048', '-out', str(folder/'dh.pem')], check=True, timeout=10)
    with ExitStack() as stack:
        sock = stack.enter_context(udp(base + (36 if sink in ('C', 'Rust') else 100)))
        sock.settimeout(5)
        procs = []
        for node, name, incoming, outgoing in [(17, sink, mode, 'udp'), (16, source, 'udp', mode)]:
            path = folder/str(node)
            if name == 'ION':
                stack.enter_context(ion_node(args, path, node, incoming, outgoing, base))
            elif name == 'HDTN':
                procs.append(hdtn_node(args, stack, path, node, incoming, outgoing, base))
            else:
                exe = args.c_peer if name == 'C' else args.rust_peer
                environment = dict(os.environ, BPLTP_RX_BUDGET=str(args.rx_budget),
                                   BPLTP_RX_SESSIONS=str(args.rx_sessions),
                                   BPLTP_RX_WAIT_MS=str(args.rx_wait_ms))
                environment.pop("LAB_ION_REPORT_PORT", None)
                environment.pop("LAB_HDTN_V4", None)
                if incoming == 'v4' and source == 'HDTN' and name == 'C':
                    environment["LAB_HDTN_V4"] = '1'
                if outgoing == 'ltp' and sink == 'ION':
                    log = (folder/'17/ion.log').read_text()
                    match = re.search(r'udplso is running, local=[0-9.]+:(\d+) ', log)
                    require(match is not None, 'missing ION report source')
                    environment["LAB_ION_REPORT_PORT"] = match[1]
                procs.append(launch(stack, path, [exe, str(node), incoming, outgoing, str(base),
                                                    str(1+COUNT*ROUNDS), 'relay'], [b'ready\n'], environment))
        time.sleep(0.25)
        batch(sock, base, 1)
        # The peers can exit immediately on final delivery. Sample only
        # complete bursts while both endpoints still have work outstanding.
        clocks = relay_clocks(folder) if args.cpu else None
        cpu = []
        results = [batch(sock, base, COUNT, clocks if i < ROUNDS-1 else None, cpu)
                   for i in range(ROUNDS)]
        if clocks:
            row['cpu_ns'] = cpu
            row['processes'] = list(map(len, clocks))
        for proc in procs:
            if proc.args[0] in (args.c_peer, args.rust_peer):
                require(proc.wait(5) == 0, 'peer exit')
            else:
                require(proc.poll() is None, 'HDTN exit')
        sock.settimeout(0.05)
        try:
            sock.recv(65535)
        except TimeoutError:
            return results
        raise RuntimeError('extra delivery')


def run(args):
    """Run selected cells in distinct directories and record failures explicitly."""
    for i, case in enumerate(cases()):
        name = '-'.join(case)
        if args.select and name not in args.select:
            continue
        folder = args.out/name
        folder.mkdir()
        row = dict(case=case)
        if case[0] == 'ltp' and case[2] == 'ION':
            row['ion_backlog'] = args.ion_backlog
        try:
            if args.cpu:
                row['load1'] = os.getloadavg()[0]
            if case[0] in ('ltp', 'ltpepp') and case[2] in ('C', 'Rust'):
                row['rx'] = [args.rx_budget, args.rx_sessions, args.rx_wait_ms]
            row['samples'] = trial(args, case, folder, args.port + 110*i, row)
        except (AssertionError, RuntimeError, OSError, subprocess.SubprocessError, ValueError) as error:
            row['error'] = type(error).__name__ + ' ' + str(error)
        with (args.out/'results.jsonl').open('a') as stream:
            print(json.dumps(row), file=stream)
        print(name, row.get('error', 'OK'), flush=True)
    return 0


def main():
    """Enter a private ION IPC and mount namespace before starting any peers."""
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('ion-root', 'hdtn-root', 'c-peer', 'rust-peer', 'out'):
        parser.add_argument('--' + option, type=lambda v: Path(v).resolve(), required=True)
    parser.add_argument('--ion-libs', default='')
    parser.add_argument('--port', type=int, default=36000)
    parser.add_argument('--select', nargs='*')
    parser.add_argument('--ion-backlog', type=int, default=COUNT,
                        help='pending LTP blocks at the ION receiver (default one burst)')
    parser.add_argument('--cpu', action='store_true', help='measure live Linux node CPU on all but the last burst')
    parser.add_argument('--rx-budget', type=int, default=32, help='LTP datagrams per poll (1..32)')
    parser.add_argument('--rx-sessions', type=int, default=2, help='LTP receive slots (1..16)')
    parser.add_argument('--rx-wait-ms', type=int, default=1000, help='LTP maximum idle wait (1..30000 ms)')
    args = parser.parse_args()
    require(1 <= args.rx_budget <= 32 and 1 <= args.rx_sessions <= 16
            and 1 <= args.rx_wait_ms <= 30000, 'LTP receive settings')
    require(2 <= args.ion_backlog <= 2**32-1, 'ION delivery backlog range')
    require(1024 <= args.port <= 55000, 'port range')
    require(not args.select or set(args.select) <= {'-'.join(c) for c in cases()}, 'unknown case')
    if not os.getenv("ION_LAB_PARENT"):
        args.out.mkdir(mode=0o700)
    return isolated(run, args)


if __name__ == '__main__':
    sys.exit(main())
