# SPDX-License-Identifier: Apache-2.0
"""Audit normalized lane counters against independently observed orbital contacts."""
import csv
import json
from pathlib import Path
from statistics import median
import sys

from report_forward_queues import table, write_tables
from report_return import enumerate_layouts, require
from report_session_windows import validate_sessions

SWEEP = [('fifo', 4, 16, 3), ('priority', 4, 16, 3), ('priority', 1, 16, 1),
         ('priority', 2, 16, 1), ('fifo', 4, 4, 1), ('priority', 4, 4, 1)]


def verify(row, policy, width, window):
    """Check contact, timer, identity, transport direction and queue invariants."""
    validate_sessions(row, width, window)
    require(row['policy'] == policy and len(row['lanes']) == 4, 'policy evidence')
    for i, lane in enumerate(row['lanes']):
        hop, back = divmod(i, 2)
        direct, reverse = row['contacts'][hop], row['contacts'][hop+2]
        src, dst = 19+hop+back, 20+hop-back
        require((lane['src'], lane['dst'], lane['owner']) == (src, dst, row['nodes'][str(src)])
                and lane['owner'] in ('C', 'Rust'), 'native owner')
        count = direct['delivered'][back]+reverse['delivered'][1-back]
        payload = direct['udp_bytes'][back]+reverse['udp_bytes'][1-back]
        require(lane['ip_bytes'] == payload+28*count and sum(lane['packets']) == count
                and 1 <= lane['peak'] <= 256, 'link budget')
        require(lane['packets'] == ([0, 16, 32] if back else [16, 0, 32]), 'class totals')
        for n, total, worst, passed in zip(lane['packets'], lane['wait_us'], lane['worst_us'],
                                           lane['jumps'], strict=True):
            require(0 <= worst <= total <= n*worst and 0 <= passed <= n, 'class accounting')
        if policy == 'fifo':
            require(not any(lane['jumps']), 'FIFO inversion')
    if policy == 'priority' and width == 4 and window == 16:
        require(row['lanes'][2]['jumps'][2] > 0, 'missing priority exercise')


def chart(folder, groups):
    """Compare record positions, separating custody latency from wire delivery."""
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="660" '
           'viewBox="0 0 1080 660" font-family="DejaVu Sans, sans-serif">',
           '<title>Signed response time by record position on the orbital route</title>',
           '<rect width="1080" height="660" fill="#f6f8fb"/>']

    def label(x, y, text, size=16, color='#163248', bold=False, align='start'):
        """Draw a chart annotation in readable guest-independent units."""
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{700 if bold else 400}" text-anchor="{align}">{text}</text>')

    label(40, 47, 'Priority scheduling clears the early custody delays', 29, bold=True)
    label(40, 82, 'Signed response time by record  ·  4 LTP sessions  ·  16 outstanding offers  ·  six passes per policy', 17)
    series = [('FIFO', '#ae5121'), ('Priority', '#007a72')]
    for j, (name, color) in enumerate(series):
        label(760+125*j, 134, '■ '+name, 17, color, True)
    rows = [groups[name+' ×4', 16] for name, _ in series]
    times = [[median(ts)/1e6 for ts in zip(*(r['response_ns'] for r in run))] for run in rows]
    label(40, 134, 'Median elapsed time (ms)', 17, bold=True)
    top = max(600, 100*(1+int(max(map(max, times))//100)))
    scale = 340/top
    for tick in range(0, top+1, 100):
        y = 521-tick*scale
        svg.append(f'<path d="M87 {y}h948" stroke="#ced8df"/>')
        label(74, y+5, str(tick), 15, align='end')
    for i in range(16):
        x = 119+59*i
        label(x, 548, i+1, 16, align='middle')
        for j, (_, color) in enumerate(series):
            t = times[j][i]
            height = t*scale
            left = x-20+21*j
            svg.append(f'<rect x="{left}" y="{521-height}" width="19" height="{height}" rx="3" fill="{color}"/>')
            if t > 200:
                label(left+10, 511-height, round(t), 15, color, True, 'middle')
    label(555, 582, 'Record in burst', 16, bold=True, align='middle')
    label(40, 623, 'Measured from the destination frame check through durable processing, signed return and source release.', 16)
    (folder/'alma-priority.svg').write_text('\n'.join(svg+['</svg>', '']))


def report(folder):
    """Use the prior seven-metric definitions and export each physical lane."""
    groups = {}
    for policy, width, window, rounds in SWEEP:
        rows = json.loads((folder/f'alma-priority-{policy}{width}w{window}.json').read_text())
        require([(r['round'], r['layout']) for r in rows] ==
                list(enumerate_layouts())[:2*rounds], 'run order')
        for row in rows:
            verify(row, policy, width, window)
        label = ('FIFO' if policy == 'fifo' else 'Priority')+' ×'+str(width)
        groups[label, window] = rows
    chart(folder, groups)
    write_tables(folder, groups, 'alma-priority', 'policy_sessions')
    with (folder/'alma-priority-lanes.csv').open('w', newline='') as stream:
        out = csv.writer(stream, lineterminator='\n')
        out.writerow(('policy tx_sessions window round layout src dst owner peak lane_ip_bytes '
                      'class packets jumps sum_wait_us worst_wait_us').split())
        for rows in groups.values():
            for row in rows:
                for lane in row['lanes']:
                    for i, kind in enumerate(('data', 'custody', 'control')):
                        out.writerow([row[k] for k in ('policy', 'tx_sessions', 'window', 'round', 'layout')]
                                     + [lane[k] for k in ('src', 'dst', 'owner', 'peak', 'ip_bytes')]
                                     + [kind]+[lane[k][i] for k in ('packets', 'jumps', 'wait_us', 'worst_us')])
    print('| Policy / window | Control advances | Control mean ms | Control worst ms | '
          'First reverse send ms | Signed release s |')
    print('|---|---:|---:|---:|---:|---:|')
    for (label, window), rows in groups.items():
        lanes = [r['lanes'][2] for r in rows]
        count = sum(l['packets'][2] for l in lanes)
        jumps = sum(l['jumps'][2] for l in lanes)
        mean = sum(l['wait_us'][2] for l in lanes)/1000/count
        worst = max(l['worst_us'][2] for l in lanes)/1000
        first = median(r['queues']['return']['21']['send_ns'][0] for r in rows)/1e6
        release = median(r['exchange_ns'] for r in rows)/1e9
        print(f'| {label} / {window} | {jumps} of {count} | {mean:.2f} | {worst:.2f} | '
              f'{first:.2f} | {release:.3f} |')
    print('\n### Seven-metric comparison\n')
    table(groups, 'policy × sessions')


if __name__ == '__main__':
    report(Path(sys.argv[1]))
