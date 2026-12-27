# SPDX-License-Identifier: Apache-2.0
"""Audit both orbital window sizes and export cumulative source-to-node rates."""
import csv
import json
import math
from pathlib import Path
from statistics import median
import sys

from report_orbit import enumerate_layouts
from test_ion import require
from test_mixed_cla import LINKS, NODES, layout

BITS = 16*4096*8
LABELS = dict(v4='TCPCLv4', tls='TCPCLv4 TLS', stcp='STCP', udp='BP/UDP',
              tcp='TCPCLv3', epp='BP/EPP', ltp='LTP/UDP', ltpepp='LTP/EPP')


def validate(r, window):
    """Fail closed on changes to the route, timers, process labels or custody outcomes."""
    expected = layout(r['layout'])
    expected[10] = expected[50] = 'Rust'
    require(r['nodes'] == {str(k): v for k, v in expected.items()} and
            r['window'] == window and r['license'] == 'Apache-2.0', 'configuration')
    require(r['domain'] == 'container_t' and all(r[k] is True for k in
            ('restart_confined', 'denied_other_label', 'fips', 'enforcing')), 'SELinux')
    require(r['nodes'].keys() == r['confined'].keys() == r['cpu_s'].keys(), 'missing node')
    for n, (forward, reverse) in r['confined'].items():
        minimum = 5 if expected[int(n)] == 'ION' else 1
        require(forward >= minimum and (reverse == 0 if n in ('10', '50') else reverse >= minimum),
                'directional cohort')
    require(sum(map(sum, r['confined'].values())) == r['ready']['processes'], 'cohort total')
    require(all(0 < r['ready'][key] <= r['peak'][key] for key in
                ('processes', 'threads', 'fds', 'pss_kib', 'rss_kib', 'writes')), 'resources')
    require(min(r['cpu_s'].values()) >= 0 and math.isclose(
        sum(r['cpu_s'].values())*1e11/r['exchange_ns'], r['cpu_pct']), 'CPU')
    require(r['timer_ms'] == 1000 and 999000000 <= r['retry_ns'] <=
            r['recovery_ns']-r['exchange_ns'], 'retry deadline')
    require(r['delivered'] == r['reopened'] == 16 and r['size'] == 4096 and
            r['source_pending'] == 0 and r['cteb_checks'] == r['bib_checks'] == 240
            and r['tamper_rejected'] == ['BCB', 'CCS'] and r['exact_retry'] is True
            and r['ccs_bytes'] > 0 and min(r['accept_ns'], r['publish_ns']) > 0, 'custody')
    require(r['ion'] == r['return_ion'] == {str(n): dict(rcv=16, xmt=16, fwd=16)
            for n in (13, 15, 16)} and r['refusals'] == dict.fromkeys(('13', '15', '16'), 32), 'ION')
    require(r['hdtn'] == dict(m_ingressBundleCount=16, totalBundlesSentAndAcked=16) and
            r['return_hdtn'] == dict(m_ingressBundleCount=16, totalBundlesAcked=16), 'HDTN')
    require([x['hop'] for x in r['contacts']] == [[19, 20], [20, 21], [20, 19], [21, 20]],
            'contact plan')
    for i, c in enumerate(r['contacts']):
        require(min(c['delivered']) > 0 and min(c['udp_bytes']) > 0 and
                (i >= 2 or c['outage'][0] > 0) and 100 <= c['min_km'] < c['max_km']
                and 0 < c['first_visible_packet_s'] <= c['last_s'], 'visibility')
    require(len(r['latency_ns']) == len(r['release_ns']) == len(r['response_ns']) == 16 and
            all(0 < a < b <= r['exchange_ns'] and 0 < c < b for a, b, c in
                zip(r['latency_ns'], r['release_ns'], r['response_ns'])), 'timing')
    previous = [0]*16
    require(len(r['links']) == 19, 'hop count')
    for a, b, link in zip(NODES, NODES[1:], r['links']):
        require((link['src'], link['dst'], link['cla']) == (a, b, LINKS[a]), 'path')
        times = link['arrival_ns']
        require(len(times) == 16 and times == sorted(times) and 0 < times[-1] <= r['exchange_ns']
                and link['hop_ns'] == [t-p for t, p in zip(times, previous)]
                and min(link['hop_ns']) >= 0, 'arrival order')
        require(math.isclose(link['prefix_kbps'], BITS*1e6/times[-1]), 'cumulative rate')
        data, back = totals(link)
        require(link['tx_ip'] >= BITS//8 and link['ccs_tx_ip'] >= r['ccs_bytes']
                and min(link['rx_ip'], link['ccs_rx_ip']) >= 0 and
                math.isclose(link['efficiency'], BITS/8/data) and
                math.isclose(link['duplex_efficiency'], BITS/8/(data+back)), 'route accounting')
        previous = times


def totals(link):
    """Count each IP transmission once, including CLA protocol feedback in both directions."""
    return link['tx_ip']+link['rx_ip'], link['ccs_tx_ip']+link['ccs_rx_ip']


def p95(values):
    """Return nearest-rank p95 without interpolating the small sample."""
    return sorted(values)[math.ceil(.95*len(values))-1]


