# SPDX-License-Identifier: Apache-2.0
"""Validate the mixed orbital evidence and write one row per measured hop."""
import csv
import json
import math
from pathlib import Path
import statistics
import sys

from test_ion import require
from test_mixed_cla import LINKS, NODES, layout


def route(row, count):
    """Cross-check every native counter and both independently obstructed contacts."""
    hdtn = row.get('hdtn', row.get('hdtn_counts'))
    ion = row.get('ion', row.get('ion_counts'))
    require(hdtn == dict(m_ingressBundleCount=count, totalBundlesSentAndAcked=count), 'HDTN count')
    require(ion == {str(i): dict(rcv=count, xmt=count, fwd=count) for i in (13, 15, 16)}, 'ION count')
    require(row['delivered'] == count and row['license'] == 'Apache-2.0', 'batch')
    for i, link in enumerate(row['contacts']):
        require(link['hop'] == [19+i, 20+i] and link['outage'][0] > 0 and min(link['delivered']) > 0
                and 100 <= link['min_km'] < link['max_km'] and 0 < link['first_visible_packet_s']
                < link['last_s'], 'contact')
    require(len(row['contacts']) == 2, 'contact count')


def validate(native, rows):
    """Reject missing trials, early retries, mismatched integrity evidence or invalid meters."""
    require(native['nodes'] == 20 and native['links'] == 19 and native['delivered'] == 48, 'baseline')
    require([(r['source'], r['profile']) for r in native['passes']] ==
            [(s, m) for m in ('bcb', 'bib') for s in ('C', 'Rust')], 'baseline coverage')
    for r in native['passes']:
        route(r, 12)
        require(r['sizes'] == [32, 256, 1024, 8192]*3 and r['destination'] == layout(r['source'])[50]
                and r['nodes'] == [dict(node=n, implementation=layout(r['source'])[n],
                                        outduct=LINKS.get(n)) for n in NODES], 'native route')
    require([(r['round'], r['layout']) for r in rows] ==
            list(enumerate_layouts()), 'layout coverage')
    for r in rows:
        route(r, 16)
        expected = layout(r['layout'])
        expected[10] = expected[50] = 'Rust'
        require(r['nodes'] == {str(k): v for k, v in expected.items()}, 'assignment')
        require(r['size'] == 4096 and r['source_pending'] == 0 and r['reopened'] == 16
                and r['cteb_checks'] == 240 and r['refusals'] == dict.fromkeys(('13', '15', '16'), 32)
                and r['tamper_rejected'] == ['BCB', 'CCS'] and r['exact_retry'] is True, 'custody')
        require(r['timer_ms'] == 1000 and 999000000 <= r['retry_ns'] <=
                r['recovery_ns']-r['exchange_ns'], 'retry deadline')
        require(0 < r['accept_ns']+r['publish_ns'] < r['exchange_ns'] and r['ccs_ip'] > 16*28,
                'durability')
        require(len(r['latency_ns']) == len(r['release_ns']) == 16 and
                all(0 < a <= b <= r['exchange_ns'] for a, b in zip(r['latency_ns'], r['release_ns'])),
                'delivery timing')
        require(r['nodes'].keys() == r['cpu_s'].keys() and min(r['cpu_s'].values()) >= 0 and
                math.isclose(sum(r['cpu_s'].values())*1e11/r['exchange_ns'], r['cpu_pct']), 'CPU')
        require(all(0 < r['ready'][k] <= r['peak'][k] for k in
                    ('rss_kib', 'pss_kib', 'threads', 'fds', 'processes', 'writes')), 'resources')
        previous = 0
        for src, dst, hop in zip(NODES[:-1], NODES[1:], r['links'], strict=True):
            require((hop['src'], hop['dst'], hop['cla']) == (src, dst, LINKS[src]), 'link')
            require(hop['step_ns'] == hop['first_4k_ns']-previous and hop['step_ns'] >= 0, 'timing')
            previous = hop['first_4k_ns']
            require(hop['tx_ip'] >= 65536 and hop['rx_ip'] >= 0 and hop['payload'] >= 65536 and
                    math.isclose(hop['efficiency'], 65536/(hop['tx_ip']+hop['rx_ip'])), 'IP bytes')


def enumerate_layouts():
    """Give each alternating language assignment three fresh runs."""
    for i, label in enumerate(('C', 'Rust', 'Rust', 'C', 'C', 'Rust')):
        yield i//2+1, label


def report(folder):
    """Write validated per-hop CSV and print per-pass end-to-end results."""
    rows = json.loads((folder/'alma-orbit-custody.json').read_text())
    validate(json.loads((folder/'alma-orbit-native.json').read_text()), rows)
    with (folder/'alma-orbit-links.csv').open('w', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow('round layout src dst sender receiver cla tx_ip_bytes reverse_ip_bytes '
                        'efficiency_pct first_4k_ms step_ms'.split())
        for r in rows:
            for h in r['links']:
                writer.writerow([r['round'], r['layout'], h['src'], h['dst'], r['nodes'][str(h['src'])],
                                 r['nodes'][str(h['dst'])], h['cla'], h['tx_ip'], h['rx_ip'],
                                 f"{100*h['efficiency']:.3f}", f"{h['first_4k_ns']/1e6:.4f}",
                                 f"{h['step_ns']/1e6:.4f}"])
            print(f"| {r['round']} | {r['layout']} | {r['exchange_ns']/1e9:.3f} | "
                  f"{65536*8e6/r['exchange_ns']:.2f} | {65536*8e6/r['recovery_ns']:.2f} | "
                  f"{statistics.median(r['latency_ns'])/1e6:.2f} | {max(r['release_ns'])/1e6:.2f} | "
                  f"{r['cpu_pct']:.2f} | {r['ready']['pss_kib']} / {r['peak']['pss_kib']} |")


if __name__ == '__main__':
    report(Path(sys.argv[1]))
