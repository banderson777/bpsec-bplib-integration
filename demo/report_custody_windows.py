# SPDX-License-Identifier: Apache-2.0
"""Validate both encrypted access sweeps and the grouped IPv4 outage sweep."""
import argparse
import json
from pathlib import Path
from statistics import median

from report_secure_relays import LICENSE, expected, protected, write_csv
from test_ion import require


def export_experiments(root, target, rotate=False):
    """Read private control and newgrid workspaces, excluding keys, databases and logs."""
    from collect_secure_relays import collect
    with target.open('x') as output:
        def emit(row):
            """Serialize measurements without host paths or nonfinite counters."""
            require('error' not in row, 'unexpected trial failure')
            print(json.dumps(row, allow_nan=False, separators=(',', ':')), file=output)

        if rotate:
            for path in sorted((root/'newgrid/alternating').glob('*/results.jsonl')):
                trial, arm = path.parent.name.split('-')
                for line in path.read_text().splitlines():
                    emit(dict(json.loads(line), run='native', arm=arm, trial=int(trial), license=LICENSE))
        else:
            for arm in ('control', 'newgrid'):
                for row in collect(root/arm):
                    emit(dict(row, arm=arm))


def matrix(rows, *, ion_forwarding=False):
    """Require complete coverage per revision and check the observed commit accounting."""
    required = {(arm, run, case) for run, case in expected() if '/' not in run
                for arm in ('control', 'newgrid') if arm == 'newgrid' or not run.startswith('middle-')}
    if ion_forwarding:
        required = {k for k in required if k[0] == 'newgrid'}
        required.update((arm, run.replace('middle-1-', 'middle-opaque-'), case)
                        for arm, run, case in list(required) if run.startswith('middle-1-'))
    results = []
    for row in rows:
        key = row['arm'], row['run'], tuple(row['case'])
        require(key in required and 'error' not in row and row['license'] == LICENSE, str(key))
        required.remove(key)
        grouped = row['arm'] == 'newgrid'
        require(row.get('window') == (4 if grouped else None), 'unexpected window')
        checked = list(protected(row, ion_forwarding=ion_forwarding))
        for stats, phase in zip(checked, row['phases'], strict=True):
            active = grouped and stats['phase'] != 'encrypted'
            if active:
                sizes = [4]*4 if stats['phase'] == 'custody' else [1, 1, 4, 4, 4, 2]
                require(phase['groups'] == sizes and phase['commits'] == [2*len(sizes), len(sizes)],
                        'incomplete durable group')
                require(len(phase['store_ns']) == 2 and all(0 < n <= phase['elapsed_ns']
                        for n in phase['store_ns']), 'storage timing')
            else:
                require('commits' not in phase, 'unexpected transaction counts')
            stats.update(arm=row['arm'], max_offers=row.get('window', 1),
                         origin_commits=phase['commits'][0] if active else '',
                         dest_commits=phase['commits'][1] if active else '',
                         origin_store_ms=round(phase['store_ns'][0]/1e6, 4) if active else '',
                         dest_store_ms=round(phase['store_ns'][1]/1e6, 4) if active else '')
            results.append(stats)
    require(not required, f'missing {len(required)} cases')
    return results


def alternating(rows):
    """Validate the rotating single-pair experiment independently of the main grid."""
    required = {(i, arm, ('ltp', a, b)) for i in range(1, 4)
                for arm in ('serial', 'one', 'four') for a in ('Rust', 'C') for b in ('Rust', 'C')}
    results = []
    for row in rows:
        arm = row['arm']
        key = row['trial'], arm, tuple(row['case'])
        require(key in required and row['run'] == 'native' and row['license'] == LICENSE
                and 'error' not in row, str(key))
        required.remove(key)
        window = {'serial': None, 'one': 1, 'four': 4}[arm]
        require(row.get('window') == window, 'wrong setting')
        for stats, phase in zip(list(protected(row)), row['phases'], strict=True):
            if stats['phase'] != 'encrypted' and window:
                count = 16 if window == 1 else (4 if stats['phase'] == 'custody' else 6)
                require(phase['commits'] == [2*count, count] and sum(phase['groups']) == 16
                        and max(phase['groups']) == window, 'commit coverage')
            stats.update(arm=arm, trial=row['trial'])
            results.append(stats)
    require(not required, 'incomplete rotating comparison')
    return results


def compare(rows):
    """Use medians across trial and relay direction, keeping unrelated workloads separate."""
    for arm in ('serial', 'one', 'four'):
        for phase in ('encrypted', 'custody', 'interrupted'):
            group = [r for r in rows if r['arm'] == arm and r['phase'] == phase]
            print(arm, phase, *[round(median(r[k] for r in group), 4)
                                for k in ('mbps', 'p50_ms', 'useful_pct', 'origin_cpu_pct',
                                          'destination_cpu_pct', 'origin_write_bytes',
                                          'destination_write_bytes', 'load1')])


def summary(rows):
    """Use each CLA direction once per scenario, never average in fallback duplicates."""
    for arm in ('control', 'newgrid'):
        for phase, runs in (('encrypted', ('native', 'iondirect')),
                            ('custody', ('native', 'tunnel')),
                            ('interrupted', ('native', 'tunnel')),
                            ('interrupted', ('middle-',))):
            data = [r for r in rows if r['arm'] == arm and r['phase'] == phase
                    and r['run'].startswith(runs)]
            if not data:
                continue
            print(arm, phase, runs[0], len(data))
            for field in ('mbps', 'p50_ms', 'p95_ms', 'useful_pct', 'recovery_ms', 'resume_ms',
                          'load1', 'origin_store_ms', 'dest_store_ms', 'origin_write_bytes',
                          'destination_write_bytes', 'tx_cpu_pct', 'rx_cpu_pct', 'origin_cpu_pct',
                          'destination_cpu_pct'):
                values = [r[field] for r in data if r[field] != '']
                if values:
                    print(field, round(median(values), 3))
            for field in ('ready_pss_kib', 'max_pss_kib', 'high_rss_kib', 'fds', 'threads'):
                totals = [sum(r[role+'_'+field] for role in ('origin', 'tx', 'rx', 'destination'))
                          for r in data]
                print(field, median(totals), max(totals))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--alternating', action='store_true')
    parser.add_argument('--collect', type=Path, help='create the input JSONL from this private lab first')
    args = parser.parse_args()
    if args.collect:
        export_experiments(args.collect, args.input, args.alternating)
    with args.input.open() as stream:
        observations = (alternating if args.alternating else matrix)(map(json.loads, stream))
    write_csv(args.output, observations)
    (compare if args.alternating else summary)(observations)
