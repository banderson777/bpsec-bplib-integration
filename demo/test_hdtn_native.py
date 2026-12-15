"""Live CCSDS custody tests for the optional native HDTN relay.

The five-node runs use direct TCPCL connections. The independent UDP
controls supply test inputs to a separate process with a test-only policy.
"""
import argparse
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import select
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time

import cbor2
from test_custody_edges import Lab
from test_hdtn_custody import configure_route, stop_station, wait_station
from test_hdtn_ground import block_crc, primary_crc, wire


def station(stack, root, path, limit=8, retry=3000, transit=False):
    """Start two real HDTN routes for data and upstream administrative traffic."""
    path.mkdir(exist_ok=True)
    configure_route(root, path, 30)
    cfg = json.loads((path / 'hdtn.json').read_text())
    cfg['maxBundleSizeBytes'] = 1024
    out = cfg['outductsConfig']['outductVector']
    out.append(dict(out[0], name='return', nextHopNodeId=20, remotePort=4559))
    (path / 'hdtn.json').write_text(json.dumps(cfg))
    plan = json.loads((path / 'plan.json').read_text())
    plan['contacts'].append(dict(plan['contacts'][0], contact=2, dest=20))
    (path / 'plan.json').write_text(json.dumps(plan))
    env = {k: v for k, v in os.environ.items() if not k.startswith(('HDTN_CCS_', 'HDTN_ENDPOINT_'))}
    env.update(HDTN_SOURCE_ROOT=str(root))
    if transit:
        env.update(HDTN_CCS_TRANSIT='1')
    else:
        env.update(HDTN_CCS_TRUSTED_UDP_TEST='1', HDTN_CCS_DB=str(path / 'custody.db'), HDTN_CCS_UPSTREAM='20',
                   HDTN_CCS_DOWNSTREAM='40', HDTN_CCS_RETRY_MS=str(retry),
                   HDTN_CCS_MAX_HELD=str(limit))
    log = stack.enter_context((path / 'console.log').open('wb'))
    proc = subprocess.Popen([root / 'build/module/hdtn_one_process/hdtn-one-process',
                             '--hdtn-config-file=hdtn.json', '--contact-plan-file=plan.json'],
                            cwd=path, env=env, stdout=log, stderr=log)
    stack.callback(stop_station, proc)
    wait_station(proc, path / 'console.log')
    wait(lambda: 'Ingress sending bundles to egress for outductArrayIndex=1' in
         (path / 'console.log').read_text(errors='replace'), 'upstream contact')
    return proc


def wait(condition, label, timeout=8):
    """Poll durable state within a bounded interval."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.05)
    raise TimeoutError(label)


def channels(stack):
    """Bind both outducts before starting any input."""
    result = []
    for port in (4558, 4559):
        sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        sock.bind(('127.0.0.1', port))
        sock.settimeout(5)
        result.append(sock)
    return result


def send(sock, data):
    """Submit unmodified BPv7 wire bytes to the HDTN induct."""
    sock.sendto(data, ('127.0.0.1', 4556))


def held(path):
    """Count live retained frames separately from durable replay identities."""
    with closing(sqlite3.connect((path / 'custody.db').as_uri() + '?mode=ro', uri=True)) as db:
        return db.execute('SELECT count(wire),count(*) FROM offers').fetchone()


def block(kind, number, body):
    """Create a deterministic test canonical block with a verified CRC."""
    value = [kind, number, 0, 2, cbor2.dumps(body), b'']
    value[-1] = block_crc(value, 2)
    return value


def offer(seq, stream=7, ttl=60000):
    """Offer one synthetic subject with the same administrative EID as C node 2."""
    stamp = time.time_ns() // 1000000 - 946684800000
    return wire([primary_crc([7, 4, 0, [2, [50, 1]], [2, [10, 1]], [2, [10, 0]], [stamp, seq], ttl]),
                 block(13, 2, [seq, stream, [2, [20, 0]]]), block(1, 1, seq)])


def near_limit_offer(length):
    """Exercise both sides of a 1024-byte wire ceiling.

    Previous Node and sequence numbers keep their encoded widths. Custodian
    20 to 30 adds one octet. Age zero to 256 ms adds two more.
    """
    primary, cteb, _ = cbor2.loads(offer(12))
    prefix = [primary, block(6, 3, [2, [25, 0]]), block(7, 4, 0), cteb]
    size = 800
    for _ in range(2):
        candidate = wire(prefix + [block(1, 1, bytes(size))])
        if len(candidate) == length:
            return candidate
        size += length - len(candidate)
    raise AssertionError('unexpected CBOR width in age boundary fixture')


def reply(record, peer=40, expired=False):
    """Create bounded positive and negative controls for HDTN's signal parser."""
    stamp = time.time_ns() // 1000000 - 946684800000
    return wire([primary_crc([7, 6, 0, [2, [30, 0]], [2, [peer, 0]], [1, 0],
                              [stamp - (120000 if expired else 0), 1], 60000]), block(1, 1, record)])


