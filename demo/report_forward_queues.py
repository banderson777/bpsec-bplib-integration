# SPDX-License-Identifier: Apache-2.0
"""Audit the bounded LTP orbital sweep and export link and worker observations."""
import csv
import json
from pathlib import Path
from statistics import median
import sys

from report_return import BITS, LABELS, NODES, enumerate_layouts, p95, require, totals, validate

# Forward slots, source custody window, alternating pairs of layouts.
RUNS = [(0, 16, 1), (2, 16, 1), (16, 16, 3), (16, 4, 3)]


def check(row, slots, window):
    """Require the same security and route evidence plus every enabled worker."""
    validate(row, window)
    require(row['forward_slots'] == slots and ('queues' in row) == bool(slots), 'slots')
    if not slots:
        return
    queues = row['queues']
    require(set(queues) == {'data', 'return'}, 'directions')
    for direction, first in [('data', 19), ('return', 20)]:
        group = queues[direction]
        require(set(group) == set(map(str, range(first, first+4))), 'worker set')
        for q in group.values():
            require(1 <= q['peak'] <= slots and 0 <= q['stalls'] <= 16-slots, 'bound')
            require(len(q['wait_ns']) == len(q['send_ns']) == 16 and
                    min(q['wait_ns']) >= 0 and min(q['send_ns']) > 0, 'worker times')


def export(folder):
    """Keep pass and implementation identities when reducing timestamps."""
    groups = {}
    for slots, window, rounds in RUNS:
        rows = json.loads((folder/f'alma-forward-q{slots}w{window}.json').read_text())
        require([(r['round'], r['layout']) for r in rows] ==
                list(enumerate_layouts())[:2*rounds], 'replicates')
        for r in rows:
            check(r, slots, window)
        groups[slots, window] = rows

    write_tables(folder, groups, 'alma-forward', 'slots')
    return groups


def write_tables(folder, groups, stem, key):
    """Export adjacent timings and FIFO pressure for either sweep."""
    with (folder/f'{stem}-links.csv').open('w', newline='') as links, (
            folder/f'{stem}-workers.csv').open('w', newline='') as workers:
        link = csv.writer(links, lineterminator='\n')
        worker = csv.writer(workers, lineterminator='\n')
        keys = [key, 'window', 'round', 'layout']
        link.writerow(keys + ('hop src dst cla sender receiver cumulative_kbps step_change_pct '
                              'last_ms step_p50_ms step_p95_ms data_ip ccs_ip duplex_pct').split())
        worker.writerow(keys + ('direction node implementation peak stalls wait_p50_ms '
                                'wait_p95_ms send_p50_ms send_p95_ms').split())
        for (slots, window), rows in groups.items():
            for r in rows:
                prefix = [slots, window, r['round'], r['layout']]
                last = None
                for i, item in enumerate(r['links'], 1):
                    src, dst = item['src'], item['dst']
                    speed = item['prefix_kbps']
                    link.writerow(prefix + [i, src, dst, LABELS[item['cla']], r['nodes'][str(src)],
                                  r['nodes'][str(dst)], f'{speed:.4f}',
                                  '' if last is None else f'{100*(speed/last-1):.4f}',
                                  f"{item['arrival_ns'][-1]/1e6:.4f}", *times(item['hop_ns']),
                                  *totals(item), f"{100*item['duplex_efficiency']:.3f}"])
                    last = speed
                for direction, group in r.get('queues', {}).items():
                    for node, q in group.items():
                        worker.writerow(prefix + [direction, node, r['nodes'][node], q['peak'],
                                        q['stalls'], *times(q['wait_ns']), *times(q['send_ns'])])


def times(samples):
    """Use milliseconds and nearest-rank p95."""
    return [f'{f(samples)/1e6:.4f}' for f in (median, p95)]


