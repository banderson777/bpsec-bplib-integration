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


def cpu_totals(row):
    """Return live wall, sender and receiver CPU nanoseconds for equal-sized bursts."""
    samples = row['samples']
    burst_rates(samples)
    cpu = row['cpu_ns']
    require(len(cpu) == ROUNDS-1 and len(row['processes']) == 2
            and all(type(n) is int and n > 0 for n in row['processes']), 'CPU coverage')
    for record, (elapsed, _) in zip(cpu, samples):
        require(len(record) == 3 and all(type(n) is int and n >= 0 for n in record)
                and record[0] >= elapsed, 'CPU interval')
    return tuple(map(sum, zip(*cpu)))


def cpu_row(label, group):
    """Combine equal-work runs by total elapsed time and by measured bytes."""
    rates = [rate for row in group for rate in burst_rates(row['samples'])]
    wall, tx, rx = map(sum, zip(*(cpu_totals(row) for row in group)))
    mib = len(group)*(ROUNDS-1)*COUNT*SIZE/2**20
    return (f'| {label} | {median(rates):.2f} | {min(rates):.2f}–{max(rates):.2f} | '
            f'{100*tx/wall:.1f} | {100*rx/wall:.1f} | {(tx+rx)/1e6/mib:.2f} |')


def cpu_report(path, controls=False, single=False, affinity=False):
    """Report full-grid CPU or interleaved LTP comparisons without mixing profiles."""
    rows = list(map(json.loads, path.read_text().splitlines()))
    if affinity:
        order = ('single-small', 'single-default', 'free-default', 'free-small',
                 'free-small', 'free-default', 'single-default', 'single-small')
        accepted = {}
        failed = set()
        for row in rows:
            key = (row['run'], tuple(row['case']))
            require(key not in accepted and 1 <= row['run'] <= len(order)
                    and row['profile'] == order[row['run']-1], 'unexpected affinity attempt')
            if 'error' in row:
                require(row['error'] and 'samples' not in row, 'invalid affinity failure')
                failed.add(key)
            else:
                accepted[key] = row
        require(failed <= accepted.keys() and len(accepted) == 32, 'affinity coverage')
        rows = [accepted[(i, ('ltp', name, name))] for i in range(1, 9) for name in MODES['ltp']]
        for i, row in enumerate(rows):
            trial, peer = divmod(i, 4)
            name = MODES['ltp'][peer]
            require(row['case'] == ['ltp', name, name] and row['profile'] == order[trial]
                    and row['run'] == trial+1 and 'error' not in row, 'affinity case')
            if name in ('C', 'Rust'):
                expected = [1, 1, 30000] if order[trial].endswith('small') else [32, 2, 1000]
                require(row['rx'] == expected, 'affinity receiver settings')
        groups = [(f'{name} {profile}', [r for r in rows if r['case'][1] == name
                                        and r['profile'] == profile])
                  for name in MODES['ltp'] for profile in sorted(set(order))]
    elif controls:
        order = ('old', 'event', 'small', 'small', 'event', 'old',
                 'event', 'old', 'small', 'small', 'old', 'event')
        settings = {'old': None, 'event': [32, 2, 1000], 'small': [1, 1, 30000]}
        pairs = [('ltp', a, b) for a in ('C', 'Rust') for b in ('C', 'Rust')]
        require(len(rows) == len(pairs)*len(order), 'control coverage')
        for i, row in enumerate(rows):
            trial, pair = divmod(i, len(pairs))
            require(row['run'] == trial+1 and row['profile'] == order[trial]
                    and row.get('rx') == settings[order[trial]] and tuple(row['case']) == pairs[pair]
                    and 'error' not in row, 'invalid control')
        groups = [(f'{a} → {b} {profile}', [r for r in rows if r['profile'] == profile
                                            and r['case'][1:] == [a, b]])
                  for _, a, b in pairs for profile in settings]
    else:
        if single:
            require([tuple(r['case']) for r in rows] == [c for c in cases() if c[0] == 'ltp'],
                    'expected the 16 ordered LTP links')
        else:
            results, attempts = read_attempts(path)
            require(attempts == len(results), 'expected one attempt per cell')
        groups = []
        for row in rows:
            mode, a, b = row['case']
            groups.append((f'{mode} {a} → {b}', [] if 'error' in row else [row]))
    print('| Link | Median Mbit/s | Range | Tx CPU % | Rx CPU % | CPU ms/MiB |')
    print('| --- | ---: | ---: | ---: | ---: | ---: |')
    for label, group in groups:
        print(cpu_row(label, group) if group else f'| {label} | Failed | — | — | — | — |')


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
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--cpu', action='store_true', help='report CPU for one complete grid')
    modes.add_argument('--affinity', action='store_true', help='report the self-pair affinity checks')
    modes.add_argument('--single', action='store_true', help='report the one-CPU LTP matrix')
    modes.add_argument('--controls', action='store_true', help='report the 12-run LTP profile comparison')
    modes.add_argument('--check-hdtn-ion', action='store_true',
                        help='check one live LTP run using logs alongside results.jsonl')
    args = parser.parse_args()
    if args.cpu or args.controls or args.single or args.affinity:
        cpu_report(args.results, args.controls, args.single, args.affinity)
    elif args.check_hdtn_ion:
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
