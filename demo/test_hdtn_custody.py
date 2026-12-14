"""Run five native C BPNodes with protected data crossing a keyless HDTN UDP station.

The test adapter carries hop-local C custody metadata across the HDTN boundary.
Node 3 must accept six extension blocks after storage recovers. Node 5 must
publish the exact input, and all five SQLite custody databases must drain.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import tempfile
import threading
import time

import cbor2
from test_custody_edges import Lab, read_exact, relay_handshake, storage_recovery
from test_hdtn_ground import block_crc, configure_route, wire


def wait_station(process, path, timeout=30):
    """Gate the first single-shot UDP offer on both the socket and route.

    These log markers belong to the pinned HDTN build. Do not retry test
    datagrams or let startup mask a lost transfer after readiness.
    """
    deadline = time.monotonic() + timeout
    required = ('UdpBundleSink bound successfully on UDP port 4556',
                'New Outduct Next Hop is 50',
                'Ingress sending bundles to egress for outductArrayIndex=0')
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f'HDTN stopped during startup, inspect {path}')
        log = path.read_text(errors='replace')
        if all(marker in log for marker in required):
            return
        time.sleep(0.05)
    raise TimeoutError(f'HDTN ingress or route unavailable, inspect {path}')


def station_transit(udp, frame):
    """Round-trip protected blocks via HDTN and restore the CTEB before native ingress."""
    primary, *blocks = cbor2.loads(frame)
    custody, = [block for block in blocks if block[0] == 13]
    protected = [block for block in blocks if block[0] != 13]
    udp.sendto(wire([primary, *protected]), ('127.0.0.1', 4556))
    returned_primary, *forwarded = cbor2.loads(udp.recv(65535))
    previous, = [block for block in forwarded if block[0] == 6]
    if returned_primary != primary or [b for b in forwarded if b[0] != 6] != protected:
        raise AssertionError('HDTN changed the primary or protected canonical blocks')
    if cbor2.loads(previous[4]) != [2, [60, 0]]:
        raise AssertionError('Previous Node does not identify the test HDTN station')

    # HDTN may allocate the old CTEB number. Its contents still identify the
    # upstream C custodian. Security targets and the Previous Node stay intact.
    custody[1] = max(b[1] for b in forwarded) + 1
    if custody[3]:
        custody[-1] = block_crc(custody, custody[3])
    forwarded.insert(-1, custody)
    types = sorted(b[0] for b in forwarded[:-1])
    if types != [6, 7, 11, 12, 12, 13] or forwarded[-1][0:2] != [1, 1]:
        raise AssertionError(f'unexpected protected custody layout: {types}')
    return wire([primary, *forwarded]), tuple(primary[6])


def bridge(listener, udp, port, stop):
    """Relay one unsegmented, duplex TCPCL session and translate data ACK lengths."""
    while not stop.is_set():
        if select.select([listener], [], [], 0.2)[0]:
            break
    else:
        raise RuntimeError('test ended before the upstream TCPCL connection')
    sender, _ = listener.accept()
    with sender, socket.create_connection(('127.0.0.1', port), timeout=5) as receiver:
        sender.settimeout(5)
        relay_handshake(sender, receiver, b'ipn:20.0', b'ipn:30.0')
        lengths = {}
        subjects = []
        while not stop.is_set():
            for src in select.select([sender, receiver], [], [], 0.2)[0]:
                dst = receiver if src is sender else sender
                kind = read_exact(src, 1)
                if kind == b'\x01':
                    flags, ident, extensions, size = struct.unpack('>BQIQ', read_exact(src, 21))
                    if flags != 3 or extensions or not 0 < size <= 17000:
                        raise ValueError('expected a single complete TCPCL transfer')
                    frame = read_exact(src, size)
                    if src is sender:
                        frame, subject = station_transit(udp, frame)
                        subjects.append(subject)
                        lengths[ident] = (len(frame), size)
                    dst.sendall(kind + struct.pack('>BQIQ', flags, ident, 0, len(frame)) + frame)
                elif kind == b'\x02':
                    flags, ident, count = struct.unpack('>BQQ', read_exact(src, 17))
                    if src is receiver:
                        sent, original = lengths.pop(ident)
                        if flags != 3 or count != sent:
                            raise AssertionError('mismatched downstream TCPCL ACK')
                        count = original
                    dst.sendall(kind + struct.pack('>BQQ', flags, ident, count))
                elif kind == b'\x04':
                    dst.sendall(kind)
                else:
                    raise ValueError(f'unexpected TCPCL message {kind.hex()}')
        return subjects


class StationLab(Lab):
    """Place the station adapter on the TCPCL hop between nodes 2 and 3."""

    def start(self, node, **settings):
        """Offset downstream ports so node 2 connects to the adapter."""
        super().start(node, port=self.port + (20 if node >= 3 else 0), **settings)

    def wait(self, predicate, description):
        """Surface adapter failures at the current custody checkpoint."""
        def checked():
            """Check the adapter is still serving before polling custody state."""
            if self.adapter.done():
                self.adapter.result()
                raise RuntimeError('TCPCL adapter exited before drain')
            return predicate()
        return super().wait(checked, description)


def stop_station(station):
    """Reap the HDTN process even if a protocol assertion failed."""
    station.terminate()
    try:
        station.wait(5)
    except subprocess.TimeoutExpired:
        station.kill()
        station.wait()


def run(hdtn, build, work, port):
    """Exercise repeated storage refusal, verified delivery, and durable custody release."""
    lab = StationLab(work / 'lab', build, port, 130)
    station_dir = work / 'hdtn'
    station_dir.mkdir()
    configure_route(hdtn, station_dir, 60)
    with ExitStack() as stack:
        log = stack.enter_context((station_dir / 'console.log').open('wb'))
        udp = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        udp.bind(('127.0.0.1', 4558))
        udp.settimeout(3)
        listener = stack.enter_context(socket.create_server(('127.0.0.1', port + 3)))
        station = subprocess.Popen(
            [hdtn / 'build/module/hdtn_one_process/hdtn-one-process',
             '--hdtn-config-file=hdtn.json', '--contact-plan-file=plan.json'],
            cwd=station_dir, env=dict(os.environ, HDTN_SOURCE_ROOT=str(hdtn)),
            stdout=log, stderr=subprocess.STDOUT)
        stack.callback(stop_station, station)
        wait_station(station, station_dir / "console.log")
        stop = threading.Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            lab.adapter = pool.submit(bridge, listener, udp, port + 23, stop)
            try:
                storage_recovery(lab)
                lab.validate()
                custody = {node: sorted(lab.held(node)) for node in range(1, 6)}
                if any(custody.values()):
                    raise AssertionError(f'outstanding custody after delivery: {custody}')
            finally:
                stop.set()
                try:
                    subjects = lab.adapter.result()
                finally:
                    for node in sorted(lab.nodes):
                        lab.stop(node)
    if len(set(subjects)) != 2:
        raise AssertionError('both data and EOF must traverse HDTN')
    result = dict(lab.evidence, subjects=subjects, final_custody=custody,
                  extension_types=[6, 7, 11, 12, 12, 13])
    (work / 'result.json').write_text(json.dumps(result, indent=2) + '\n')


def main():
    """Choose a new evidence directory and run against the supplied native builds."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hdtn-root', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--run-dir', type=Path, help='new directory for logs and results')
    parser.add_argument('--port-base', type=int, default=38750)
    args = parser.parse_args()
    if not 1024 <= args.port_base <= 65510:
        parser.error('port base must leave room for five downstream ports and their offset')
    if args.run_dir:
        work = args.run_dir.resolve()
        work.mkdir(parents=True, mode=0o700)
    else:
        work = Path(tempfile.mkdtemp(prefix='hdtn-six-block-custody-'))
    print(f'Evidence directory: {work}', flush=True)
    run(args.hdtn_root.resolve(), args.build_dir.resolve(), work, args.port_base)
    print((work / 'result.json').read_text())


if __name__ == '__main__':
    main()
