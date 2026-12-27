# SPDX-License-Identifier: Apache-2.0
"""Check three matched rounds and separate receiver waiting from sender work."""
import json
from pathlib import Path
from statistics import median
import sys

from diagnose_stream import CASES, plan
from report_stream_cla import LABELS, metrics, write
from test_ion import require


def audit(row):
    """Validate delivery coverage and convert actual timed backoffs to elapsed share."""
    item = metrics(row, 2)
    empty, ns = row['empty'], row['sleep_ns']
    require(0 <= ns <= row['elapsed_ns'] and empty >= 0, 'sleep time')
    require((ns == 0 if 'active' in row['setting'] or empty == 0 else ns > 0)
            and (row['cla'] != 'v4' or not empty), 'backoff mode')
    item.update(round=row['round'], setting=row['setting'], empty=empty, sleep_ns=ns,
                sleep_pct=round(100*ns/row['elapsed_ns'], 3),
                empty_per_1000=round(1000*empty/row['records'], 3),
                us_per_backoff=round(ns/1000/empty, 3) if ns else '',
                cpu_us_per_record=round(row['cpu_us']/row['records'], 4))
    return item


def report(folder):
    """Group only trials with identical source, sink, packet size and policy."""
    rows = []
    groups = {}
    lines = (folder/'alma-stream-diagnosis.jsonl').read_text().splitlines()
    for case, raw in zip(plan(), lines, strict=True):
        row = json.loads(raw)
        require(case == tuple(row[k] for k in
                ('round', 'cla', 'size', 'width', 'src', 'dst', 'setting')), 'plan mismatch')
        stats = audit(row)
        rows.append(stats)
        groups.setdefault(case[1:], []).append(stats)
    require(len(rows) == 120 and all(len(v) == 3 for v in groups.values()), 'coverage')
    write(folder/'alma-stream-diagnosis.csv', rows)

    def mid(key, metric='payload_mbps'):
        """Use equal trial weight, including for CPU and receiver sleep fractions."""
        return median(r[metric] for r in groups[key])

    print('| CLA | KiB | Sessions | C Mbit/s | Rust Mbit/s | Rust vs C | Rust wins | '
          'C / Rust sleep % | C / Rust CPU % |')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|')
    for case in CASES:
        mode, size, width = case
        c = (*case, 'C', 'C', 'sleep')
        rust = (*case, 'Rust', 'Rust', 'sleep')
        wins = sum(r['payload_mbps'] > a['payload_mbps'] for a, r in zip(groups[c], groups[rust]))
        print(f"| {LABELS[mode]} | {size//1024} | {width if mode == 'ltp' else '—'} | "
              f"{mid(c):,.1f} | {mid(rust):,.1f} | {100*(mid(rust)/mid(c)-1):+.2f}% | {wins}/3 | "
              f"{mid(c, 'sleep_pct'):.1f} / {mid(rust, 'sleep_pct'):.1f} | "
              f"{mid(c, 'cpu_pct'):.1f} / {mid(rust, 'cpu_pct'):.1f} |")

    print('\n### Controlled changes\n')
    print('| CLA | KiB | Sessions | Source → sink | Configuration | Mbit/s | CPU % | '
          'Sleep % | Empty reads per 1,000 | p95 µs |')
    print('|---|---:|---:|---|---|---:|---:|---:|---:|---:|')
    for key in sorted(groups):
        mode, size, width, src, dst, setting = key
        if mode == 'v4' and setting == 'sleep':
            setting = '512 B'
        print(f"| {LABELS[mode]} | {size//1024} | {width if mode == 'ltp' else '—'} | "
              f"{src} → {dst} | {setting} | {mid(key):,.1f} | {mid(key, 'cpu_pct'):.1f} | "
              f"{mid(key, 'sleep_pct'):.1f} | {mid(key, 'empty_per_1000'):,.1f} | {mid(key, 'p95_us'):,} |")


if __name__ == '__main__':
    report(Path(sys.argv[1]))
