# SPDX-License-Identifier: Apache-2.0
"""Validate and summarize the uncapped two-endpoint and native relay trials."""
import csv
import json
from pathlib import Path
import sys

from report_relay_metrics import summarize
from stream_cla import plan
from test_ion import require

LABELS = dict(udp='BP/UDP', stcp='STCP', v4='TCPCLv4', tls='TCPCLv4 TLS',
              epp='BP/EPP', ltp='LTP/UDP', ltpepp='LTP/EPP')
EXTRA = {'HDTN': 'udp stcp tcp v4 ltp tls ipc encap ltpencap',
         'ION': 'udp stcp tcp epp spp file dgr bibe'}
LONG = [('C', 'C', 'stcp', 1, 16384), ('Rust', 'Rust', 'stcp', 1, 16384),
        ('Rust', 'Rust', 'ltp', 4, 16384)]
KEYS = ('src', 'dst', 'cla', 'width', 'size')


def spec(row):
    """Identify the adapter pair, window and application payload."""
    return tuple(row[key] for key in KEYS)


def metrics(row, seconds):
    """Use completed records in full one-second bins and count the tail separately."""
    count = row['records']
    bins = row['bins']
    ns = row['elapsed_ns']
    require(row['seconds'] == seconds and seconds*1e9 <= ns < (seconds+5)*1e9 and
            len(bins) == seconds and all(type(n) is int and n >= 0 for n in bins) and
            count > 0 and count % 4 == 0 and 0 <= count-sum(bins) <= 12, 'coverage')
    payload = row['size']*count
    require(row['forward'] >= payload and row['reverse'] >= 0 and
            0 < row['ready_kib'] <= row['peak_kib'] and row['cpu_us'] > 0 and
            0 <= row['p50_us'] <= row['p95_us'] <= 100001 and
            0 <= row['repeats'] <= 2*count, 'resource counters')
    rates = [n*row['size']*8/1e6 for n in bins]
    return dict(zip(KEYS, spec(row)), seconds=seconds, records=count,
                payload_mbps=round(payload*8000/ns, 3), min_mbps=round(min(rates), 3),
                max_mbps=round(max(rates), 3), gigabit_bins=sum(v >= 1000 for v in rates),
                forward_ip_mbps=round(row['forward']*8000/ns, 3),
                reverse_ip_mbps=round(row['reverse']*8000/ns, 3),
                useful_pct=round(100*payload/(row['forward']+row['reverse']), 3),
                p50_us=row['p50_us'], p95_us=row['p95_us'], cpu_pct=round(row['cpu_us']*1e5/ns, 2),
                ready_kib=row['ready_kib'], peak_kib=row['peak_kib'],
                checkpoint_repeats=row['repeats'] if row['width'] > 1 else '',
                load1=row['load1'])


def records(path):
    """Read the exported records with no reliance on trial order."""
    return [json.loads(line) for line in path.read_text().splitlines()]


def write(path, rows):
    """Preserve rates, quantiles and CPU figures for every individual combination."""
    with path.open('w', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def chart(folder, rows):
    """Plot self-pair five-second averages and mark the gigabit threshold."""
    from math import log10
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="660" '
           'viewBox="0 0 1080 660" font-family="DejaVu Sans, sans-serif">',
           '<title>Uncapped loopback payload rates by adapter and size</title>',
           '<rect width="1080" height="660" fill="#f8fafc"/>']

    def label(x, y, text, size=16, color='#163248', strong=False, align='start'):
        """Draw a plain label with consistent alignment."""
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{700 if strong else 400}" text-anchor="{align}">{text}</text>')

    def position(speed):
        """Use a logarithmic scale to show a wide range of rates."""
        return 205+175*log10(speed/50)

    label(32, 42, 'Uncapped two-node goodput on AlmaLinux', 29, strong=True)
    label(32, 75, 'Five-second average in Mbit/s   ·   logarithmic scale   ·   same-implementation pairs', 18)
    label(32, 111, 'Payload', 16, strong=True)
    series = [('C', 4096, '#345585'), ('C', 16384, '#345585'),
              ('Rust', 4096, '#b04e15'), ('Rust', 16384, '#b04e15')]
    for j, (impl, size, color) in enumerate(series):
        label(194+148*j, 111, ('○' if size == 4096 else '●')+f' {impl} {size//1024} KiB', 16, color, True)
    label(936, 111, 'C', 16, strong=True, align='middle')
    label(1013, 111, 'Rust', 16, strong=True, align='middle')
    label(975, 132, '16 KiB', 14, align='middle')
    for tick in (50, 100, 300, 1000, 3000, 10000, 30000, 100000):
        x = position(tick)
        color = '#007a68' if tick == 1000 else '#cbd5df'
        svg.append(f'<path d="M{x} 140v416" stroke="{color}" stroke-width="{2 if tick==1000 else 1}"/>')
        label(x, 581, f'{tick:,}', 14, '#007a68' if tick == 1000 else '#32485f', True, 'middle')
    by_case = {spec(r): r['payload_mbps'] for r in rows}
    for i, (cla, width) in enumerate([('udp', 1), ('stcp', 1), ('epp', 1), ('ltp', 1),
                                      ('ltp', 4), ('ltpepp', 1), ('ltpepp', 4), ('v4', 1), ('tls', 1)]):
        y = 161+i*46
        name = LABELS[cla] + (f' ×{width}' if cla.startswith('ltp') else '')
        label(32, y+6, name, 16, strong=True)
        for j, impl in enumerate(('C', 'Rust')):
            color = series[2*j][2]
            x = 936+j*77
            if (impl, impl, cla, width, 4096) not in by_case:
                label(x, y+5, '—', 16, align='middle')
                continue
            a, b = [by_case[impl, impl, cla, width, n] for n in (4096, 16384)]
            cy = y-7+j*14
            svg.append(f'<path d="M{position(a)} {cy}H{position(b)}" stroke="{color}" stroke-width="2"/>')
            for pos, fill in [(a, 'white'), (b, color)]:
                svg.append(f'<circle cx="{position(pos)}" cy="{cy}" r="4" stroke="{color}" '
                           f'stroke-width="2" fill="{fill}"/>')
            label(x, y+5, f'{b:,.0f}', 15, color, True, 'middle')
    label(32, 619, 'Green line = 1 Gbit/s of useful payload.  ×1 and ×4 give the maximum LTP sessions per outduct.', 16)
    label(32, 644, 'Virtual loopback, pre-encoded frames, 512-byte TCPCL segments. Physical NIC capacity was not measured.', 15)
    (folder/'alma-uncapped.svg').write_text('\n'.join(svg+['</svg>', '']))


