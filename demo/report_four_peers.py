# SPDX-License-Identifier: Apache-2.0
"""Combine a complete run with exact ION reruns or recheck the exported data."""
import argparse
import gzip
import json
from pathlib import Path

from report_qualification import qualify
from report_secure_relays import protected, write_csv
from test_ion import require


def read(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream]


def encode(rows):
    return ''.join(json.dumps(r, separators=(',', ':')) + '\n' for r in rows).encode()


def replace_ion(first, pinned):
    """Require a full replacement of every ION case, including ION self-tests."""
    reruns = {tuple(r['case']): r for r in pinned}
    expected = {tuple(r['case']) for r in first if 'ION' in r['case']}
    require(len(pinned) == len(reruns) and expected == reruns.keys(), 'ION rerun inventory')
    return [reruns.get(tuple(r['case']), r) for r in first]


def gather(root, out):
    out.mkdir()
    for suite, rerun in [('original', 'base'), ('expanded', 'extra')]:
        rows = replace_ion(read(root/'run'/f'{suite}.jsonl'),
                           read(root/'final'/rerun/'results.jsonl'))
        (out/f'{suite}.jsonl').write_bytes(encode(rows))
    rows = []
    for run, folder in [('native', 'native'), ('iondirect', 'final/direct'),
                        ('tunnel', 'final/wrapped')]:
        rows.extend(dict(r, run=run) for r in read(root/folder/'results.jsonl'))
    (out/'protected.jsonl.gz').write_bytes(gzip.compress(encode(rows), mtime=0))


def verify(folder):
    original = read(folder/'original.jsonl')
    grid = qualify(original, read(folder/'expanded.jsonl'))
    expected = {('iondirect' if 'ION' in r['case'] else 'native', tuple(r['case']))
                for r in original}
    expected.update(('tunnel', case) for tag, case in list(expected) if tag == 'iondirect')
    phases = []
    with gzip.open(folder/'protected.jsonl.gz', 'rt') as stream:
        for row in map(json.loads, stream):
            key = row['run'], tuple(row['case'])
            require(key in expected and 'error' not in row and row['window'] == 4, str(key))
            expected.remove(key)
            phases.extend(protected(row, ion_forwarding=True))
    require(not expected and len(phases) == 354, 'incomplete protected run')
    write_csv(folder/'metrics.csv', list(grid.values()))
    write_csv(folder/'protected.csv', phases)
    print(f'{len(grid)} direct cases and {len(phases)} protected phases verified')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--collect', type=Path, help='raw lab root with run and final subdirectories')
    args = parser.parse_args()
    if args.collect:
        gather(args.collect, args.folder)
    verify(args.folder)
