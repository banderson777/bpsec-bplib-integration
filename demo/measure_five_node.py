"""Measure a verified native run from first source storage entry to sink completion."""
import argparse
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path


def measure(harness, build, run, port, extra):
    """Observe the sink completion marker and summarize each node's transport calls."""
    command = [sys.executable, str(harness), '--build-dir', str(build), '--run-dir', str(run),
               '--port-base', str(port), '--timeout', '150', *extra]
    completed = None
    with subprocess.Popen(command) as child:
        while child.poll() is None:
            if completed is None and (run / 'runtime/node5/output/complete').exists():
                completed = time.monotonic_ns()
            time.sleep(.01)
        if child.returncode:
            raise subprocess.CalledProcessError(child.returncode, command)
    if completed is None:
        raise ValueError('sink completion was not observed')
    metrics = {}
    for node in range(1, 6):
        log = (run / f'node{node}.log').read_text(errors='replace')
        if node == 1:
            start = int(re.search(r'BP_TIME 1 BPLib_STOR_StoreBundle \d+ (\d+)', log)[1])
        sends = sorted(int(value) for value in re.findall(r'BP_TIME \d+ BPLib_TCPCLA_Send (\d+) \d+', log))
        if sends:
            metrics[node] = {'send_calls': len(sends), 'send_p95_ms': sends[math.ceil(.95 * len(sends))-1] / 1e6}
    size = sum(p.stat().st_size for p in (run / 'segments').glob('segment-*.ts'))
    seconds = (completed - start) / 1e9
    return dict(application_bytes=size, delivery_seconds=seconds, bytes_per_second=size / seconds, nodes=metrics)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('harness', type=Path)
    parser.add_argument('build', type=Path)
    parser.add_argument('run', type=Path)
    parser.add_argument('port', type=int)
    args, extra = parser.parse_known_args()
    print(json.dumps(measure(args.harness, args.build, args.run, args.port, extra)))
