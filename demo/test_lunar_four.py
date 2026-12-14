"""Run four independent lunar surface sources through two ingress points in native C BPNode."""
import argparse
import ctypes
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


def feed_batch_size(value):
    """Validate the positive decimal batch against the native unsigned field."""
    maximum = ctypes.c_uint(-1).value
    parsed = int(value, 10)
    if not 1 <= parsed <= maximum:
        raise argparse.ArgumentTypeError(f'expected 1..{maximum}')
    return parsed


def source_window(value):
    """Accept the native unsigned-long range and resolve max for reproducible launches."""
    maximum = ctypes.c_ulong(-1).value
    if value == 'max':
        return maximum
    if not value.isascii() or not value.isdecimal() or int(value) > maximum:
        raise argparse.ArgumentTypeError(f'expected 0..{maximum} or max')
    return int(value)


def prepare(args, staged_sizes=()):
    """Create isolated cFS hosts, endpoint credentials, inputs and the expected delivery manifest."""
    installed = args.build_dir / 'install/cpu1'
    run = args.run_dir
    run.mkdir(parents=True, mode=0o700, exist_ok=False)
    credentials = [(os.urandom(16), os.urandom(32), os.urandom(64))
                   for _ in range(4 if args.four_mocs else 1)]
    segments = []
    for node in range(1, 11 if args.four_mocs else 8):
        root = run / f'node{node}'
        shutil.copytree(installed, root)
        if node <= 4 or node >= 7:
            pair = node if node <= 4 else node - 6
            session, encryption, integrity = credentials[pair - 1 if args.four_mocs else 0]
            for filename, key in [('video.key', encryption), ('integrity.key', integrity)]:
                with os.fdopen(os.open(root / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
                    f.write(key)
        else:
            session = os.urandom(16)
        (root / 'session').write_bytes(session)
        if node > 4:
            continue
        inputs = root / 'input'
        inputs.mkdir()
        if args.four_mocs or node == 4:
            (inputs / 'stream').touch()  # Allow a final completion record after both paths drain.
        for sequence in range(args.counts[node - 1]):
            segment = sequence if args.four_mocs else len(segments)
            size = staged_sizes[sequence % len(staged_sizes)] if staged_sizes else args.payload_bytes
            payload = hashlib.shake_256(struct.pack('!II', node, sequence)).digest(size)
            header = struct.pack('!IIIII', segment, 0, 1, args.counts[node - 1] if args.four_mocs else sum(args.counts), len(payload))
            suffix = 'pending' if staged_sizes else 'adu'
            (inputs / f'{sequence:08}.{suffix}').write_bytes(b'BPD1' + session + header + payload)
            segments.append(dict(source=node + 9, destination=49 + node if args.four_mocs else 50, sequence=sequence, segment=segment, size=len(payload),
                                 sha256=hashlib.sha256(payload).hexdigest()))
    manifest = dict(build=str(args.build_dir), four_mocs=args.four_mocs, counts=args.counts, intervals_ms=args.interval_ms,
                    payload_bytes=args.payload_bytes, segments=segments, withheld=args.withhold,
                    hold_seconds=args.hold_seconds)
    if staged_sizes:
        manifest.pop('payload_bytes')
        manifest['payload_cycle_bytes'] = list(staged_sizes)
    if args.four_mocs:
        manifest['routes'] = {
            f'LUN{pair}': dict(source_eid=f'ipn:{9 + pair}.1', via=['orbiter', 'ground'] if pair < 4 else ['ground'],
                               receiver=f'MOC{pair}', destination_eid=f'ipn:{49 + pair}.1',
                               output=f'node{6 + pair}/output')
            for pair in range(1, 5)
        }
    (run / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    return manifest


def custody(run, node, *, destination=None):
    """Count durable custody at a node, optionally filtering for a specific destination node."""
    database = run / f'node{node}/bplib-storage.db'
    with closing(sqlite3.connect(f'{database.as_uri()}?mode=ro', uri=True, timeout=2)) as db:
        query = 'SELECT count(*) FROM bundle_data WHERE is_custodial=1'
        if destination is None:
            return db.execute(query).fetchone()[0]
        return db.execute(query + ' AND dest_node=?', (destination,)).fetchone()[0]


def verify_routes(run, counts, four_mocs):
    """Check primary-block identities and destinations at every hop, including absence on other paths."""
    traces = {}
    totals = {}
    receivers = range(7, 11 if four_mocs else 8)
    for node in (5, 6, *receivers):
        lines = (run / f'node{node}.log').read_text(errors='replace').splitlines()
        identities = set()
        for line in lines:
            if not line.startswith('DEMO lunar ingress '):
                continue
            match = re.fullmatch(r'DEMO lunar ingress source=(\d+) time=(\d+) seq=(\d+)(?: destination=(\d+))?', line)
            if not match:
                raise AssertionError(f'invalid ingress evidence at node {node}: {line}')
            source, timestamp, sequence, destination = match.groups()
            src = int(source)
            if four_mocs and (destination is None or int(destination) != 40 + src):
                raise AssertionError(f'incorrect destination on node {node}: {line}')
            identities.add((src, timestamp, sequence))
        traces[node] = identities
        observed = {src: sum(entry[0] == src for entry in identities) for src in range(10, 14)}
        expected = {src: counts[src-10] + int(four_mocs or src == 13) for src in range(10, 14)}
        if node == 5:
            expected[13] = 0
        if four_mocs and node in receivers:
            expected = {src: count if src == node + 3 else 0 for src, count in expected.items()}
        if observed != expected or len(identities) != sum(expected.values()):
            raise AssertionError(f'node {node} observed {observed}, expected {expected}')
        totals[node] = observed
    delivered = set().union(*(traces[node] for node in receivers))
    if traces[5] != {entry for entry in traces[6] if entry[0] != 13} or delivered != traces[6]:
        raise AssertionError('bundle identities changed between forwarding hops')
    return totals


def send_completion(run, source, position, count):
    """Publish one authenticated end-of-stream record after the paired receiver has all data segments."""
    root = run / f'node{source}'
    inputs = root / 'input'
    record = b'BPE1' + (root / 'session').read_bytes() + struct.pack('!IIIII', count, 0, 0, count, 0)
    pending = inputs / 'complete.pending'
    pending.write_bytes(record)
    pending.rename(inputs / f'{position:08}.adu')
    (inputs / 'eof').touch()


def launch_node(args, processes, node, *, measure_load=False):
    """Start a native host with its role, endpoint keys and independent feed pacing."""
    run = args.run_dir
    command, env = node_command(run, node, args.port_base)
    # Inherited five-node fault settings would invalidate this independent profile.
    env = {key: value for key, value in env.items() if not key.startswith('BPNODE_DEMO_')}
    env.update(BPNODE_DEMO_NODE=str(node), BPNODE_DEMO_PORT_BASE=str(args.port_base),
               BPNODE_DEMO_TOPOLOGY='four-mocs' if args.four_mocs else 'lunar-four')
    env.pop('BPLIB_ORBIT_PROBE', None)
    env.pop('BPLIB_TRACE_EGRESS_CONTACT', None)
    env.pop('BPLIB_TRACE_GROUND_CONTACT', None)
    if node == 6 and getattr(args, 'trace_egress', False):
        env['BPLIB_TRACE_GROUND_CONTACT'] = '1'  # Ground's second neighbor is the orbiter.
    if node == 5 and getattr(args, 'trace_egress', False):
        env['BPLIB_TRACE_EGRESS_CONTACT'] = '3'  # Orbiter's fourth neighbor is ground.
    if getattr(args, 'audit_releases', False) or (getattr(args, 'orbit_trace', False) and node in (5, 6)):
        env['BPLIB_ORBIT_PROBE'] = '1'
    if measure_load:
        env['BPNODE_DEMO_MEASURE_LOAD'] = '1'
    if node <= 4 or node >= 7:
        env["BPNODE_DEMO_SECURITY_PROFILE"] = "experimental-combined"
        env['BPNODE_DEMO_BIB_KEY_FILE'] = str(run / f'node{node}/integrity.key')
    if node <= 4:
        if getattr(args, 'source_custody_window', None) is not None:
            env['BPNODE_DEMO_SOURCE_CUSTODY_WINDOW'] = str(args.source_custody_window)
        env.update(BPNODE_DEMO_FEED_GATE='1', BPNODE_DEMO_FEED_DELAY_MS=str(args.interval_ms[node - 1]),
                   BPNODE_DEMO_FEED_BATCH=str(args.batch))
    with (run / f'node{node}.log').open('wb') as log:
        processes[node] = subprocess.Popen(['stdbuf', '-oL', '-eL', *command], cwd=run / f'node{node}',
                                           env=env, stdout=log, stderr=subprocess.STDOUT)
    wait_for_nodes({node: processes[node]}, run)


def run_scenario(args):
    """Stage optional outages, release concurrent traffic, and verify routes, payloads and custody."""
    manifest = prepare(args)
    run = args.run_dir
    processes = {}
    last_node = 10 if args.four_mocs else 7
    peaks = {n: 0 for n in range(1, last_node + 1)}
    destinations = {n: [s for s in manifest['segments'] if s['destination'] == 43 + n]
                    for n in range(7, last_node + 1)}
    deferred = {'none': None, 'ground': 6, 'receiver': 7, 'moc1': 7, 'moc2': 8, 'moc3': 9, 'moc4': 10}[args.withhold]

    try:
        for node in range(last_node, 0, -1):
            if node != deferred:
                launch_node(args, processes, node)
        for node in range(1, 5):
            (run / f'node{node}/input/release').touch()
        started = time.monotonic()
        hold_started = None
        held_rows = 0
        withheld_moc_rows = 0
        completion_sent = set()
        completed_before_restore = []
        while time.monotonic() - started < args.timeout:
            check_nodes(processes, run)
            rows = {node: custody(run, node) for node in processes}
            for node, pending in rows.items():
                peaks[node] = max(peaks[node], pending)
            for receiver, segments in destinations.items():
                output = run / f'node{receiver}/output'
                if receiver in processes and receiver not in completion_sent and sum(1 for _ in output.glob('ground-*.ts')) == len(segments):
                    source = receiver - 6 if args.four_mocs else 4
                    send_completion(run, source, args.counts[source - 1], len(segments))
                    completion_sent.add(receiver)
            completed = {n for n in destinations if (run / f'node{n}/output/complete').is_file()}
            if deferred is not None and deferred not in processes:
                upstream = 5 if deferred == 6 else 6
                if rows[upstream] and hold_started is None:
                    hold_started = time.monotonic()
                waiting_for_others = (args.four_mocs and deferred >= 7 and
                                      completed != set(destinations) - {deferred})
                if hold_started is not None and time.monotonic() - hold_started >= args.hold_seconds and not waiting_for_others:
                    if args.four_mocs and deferred >= 7:
                        withheld_moc_rows = custody(run, upstream, destination=43 + deferred)
                        if not withheld_moc_rows:
                            raise AssertionError('ground station lost custody for the offline MOC')
                    held_rows = rows[upstream]
                    if not held_rows:
                        raise AssertionError('upstream lost all custody while downstream was offline')
                    completed_before_restore = sorted(completed)
                    launch_node(args, processes, deferred)
            elif completed == set(destinations) and not any(rows.values()):
                for receiver, segments in destinations.items():
                    root = run / f'node{receiver}'
                    verify_outputs(root / 'output', {'segments': segments})
                    expected_files = {f'ground-{s["segment"]:06}.ts' for s in segments}
                    if {p.name for p in (root / 'output').glob('ground-*.ts')} != expected_files:
                        raise AssertionError(f'unexpected output inventory on node {receiver}')
                    expected = {f'{s["segment"]:06}-00000.adu' for s in segments}
                    if {p.name for p in (root / 'receipts').glob('*.adu')} != expected:
                        raise AssertionError(f'unexpected receipt inventory on node {receiver}')
                report = dict(unique_ingress_by_source=verify_routes(run, args.counts, args.four_mocs),
                              final_custody=rows, sampled_peak_custody=peaks, custody_before_restoring_contact=held_rows,
                              completed_receivers_before_restore=completed_before_restore,
                              custody_for_offline_moc=withheld_moc_rows,
                              data_bundles=sum(args.counts), payload_bytes=sum(args.counts) * args.payload_bytes,
                              elapsed_seconds=round(time.monotonic()-started, 3))
                if args.four_mocs:
                    report['data_bundles_by_moc'] = {f'MOC{n-6}': len(segments) for n, segments in destinations.items()}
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
    """Select the topology from its mission build and run the finite loopback workload."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', required=True, type=Path)
    parser.add_argument('--run-dir', required=True, type=Path, help='new directory for the seven nodes and results')
    parser.add_argument('--counts', type=int, nargs=4, default=[4]*4, metavar=('S1','S2','S3','DIRECT'))
    parser.add_argument('--interval-ms', type=int, nargs=4, default=[0]*4, help='minimum delay between feed batches per source')
    parser.add_argument('--source-custody-window', type=source_window, help='outstanding custody slots per lunar source (decimal or max)')
    parser.add_argument('--batch', type=feed_batch_size, default=4, help='maximum ADUs per source feed tick')
    parser.add_argument('--payload-bytes', type=int, default=512)
    parser.add_argument('--withhold', choices=['none','ground','receiver','moc1','moc2','moc3','moc4'], default='none')
    parser.add_argument('--hold-seconds', type=int, default=5, help='outage duration after custody first builds upstream')
    parser.add_argument('--port-base', type=int, default=38200)
    parser.add_argument('--timeout', type=int, default=180, help='transfer timeout in seconds')
    args = parser.parse_args()
    if not all(1 <= n <= 4096 for n in args.counts) or not all(0 <= ms <= 60000 for ms in args.interval_ms):
        parser.error('each count must be 1..4096 and each interval 0..60000 ms')
    if not (1 <= args.payload_bytes <= 4096 and 1024 <= args.port_base <= 65529):
        parser.error('choose payload size 1..4096 and port base 1024..65529')
    if args.timeout <= 0 or args.hold_seconds < 0 or (args.withhold != 'none' and args.hold_seconds >= args.timeout):
        parser.error('choose a positive timeout longer than the requested outage')
    args.build_dir = args.build_dir.resolve()
    args.run_dir = args.run_dir.resolve()
    mission = args.build_dir / 'mission/global_build_options.cmake'
    settings = mission.read_text() if mission.is_file() else ''
    args.four_mocs = 'add_compile_definitions(BPLIB_MAX_NUM_CONTACTS=6)' in settings
    if not args.four_mocs and 'add_compile_definitions(BPLIB_MAX_NUM_CONTACTS=4)' not in settings:
        parser.error('build the mission with five_node.py build --four-mocs or --lunar-four')
    if args.four_mocs and args.port_base > 65526:
        parser.error('four-MOC port base must leave room for nine loopback links')
    if args.withhold.startswith('moc') and not args.four_mocs:
        parser.error('withholding an individual MOC requires the --four-mocs build')
    run_scenario(args)


if __name__ == '__main__':
    main()
