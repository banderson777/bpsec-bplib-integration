# SPDX-License-Identifier: Apache-2.0
"""Replay uncapped trials and produce per-second and min/mean/max CSV reports."""
import argparse
from collections import defaultdict
from contextlib import redirect_stdout
import csv
from io import StringIO
from pathlib import Path
from statistics import mean

import compare_cla
from matched_duration import profiles
from report_relay_metrics import PAYLOAD
from report_relays import burst_rates
from report_stream_cla import KEYS, LABELS, metrics, records, report, spec, write
from test_ion import require


def spread(out, key, values):
    """Give equal weight to each observed interval or trial."""
    data = list(values)
    for label, op in [('min', min), ('avg', mean), ('max', max)]:
        out[f'{label}_{key}'] = round(float(op(data)), 4)


def rates(row):
    """Separate complete delivery seconds from the final drain."""
    result = metrics(row, row['seconds'])
    speeds = [n*row['size']*8/1e6 for n in row['bins']]
    spread(result, 'mbps', speeds)
    n = min(30, len(speeds))
    result.update(first_window_mbps=round(mean(speeds[:n]), 3),
                  last_window_mbps=round(mean(speeds[-n:]), 3),
                  slowest_second=1+speeds.index(min(speeds)),
                  cpu_us_per_record=round(row['cpu_us']/row['records'], 4))
    return result


def timeline(row, profile):
    """Validate each resource interval and weight latency by delivered records."""
    n = row['seconds']
    require(type(n) is int and 1 <= n <= 3600, 'duration')
    result = rates(row)
    points, delays = row['samples'], row['latency_ns']
    require(len(points) == n+1 and len(delays) == n, 'incomplete sampling')
    for i, p in enumerate(points):
        require(len(p) == 8 and all(type(x) is int and x >= 0 for x in p)
                and p[0] == i and i*10**9 <= p[1] < (i+1)*10**9
                and min(p[4:7]) > 0, 'sample time or counters')
    identity = dict(profile=profile, **dict(zip(KEYS, spec(row))))
    result.update(profile=profile, lanes=row['lanes'], vm_cpus=row['vm_cpus'],
                  cpus=' '.join(map(str, row['cpus'])), rss_growth_kib=points[-1][4]-points[0][4])
    samples = []
    for i, (count, delay, a, b) in enumerate(zip(row['bins'], delays, points[:-1], points[1:], strict=True)):
        lo, total, hi = delay
        require(count > 0 and all(type(v) is int and v >= 0 for v in delay)
                and lo*count <= total <= hi*count, 'latency observations')
        elapsed, used, traffic, writes = (b[k]-a[k] for k in (1, 2, 3, 7))
        require(min(elapsed, traffic) > 0 and min(used, writes) >= 0, 'counter delta')
        cpu = 1e5*used/elapsed
        size = row['size']*count
        samples.append(dict(**identity, second=i+1, records=count, mbps=size*8/1e6,
                            min_us=lo/1000, avg_us=total/count/1000, max_us=hi/1000,
                            cpu_pct=cpu, cpu_us_per_record=used/count,
                            vm_pct=cpu/row['vm_cpus'], ip_mbps=traffic*8000/elapsed,
                            useful_pct=100*size/traffic, rss_kib=b[4], threads=b[5], fds=b[6],
                            write_bytes=writes))
    for name in ('cpu_pct', 'cpu_us_per_record', 'vm_pct', 'ip_mbps', 'useful_pct', 'rss_kib', 'threads', 'fds', 'write_bytes'):
        spread(result, name, (s[name] for s in samples))
    result.update(min_us=min(d[0] for d in delays)/1000,
                  avg_us=round(sum(d[1] for d in delays)/sum(row['bins'])/1000, 4),
                  max_us=max(d[2] for d in delays)/1000)
    return result, [{k: round(v, 5) if isinstance(v, float) else v for k, v in s.items()} for s in samples]


def timed(folder):
    """Check full profile coverage and CPU assignments even for custom durations."""
    summaries, intervals = [], []
    reference = None
    for profile, cases in profiles().items():
        rows = records(folder/(profile+'.jsonl'))
        require(list(map(spec, rows)) == cases and len({r['seconds'] for r in rows}) == 1,
                'case coverage or duration')
        lanes = rows[0]['lanes']
        require(lanes in (1, 2), 'lane count')
        sets = [r['cpus'] for r in rows[:lanes]]
        flat = sum(sets, [])
        require(flat and len(set(flat)) == len(flat) and len(set(map(len, sets))) == 1
                and len(flat) <= rows[0]['vm_cpus'], 'lane affinity')
        if reference is None:
            reference = (sets, rows[0]['vm_cpus'])
        for i, row in enumerate(rows):
            require((sets, row['vm_cpus']) == reference and row['lanes'] == lanes
                    and row['cpus'] == sets[i % lanes], 'changed scheduling')
            summary, seconds = timeline(row, profile)
            summaries.append(summary)
            intervals.extend(seconds)
    write(folder/'summary.csv', summaries)
    write(folder/'seconds.csv', intervals)
    return [s for s in summaries if s['profile'] == 'soak']


