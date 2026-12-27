# SPDX-License-Identifier: Apache-2.0
"""Regenerate the orbital session-window comparison from the four raw sweeps."""
import csv
import json
from pathlib import Path
from statistics import median
import sys

from report_forward_queues import check, table, write_tables
from report_return import enumerate_layouts, require

SWEEP = [(1, 16, 1), (2, 16, 1), (4, 16, 3), (4, 4, 3)]


def validate_sessions(row, width, window):
    """Check actual dispatch widths, retry limits and TCP observation accounting."""
    check(row, 16, window)
    require(row['tx_sessions'] == width and row['rx_sessions'] == 4, 'session configuration')
    for link in row['links']:
        if link['dst'] in (13, 15, 50):
            require(0 <= link['tcp_repeat_bytes'] <= link['tx_ip']-65536, 'TCP accounting')
    for group in row['queues'].values():
        for q in group.values():
            if width == 1:
                require('windows' not in q and 'repeats' not in q, 'serial evidence')
                continue
            sizes, repeats = q['windows'], q['repeats']
            require(sum(sizes) == 16 and sizes[0] == 1 and len(sizes) == len(repeats),
                    'window coverage')
            first = 0
            for n, retry in zip(sizes, repeats):
                require(1 <= n <= min(width, q['peak']) and 0 <= retry <= 2*n and
                        len(set(q['send_ns'][first:first+n])) == 1, 'window accounting')
                first += n
    if width > 1 and window == 16:
        for node in ('19', '20'):
            require(max(row['queues']['data'][node]['windows']) == width, 'concurrency not reached')


def report(folder):
    """Retain per-outduct window counts and per-hop goodput with both limits."""
    groups = {}
    for width, window, rounds in SWEEP:
        rows = json.loads((folder/f'alma-session-s{width}w{window}.json').read_text())
        require([(r['round'], r['layout']) for r in rows] ==
                list(enumerate_layouts())[:2*rounds], 'run order')
        for r in rows:
            validate_sessions(r, width, window)
        groups[width, window] = rows
    write_tables(folder, groups, 'alma-session', 'tx_sessions')
    with (folder/'alma-session-windows.csv').open('w', newline='') as out:
        writer = csv.writer(out, lineterminator='\n')
        writer.writerow('tx_sessions window round layout direction node impl dispatch_sizes checkpoint_repeats'.split())
        for (width, window), rows in groups.items():
            for r in rows:
                for direction, group in r['queues'].items():
                    for n, q in group.items():
                        writer.writerow([width, window, r['round'], r['layout'], direction, n,
                                         r['nodes'][n], ' '.join(map(str, q.get('windows', [1]*16))),
                                         sum(q['repeats']) if width > 1 else ''])
    table(groups, 'TX sessions')
    print('\n### Return-path pressure\n')
    print('| Sessions / window | Node 21 first return send ms | Last return ms | '
          'Checkpoint repeats | TCP repeated bytes |')
    print('|---|---:|---:|---:|---:|')
    for (width, window), rows in groups.items():
        first = median(r['queues']['return']['21']['send_ns'][0] for r in rows)/1e6
        last = median(r['exchange_ns'] for r in rows)/1e6
        repeats = sum(sum(q['repeats']) for r in rows for group in r['queues'].values()
                      for q in group.values()) if width > 1 else 'unmetered'
        duplicate = sum(l.get('tcp_repeat_bytes', 0) for r in rows for l in r['links'])
        print(f'| {width} / {window} | {first:.2f} | {last:.2f} | {repeats} | {duplicate:,} |')


if __name__ == '__main__':
    report(Path(sys.argv[1]))