def report(folder):
    """Require the full matrix of supported C and Rust pairs and external self-pairs."""
    data = records(folder/'alma-uncapped-streams.jsonl')
    require(sorted(map(spec, data)) == sorted(plan()), 'missing or duplicate stream')
    rows = [metrics(r, 5) for r in data]
    longer = records(folder/'alma-uncapped-long.jsonl')
    require(sorted(map(spec, longer)) == sorted(LONG), 'long trials')
    sustained = [metrics(r, 30) for r in longer]
    extra = records(folder/'alma-uncapped-wide.jsonl')
    wide = [metrics(r, 5) for r in extra]
    require(sorted(map(spec, wide)) == sorted(spec(r) for r in rows if
            r['src'] == r['dst'] and r['cla'] in ('v4', 'tls')), 'large segment sweep')
    for items, segment in [(rows+sustained, 512), (wide, 17000)]:
        for item in items:
            item['segment_mru'] = segment if item['cla'] in ('v4', 'tls') else ''
    chart(folder, rows)
    write(folder/'alma-uncapped-streams.csv', rows+sustained+wide)
    print('| Profile | Sessions | C → C | C → Rust | Rust → C | Rust → Rust |')
    print('|---|---:|---:|---:|---:|---:|')
    by_case = {spec(r): r for r in rows}
    for cla, label in LABELS.items():
        for width in ((1, 4) if cla in ('ltp', 'ltpepp') else (1,)):
            values = []
            for src in ('C', 'Rust'):
                for dst in ('C', 'Rust'):
                    case = by_case.get((src, dst, cla, width, 4096))
                    values.append(f"{case['payload_mbps']:,.1f}" if case else '—')
            print('|', label, '|', (width if cla.startswith('ltp') else '—'), '|', ' | '.join(values), '|')
    print('\n### Larger records and longer runs\n')
    print('| Profile | Pair | KiB | Seconds | Goodput | Worst second | Seconds ≥1 Gbit/s | '
          'Forward IP | Reverse IP | CPU % | p95 µs |')
    print('|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
    for r in sorted([r for r in rows if r['size'] > 4096]+sustained,
                    key=lambda r: (r['seconds'], r['cla'], r['width'], r['src'])):
        name = LABELS[r['cla']]
        if r['cla'].startswith('ltp'):
            name += f" ×{r['width']}"
        print(f"| {name} | {r['src']} → {r['dst']} | {r['size']//1024} | {r['seconds']} | "
              f"{r['payload_mbps']:,.1f} | {r['min_mbps']:,.1f} | {r['gigabit_bins']} | "
              f"{r['forward_ip_mbps']:,.1f} | {r['reverse_ip_mbps']:,.1f} | "
              f"{r['cpu_pct']:.1f} | {r['p95_us']:,} |")
    print('\n### TCPCLv4 segment sensitivity\n')
    print('| Adapter | KiB | 512 bytes | 17,000 bytes | Worst second at 17,000 |')
    print('|---|---:|---:|---:|---:|')
    for r in sorted(wide, key=spec):
        print(f"| {r['src']} {LABELS[r['cla']]} | {r['size']//1024} | "
              f"{by_case[spec(r)]['payload_mbps']:.1f} | {r['payload_mbps']:,.1f} | {r['min_mbps']:,.1f} |")
    native = records(folder/'alma-uncapped-relays.jsonl')
    expected = {(mode, name, name) for name, modes in EXTRA.items() for mode in modes.split()}
    require(len(native) == len(expected) and {tuple(r['case']) for r in native} == expected and
            all(r['uncapped'] is True and 'error' not in r for r in native), 'external coverage')
    print('\n### Native relay bursts\n')
    print('| Profile | Pair | Payload Mbit/s | Measured Mbit/s | Boundary | Useful % | p95 ms |')
    print('|---|---|---:|---:|---|---:|---:|')
    burst_rows = []
    for r in native:
        item = summarize(r)
        # The byte snapshots cover only the first two timed bursts, including feedback.
        item['measured_mbps'] = round(item['link_bytes']*8000/sum(t for t, _ in r['samples'][:2]), 3)
        burst_rows.append(item)
        print(f"| {item['cla']} | {item['source']} | {item['mbps']:.2f} | {item['measured_mbps']:.2f} "
              f"| {item['boundary']} | {item['useful_pct']:.2f} | {item['p95_ms']:.3f} |")
    write(folder/'alma-uncapped-relays.csv', burst_rows)


if __name__ == '__main__':
    report(Path(sys.argv[1]))