def additional(folder):
    """Keep resource bursts, serial streams and authenticated transactions separate."""
    raw = records(folder/'extended.jsonl')
    require(sorted(map(spec, raw)) == sorted(profiles()['soak'][i] for i in (0, 1, 2, 4, 5))
            and all(r['seconds'] == 30 for r in raw), 'extra trials')
    serial = []
    for name in ('streams', 'wide', 'long', 'extended'):
        items = raw if name == 'extended' else records(folder/f'alma-uncapped-{name}.jsonl')
        serial.extend(dict(profile=name, **rates(row)) for row in items)
    write(folder/'serial.csv', serial)
    with redirect_stdout(StringIO()):
        compare_cla.report(folder/'protected.csv')
    grouped = defaultdict(list)
    with (folder/'protected.csv').open() as src:
        for r in csv.DictReader(src):
            key = tuple(r[k] for k in ('source', 'sink', 'data', 'ccs'))
            grouped[key].append(int(r['payload_bytes'])*8000/int(r['elapsed_ns']))
    secure = []
    for (tx, rx, data, ack), speeds in sorted(grouped.items()):
        out = dict(src=tx, dst=rx, cla=data, ccs=ack)
        spread(out, 'mbps', speeds)
        secure.append(out)
    write(folder/'authenticated.csv', secure)
    relays = []
    for r in records(folder/'alma-uncapped-relays.jsonl'):
        relays.append(burst_summary(r))
    write(folder/'bursts.csv', relays)


def burst_summary(r):
    """Give a single relay pair its min, mean and max observed burst metrics."""
    p = r['profile']
    out = dict(cla=r['case'][0], implementation=r['case'][1])
    spread(out, 'mbps', burst_rates(r['samples']))
    spread(out, 'cpu_pct', (100*(a+b)/wall for wall, a, b in r['cpu_ns']))
    spread(out, 'latency_us', (x/1000 for x in p['latencies_ns']))
    spread(out, 'useful_pct', (100*PAYLOAD/x for x in p['link_bytes']))
    for k in ('rss_kib', 'pss_kib', 'threads', 'fds'):
        spread(out, k, (sum(node[k] for node in pair) for pair in p['loaded']))
    writes = [sum(node['writes'] for node in pair) for pair in [p['warm'], *p['loaded']]]
    spread(out, 'write_bytes', (b-a for a, b in zip(writes, writes[1:])))
    return out


def show(rows):
    """Print minimum, average and maximum observations in a fixed order."""
    print('| Pair | CLA | Seconds | Payload Mbps | CPU % | VM % | RSS KiB | ≥1 Gbps |')
    print('|---|---|---:|---:|---:|---:|---:|---:|')
    for s in rows:
        print(f"| {s['src']} → {s['dst']} | {LABELS[s['cla']]} | {s['seconds']} | "
              + ' | '.join(' / '.join(f'{s[p+"_"+key]:,.1f}' for p in ('min', 'avg', 'max'))
                           for key in ('mbps', 'cpu_pct', 'vm_pct', 'rss_kib'))
              + f" | {s['gigabit_bins']} |")
    print('\n| Pair | CLA | Delay µs | IP Mbps | Useful % | First window Mbps | Last window Mbps | Δ RSS KiB |')
    print('|---|---|---:|---:|---:|---:|---:|---:|')
    for s in rows:
        print(f"| {s['src']} → {s['dst']} | {LABELS[s['cla']]} | "
              + ' | '.join(' / '.join(f'{s[p+"_"+key]:,.2f}' for p in ('min', 'avg', 'max'))
                           for key in ('us', 'ip_mbps', 'useful_pct'))
              + f" | {s['first_window_mbps']:,.1f} | {s['last_window_mbps']:,.1f} | {s['rss_growth_kib']} |")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--timed', action='store_true', help='replay a matched_duration output directory only')
    parser.add_argument('--vm-cpus', type=int, help='replay one stream JSONL file with this guest CPU count')
    args = parser.parse_args()
    if args.vm_cpus is not None:
        require(not args.timed and args.vm_cpus > 0 and args.folder.is_file(), 'guest CPU count or input')
        rows, intervals = [], []
        for trial in records(args.folder):
            trial.update(vm_cpus=args.vm_cpus, lanes=1, cpus=[])
            stats, points = timeline(trial, 'custom')
            rows.append(stats)
            intervals.extend(points)
        require(rows, 'empty stream file')
        write(args.folder.with_suffix('.summary.csv'), rows)
        write(args.folder.with_suffix('.seconds.csv'), intervals)
        show(rows)
    elif args.timed:
        show(timed(args.folder))
    else:
        show(timed(args.folder/'timed'))
        print('\n### Sequential comparison with 4 KiB records\n')
        report(args.folder)
        additional(args.folder)
