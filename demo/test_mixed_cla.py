"""Run twenty live, fixed-route BPv7 test processes across the supported lab CLAs."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import cbor2
from cla_certs import certificates
from orbital_links import Contact, Samples, offset
from test_hdtn_custody import stop_station
from test_hdtn_ground import configure_route
from test_ion import bundle, check_delivery, check_security, ion, isolated, require

NODES = [*range(10, 29), 50]
LINKS = dict(zip(NODES[:-1], (
    'v4', 'tls', 'stcp', 'udp', 'tcp', 'udp', 'stcp',
    'epp', 'epp', 'ltp', 'ltp', 'ltpepp', 'ltpepp',
    'stcp', 'v4', 'v4', 'stcp', 'v4', 'stcp'), strict=True))


def layout(source):
    """Swap endpoint languages and both ends of the managed packet links."""
    other = 'Rust' if source == 'C' else 'C'
    peers = {10: source, 11: 'Rust', 12: 'Rust', 13: 'ION', 14: 'HDTN',
             15: 'ION', 16: 'ION', 50: other}
    for n in range(17, 29):
        peers[n] = source if n % 2 or n == 28 else other
    return peers


def launch(stack, folder, command, markers, env=None):
    """Wait for the actual induct or routing log before enabling upstream traffic."""
    path = folder / 'console.log'
    log = stack.enter_context(path.open('wb'))
    proc = subprocess.Popen(command, cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT)
    stack.callback(stop_station, proc)
    end = time.monotonic() + 20
    while time.monotonic() < end:
        status = proc.poll()
        if status in (None, 0) and all(marker in path.read_bytes() for marker in markers):
            return proc
        if status is not None:
            break
        time.sleep(0.03)
    detail = path.read_text(errors='replace')[-400:]
    raise RuntimeError(f'node {folder.name} startup failed (status {status}) {detail}')


def hdtn(stack, root, folder, base, *, transit=False, reverse=False, prefix=()):
    """Configure one direction of the UDP and TCPCLv3 link between ION relays."""
    configure_route(root, folder, 14)
    path = folder / 'hdtn.json'
    config = json.loads(path.read_text())
    config['inductsConfig']['inductVector'][0]['boundPort'] = base + 28
    template = root / 'config_files/hdtn/hdtn_ingress1tcpcl_port4556_egress1tcpcl_port4558flowid2.json'
    tcp = json.loads(template.read_text())
    peer, target = (13, 10) if reverse else (15, 50)
    if reverse:
        config.update(zmqBoundRouterPubSubPortPath=base+14, zmqBoundTelemApiPortPath=base+16)
        induct = tcp['inductsConfig']['inductVector'][0]
        induct['boundPort'] = base+28
        config['inductsConfig']['inductVector'] = [induct]
    duct = (config if reverse else tcp)['outductsConfig']['outductVector'][0]
    duct.update(nextHopNodeId=peer, remoteHostname='127.0.0.1', remotePort=base+2*peer)
    config['outductsConfig']['outductVector'] = [duct]
    path.write_text(json.dumps(config))
    contacts = [dict(contact=i, source=a, dest=b, startTime=0, endTime=600,
                     rateBitsPerSec=10000000, owlt=1)
                for i, (a, b) in enumerate([(14, peer), (peer, target)], 1)]
    (folder / 'plan.json').write_text(json.dumps(dict(contacts=contacts)))
    return launch(stack, folder, [*prefix, root / 'build/module/hdtn_one_process/hdtn-one-process',
                  '--hdtn-config-file=hdtn.json', '--contact-plan-file=plan.json'],
                  [f'New Outduct Next Hop is {peer}'.encode(), b'Ingress sending bundles to egress for outductArrayIndex=0'],
                  dict(os.environ, HDTN_SOURCE_ROOT=str(root),
                       **({'HDTN_CCS_TRANSIT': '1'} if transit else {})))


def identity(frame):
    """Identify each offer independently of arrival order or hop metadata."""
    return tuple(cbor2.loads(frame)[0][6])


def verify(work, peers, mode, offers):
    """Compare every protected target, security block and primary against the source."""
    expected = {identity(data): data for data in offers}
    require(len(expected) == len(offers), 'duplicate creation tuple')
    original = {}
    for node in NODES:
        if peers[node] in ('ION', 'HDTN'):
            continue
        folder = work / str(node)
        seen = set()
        for i in range(len(offers)):
            frame = (folder / f'wire-{i}').read_bytes()
            uid = identity(frame)
            require(uid in expected and uid not in seen, f'unknown or repeated bundle {node}')
            seen.add(uid)
            body = cbor2.loads(expected[uid])[-1][4]
            fields = check_security(frame, mode, body)
            if node == 10:
                original[uid] = fields
            require(fields == original[uid], f'protected fields changed at {node}')
            if node == 50:
                opened = (folder / f'output-{i}').read_bytes()
                require(identity(opened) == uid, 'delivery tuple changed')
                check_delivery(opened, body, 10, 50)
    return hashlib.sha256(b''.join(offers)).hexdigest()


def relay_counts(work, count, *, udp=False):
    """Require native ION and HDTN statistics to account for the complete batch."""
    hdtn_log = (work / '14/console.log').read_text(errors='replace')
    hdtn_counts = {}
    # UDP completion is a send callback. Only TCPCL has a peer transfer ACK.
    completion = 'totalBundlesAcked' if udp else 'totalBundlesSentAndAcked'
    for name in ('m_ingressBundleCount:', completion):
        counts = re.findall(rf'{name}\s+(\d+)\b', hdtn_log)
        require(counts and int(counts[-1]) == count, f'HDTN count mismatch {name} {counts}')
        hdtn_counts[name.rstrip(':')] = int(counts[-1])
    counters = {}
    for n in (13, 15, 16):
        log = (work / str(n) / 'ion.log').read_text(errors='replace')
        snapshot = log.split('Start of statistics snapshot...')[-1]
        counters[n] = {event: int(value) for event, value in re.findall(
            r'\[x\] (rcv|xmt|fwd) from .*\(\+\) (\d+) ', snapshot)}
        require(counters[n] == dict(rcv=count, fwd=count, xmt=count),
                f'ION {n} count mismatch {counters[n]}')
    return hdtn_counts, counters


def trial(args, work, base, source, mode):
    """Start sink first. Only the optional orbital datagram emulator handles traffic."""
    started = time.monotonic()
    before = os.times()
    peers = layout(source)
    sizes = [32, 256, 1024, 8192] * args.repeat
    offers = [bundle(os.urandom(n)) for n in sizes]
    for node in NODES:
        if peers[node] != 'ION':
            (work / str(node)).mkdir()
    certificates(work)
    key = os.urandom(64 if mode == 'bib' else 32)
    for node in ('10', '50'):
        (work / node / 'key').write_bytes(key)
    for i, data in enumerate(offers):
        (work / '10' / f'input-{i}').write_bytes(data)
    processes = {}
    with ExitStack() as stack:
        orbit = Contact(stack, base) if args.orbit else None
        for pos in reversed(range(len(NODES))):
            n = NODES[pos]
            folder = work / str(n)
            incoming = LINKS[NODES[pos-1]] if pos else 'file'
            outgoing = LINKS.get(n, 'file')
            if peers[n] == 'ION':
                stack.enter_context(ion(args, folder, n, n+1, base+2*(n+1),
                                        induct=(incoming, base+2*n), outduct=outgoing, relay=True))
            elif peers[n] == 'HDTN':
                station = hdtn(stack, args.hdtn_root, folder, base)
            else:
                exe = args.c_peer if peers[n] == 'C' else args.rust_peer
                if orbit and n == 10:
                    samples = Samples(work)
                    sent = time.monotonic()
                local = base + offset(n) if orbit else base
                processes[n] = launch(stack, folder, [exe, str(n), incoming, outgoing, str(local),
                                                       str(len(sizes)), mode], [b'ready\n'])
        if orbit:
            samples.targets[processes[10].pid] = (work/'10').resolve()
        end = time.monotonic() + 45
        while any(p.poll() is None for p in processes.values()):
            if orbit:
                if orbit.error:
                    raise orbit.error
                samples.poll()
            require(station.poll() is None, 'HDTN exited')
            require(time.monotonic() < end, 'chain timeout')
            for n, proc in processes.items():
                if proc.poll() not in (None, 0):
                    raise RuntimeError(f'node {n} failed')
            time.sleep(0.03)
        require(all(p.returncode == 0 for p in processes.values()), 'peer failure')
        finished = time.monotonic()
        # Let ION flush pending transfer statistics before bpstats runs on teardown.
        time.sleep(1.5)
    hdtn_counts, counters = relay_counts(work, len(sizes))
    digest = verify(work, peers, mode, offers)
    extra = {}
    if orbit:
        after = os.times()
        extra.update(contacts=orbit.report(), ready=samples.ready, sampled_max=samples.peak,
                     lifecycle_s=time.monotonic()-started, exchange_s=finished-sent,
                     child_cpu_s=(after.children_user-before.children_user +
                                  after.children_system-before.children_system), license='Apache-2.0')
    return dict(source=source, destination=peers[50], profile=mode, **extra,
                ion_counts=counters, hdtn_counts=hdtn_counts, sizes=sizes, delivered=len(sizes), input_sha256=digest,
                nodes=[dict(node=n, implementation=peers[n], outduct=LINKS.get(n)) for n in NODES])


def run(args):
    """Use independent keys, processes, storage and contact plans in each pass."""
    results = []
    for i, (source, mode) in enumerate([('C', 'bcb'), ('Rust', 'bcb'), ('C', 'bib'), ('Rust', 'bib')]):
        with tempfile.TemporaryDirectory(prefix='mixed20-') as tmp:
            work = Path(tmp)
            print(source, mode, tmp, file=sys.stderr, flush=True)
            result = trial(args, work, args.port_base + i*120, source, mode)
            results.append(result)
    print(json.dumps(dict(nodes=20, links=19, delivered=sum(r['delivered'] for r in results),
                          passes=results), indent=2))
    return 0


def main():
    """Run only in a private ION namespace on an idle Linux host."""
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('ion-root', 'hdtn-root', 'c-peer', 'rust-peer'):
        parser.add_argument('--' + option, type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument('--ion-libs', default='')
    parser.add_argument('--port-base', type=int, default=39000)
    parser.add_argument('--repeat', type=int, default=3)
    parser.add_argument('--orbit', action='store_true', help='emulate a circular pass across links 19 and 20')
    args = parser.parse_args()
    require(not args.orbit or (args.port_base <= 62240 and args.repeat <= 3), 'orbital contact bounds')
    require(1024 <= args.port_base <= 64000 and 1 <= args.repeat <= 25, 'invalid ports or repeat')
    return isolated(run, args)


if __name__ == '__main__':
    sys.exit(main())
