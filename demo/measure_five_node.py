"""Measure a verified native run from first source storage entry to sink completion."""
import argparse
import json
import math
import re
import sqlite3
import subprocess
from contextlib import closing
import sys
import time
from pathlib import Path


def custody_sample(run, peaks):
    """Sample committed custody counts using short read-only SQLite transactions."""
    counts = {}
    for node in peaks:
        db = run / f'runtime/node{node}/bplib-storage.db'
        if not db.is_file():
            continue
        try:
            with closing(sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=.01)) as conn:
                count, = conn.execute('SELECT count(*) FROM bundle_data WHERE is_custodial=1').fetchone()
        except sqlite3.OperationalError:
            continue
        peaks[node] = max(peaks[node] or 0, count)
        counts[node] = count
    return counts


def percentile(values, rank):
    """Return nearest-rank latency in milliseconds, or None for missing probes."""
    return sorted(values)[math.ceil(rank * len(values)) - 1] / 1e6 if values else None


def measure(harness, build, run, port, extra):
    """Observe the sink completion marker and summarize each node's transport calls."""
    command = [sys.executable, str(harness), '--build-dir', str(build), '--run-dir', str(run),
               '--port-base', str(port), '--timeout', '150', *extra]
    completed = None
    peaks = dict.fromkeys(range(1, 6))
    next_sample = 0.0
    samples = []
    with subprocess.Popen(command) as child:
        while child.poll() is None:
            if completed is None and (run / 'runtime/node5/output/complete').exists():
                completed = time.monotonic_ns()
            now = time.monotonic()
            if now >= next_sample:
                counts = custody_sample(run, peaks)
                if counts:
                    samples.append((time.monotonic_ns(), counts))
                next_sample = now + .2
            time.sleep(.01)
    if run.is_dir() and samples:
        origin = samples[0][0]
        with (run / 'custody-samples.jsonl').open('w') as trace:
            for stamp, counts in samples:
                trace.write(json.dumps(dict(seconds=(stamp - origin) / 1e9, custody=counts)) + '\n')
    if child.returncode:
        raise subprocess.CalledProcessError(child.returncode, command)
    if completed is None:
        raise ValueError('sink completion was not observed')
    metrics = {}
    for node in range(1, 6):
        log = (run / f'node{node}.log').read_text(errors='replace')
        if node == 1:
            source_starts = [int(stamp) for stamp in re.findall(
                r'BP_TIME 1 BPLib_STOR_StoreBundle \d+ (\d+)', log)]
            if not source_starts:
                raise ValueError('no source storage probes found')
            start = min(source_starts)
        stages = {}
        for stage in ('BPLib_TCPCLA_Send', 'BPLib_STOR_FlushPendingUnlocked'):
            durations = [int(value) for value in re.findall(rf'BP_TIME \d+ {stage} (\d+) \d+', log)]
            stages[stage] = dict(calls=len(durations), p95_ms=percentile(durations, .95),
                                 p99_ms=percentile(durations, .99))
        residence = []
        boundaries = {}
        for stage, key, stamp in re.findall(r'BP_BUNDLE \d+ (ingress|egress) ([0-9a-f]{16}) (\d+)', log):
            boundaries.setdefault(key, {}).setdefault(stage, []).append(int(stamp))
        if node == 1:
            source_egress = [min(times['egress']) for times in boundaries.values() if 'egress' in times]
        for times in boundaries.values():
            if 'ingress' in times and 'egress' in times:
                elapsed = min(times['egress']) - min(times['ingress'])
                if elapsed >= 0:
                    residence.append(elapsed)
        metrics[node] = dict(stages=stages, sampled_peak_custody=peaks[node],
                             matched_residence=len(residence), residence_p95_ms=percentile(residence, .95),
                             repeated_data_sends=sum(max(0, len(times.get('egress', [])) - 1)
                                                     for times in boundaries.values()) if boundaries else None)
    # The harness verifies published files, so count the actual delivered application bytes.
    size = sum(p.stat().st_size for p in (run / 'runtime/node5/output').glob('ground-*.ts'))
    seconds = (completed - start) / 1e9
    source_span = (max(source_egress) - min(source_egress)) / 1e9 if source_egress else 0
    return dict(application_bytes=size, delivery_seconds=seconds, bytes_per_second=size / seconds,
                source_store_calls=len(source_starts), source_distinct_egress=len(source_egress),
                source_egress_per_second=(len(source_egress) - 1) / source_span if source_span else None,
                last_new_source_egress_to_delivery_seconds=(completed - max(source_egress)) / 1e9
                if source_egress else None, nodes=metrics)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('harness', type=Path)
    parser.add_argument('build', type=Path)
    parser.add_argument('run', type=Path)
    parser.add_argument('port', type=int)
    args, extra = parser.parse_known_args()
    print(json.dumps(measure(args.harness, args.build, args.run, args.port, extra)))
