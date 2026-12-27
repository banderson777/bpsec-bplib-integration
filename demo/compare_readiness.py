# SPDX-License-Identifier: Apache-2.0
"""Paired Rust checks using the previous and current release binaries on one VM."""
import argparse
import json
from pathlib import Path
import random
import tempfile

from relay_metrics import private_network
from stream_cla import trial


def schedule():
    """Shuffle cases and alternate which build runs first across consecutive pairs."""
    for repeat in range(3):
        cases = [('epp', 1, 4096), ('epp', 1, 16384), ('ltp', 1, 16384),
                 ('ltp', 4, 16384), ('ltpepp', 4, 16384)]
        random.Random(4200 + repeat).shuffle(cases)
        for index, (mode, width, size) in enumerate(cases):
            order = ('previous', 'ready')
            for version in (order if (index + repeat) % 2 else order[::-1]):
                yield repeat + 1, version, ('Rust', 'Rust', mode, width, size)


def run(previous, current, output):
    """Preserve the standard stream settings on both builds without idle overrides."""
    network = private_network()
    binaries = dict(previous=previous.resolve(), ready=current.resolve())
    with tempfile.TemporaryDirectory() as folder, output.open('x') as out:
        for i, (repeat, version, spec) in enumerate(schedule()):
            row = trial(binaries[version], Path(folder), network, spec, 28000+100*i, 2)
            row.update(version=version, repeat=repeat)
            print(json.dumps(row), file=out, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('previous', 'current', 'output'):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    run(args.previous, args.current, args.output)
