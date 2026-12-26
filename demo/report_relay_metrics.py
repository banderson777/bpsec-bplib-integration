# SPDX-License-Identifier: Apache-2.0
"""Validate the 85-cell relay resource matrix and export one CSV row per direction."""
import argparse
import csv
import json
from math import ceil, isfinite
from pathlib import Path
from statistics import median

from compare_relays import COUNT, ROUNDS, SIZE, cases
from relay_metrics import boundary
from report_relays import burst_rates, cpu_totals
from test_ion import require

PAYLOAD = COUNT*SIZE
TIMED = ROUNDS*COUNT


def natural(value):
    """Use integer counters and reject booleans and negative deltas."""
    return type(value) is int and value >= 0


def node(stats, prefix, observations, cpu, wall):
    """Summarize a process group, keeping ready and high-water readings distinct."""
    ready, warm, *loaded = observations
    for item in observations:
        require(set(item) == {'processes', 'threads', 'fds', 'rss_kib', 'pss_kib', 'hwm_kib', 'writes'}
                and all(natural(v) for v in item.values()), 'resource fields')
        require(item['threads'] >= item['processes'] > 0 and item['fds'] > 0
                and item['hwm_kib'] >= item['rss_kib'] > 0 and item['pss_kib'] > 0, 'resource values')
    writes = loaded[-1]['writes'] - warm['writes']
    require(writes >= 0 and all(r['processes'] == warm['processes'] for r in loaded), 'process cohort')
    fields = dict(cpu_pct=round(100*cpu/wall, 2), cpu_us_per_bundle=round(cpu/1000/(COUNT*(ROUNDS-1)), 2),
                  ready_rss_kib=ready['rss_kib'], high_rss_kib=max(r['hwm_kib'] for r in observations),
                  ready_pss_kib=ready['pss_kib'], max_pss_kib=max(r['pss_kib'] for r in observations),
                  processes=warm['processes'], threads=max(r['threads'] for r in observations),
                  fds=max(r['fds'] for r in observations), write_bytes=writes)
    stats.update({prefix+'_'+k: v for k, v in fields.items()})


def summarize(row):
    """Check measured coverage before deriving efficiency, timing and pressure signals."""
    mode, tx, rx = row['case']
    profile = row['profile']
    rates = burst_rates(row['samples'])
    wall, sender, receiver = cpu_totals(row)
    require(wall > 0 and isfinite(row['load1']) and row['load1'] >= 0, 'load or interval')
    latencies = sorted(profile['latencies_ns'])
    require(len(latencies) == TIMED and all(natural(v) and v for v in latencies)
            and natural(profile['first_ns']) and profile['first_ns'] > 0
            and max(latencies) <= max(r[0] for r in row['samples']), 'latency coverage')
    link = profile['link_bytes']
    require(profile['boundary'] == boundary(mode) and len(link) == ROUNDS-1
            and all(natural(v) and v >= PAYLOAD for v in link), 'byte accounting')
    security = ('mutual TLS' if rx == 'Rust' else 'server TLS') if mode == 'tls' else 'delivery'
    require(profile['security'] == security and profile['verified'] == TIMED+1
            and profile['crc_checked'] == TIMED, 'security coverage')
    require(len(profile['loaded']) == ROUNDS-1, 'resource coverage')
    snapshots = [profile['ready'], profile['warm'], *profile['loaded']]
    require(all(len(group) == 2 for group in snapshots)
            and [r['processes'] for r in profile['warm']] == row['processes'], 'peer count')
    stats = dict(cla=mode, source=tx, sink=rx, mbps=round(median(rates), 3),
                 min_mbps=round(min(rates), 3), max_mbps=round(max(rates), 3),
                 first_ms=round(profile['first_ns']/1e6, 4),
                 p50_ms=round(median(latencies)/1e6, 4),
                 p95_ms=round(latencies[ceil(.95*TIMED)-1]/1e6, 4),
                 boundary=boundary(mode), link_bytes=sum(link),
                 useful_pct=round(100*PAYLOAD*len(link)/sum(link), 3),
                 security=security, delivered=profile['verified'], payload_crc=profile['crc_checked'],
                 load1=round(row['load1'], 3))
    node(stats, 'tx', [s[0] for s in snapshots], sender, wall)
    node(stats, 'rx', [s[1] for s in snapshots], receiver, wall)
    flags = []
    if sender >= .8*wall:
        flags.append('TX CPU')
    if receiver >= .8*wall:
        flags.append('RX CPU')
    if stats['useful_pct'] < 85:
        flags.append('overhead')
    if max(rates) >= 2*min(rates):
        flags.append('spread')
    if max(sender, receiver) < .25*wall:
        flags.append('low CPU')
    stats['signals'] = ', '.join(flags) or 'none'
    stats['license'] = 'Apache-2.0'
    return stats


