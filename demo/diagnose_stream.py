# SPDX-License-Identifier: Apache-2.0
"""Isolate the seven historical Rust shortfalls in the uncapped adapter fixture."""
import argparse
import json
from pathlib import Path
import random
import tempfile

from relay_metrics import private_network
from stream_cla import trial

CASES = [('epp', 4096, 1), ('epp', 16384, 1), ('ltp', 4096, 1),
         ('ltp', 4096, 4), ('ltp', 16384, 1), ('v4', 4096, 1), ('v4', 16384, 1)]


def plan():
    """Group matched trials but vary their order independently in three rounds."""
    for rep in range(1, 4):
        rng = random.Random(8800+rep)
        groups = []
        for mode, size, width in CASES:
            for setting in ['sleep', 'wide' if mode == 'v4' else 'active']:
                group = [(mode, size, width, lang, lang, setting) for lang in ('C', 'Rust')]
                if mode == 'epp':
                    group.extend([(mode, size, width, 'C', 'Rust', setting),
                                  (mode, size, width, 'Rust', 'C', setting),
                                  (mode, size, width, 'Rust', 'Rust',
                                   'vector' if setting == 'sleep' else 'vector-active')])
                rng.shuffle(group)
                groups.append(group)
        rng.shuffle(groups)
        for group in groups:
            for case in group:
                yield (rep, *case)


def run(binary, output, seconds, smoke):
    """Use fresh sockets and nft counters per pair and retain no test payloads."""
    network = private_network()
    with tempfile.TemporaryDirectory() as folder, output.open('x') as stream:
        for index, item in enumerate(plan()):
            rep, mode, size, width, src, dst, setting = item
            if smoke and not (rep == 1 and src == dst == 'Rust' and size == 16384):
                continue
            print(index, *item, flush=True)
            row = trial(binary, Path(folder), network, (src, dst, mode, width, size),
                        25000+index*100, seconds, setting)
            row.update(round=rep, setting=setting)
            print(json.dumps(row), file=stream, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--smoke', action='store_true')
    args = parser.parse_args()
    run(args.binary.resolve(), args.output, 1 if args.smoke else 2, args.smoke)
