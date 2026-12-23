"""Validate and summarize the two-relay goodput runs, including failed attempts."""
import json
from pathlib import Path
import re
from statistics import median
import sys

from compare_relays import COUNT, ROUNDS, SIZE, MODES, cases
from test_ion import require


def read_attempts(path):
    """Retain every attempt and permit a replacement only for a failed cell."""
    allowed = set(cases())
    results = {}
    attempts = 0
    for line in path.read_text().splitlines():
        row = json.loads(line)
        case = tuple(row['case'])
        require(case in allowed and results.get(case) is None, 'unexpected cell or duplicate pass')
        attempts += 1
        if 'error' in row:
            require(row['error'] and 'samples' not in row, 'invalid failed cell')
            results[case] = None
            continue
        samples = row['samples']
        require(len(samples) == ROUNDS and len({h for _, h in samples}) == ROUNDS, 'burst count')
        require(all(type(ns) is int and ns > 0 and re.fullmatch('[a-f0-9]{64}', digest)
                    for ns, digest in samples), 'bad measurement')
        results[case] = [COUNT*SIZE*8000/ns for ns, _ in samples]
    require(set(results) == allowed, 'missing cells')
    return results, attempts


def report(path):
    """Print median application Mbit/s and the observed range for every directed link."""
    results, attempts = read_attempts(path)
    print(f'{sum(bool(v) for v in results.values())} of {len(results)} configurations passed '
          f'across {attempts} attempts.')
    for mode, peers in MODES.items():
        print(f'\n### {mode}\n')
        print('| Sender | ' + ' | '.join(peers) + ' |')
        print('| --- |' + ' ---: |'*len(peers))
        for source in peers:
            cells = []
            for sink in peers:
                group = results[mode, source, sink]
                cells.append(f'{median(group):.2f} ({min(group):.2f}–{max(group):.2f})'
                             if group else 'Failed')
            print('| ' + source + ' | ' + ' | '.join(cells) + ' |')


if __name__ == '__main__':
    report(Path(sys.argv[1]))
