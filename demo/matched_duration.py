# SPDX-License-Identifier: Apache-2.0
"""Measure matched C/Rust pairs with independent namespaces and optional CPU sets."""
import argparse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import os
import subprocess
import sys

from stream_cla import plan
from test_ion import require


def profiles():
    """Use the same record sizes and transport windows as the original sweep."""
    stream = sorted(plan(), key=lambda s: (s[2:], s[0] != s[1], s[0]))
    wide = [s for s in stream if s[2] in ('v4', 'tls') and s[0] == s[1]]
    soak = [(lang, lang, mode, width, 16384) for mode, width in
            [('epp', 1), ('ltp', 4), ('ltpepp', 4)] for lang in ('C', 'Rust')]
    return dict(soak=soak, stream=stream, wide=wide)


def run(args):
    """Never launch competing cases in the same CPU set or share network counters."""
    affinity = os.sched_getaffinity(0)
    lanes = [sorted(affinity)]
    if args.lanes:
        lanes = [sorted(set(map(int, lane.split(',')))) for lane in args.lanes]
        require(len(lanes[0]) == len(lanes[1]) and not set(lanes[0]).intersection(lanes[1])
                and all(set(lane) <= affinity for lane in lanes), 'CPU partition')
    args.folder.mkdir(mode=0o700)

    def one(index):
        """Launch a single private endpoint pair. Export only validated observations."""
        cpus = lanes[index % len(lanes)]
        path = args.folder/f'{profile}-{index}.tmp'
        cmd = ['taskset', '-c', ','.join(map(str, cpus)), sys.executable,
               str(Path(__file__).with_name('stream_cla.py')), str(args.binary), str(path),
               '--seconds', str(duration), '--intervals', '--select', '-'.join(map(str, cases[index]))]
        if profile == 'wide':
            cmd.append('--wide')
        subprocess.run(cmd, check=True, timeout=duration+60)
        item = json.loads(path.read_text())
        item.update(cpus=cpus, vm_cpus=os.cpu_count(), lanes=len(lanes))
        path.unlink()
        return item

    with ThreadPoolExecutor(max_workers=len(lanes)) as pool:
        for profile, cases in profiles().items():
            duration = args.seconds if profile == 'soak' else args.stream_seconds
            with (args.folder/(profile+'.jsonl')).open('x') as out:
                for i in range(0, len(cases), len(lanes)):
                    # Barrier between pairs so neither lane can start the next CLA early.
                    batch = list(pool.map(one, range(i, min(i+len(lanes), len(cases)))))
                    for row in batch:
                        print(json.dumps(row), file=out, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--seconds', type=int, default=180, help='soak seconds per case (1..3600)')
    parser.add_argument('--stream-seconds', type=int, default=5, help='matrix seconds per case (1..3600)')
    parser.add_argument('--lanes', nargs=2, help='optional disjoint CPU lists, e.g. 0,1 2,3')
    options = parser.parse_args()
    require(all(1 <= n <= 3600 for n in (options.seconds, options.stream_seconds)), 'duration')
    run(options)