def check_signal(sock, expected):
    """Validate both CRCs, administrative endpoints and the nested sequence collection."""
    header, payload = cbor2.loads(sock.recv(65535))
    if (header[1:6] != [6, 2, [2, [20, 0]], [2, [30, 0]], [1, 0]] or
            primary_crc(header) != header or payload != block(1, 1, expected)):
        raise AssertionError(f'unexpected CCS: {header} {payload}')
def native(root, work, build, rust, upstream, append_tag):
    """Replace node 3 with HDTN TCPCLv4, with Rust optionally at node 2 or 4."""
    port = 40350
    lab = Lab(work / 'lab', build, port, 55, security='bcb' if rust or append_tag else 'bib')
    path = work / 'station'
    path.mkdir()
    template = root / 'config_files/hdtn/hdtn_ingress1tcpclv4_port4556_egress1tcpclv4_port4558flowid2.json'
    cfg = json.loads(template.read_text())
    cfg.update(myNodeId=30, userInterfaceOn=False, maxBundleSizeBytes=65535)
    cfg['storageConfig']['totalStorageCapacityBytes'] = 16000000
    cfg['inductsConfig']['inductVector'][0].update(boundPort=port + 3, tcpclV4MyMaxRxSegmentSizeBytes=16384)
    cfg['outductsConfig']['outductVector'][0].update(nextHopNodeId=40, remoteHostname='127.0.0.1',
                                                   remotePort=port + 4, tcpclV4MyMaxRxSegmentSizeBytes=16384)
    (path / 'hdtn.json').write_text(json.dumps(cfg))
    contacts = [dict(contact=i, source=n, dest=n+10, startTime=0, endTime=600,
                     rateBitsPerSec=10000000, owlt=1) for i, n in enumerate((30, 40), 1)]
    (path / 'plan.json').write_text(json.dumps(dict(contacts=contacts)))
    with ExitStack() as stack:
        lab.start(5)
        stack.callback(lab.stop, 5)
        if rust and upstream:
            lab.start(4)
            stack.callback(lab.stop, 4)
        if rust:
            sys.path.insert(0, str(rust.resolve() / 'examples'))
            from check_five_node_source_restart import start_rust, rows
            from check_hdtn_custody import audit_relay_drain
            n = 2 if upstream else 4
            relay = start_rust(stack, build, work / 'rust', port+n, port+n+1, 10*n-10, 10*n, 10*n+10,
                               session_bundles=8, trace=True, ingress_bundles=8)
        else:
            lab.start(4)
            stack.callback(lab.stop, 4)
        log = stack.enter_context((path / 'console.log').open('wb'))
        proc = subprocess.Popen([root / 'build/module/hdtn_one_process/hdtn-one-process',
                                 '--hdtn-config-file=hdtn.json', '--contact-plan-file=plan.json'],
                                cwd=path, env=dict(os.environ, HDTN_SOURCE_ROOT=str(root),
                                                   HDTN_CCS_DB=str(path / 'custody.db'),
                                                   HDTN_CCS_UPSTREAM='20', HDTN_CCS_DOWNSTREAM='40',
                                                   HDTN_CCS_RETRY_MS='3000'), stdout=log, stderr=log)
        stack.callback(stop_station, proc)
        wait(lambda: 'Now running and fully initialized' in (path / 'console.log').read_text(errors='replace'),
             'HDTN ready', 25)
        for node in ((1,) if upstream else (2, 1)):
            lab.start(node, BPNODE_DEMO_APPEND_AUTHTAG='1' if append_tag and node == 1 else '0')
            stack.callback(lab.stop, node)
        lab.gate.touch()

        def drained():
            """Require no remaining live offers and correct durable replay count."""
            if proc.poll() is not None or (rust and relay.poll() is not None):
                raise RuntimeError(f'unexpected relay exit, HDTN {proc.poll()}, Rust {relay.poll() if rust else None}')
            if rust and any(rows(work / 'rust' / filename,
                                 'SELECT count(frame) FROM records') != [(0,)]
                            for filename in ('rust-bpnode-in.db', 'rust-bpnode.db')):
                return False
            return (held(path) == (0, 2) and (lab.output / 'complete').exists()
                    and all(not lab.held(n) for n in lab.nodes))
        lab.wait(drained, 'five-node native delivery and drain')
        lab.validate()
        if append_tag and 'DEMO BCB source appended' not in (work / 'lab/node1.log').read_text(errors='replace'):
            raise AssertionError('source did not exercise appended tags')
        if rust:
            print(audit_relay_drain(work / 'rust', 2))
    # The C downstream stays connected until HDTN initiates shutdown.
    # Rust may close an idle session before HDTN starts that handshake.
    console = (path / 'console.log').read_text(errors='replace')
    if (not rust or upstream) and ('termination Ack message was received' not in console
                                   or 'Connection reset by peer' in console):
        raise AssertionError('missing TCPCL shutdown acknowledgment from C downstream')
    print('PASS C →', 'Rust' if upstream else 'C', '→ HDTN →',
          'Rust' if rust and not upstream else 'C', '→ C, 1024 bytes + EOF, zero custody')


