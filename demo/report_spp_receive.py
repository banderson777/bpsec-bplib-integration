# SPDX-License-Identifier: Apache-2.0
"""Check saved SPP receiver trial evidence and print comparable Markdown tables."""
import argparse
import json
from pathlib import Path
from statistics import mean


def require(value, message):
    """Keep evidence checks active under python -O."""
    if not value:
        raise ValueError(message)


def check_run(run, size, batch, window):
    """Reject incomplete or lossy measurements before summarizing a clean profile."""
    count = size // 4096 + 1
    require((run['application_bytes'], run['records'], run['batch'], run['window']) ==
            (size, count, batch, window), 'unexpected workload')
    require(set(run['links']) == set('1234') and set(run['nodes']) == set('12345'), 'incomplete route')
    require(abs(run['mbps'] - size * 8e-6 / run['seconds']) < 1e-6, 'goodput mismatch')
    security = run['security']
    require(security['custody_drained'] and security['sha256_match'] and security['fresh_cosmos'] and
            security['verified_transit_ccs'] >= count, 'incomplete delivery checks')
    require(security['verified_transit_ccs'] + security['rejected_ion_reports'] ==
            run['links']['2']['reply_packets'], 'unaccounted response')
    for link in run['links'].values():
        require(link['data_packets'] == count and link['reply_packets'] > 0, 'unexpected forward count or missing replies')
        for direction in ('forward', 'reverse'):
            require(link['unmatched_'+direction] == link[direction+'_udp_drops'] ==
                    link[direction+'_pending_bytes'] == 0, 'packet loss or pending traffic')
        expected = size * 100 / (link['data_bytes'] + link['reply_bytes'])
        require(abs(link['efficiency_pct'] - expected) < 1e-6, 'efficiency mismatch')


def span(values, digits=3):
    """Report min, arithmetic mean and max in trial order independent form."""
    values = list(values)
    return ' / '.join(f'{n:.{digits}f}' for n in (min(values), mean(values), max(values)))


def report(runs):
    """Compute per-profile goodput, per-link latency and node resource use."""
    profiles = [('512 KiB, 4/32', 'small', 524288, 4, 32),
                ('512 KiB, 32/1024', 'batch', 524288, 32, 1024),
                ('1 MiB, 32/1024', 'double', 1048576, 32, 1024)]
    print('| File, batch/window | Goodput Mbps | Network efficiency % | Drain ms | Node CPU seconds |')
    print('|---|---:|---:|---:|---:|')
    for label, name, size, batch, window in profiles:
        group = [runs[name+str(i)] for i in range(1, 4)]
        for row in group:
            check_run(row, size, batch, window)
            require(set(row['receiver']) == {'1.0', '2.0', '2.1', '5.0'} and
                    all(v['budget'] == 8 and v['slots'] == 128 for v in row['receiver'].values()),
                    'unexpected receiver settings')
        rate = span(r['mbps'] for r in group)
        efficiency = span(400 * size / sum(v['data_bytes'] + v['reply_bytes']
                          for v in r['links'].values()) for r in group)
        drain = span((r['custody_tail_ms'] for r in group), 1)
        cpu = span(sum(n['cpu_seconds'] for n in r['nodes'].values()) for r in group)
        print(f'| {label} | {rate} | {efficiency} | {drain} | {cpu} |')
    for label, name, *_ in profiles:
        group = [runs[name+str(i)] for i in range(1, 4)]
        print(f'\n### {label}\n')
        print('| Hop | Forward ms | Reverse ms | SPP efficiency % | SPP Mbps |')
        print('|---|---:|---:|---:|---:|')
        for hop in '1234':
            links = [r['links'][hop] for r in group]
            fwd = span(l['forward_ms'][1] for l in links)
            rev = span(l['reply_ms'][1] for l in links)
            eff = span(l['efficiency_pct'] for l in links)
            rate = span(l['data_mbps'] for l in links)
            print(f'| {hop} | {fwd} | {rev} | {eff} | {rate} |')
        print('\n| Node | CPU % | Idle RSS MiB | Peak RSS MiB | SQLite MiB |')
        print('|---|---:|---:|---:|---:|')
        for node in '12345':
            items = [r['nodes'][node] for r in group]
            cpu = span((100 * n['cpu_seconds'] / (r['seconds'] + r['custody_tail_ms']/1000)
                        for n, r in zip(items, group)), 2)
            idle = span((n['idle_rss']/1048576 for n in items), 2)
            peak = span((n['rss_bytes'][2]/1048576 for n in items), 2)
            db = span((n['sqlite_files_bytes']/1048576 for n in items), 2) if node != '3' else 'SDR'
            print(f'| {node} | {cpu} | {idle} | {peak} | {db} |')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path, help='published JSON file or parent of run directories')
    path = parser.parse_args().results
    report({p.parent.name: json.loads(p.read_text()) for p in path.glob('*/metrics.json')}
           if path.is_dir() else json.loads(path.read_text()))
