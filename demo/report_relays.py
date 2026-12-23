"""Validate and summarize the two-relay goodput runs, including failed attempts."""
import argparse
import json
from pathlib import Path
import re
from statistics import median

from compare_relays import COUNT, ROUNDS, SIZE, MODES, cases
from test_ion import require


def burst_rates(samples):
    """Check each burst before converting elapsed nanoseconds to application Mbit/s."""
    require(len(samples) == ROUNDS and len({h for _, h in samples}) == ROUNDS, 'burst count')
    require(all(type(ns) is int and ns > 0 and re.fullmatch('[a-f0-9]{64}', digest)
                for ns, digest in samples), 'bad measurement')
    return [COUNT*SIZE*8000/ns for ns, _ in samples]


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
        results[case] = burst_rates(row['samples'])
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


def ltp_counters(folder):
    """Read one HDTN shutdown summary and one ION span snapshot from a fresh run."""
    hdtn = (folder/'16/console.log').read_text()
    ion = (folder/'17/ion.log').read_text()
    counters = {}
    for name in ('totalBundlesSent', 'totalBundlesAcked', 'totalBundlesFailedToSend',
                 'numCheckpointTimerExpiredCallbacks'):
        values = re.findall(rf'^[ \t]*{name}:?[ \t]+(\d+)[ \t]*$', hdtn, re.M)
        require(len(values) == 1, f'missing or duplicate HDTN counter {name}')
        counters[name] = int(values[0])
    for name in ('ckpt_recv', 'pos_rpt_xmit', 'import_complete', 'in_seg_too_fast'):
        values = re.findall(rf'\[x\] span 16 {name} from .+ to .+: (\d+) \d+$', ion, re.M)
        require(len(values) == 1, f'missing or duplicate ION counter {name}')
        counters[name] = int(values[0])
    return counters


def check_ltp(counters):
    """Require one successful LTP session per bundle including warm-up, without retries."""
    expected = 1 + COUNT*ROUNDS
    for name in ('totalBundlesSent', 'totalBundlesAcked', 'ckpt_recv', 'pos_rpt_xmit', 'import_complete'):
        require(counters[name] == expected, f'{name} expected {expected}')
    for name in ('totalBundlesFailedToSend', 'numCheckpointTimerExpiredCallbacks', 'in_seg_too_fast'):
        require(counters[name] == 0, f'{name} expected zero')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path)
    parser.add_argument('--check-hdtn-ion', action='store_true',
                        help='check one live LTP run using logs alongside results.jsonl')
    args = parser.parse_args()
    if args.check_hdtn_ion:
        rows = [json.loads(line) for line in args.results.read_text().splitlines()]
        matches = [row for row in rows if row['case'] == ['ltp', 'HDTN', 'ION']]
        require(len(matches) == 1 and 'error' not in matches[0],
                'expected one successful HDTN to ION run')
        burst_rates(matches[0]['samples'])
        counts = ltp_counters(args.results.parent/'ltp-HDTN-ION')
        print(json.dumps(counts))
        check_ltp(counts)
    else:
        report(args.results)