def controls(root, work):
    """Exercise transit, replay, full store, process death, expiry and invalid release."""
    first = offer(5, 0)
    with ExitStack() as stack:
        data, back = channels(stack)
        station(stack, root, work / 'transit', transit=True)
        primary, cteb, payload = cbor2.loads(first)
        for bad in ([primary, block(13, 2, 1), payload],
                    [primary, cteb, block(13, 3, [7, 1, [2, [20, 0]]]), payload],
                    [primary, block(13, 2, [7, 1]), payload]):
            send(data, wire(bad))
        if select.select([data, back], [], [], 0.4)[0]:
            raise AssertionError('malformed CTEB escaped transit')
        send(data, first)
        forwarded = cbor2.loads(data.recv(65535))
        if [b for b in forwarded if b[0] != 6] != cbor2.loads(first):
            raise AssertionError('passive transit rewrote custody or payload')
    path = work / 'controls'
    accepted = [13, {1: [[[2, [50, 1]], 5, [1]]]}]
    with ExitStack() as stack:
        data, back = channels(stack)
        proc = station(stack, root, path, 1, 1500)
        # An accepted bundle must remain sendable throughout its lifetime.
        send(data, near_limit_offer(1023))
        wait(lambda: 'insufficient custody headroom' in (path / 'console.log').read_text(errors='replace'),
             'age growth checked before acceptance')
        if select.select([data, back], [], [], 0.35)[0] or held(path) != (0, 0):
            raise AssertionError('age expansion would strand accepted custody')
        # Force rollback after reserving a sequence and before the blob is
        # committed. A failed write must not emit acceptance or leak a row.
        with closing(sqlite3.connect(path / 'custody.db')) as db:
            db.execute("CREATE TRIGGER fail_hold BEFORE UPDATE OF wire ON offers "
                       "BEGIN SELECT RAISE(ABORT, 'injected storage fault'); END")
            db.commit()
            send(data, first)
            wait(lambda: 'injected storage fault' in (path / 'console.log').read_text(errors='replace'),
                 'storage transaction failure')
            if select.select([data, back], [], [], 0.3)[0] or held(path) != (0, 0):
                raise AssertionError('uncommitted custody escaped')
            db.execute("DROP TRIGGER fail_hold")
            db.commit()
        send(data, first)
        check_signal(back, accepted)
        if held(path) != (1, 1):
            raise AssertionError('upstream release before durable acceptance')
        sent = data.recv(65535)
        original = cbor2.loads(first)
        forwarded = cbor2.loads(sent)
        if (original[0] != forwarded[0] or original[-1] != forwarded[-1] or
                [b for b in forwarded if b[0] == 13] != [block(13, 2, [1, 1, [2, [30, 0]]])]):
            raise AssertionError('wrong CTEB replacement or changed application data')
        send(data, offer(6))
        check_signal(back, [13, {-1: [[7, 6, [1]]]}])
        send(data, first)
        check_signal(back, accepted)
        if held(path) != (1, 1):
            raise AssertionError('duplicate or refusal changed durable count')
        proc.kill()
        proc.wait()
    with ExitStack() as stack:
        data, back = channels(stack)
        station(stack, root, path, 3, 2000)
        recovered = data.recv(65535)
        if recovered != sent or held(path) != (1, 1):
            raise AssertionError('restart did not retain the exact offer')
        valid = [13, {1: [[1, 1, [1]]]}]
        for invalid in (reply(valid, peer=41), reply(valid, expired=True),
                        reply([13, {-1: [[1, 1, [1]]]}]), reply([13, {1: [1, 1, [1]]}]),
                        reply([13, {1: [[1, 1, [1]]], -1: [[1, 1, [1]]]}]),
                        reply([13, {1: [[1, 1, [0]]]}]), reply([269, valid[1]]),
                        reply([13, {1: [[2, 1, [1]]]}]), reply([13, {1: [[1, 1, [1, 2]]]}])):
            send(data, invalid)
        if data.recv(65535) != sent or held(path) != (1, 1):
            raise AssertionError('invalid CCS released custody or retry failed')
        send(data, reply(valid))
        wait(lambda: held(path) == (0, 1), 'downstream release')
        send(data, first)
        check_signal(back, accepted)
        if held(path) != (0, 1):
            raise AssertionError('replay resurrected a released offer')
        for seq in (7, 8, 9):
            send(data, offer(seq))
            check_signal(back, [13, {1: [[7, seq, [1]]]}])
            data.recv(65535)
        send(data, reply([13, {1: [[1, 2, [1, 1, 1]]]}]))
        wait(lambda: held(path) == (1, 4), 'sparse acceptance')
        send(data, reply([13, {1: [[1, 3, 1]]}]))
        wait(lambda: held(path) == (0, 4), 'compact acceptance')
        send(data, offer(10, ttl=750))
        check_signal(back, [13, {1: [[7, 10, [1]]]}])
        data.recv(65535)
        wait(lambda: held(path) == (0, 4), 'expiry')
        # An exact fit must remain eligible even after a lost response.
        send(data, near_limit_offer(1021))
        check_signal(back, [13, {1: [[7, 12, [1]]]}])
        data.recv(65535)
        retry = data.recv(65535)
        blocks = cbor2.loads(retry)[1:]
        ages = [cbor2.loads(b[4]) for b in blocks if b[0] == 7]
        if len(retry) != 1024 or len(ages) != 1 or ages[0] < 256:
            raise AssertionError('exact-fit age retry failed')
        seq = next(cbor2.loads(b[4])[0] for b in blocks if b[0] == 13)
        send(data, reply([13, {1: [[1, seq, 1]]}]))
        wait(lambda: held(path) == (0, 5), 'exact-fit custody release')
        print('PASS native transit, refusal, replay, crash recovery, invalid CCS, retry, sparse/compact release, expiry', flush=True)


def main():
    """Create private, isolated evidence directories for each live topology."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('hdtn', type=Path)
    parser.add_argument('--build', type=Path)
    parser.add_argument('--rust', type=Path)
    parser.add_argument('--rust-upstream', action='store_true')
    parser.add_argument('--append-tag', action='store_true', help='use appended BCB tags at the C source')
    args = parser.parse_args()
    if args.rust_upstream and not (args.build and args.rust):
        parser.error('--rust-upstream requires --build and --rust')
    work = Path(tempfile.mkdtemp(prefix='hdtn-native-'))
    print(work, flush=True)
    if args.build:
        native(args.hdtn.resolve(), work, args.build.resolve(), args.rust, args.rust_upstream, args.append_tag)
    else:
        controls(args.hdtn.resolve(), work)


if __name__ == '__main__':
    main()