def table(groups, key='slots'):
    """Aggregate per pass for resource consumption and per record for latency."""
    def line(name, measure):
        """Apply a formatter to each sweep configuration."""
        print('|', name, '|', ' | '.join(str(measure(rows)) for rows in groups.values()), '|')

    def typical(name, measure):
        """Weight each pass equally."""
        line(name, lambda rows: f'{median(map(measure, rows)):,.2f}')

    def latency(name, samples):
        """Pool all records for each configuration."""
        line(name, lambda rows: ' / '.join(f'{float(x):,.2f}' for x in
                                           times([v for r in rows for v in samples(r)])))

    def header(label):
        """Identify both independent capacity limits."""
        print('|', label, '|', ' | '.join(f'{s} / {w}' for s, w in groups), '|')
        print('|---|' + '---:|'*len(groups))

    header(f'Measure by {key} / window')
    line('Passes', len)
    typical('Node 19 last receive, ms', lambda r: r['links'][8]['arrival_ns'][-1]/1e6)
    typical('Node 50 last arrival, ms', lambda r: r['links'][-1]['arrival_ns'][-1]/1e6)
    typical('Verified release, kbit/s', lambda r: BITS*1e6/r['exchange_ns'])
    typical('Including restart, kbit/s', lambda r: BITS*1e6/r['recovery_ns'])
    typical('All nodes, CPU ms', lambda r: 1000*sum(r['cpu_s'].values()))
    typical('All nodes, % of one core', lambda r: r['cpu_pct'])
    for impl in ('C', 'Rust', 'ION', 'HDTN'):
        typical(impl+' CPU ms', lambda r: 1000*sum(v for k, v in r['cpu_s'].items()
                                                   if r['nodes'][k] == impl))
    for label, key in [('Destination read', 'latency'), ('Verified release', 'release'),
                       ('Signed response', 'response')]:
        latency(label+' p50 / p95, ms', lambda r: r[key+'_ns'])
    for node in (19, 20, 21):
        latency(f'Step into {node} p50 / p95, ms', lambda r: r['links'][node-11]['hop_ns'])
    line('Ready PSS, KiB', lambda rows: f"{median(r['ready']['pss_kib'] for r in rows):,.0f}")
    for label, key in [('PSS, KiB', 'pss_kib'), ('RSS, KiB', 'rss_kib'), ('threads', 'threads'),
                       ('file descriptors', 'fds'), ('bytes written', 'writes')]:
        line('Max '+label, lambda rows: f"{max(r['peak'][key] for r in rows):,}")

    print('\n### FIFO pressure by direction and node\n')
    header('Peak / total stalls / median wait ms')
    for direction, first in [('data', 19), ('return', 20)]:
        for node in range(first, first+4):
            def pressure(rows):
                """Summarize the actual accepted frames and waits for credit."""
                if not rows[0]['forward_slots']:
                    return '—'
                qs = [r['queues'][direction][str(node)] for r in rows]
                peak = max(q['peak'] for q in qs)
                stalls = sum(q['stalls'] for q in qs)
                wait = median(t for q in qs for t in q['wait_ns'])/1e6
                return f'{peak} / {stalls} / {wait:,.3f}'
            line(f'{direction.title()} {node}', pressure)

    print('\n### Route progress in kbit/s\n')
    header('Hop · destination · last CLA')
    for i, node in enumerate(NODES[1:]):
        cla = next(iter(groups.values()))[0]['links'][i]['cla']
        typical(f'{i+1} · {node} · {LABELS[cla]}', lambda r: r['links'][i]['prefix_kbps'])

    print('\n### Useful byte-hop efficiency in percent\n')
    header('Forward and return IPv4 traffic')
    for cla in [*LABELS, None]:
        def efficiency(rows):
            """Weight byte transfers by their IPv4 traffic."""
            items = [l for r in rows for l in r['links'] if not cla or l['cla'] == cla]
            return f'{100*BITS/8*len(items)/sum(sum(totals(l)) for l in items):.2f}'
        line(LABELS.get(cla, 'All links'), efficiency)


def chart(folder, groups):
    """Compare elapsed burst completion times with the same 16-record window."""
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="660" '
           'viewBox="0 0 1080 660" font-family="DejaVu Sans, sans-serif">',
           '<title>Elapsed time until all 16 records reach each checkpoint</title>',
           '<rect width="1080" height="660" fill="#f6f8fb"/>']

    def label(x, y, text, size=16, fill='#183249', bold=False, align='start'):
        """Place a single line of chart text."""
        weight = 700 if bold else 400
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" '
                   f'font-weight="{weight}" text-anchor="{align}">{text}</text>')

    label(40, 44, 'Receiving ahead of a slow orbital link', 30, bold=True)
    label(40, 76, 'Median seconds to complete a 64 KiB burst  ·  16 outstanding records  ·  lower is faster', 18)
    series = [(0, '#586d83', 'Serial'), (2, '#a65513', '2 slots'), (16, '#007a74', '16 slots')]
    for j, (slots, color, name) in enumerate(series):
        label(202+240*j, 117, f'●  {name}  (n = {len(groups[slots, 16])})', 17, color, True)
    points = [('Node 19', 8), ('Node 20', 9), ('Node 21', 10), ('Node 50', 18), ('Custody release', None)]
    data = [[median((r['exchange_ns'] if i is None else r['links'][i]['arrival_ns'][-1])/1e9
                    for r in groups[slots, 16]) for slots, _, _ in series] for _, i in points]
    limit = max(5, int(max(map(max, data)))+1)
    scale = 770/limit
    for s in range(limit+1):
        x = 196+s*scale
        svg.append(f'<path d="M{x} 140v435" stroke="#c9d6e3"/>')
        label(x, 598, f'{s} s', 15, align='middle')
    for i, ((name, _), values) in enumerate(zip(points, data)):
        top = 148+i*88
        label(40, top+38, name, 17, bold=True)
        for j, (elapsed, (_, color, _)) in enumerate(zip(values, series)):
            y = top+j*23
            width = scale*elapsed
            svg.append(f'<rect x="196" y="{y}" width="{width}" height="17" rx="3" fill="{color}"/>')
            label(204+width, y+14, f'{elapsed:.3f}', 15, color, True)
    label(40, 635, 'From first handoff after restart. Nodes 19 → 20 → 21 traverse two modeled 256 kbit/s links.', 17)
    (folder/'alma-forward.svg').write_text('\n'.join(svg+['</svg>', '']))


if __name__ == '__main__':
    directory = Path(sys.argv[1])
    runs = export(directory)
    chart(directory, runs)
    table(runs)