def export(folder, sizes):
    """Require every trial and preserve each pass, window and ordered hop."""
    groups = {}
    for size in sizes:
        rows = json.loads((folder/f'alma-return-{size}.json').read_text())
        require([(r['round'], r['layout']) for r in rows] == list(enumerate_layouts()), 'trials')
        for r in rows:
            validate(r, size)
        groups[size] = rows
    with (folder/'alma-return-links.csv').open('w', newline='') as stream:
        out = csv.writer(stream, lineterminator='\n')
        out.writerow(('window round layout hops source through_node last_link sender receiver '
                      'cumulative_kbps change_from_prior_pct first_ms last_ms step_median_ms '
                      'step_p95_ms data_ip_bytes ccs_ip_bytes duplex_efficiency_pct').split())
        for size, rows in groups.items():
            for row in rows:
                prior = None
                for i, link in enumerate(row['links'], 1):
                    a, b = link['src'], link['dst']
                    speed = link['prefix_kbps']
                    change = '' if prior is None else f'{100*(speed/prior-1):.4f}'
                    times = link['arrival_ns']
                    out.writerow([size, row['round'], row['layout'], i, 10, b, LABELS[link['cla']],
                                  row['nodes'][str(a)], row['nodes'][str(b)], f'{speed:.4f}', change,
                                  f'{times[0]/1e6:.4f}', f'{times[-1]/1e6:.4f}',
                                  f"{median(link['hop_ns'])/1e6:.4f}", f"{p95(link['hop_ns'])/1e6:.4f}",
                                  *totals(link), f"{100*link['duplex_efficiency']:.3f}"])
                    prior = speed
    return groups


def summary(groups):
    """Show rates through the same path with and without an intermediate window barrier."""
    lines = []
    for i, (src, dst) in enumerate(zip(NODES, NODES[1:])):
        links = [row['links'][i] for row in groups[16]]
        rates = [median(row['links'][i]['prefix_kbps'] for row in groups[w]) for w in (4, 16)]
        first = median(link['arrival_ns'][0] for link in links)
        last = median(link['arrival_ns'][-1] for link in links)
        lines.append(f'| {i+1} | {src} → {dst} | {LABELS[LINKS[src]]} | {rates[0]:,.2f} | '
                     f'{rates[1]:,.2f} | {first/1e6:,.3f} | {last/1e6:,.3f} |')
    return '\n'.join(lines)


def figure(groups, output):
    """Plot median rates on one logarithmic axis and magnify the constrained section."""
    series = {w: [median(row['links'][i]['prefix_kbps'] for row in rows) for i in range(19)]
              for w, rows in groups.items()}
    colors = {4: '#ab470b', 16: '#006c72'}
    xml = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="660" viewBox="0 0 1080 660">',
           '<title>Source goodput through each node on the lunar route</title>',
           '<desc>Median across six passes per window. Large drop at node 19 before the moving links.</desc>',
           '<rect width="1080" height="660" fill="#fafafa"/>',
           '<g font-family="Arial, sans-serif" fill="#1e3447">']

    def label(x, y, text, size=15, anchor='start', color='#1e3447', weight=400):
        """Use only fixed captions and numeric values in SVG text."""
        xml.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{weight}" text-anchor="{anchor}">{text}</text>')

    label(45, 42, 'Goodput from node 10 through each receiver', 26, weight=700)
    label(45, 70, '16 × 4 KiB per pass   /   six passes per window   /   median application kbit/s', 16)
    for w, x in [(16, 750), (4, 905)]:
        label(x, 43, f'{w} in flight', 18, color=colors[w], weight=700)
    for start, top, bottom, ticks in [(0, 125, 318, [100, 300, 1000, 3000, 10000]),
                                      (8, 425, 575, [100, 110, 120, 130])]:
        def pos(index):
            """Map hop ordinal to column center."""
            return 115+(index-start)*875/(18-start)

        def height(rate):
            """Use a linear lower panel and a log upper panel."""
            return bottom-(bottom-top)*((rate-100)/30 if start else math.log10(rate/100)/2)

        label(45, top-17, 'Detail from node 19 onward · linear scale' if start else
              'Complete route · logarithmic scale', 16, weight=700)
        left, right = pos(8), pos(10)
        xml.append(f'<rect x="{left}" width="{right-left}" y="{top}" height="{bottom-top}" fill="#dceaf0"/>')
        for tick in ticks:
            y = height(tick)
            xml.append(f'<path d="M105 {y}H1000" stroke="#cdd7db"/>')
            label(92, y+5, f'{tick:,}', 14, 'end')
        for i in range(start, 19):
            label(pos(i), bottom+24, str(NODES[i+1]), 14, 'middle')
        for w in (4, 16):
            points = [(pos(i), height(series[w][i])) for i in range(start, 19)]
            coords = ' '.join(f'{x:.2f},{y:.2f}' for x, y in points)
            xml.append(f'<polyline points="{coords}" fill="none" stroke="{colors[w]}" stroke-width="3"/>')
            for x, y in points:
                xml.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="{colors[w]}"/>')
            if start:
                label(1005, round(points[-1][1])+5, f'{series[w][-1]:.1f}', 15, color=colors[w], weight=700)
    label(545, 365, 'Receiver node ID', 15, 'middle')
    label(545, 625, 'Receiver node ID   /   shaded region spans the two moving LTP links', 15, 'middle')
    output.write_text('\n'.join(xml+['</g></svg>'])+'\n')


if __name__ == '__main__':
    directory = Path(sys.argv[1])
    data = export(directory, (4, 16))
    figure(data, directory/'alma-return.svg')
    print(summary(data))
