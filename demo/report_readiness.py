# SPDX-License-Identifier: Apache-2.0
"""Validate the full stream and relay comparison, matched builds and secure paths."""
from collections import defaultdict
from contextlib import redirect_stdout
import csv
from io import StringIO
from pathlib import Path
from statistics import median
import sys

import compare_cla
from compare_readiness import schedule
from report_stream_cla import LABELS, metrics, records, report, spec, write
from test_ion import require

EXTRA = [('Rust', 'Rust', 'epp', 1, 16384), ('Rust', 'Rust', 'ltpepp', 4, 16384)]


def matched(data):
    """Require an exact scheduled pair and a full two-second sample for every build."""
    rows = []
    for (repeat, version, case), row in zip(schedule(), data, strict=True):
        require((repeat, version, case) == (row['repeat'], row['version'], spec(row)),
                'wrong build or trial order')
        require(row['sleep_ns'] == row['empty'] == 0, 'diagnostic override')
        stats = metrics(row, 2)
        stats.update(repeat=repeat, version=version,
                     cpu_us_per_record=round(row['cpu_us']/row['records'], 4))
        rows.append(stats)
    return rows


def comparison(rows):
    """Give every trial equal weight. Show both core consumption and CPU per record."""
    groups = defaultdict(list)
    for r in rows:
        groups[spec(r), r['version']].append(r)
    print('| Rust → Rust | KiB | Sessions | Previous Mbps | Current Mbps | Gain | '
          'CPU % | CPU µs/record | p95 µs | Peak KiB |')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
    for case in sorted({spec(r) for r in rows}):
        def pair(metric):
            """Return the two medians in baseline-first order."""
            return [median(v[metric] for v in groups[case, b]) for b in ('previous', 'ready')]

        def both(metric, precision=0):
            """Format the per-build comparison."""
            return ' → '.join(f'{x:,.{precision}f}' for x in pair(metric))

        old, new = pair('payload_mbps')
        _, _, mode, width, size = case
        print(f"| {LABELS[mode]} | {size//1024} | {width if mode != 'epp' else '—'} | "
              f"{old:,.1f} | {new:,.1f} | {new/old:.2f}× | {both('cpu_pct', 1)} | "
              f"{both('cpu_us_per_record', 2)} | {both('p95_us')} | {both('peak_kib')} |")


def verify(folder):
    """Use the original four-input report and independently check every new observation."""
    output = StringIO()
    with redirect_stdout(output):
        report(folder)
    rows = matched(records(folder/'paired.jsonl'))
    write(folder/'paired.csv', rows)
    longer = records(folder/'extended.jsonl')
    require(sorted(map(spec, longer)) == EXTRA, 'extended coverage')
    sustained = [metrics(r, 30) for r in longer]
    write(folder/'extended.csv', sustained)
    with redirect_stdout(StringIO()):
        compare_cla.report(folder/'protected.csv')
    comparison(rows)
    print('\n### Additional 30-second Rust runs at 16 KiB\n')
    print('| Adapter | Sessions | Mbps | Slowest second | Seconds ≥1 Gbit/s | '
          'CPU % | p95 µs | Useful % | Ready / peak KiB |')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|')
    for r in sustained:
        print(f"| {LABELS[r['cla']]} | {r['width'] if r['cla'] != 'epp' else '—'} | "
              f"{r['payload_mbps']:,.1f} | {r['min_mbps']:,.1f} | {r['gigabit_bins']} | "
              f"{r['cpu_pct']:.1f} | {r['p95_us']} | {r['useful_pct']:.2f} | "
              f"{r['ready_kib']:,} / {r['peak_kib']:,} |")
    print('\n## Stream rates at 4 KiB in Mbit/s\n')
    print(output.getvalue(), end='')
    groups = defaultdict(list)
    with (folder/'protected.csv').open(newline='') as f:
        for row in csv.DictReader(f):
            key = (row['source'], row['sink'], row['data'], row['ccs'])
            groups[key].append(compare_cla.SIZE*8000/int(row['elapsed_ns']))
    print('\n### Authenticated transfer checks\n')
    print('| Custody | Distinct paths | Trials | Median of path medians, Mbps |')
    print('|---|---:|---:|---:|')
    for enabled in (False, True):
        values = [median(v) for k, v in groups.items() if (k[-1] != 'off') == enabled]
        print(f"| {'On' if enabled else 'Off'} | {len(values)} | "
              f"{len(values)*compare_cla.ROUNDS} | {median(values):.3f} |")


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