def matrix(rows):
    """Require one passing observation per supported case, preserving the driver order."""
    expected = cases()
    require(len(expected) == 85 and len(rows) == len(expected), 'grid coverage')
    require([tuple(r['case']) for r in rows] == expected and all('error' not in r for r in rows),
            'unexpected case, duplicate, failure or order')
    return [summarize(row) for row in rows]


def main():
    """Write the machine-readable comparison and print a compact report by CLA."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('observations', type=Path)
    parser.add_argument('csv', type=Path)
    args = parser.parse_args()
    data = matrix([json.loads(line) for line in args.observations.read_text().splitlines()])
    with args.csv.open('x', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(data[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(data)
    print('| CLA | Pairs | Mbit/s | p95 ms | Useful % | CPU % TX / RX | Peak PSS MiB TX / RX |')
    print('| --- | ---: | ---: | ---: | ---: | ---: | ---: |')

    def mid(group, key):
        """Give each supported direction in the current group equal weight."""
        return median(r[key] for r in group)

    for mode in dict.fromkeys(r['cla'] for r in data):
        group = [r for r in data if r['cla'] == mode]

        print(f"| {mode} | {len(group)} | {mid(group, 'mbps'):.2f} | {mid(group, 'p95_ms'):.3f} | "
              f"{mid(group, 'useful_pct'):.2f} | {mid(group, 'tx_cpu_pct'):.1f} / {mid(group, 'rx_cpu_pct'):.1f} | "
              f"{mid(group, 'tx_max_pss_kib')/1024:.2f} / {mid(group, 'rx_max_pss_kib')/1024:.2f} |")


    print('\n## Deployment resources by role\n')
    print('| Implementation | Role | Pairs | Median CPU % | Ready PSS MiB | Peak PSS MiB | Max processes | Max threads | Max FDs | Max writes KiB |')
    print('| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |')
    for name in ('C', 'Rust', 'HDTN', 'ION'):
        for key, role in [('source', 'tx'), ('sink', 'rx')]:
            group = [r for r in data if r[key] == name]

            def high(field):
                """Size the resource envelope using the largest observed group total."""
                return max(r[role+'_'+field] for r in group)

            print(f"| {name} | {role.upper()} | {len(group)} | {mid(group, role+'_cpu_pct'):.1f} | "
                  f"{mid(group, role+'_ready_pss_kib')/1024:.2f} | {high('max_pss_kib')/1024:.2f} | "
                  f"{high('processes')} | {high('threads')} | {high('fds')} | {high('write_bytes')/1024:.1f} |")

    print('\n## Direction details\n')
    print('CPU and maximum sampled PSS give sender first and receiver second. '
          'Every row includes content and routing checks. See the CSV for complete counters.')
    group_name = None
    for r in data:
        if r['cla'] != group_name:
            group_name = r['cla']
            print(f"\n### {group_name} ({r['boundary']})\n")
            print('| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |')
            print('| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |')
        print(f"| {r['source']} → {r['sink']} | {r['mbps']:.2f} | {r['p50_ms']:.3f} / {r['p95_ms']:.3f} | "
              f"{r['useful_pct']:.2f} | {r['tx_cpu_pct']:.1f} / {r['rx_cpu_pct']:.1f} | "
              f"{r['tx_max_pss_kib']/1024:.2f} / {r['rx_max_pss_kib']/1024:.2f} | "
              f"{r['security']} | {r['signals']} |")


if __name__ == '__main__':
    main()
