# SPDX-License-Identifier: Apache-2.0
"""Combine historical and expanded relay evidence without replacing failed stock results."""
import argparse
from itertools import product
from pathlib import Path

from compare_relays import MODES, NAMES
from expanded_relays import ADDED, NEW, additions
from report_matched import burst_summary
from report_relay_metrics import matrix, summarize
from report_stream_cla import records, write
from test_ion import require

PEERS = NAMES+NEW
LABELS = dict(ud3tn='µD3TN', Unibo='Unibo-BP')
BRIDGES = [('via', a, b) for name in ('C', 'Rust') for a, b in ((name, 'ud3tn'), ('ud3tn', name))]
LIMITS = [('v4', 'HDTN', 'Unibo'), ('v4', 'Unibo', 'HDTN')]
CONTROLS = dict(control=LIMITS, bigger=[('tcp', 'Unibo', 'ud3tn')],
                fivetest=[('v4', 'Unibo', 'C')], bridged=BRIDGES)


def peer(name):
    """Use full display names for new peers."""
    return LABELS.get(name, name)


def index(rows, expected):
    """Reject ambiguous case identity and incomplete evidence before summarizing."""
    keys = [tuple(r['case']) for r in rows]
    require(len(set(keys)) == len(keys) and set(keys) == set(expected), 'case coverage')
    for row in rows:
        if 'error' in row:
            require(set(row) == {'case', 'error'} and row['error'] in
                    ('RuntimeError', 'AssertionError', 'TimeoutError', 'ConnectionResetError',
                     'CalledProcessError', 'BrokenPipeError'), 'failed observation')
        else:
            summarize(row)
    return dict(zip(keys, rows))


def result(raw, origin):
    """Keep blanks for missing measurements. Never turn a timeout into zero Mbps."""
    mode, tx, rx = raw['case']
    if 'error' in raw:
        return dict(cla=mode, source=tx, sink=rx, evidence=origin, status=raw['error'])
    stats = summarize(raw)
    stats.pop('license')
    stats.update(evidence=origin, status='pass')
    values = burst_summary(raw)
    values.pop('implementation')
    stats.update(values)
    return stats


def table(rows, modes):
    """Show burst means, with failures explicit, for each directed pair."""
    for mode, title in modes:
        names = MODES.get(mode, ())+ADDED[mode]
        print(f'### {title}\n')
        print('| From ↓ / To → | '+' | '.join(map(peer, names))+' |')
        print('|---|'+'---:|'*len(names))
        for tx in names:
            cells = []
            for rx in names:
                r = rows[mode, tx, rx]
                cells.append(f"{r['avg_mbps']:.2f}" if r['status'] == 'pass' else 'Fail')
            print(f'| {peer(tx)} | ' + ' | '.join(cells) + ' |')
        print()


def report(folder, history):
    """Preserve prior non-TCP cases and report controls outside the primary matrix."""
    old = records(history)
    matrix(old)
    grid = {tuple(r['case']): result(r, 'historical') for r in old}
    direct = index(records(folder/'direct.jsonl'), additions(True))
    for case, row in direct.items():
        grid[case] = result(row, 'current')
    require(len(grid) == len(old)+len(list(additions())), 'matrix size')
    all_rows = []
    for mode, tx, rx in product((*MODES, 'mtcp'), PEERS, PEERS):
        all_rows.append(grid.get((mode, tx, rx), dict(cla=mode, source=tx, sink=rx,
                                                      status='not profiled')))
    write(folder/'matrix.csv', all_rows)
    table(grid, [('v4', 'TCPCLv4'), ('tcp', 'TCPCLv3'), ('mtcp', 'MTCP')])
    controls = []
    print('### Separate controls and routes via ION\n')
    print('| Profile | From | To | Mbps min / mean / max | p95 ms | CPU % mean | RSS KiB mean |')
    print('|---|---|---|---:|---:|---:|---:|')
    for group, expected in CONTROLS.items():
        data = index(records(folder/(group+'.jsonl')), expected)
        for key in expected:
            r = result(data[key], group)
            require(r['status'] == 'pass', 'control failure')
            controls.append(r)
            print(f"| {r['cla']} | {peer(r['source'])} | {peer(r['sink'])} | "
                  f"{r['min_mbps']:.2f} / {r['avg_mbps']:.2f} / {r['max_mbps']:.2f} | "
                  f"{r['p95_ms']:.3f} | {r['avg_cpu_pct']:.1f} | {r['avg_rss_kib']:,.0f} |")
    write(folder/'controls.csv', controls)
    print()
    attempts = []
    for row in records(folder/'checks.jsonl'):
        group = row.pop('run')
        require(tuple(row['case']) in set(additions(True)), 'unexpected check')
        if 'error' in row:
            index([row], [tuple(row['case'])])
        attempts.append(result(row, group))
    write(folder/'checks.csv', sorted(attempts, key=lambda r: r['status'] != 'pass'))
    for label, cases in [('New', list(additions())), ('Fresh', list(direct)), ('Combined', list(grid))]:
        print(f"{label} passes **{sum(grid[k]['status']=='pass' for k in cases)}/{len(cases)}**.")


def trial_report(folder):
    """Summarize a fresh driver run separately, even if some directions failed."""
    raw = records(folder/'results.jsonl')
    allowed = set(additions(True)).union(BRIDGES)
    require(raw and all(tuple(r['case']) in allowed for r in raw), 'unknown case')
    rows = index(raw, (tuple(r['case']) for r in raw))
    stats = [result(r, 'current') for r in rows.values()]
    write(folder/'metrics.csv', sorted(stats, key=lambda r: r['status'] != 'pass'))
    print(f"{sum(r['status']=='pass' for r in stats)} of {len(stats)} passed")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--history', type=Path, default=Path('docs/alma-cla-resources.jsonl'))
    parser.add_argument('--run', action='store_true', help='report one new results.jsonl directory')
    args = parser.parse_args()
    if args.run:
        trial_report(args.folder)
    else:
        report(args.folder, args.history)
