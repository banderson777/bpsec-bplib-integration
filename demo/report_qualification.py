# SPDX-License-Identifier: Apache-2.0
"""Validate and report one complete AlmaLinux run, without historical substitutions."""
import argparse
from pathlib import Path

from expanded_relays import additions
from report_expanded import index, peer, result, table
from report_relay_metrics import matrix
from report_stream_cla import records, write
from test_ion import require


def qualify(original, expanded):
    """Require all 114 distinct direct cases and reject incomplete measurements."""
    matrix(original)
    extra = index(expanded, additions())
    grid = {tuple(row['case']): result(row, 'original') for row in original}
    for key, row in extra.items():
        require('error' not in row and key not in grid, 'failed or overlapping case')
        grid[key] = result(row, 'expanded')
    require(len(grid) == 114, 'direct cases')
    return grid


def report(folder):
    """Export per-case metrics and print the TCP matrices and investigated paths."""
    grid = qualify(records(folder/'original.jsonl'), records(folder/'expanded.jsonl'))
    write(folder/'metrics.csv', list(grid.values()))
    print('### Investigated directions\n')
    print('| CLA | From | To | Mbps min / mean / max | p95 ms | CPU % mean | Useful % | RSS KiB mean |')
    print('|---|---|---|---:|---:|---:|---:|---:|')
    for mode, tx, rx in [
        ('v4', 'Unibo', 'C'), ('v4', 'Unibo', 'HDTN'), ('v4', 'HDTN', 'Unibo'),
        ('tcp', 'HDTN', 'ud3tn'), ('tcp', 'Unibo', 'ud3tn'),
        ('v4', 'Hardy', 'Unibo'), ('v4', 'Hardy', 'C'),
    ]:
        r = grid[mode, tx, rx]
        cla = 'TCPCLv4' if mode == 'v4' else 'TCPCLv3'
        print(f"| {cla} | {peer(tx)} | {peer(rx)} | "
              f"{r['min_mbps']:.2f} / {r['avg_mbps']:.2f} / {r['max_mbps']:.2f} | "
              f"{r['p95_ms']:.3f} | {r['avg_cpu_pct']:.1f} | {r['useful_pct']:.2f} | "
              f"{r['avg_rss_kib']:,.0f} |")
    print()
    table(grid, [('v4', 'TCPCLv4'), ('tcp', 'TCPCLv3'), ('mtcp', 'MTCP')])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    report(parser.parse_args().folder)
