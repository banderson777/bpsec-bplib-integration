"""Run four independent lunar surface sources through two ingress points in native C BPNode."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import struct
import subprocess
import time

from five_node import check_nodes, node_command, verify_outputs, wait_for_nodes


def prepare(args):
    """Create seven isolated cFS runtimes and a finite, identifiable workload for each source."""
    installed = args.build_dir / 'install/cpu1'
    mission = args.build_dir / 'mission/global_build_options.cmake'
    if not mission.is_file() or 'add_compile_definitions(BPLIB_MAX_NUM_CONTACTS=4)' not in mission.read_text():
        raise ValueError('build this mission with five_node.py build --lunar-four')
    run = args.run_dir
    run.mkdir(parents=True, mode=0o700, exist_ok=False)
    session, encryption, integrity = os.urandom(16), os.urandom(32), os.urandom(64)
    segments = []
    for node in range(1, 8):
        root = run / f'node{node}'
        shutil.copytree(installed, root)
        (root / 'session').write_bytes(session)
        if node <= 4 or node == 7:
            for filename, key in [('video.key', encryption), ('integrity.key', integrity)]:
                with os.fdopen(os.open(root / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
                    f.write(key)
        if node > 4:
            continue
        inputs = root / 'input'
        inputs.mkdir()
        if node == 4:
            (inputs / 'stream').touch()  # Allow a final completion record after both paths drain.
        for sequence in range(args.counts[node - 1]):
            segment = len(segments)
            payload = hashlib.shake_256(struct.pack('!II', node, sequence)).digest(args.payload_bytes)
            header = struct.pack('!IIIII', segment, 0, 1, sum(args.counts), len(payload))
            (inputs / f'{sequence:08}.adu').write_bytes(b'BPD1' + session + header + payload)
            segments.append(dict(source=node + 9, sequence=sequence, segment=segment, size=len(payload),
                                 sha256=hashlib.sha256(payload).hexdigest()))
    manifest = dict(build=str(args.build_dir), counts=args.counts, intervals_ms=args.interval_ms,
                    payload_bytes=args.payload_bytes, segments=segments, withheld=args.withhold,
                    hold_seconds=args.hold_seconds)
    (run / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    return manifest


def custody(run, node):
    """Sample durable custodial rows in one running node using a read-only SQLite connection."""
    database = run / f'node{node}/bplib-storage.db'
    with closing(sqlite3.connect(f'{database.as_uri()}?mode=ro', uri=True, timeout=2)) as db:
        return db.execute('SELECT count(*) FROM bundle_data WHERE is_custodial=1').fetchone()[0]


def verify_routes(run, counts):
    """Compare observed primary identities at both relays and the destination, allowing retransmission."""
    traces = {}
    totals = {}
    for node in (5, 6, 7):
        entries = re.findall(r'^DEMO lunar ingress source=(\d+) time=(\d+) seq=(\d+)$',
                             (run / f'node{node}.log').read_text(errors='replace'), re.MULTILINE)
        identities = set(entries)
        traces[node] = identities
        observed = {src: sum(int(source) == src for source, _, _ in identities) for src in range(10, 14)}
        expected = dict(zip(range(10, 14), counts))
        expected[13] = 0 if node == 5 else expected[13] + 1  # Direct source sends completion.
        if observed != expected or len(identities) != sum(expected.values()):
            raise AssertionError(f'node {node} observed {observed}, expected {expected}')
        totals[node] = observed
    if traces[5] != {item for item in traces[6] if item[0] != '13'} or traces[6] != traces[7]:
        raise AssertionError('bundle identities changed between forwarding hops')
    return totals


def run_scenario(args):
    """Stage optional outages, release concurrent traffic, and verify routes, payloads and custody."""
    manifest = prepare(args)
    run = args.run_dir
    processes = {}
    peaks = {n: 0 for n in range(1, 8)}
    deferred = {'none': None, 'ground': 6, 'receiver': 7}[args.withhold]

    def launch(node):
        """Start a native host with its role, endpoint keys and independent feed pacing."""
        command, env = node_command(run, node, args.port_base)
        # Inherited five-node fault settings would invalidate this independent profile.
        env = {key: value for key, value in env.items() if not key.startswith('BPNODE_DEMO_')}
        env.update(BPNODE_DEMO_NODE=str(node), BPNODE_DEMO_PORT_BASE=str(args.port_base),
                   BPNODE_DEMO_TOPOLOGY='lunar-four')
        if node <= 4 or node == 7:
            env['BPNODE_DEMO_BIB_KEY_FILE'] = str(run / f'node{node}/integrity.key')
        if node <= 4:
            env.update(BPNODE_DEMO_FEED_GATE='1', BPNODE_DEMO_FEED_DELAY_MS=str(args.interval_ms[node - 1]),
                       BPNODE_DEMO_FEED_BATCH=str(args.batch))
        with (run / f'node{node}.log').open('wb') as log:
            processes[node] = subprocess.Popen(['stdbuf', '-oL', '-eL', *command], cwd=run / f'node{node}',
                                               env=env, stdout=log, stderr=subprocess.STDOUT)
        wait_for_nodes({node: processes[node]}, run)

    try:
        for node in range(7, 0, -1):
            if node != deferred:
                launch(node)
        for node in range(1, 5):
            (run / f'node{node}/input/release').touch()
        started = time.monotonic()
        hold_started = None
        held_rows = 0
        completion_sent = False
        output = run / 'node7/output'
        while time.monotonic() - started < args.timeout:
            check_nodes(processes, run)
            rows = {node: custody(run, node) for node in processes}
            for node, pending in rows.items():
                peaks[node] = max(peaks[node], pending)
            if deferred is not None and deferred not in processes:
                upstream = deferred - 1
                if rows[upstream] and hold_started is None:
                    hold_started = time.monotonic()
                if hold_started is not None and time.monotonic() - hold_started >= args.hold_seconds:
                    held_rows = rows[upstream]
                    if not held_rows:
                        raise AssertionError('upstream lost all custody while downstream was offline')
                    launch(deferred)
            elif not completion_sent:
                if sum(1 for _ in output.glob('ground-*.ts')) == len(manifest['segments']):
                    inputs = run / 'node4/input'
                    count = len(manifest['segments'])
                    record = b'BPE1' + (run / 'node4/session').read_bytes() + struct.pack('!IIIII', count, 0, 0, count, 0)
                    pending = inputs / 'complete.pending'
                    pending.write_bytes(record)
                    pending.rename(inputs / f'{args.counts[3]:08}.adu')
                    (inputs / 'eof').touch()
                    completion_sent = True
            elif (output / 'complete').is_file() and len(rows) == 7 and not any(rows.values()):
                verify_outputs(output, manifest)
                expected = {f'{s["segment"]:06}-00000.adu' for s in manifest['segments']}
                if {p.name for p in (run / 'node7/receipts').glob('*.adu')} != expected:
                    raise AssertionError('unexpected final receipt inventory')
                report = dict(unique_ingress_by_source=verify_routes(run, args.counts), final_custody=rows,
                              sampled_peak_custody=peaks, custody_before_restoring_contact=held_rows,
                              data_bundles=sum(args.counts), payload_bytes=sum(args.counts) * args.payload_bytes,
                              elapsed_seconds=round(time.monotonic()-started, 3))
                (run / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
                print(f'PASS {report["data_bundles"]} data bundles; results in {run / "result.json"}')
                return
            time.sleep(0.2)
        raise TimeoutError(f'lunar scenario timed out; inspect node logs and custody databases in {run}')
    finally:
        for process in processes.values():
            process.terminate()
        for process in processes.values():
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def main():
    """Validate the finite workload and run it on six loopback TCPCL links."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', required=True, type=Path)
    parser.add_argument('--run-dir', required=True, type=Path, help='new directory for the seven nodes and results')
    parser.add_argument('--counts', type=int, nargs=4, default=[4]*4, metavar=('S1','S2','S3','DIRECT'))
    parser.add_argument('--interval-ms', type=int, nargs=4, default=[0]*4, help='minimum delay between feed batches per source')
    parser.add_argument('--batch', type=int, default=4, help='maximum ADUs per source feed tick')
    parser.add_argument('--payload-bytes', type=int, default=512)
    parser.add_argument('--withhold', choices=['none','ground','receiver'], default='none')
    parser.add_argument('--hold-seconds', type=int, default=5, help='outage duration after custody first builds upstream')
    parser.add_argument('--port-base', type=int, default=38200)
    parser.add_argument('--timeout', type=int, default=180, help='transfer timeout in seconds')
    args = parser.parse_args()
    if not all(1 <= n <= 4096 for n in args.counts) or not all(0 <= ms <= 60000 for ms in args.interval_ms):
        parser.error('each count must be 1..4096 and each interval 0..60000 ms')
    if not (1 <= args.batch <= 8 and 1 <= args.payload_bytes <= 4096 and 1024 <= args.port_base <= 65529):
        parser.error('choose batch 1..8, payload size 1..4096 and port base 1024..65529')
    if args.timeout <= 0 or args.hold_seconds < 0 or (args.withhold != 'none' and args.hold_seconds >= args.timeout):
        parser.error('choose a positive timeout longer than the requested outage')
    args.build_dir = args.build_dir.resolve()
    args.run_dir = args.run_dir.resolve()
    run_scenario(args)


if __name__ == '__main__':
    main()
