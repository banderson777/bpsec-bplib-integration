"""Measure finite, concurrent, mixed-size traffic on the ten-node native C lunar loopback lab."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import csv
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import threading
import time

from five_node import verify_outputs
from test_lunar_four import feed_batch_size, launch_node, prepare, send_completion, source_window, verify_routes

# Largest to smallest nonempty application payload supported by the lunar runner.
SIZES = (4096, 2048, 1024, 512, 256, 128, 64, 32, 16, 8, 4, 2, 1)
# Repeat the control's complete two-minute size sequence at higher offered rates
# so increasing the rate eightfold increases each size's count exactly eightfold.
TRIAL_SIZES = tuple(SIZES[i % len(SIZES)] for i in range(120))
NS = 1_000_000_000


def check_hosts(processes):
    """Stop the test if any cFS host exits unexpectedly."""
    for node, process in processes.items():
        if process.poll() is not None:
            raise RuntimeError(f'node {node} exited with {process.returncode}')


def wait_for_contacts(run, processes):
    """Wait for both ends of every duplex contact before starting the measurement clock."""
    required = (1, 1, 1, 1, 4, 6, 1, 1, 1, 1)
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        check_hosts(processes)
        for node, count in enumerate(required, 1):
            log = (run / f'node{node}.log').read_text(errors='replace')
            if any(f'DEMO node={node} contact={contact} started\n' not in log for contact in range(count)):
                break
        else:
            return
        time.sleep(0.1)
    raise TimeoutError('all nine TCPCL links must be established before load starts')


def publish(run, start, duration, rate, stop):
    """Offer an equal number of staged ADUs per source on an absolute monotonic schedule."""
    offered = 0
    with (run / 'offers.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(('source', 'sequence', 'size', 'offer_ns'))
        for seq in range(duration * rate):
            due = start + seq * NS // rate
            if stop.wait(max(0, (due - time.monotonic_ns()) / NS)):
                break
            for source in range(1, 5):
                folder = run / f'node{source}/input'
                stamp = time.monotonic_ns()
                if stamp >= start + duration * NS:
                    raise RuntimeError('publisher missed the fixed measurement window')
                (folder / f'{seq:08}.pending').rename(folder / f'{seq:08}.adu')
                writer.writerow((source, seq, TRIAL_SIZES[seq % len(TRIAL_SIZES)], stamp))
                offered += 1
            if seq % rate == 0:
                stream.flush()
    return offered


def socket_queues(base):
    """Sample both directions of established IPv4 lab sockets by their loopback listener port."""
    queues = [[0, 0] for _ in range(9)]
    for line in Path('/proc/net/tcp').read_text().splitlines()[1:]:
        fields = line.split()
        if fields[3] != '01':
            continue
        local, remote = (item.split(':') for item in fields[1:3])
        if local[0] != '0100007F' or remote[0] != '0100007F':
            continue
        for address in (local, remote):
            offset = int(address[1], 16) - base
            if 1 <= offset <= 9:
                tx, rx = (int(value, 16) for value in fields[4].split(':'))
                queues[offset-1][0] += tx
                queues[offset-1][1] += rx
                break
    return queues


def kib_field(path, name):
    """Read one required KiB field in a Linux proc status or meminfo file as bytes."""
    for line in path.read_text().splitlines():
        if line.startswith(name + ':'):
            return int(line.split()[1]) * 1024
    raise ValueError(f'{name} unavailable in {path}')


def allocated(path):
    """Return allocated filesystem bytes, allowing SQLite sidecars to disappear between probes."""
    try:
        return path.stat().st_blocks * 512
    except FileNotFoundError:
        return 0


def sample(args, processes):
    """Take per-process Linux and SQLite observations plus whole-guest capacity and TCP queues."""
    ticks, rows, resources = [], [], []
    for node in range(1, 11):
        proc = Path('/proc') / str(processes[node].pid)
        fields = (proc / 'stat').read_text().rsplit(')', 1)[1].split()
        ticks.append(int(fields[11]) + int(fields[12]))
        io = dict(line.split(': ') for line in (proc / 'io').read_text().splitlines())
        dbfile = args.run_dir / f'node{node}/bplib-storage.db'
        with closing(sqlite3.connect(f'{dbfile.as_uri()}?mode=ro', uri=True, timeout=2)) as db:
            count, volume = db.execute('SELECT count(*), COALESCE(sum(bundle_bytes),0) '
                                       'FROM bundle_data WHERE is_custodial=1').fetchone()
        rows.append(count)
        resources.append(dict(rss_bytes=kib_field(proc / 'status', 'VmRSS'), major_faults=int(fields[9]),
                              read_bytes=int(io['read_bytes']), write_bytes=int(io['write_bytes']),
                              custody_bytes=volume, sqlite_bytes=sum(allocated(Path(str(dbfile) + suffix))
                              for suffix in ('', '-wal', '-shm'))))
    disk = os.statvfs(args.run_dir)
    guest = dict(available_memory_bytes=kib_field(Path('/proc/meminfo'), 'MemAvailable'),
                 available_disk_bytes=disk.f_bavail * disk.f_frsize)
    # Linux PSI is a guest-wide indicator, not per-node disk service time.
    for resource in ('cpu', 'memory', 'io'):
        path = Path('/proc/pressure') / resource
        if path.exists():
            some = next(line for line in path.read_text().splitlines() if line.startswith('some '))
            guest[resource + '_stall_us'] = int(some.split('total=')[1])
    return dict(ns=time.monotonic_ns(), custody=rows, cpu_ticks=ticks, resources=resources,
                guest=guest, sockets=socket_queues(args.port_base))


def verify_files(run, manifest, count):
    """Require exact output/receipt inventories, source hashes, and protected routing to all four MOCs."""
    for source in range(1, 5):
        root = run / f'node{source+6}'
        segments = [item for item in manifest['segments'] if item['source'] == source + 9]
        verify_outputs(root / 'output', dict(segments=segments))
        for folder, pattern, expected in (
            ('output', 'ground-*.ts', {f'ground-{seq:06}.ts' for seq in range(count)}),
            ('receipts', '*.adu', {f'{seq:06}-00000.adu' for seq in range(count)}),
        ):
            actual = {p.name for p in (root / folder).glob(pattern)}
            if actual != expected:
                raise AssertionError(f'incorrect {folder} inventory at MOC{source}')
    return verify_routes(run, [count] * 4, True)


def audit_custody_releases(run):
    """Reopen every stopped node database and reconcile positive CCS matches with durable commits.

    Custody sequence IDs and numbers identify each handoff for a given bundle.
    Count duplicate matches independently. The live-drain condition also
    requires every MOC's file/receipt inventory, payload hashes and source route.
    """
    from lunar_load_metrics import native_record
    from orbit_contact_trace import TRACE
    report = {}
    for node in range(1, 11):
        matches, commits = Counter(), Counter()
        accepted = set()
        traced = False
        with (run / f'node{node}.log').open(errors='replace') as log:
            for line in log:
                record = native_record(line, 'BPTRACE ')
                if not record:
                    continue
                trace = TRACE.fullmatch(record)
                if not trace:
                    raise ValueError(f'incomplete trace record at node {node}')
                traced = True
                kind = trace[2]
                if kind not in ('accept', 'signal_received', 'release_committed'):
                    continue
                fields = dict(pair.split('=', 1) for pair in trace[3].split())
                if kind == 'accept':
                    accepted.add(int(fields['id']))
                elif kind == 'release_committed' or int(fields['disp']) > 0:
                    key = tuple(int(fields[k]) for k in ('id', 'sid', 'seq'))
                    (commits if kind == 'release_committed' else matches)[key] += 1
        path = run / f'node{node}/bplib-storage.db'
        with closing(sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True)) as db:
            retained = [row[0] for row in db.execute('SELECT bundle_id FROM bundle_data WHERE is_custodial=1')]
        released = {key[0] for key in commits}
        # MOCs terminate application delivery locally; upstream ownership at sources and
        # relays must instead end in a matched downstream signal during this clean run.
        missing = sorted(accepted - released) if node <= 6 else []
        passed = (traced and matches == commits and not retained and not missing
                  and (node > 6 or bool(accepted and released)))
        report[node] = dict(passed=passed, accepted_ids=len(accepted), matched_signals=sum(matches.values()),
                            committed_releases=sum(commits.values()), released_ids=len(released),
                            missing_release_ids=missing, retained_ids=retained,
                            unmatched_signals=list((matches-commits).elements()),
                            unexpected_commits=list((commits-matches).elements()))
    (run / 'custody-release-audit.json').write_text(json.dumps(report, indent=2) + '\n')
    return all(row['passed'] for row in report.values())


def run_test(args):
    """Measure a fixed offer window then allow a separately bounded interval for delivery and custody drain."""
    from lunar_load_metrics import summarize
    run = args.run_dir
    count = args.seconds * args.rate
    args.counts, args.interval_ms, args.batch = [count] * 4, [0] * 4, args.feed_batch
    args.four_mocs, args.withhold, args.hold_seconds, args.payload_bytes = True, 'none', 0, None
    manifest = prepare(args, staged_sizes=TRIAL_SIZES)
    processes = {}
    stop = threading.Event()
    state = dict(feed_batch=args.feed_batch, orbit_trace=args.orbit_trace, duration_seconds=args.seconds, per_source_offers_per_second=args.rate,
                 tick_hz=os.sysconf('SC_CLK_TCK'), payload_sizes=list(SIZES), verified=False,
                 kernel=os.uname().release, logical_cpus=len(os.sched_getaffinity(0)),
                 guest_memory_bytes=kib_field(Path('/proc/meminfo'), 'MemTotal'),
                 transport='IPv4 TCPCL loopback', filesystem_block_bytes=os.statvfs(run).f_frsize)
    try:
        for node in range(10, 0, -1):
            launch_node(args, processes, node, measure_load=True)
        wait_for_contacts(run, processes)
        windows = {}
        for node in processes:
            expected = 1024 if node <= 5 else source_window('max')
            if node <= 4 and args.source_custody_window is not None:
                expected = args.source_custody_window
            marker = f'DEMO node={node} source_custody_window={expected}'
            startup = (run / f'node{node}.log').read_text(errors='replace').splitlines()
            if node <= 4 and f'DEMO node={node} feed_batch={args.feed_batch}' not in startup:
                raise RuntimeError(f'node {node} did not confirm feeder batch {args.feed_batch}')
            if marker not in startup:
                raise RuntimeError(f'node {node} did not confirm custody window {expected}')
            windows[node] = expected
        state['source_custody_windows'] = windows
        for source in range(1, 5):
            (run / f'node{source}/input/release').touch()
        sent_eof = set()
        with (run / 'samples.jsonl').open('w', buffering=1) as samples, ThreadPoolExecutor(1) as worker:
            first = sample(args, processes)
            samples.write(json.dumps(first) + '\n')
            start = state['start_ns'] = time.monotonic_ns()
            end = start + args.seconds * NS
            deadline = end + args.drain_seconds * NS
            future = worker.submit(publish, run, start, args.seconds, args.rate, stop)
            try:
                while time.monotonic_ns() < deadline:
                    check_hosts(processes)
                    reading = sample(args, processes)
                    samples.write(json.dumps(reading) + '\n')
                    if future.done():
                        if future.result() != count * 4:
                            raise AssertionError('incomplete offer schedule')
                    if reading['ns'] >= end and future.done():
                        for source in range(1, 5):
                            output = run / f'node{source+6}/output'
                            if source not in sent_eof and sum(1 for _ in output.glob('ground-*.ts')) == count:
                                send_completion(run, source, count, count)
                                sent_eof.add(source)
                        complete = all((run / f'node{n}/output/complete').is_file() for n in range(7, 11))
                        if complete and not any(reading['custody']):
                            state['drained_ns'] = time.monotonic_ns()
                            state['routes'] = verify_files(run, manifest, count)
                            state['verified'] = True
                            break
                    time.sleep(max(0, (reading['ns'] + NS - time.monotonic_ns()) / NS))
                if not state['verified']:
                    raise TimeoutError('drain deadline reached; partial delivery metrics were retained')
            finally:
                stop.set()
    finally:
        for process in processes.values():
            process.terminate()
        for process in processes.values():
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        if args.audit_releases and 'start_ns' in state:
            state['release_audit_passed'] = audit_custody_releases(run)
            state['verified'] &= state['release_audit_passed']
        (run / 'window.json').write_text(json.dumps(state, indent=2) + '\n')
        if 'start_ns' in state:
            summarize(run)
    if args.audit_releases and not state['release_audit_passed']:
        raise AssertionError('matched custody commits or post-shutdown retention failed; see custody-release-audit.json')
    if args.trace_egress:
        from orbital_egress import summarize_egress
        summarize_egress(run, count)


def main():
    """Parse a bounded per-source load and run it on an isolated six-contact mission build."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', required=True, type=Path)
    parser.add_argument('--run-dir', required=True, type=Path)
    parser.add_argument('--feed-batch', type=feed_batch_size, default=8,
                        help='maximum native admissions per source wakeup; independent of offer schedule')
    parser.add_argument('--audit-releases', action='store_true', help='trace all ten nodes and verify matched custody commits and post-shutdown stores')
    parser.add_argument('--trace-egress', action='store_true', help='trace the orbital ground-facing queue through final TCPCL ACK; requires --audit-releases')
    parser.add_argument('--orbit-trace', action='store_true', help='enable probes on orbiter and ground only')
    parser.add_argument('--source-custody-window', type=source_window, help='outstanding custody slots per lunar source (decimal or max)')
    parser.add_argument('--rate', type=int, default=8, help='offered data bundles per second per LUN')
    parser.add_argument('--seconds', type=int, default=120)
    parser.add_argument('--drain-seconds', type=int, default=480)
    parser.add_argument('--port-base', type=int, default=38400)
    args = parser.parse_args()
    args.build_dir, args.run_dir = args.build_dir.resolve(), args.run_dir.resolve()
    if not 1 <= args.rate <= 512 or not 1 <= args.seconds <= 120 or not 1 <= args.drain_seconds <= 1800:
        parser.error('choose rate 1..512, duration 1..120, and drain timeout 1..1800 seconds')
    if not 1024 <= args.port_base <= 65526:
        parser.error('choose a base port from 1024 through 65526')
    if args.trace_egress and not args.audit_releases:
        parser.error('--trace-egress requires --audit-releases')
    options = args.build_dir / 'mission/global_build_options.cmake'
    if not options.is_file() or 'add_compile_definitions(BPLIB_MAX_NUM_CONTACTS=6)' not in options.read_text():
        parser.error('build the instrumented native mission with five_node.py build --four-mocs')
    if (args.orbit_trace or args.audit_releases) and 'BPLIB_LUNAR_TRACE=1' not in options.read_text():
        parser.error('build with --four-mocs --orbit-trace to enable probes')
    run_test(args)


if __name__ == '__main__':
    main()
