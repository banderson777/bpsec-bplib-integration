# SPDX-License-Identifier: Apache-2.0
"""Compare six-burst Unibo-BP to C controls without changing the 114-case gate."""
import argparse
import csv
import json
from math import ceil
from pathlib import Path
from statistics import mean, pstdev

VARIANTS = ('baseline', 'packed')


def check(condition, message):
    """Reject partial timing, identity or integrity observations even with Python -O."""
    if not condition:
        raise ValueError(message)


def summarize(root):
    """Require ten matched trials per method with 96 timed CRCs and one warm-up each."""
    for variant in VARIANTS:
        times, latency, cpu, efficiency, rss = [], [], [], [], []
        for trial in range(1, 11):
            path = root / f'{variant}-{trial}' / 'results.jsonl'
            row = json.loads(path.read_text())
            check(row['case'] == ['v4', 'Unibo', 'C'] and 'error' not in row, path)
            p = row['profile']
            check(p['verified'] == 97 and p['crc_checked'] == len(p['latencies_ns']) == 96
                  and p['security'] == 'delivery' and p['boundary'] == 'IPv4', path)
            check(len(row['samples']) == len({h for _, h in row['samples']}) == 6, path)
            check(len(row['cpu_ns']) == len(p['loaded']) == len(p['link_bytes']) == 5, path)
            check(all(t > 0 for t in p['latencies_ns']) and all(t > 0 for t, _ in row['samples'])
                  and all(b >= 16*4096 for b in p['link_bytes']), path)
            times.extend(t for t, _ in row['samples'])
            latency.extend(t / 1e6 for t in p['latencies_ns'])
            cpu.extend(100*(tx+rx)/wall for wall, tx, rx in row['cpu_ns'])
            efficiency.extend(100*16*4096/b for b in p['link_bytes'])
            rss.extend(sum(peer['rss_kib'] for peer in pair) for pair in p['loaded'])
        rates = [16*4096*8000/t for t in times]
        result = dict(method=variant, bursts=len(times), timed=len(latency),
                      bursts_over_30ms=sum(t > 30_000_000 for t in times),
                      aggregate_mbps=round(len(times)*16*4096*8000/sum(times), 4),
                      rate_cv_pct=round(100*pstdev(rates)/mean(rates), 4))
        for label, values in [('mbps', rates), ('latency_ms', latency), ('cpu_pct', cpu),
                              ('useful_pct', efficiency), ('rss_kib', rss)]:
            for key, op in [('min', min), ('mean', mean), ('max', max)]:
                result[key+'_'+label] = round(op(values), 5)
        for q in (95, 99):
            result[f'p{q}_ms'] = round(sorted(latency)[ceil(q*len(latency)/100)-1], 5)
        yield result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    rows = list(summarize(args.root))
    with (args.root/'comparison.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
