"""Compare measured ten-node Linux resource usage and protected bundle throughput across two runs."""
import argparse
import csv
import json
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path

from lunar_load_metrics import NS, read_events

NAMES = ('LUN1', 'LUN2', 'LUN3', 'LUN4', 'Orbiter', 'Ground', 'MOC1', 'MOC2', 'MOC3', 'MOC4')
# Listener port offsets 1..9 correspond to these data-direction endpoints.
LINKS = ((1, 5), (2, 5), (3, 5), (4, 6), (5, 6), (6, 7), (6, 8), (6, 9), (6, 10))
MIB = 1024 ** 2


def timelines(run):
    """Index native events per node, deduplicating each wire identity separately on each directed link."""
    app, links, _ = read_events(run)
    times = defaultdict(list)
    for stage, offset, name in [('admit', 0, 'input'), ('deliver', 6, 'output')]:
        for (source, _), (stamp, _) in app[stage].items():
            times[source + offset, name].append(stamp)
    for (sender, receiver), arrivals in links.items():
        seen = set()
        for stamp, source, created, seq, _ in sorted(arrivals):
            identity = source, created, seq
            if identity in seen:
                times[receiver, 'repeat_input'].append(stamp)
            else:
                seen.add(identity)
                times[receiver, 'input'].append(stamp)
                times[sender, 'output'].append(stamp)
    for stamps in times.values():
        stamps.sort()
    return times


def count(stamps, start, end):
    """Count events in a half-open monotonic interval, including events exactly at its start."""
    return bisect_left(stamps, end) - bisect_left(stamps, start)


def measure_node(node, times, samples, start, end, hz):
    """Combine exact event counts with nearest sampled counter deltas and sampled storage/RSS peaks."""
    left = min(range(len(samples)), key=lambda i: abs(samples[i]['ns'] - start))
    right = min(range(len(samples)), key=lambda i: abs(samples[i]['ns'] - end))
    if right <= left:
        raise ValueError('resource interval requires at least two distinct observations')
    a, b = samples[left], samples[right]
    i = node - 1
    elapsed = (b['ns'] - a['ns']) / NS
    duration = (end - start) / NS
    first, last = a['resources'][i], b['resources'][i]
    observed = [s['resources'][i] for s in samples[left:right + 1]]
    row = {key + '_bundles_s': count(times[node, key], start, end) / duration
           for key in ('input', 'output', 'repeat_input')}
    # Both ends and directions of incident loopback contacts are visible here.
    # These are contact observations shared by adjacent nodes, hence non-additive.
    incident = [index for index, link in enumerate(LINKS) if node in link]
    for column, direction in enumerate(('tx', 'rx')):
        row['contact_' + direction + '_peak_KiB'] = max(
            sum(sample['sockets'][index][column] for index in incident)
            for sample in samples[left:right + 1]) / 1024
    row.update(cpu_pct=(b['cpu_ticks'][i] - a['cpu_ticks'][i]) * 100 / hz / elapsed,
               rss_peak_MiB=max(r['rss_bytes'] for r in observed) / MIB,
               sqlite_peak_MiB=max(r['sqlite_bytes'] for r in observed) / MIB,
               custody_peak_MiB=max(r['custody_bytes'] for r in observed) / MIB,
               custody_peak_rows=max(s['custody'][i] for s in samples[left:right + 1]),
               read_KiB_s=(last['read_bytes'] - first['read_bytes']) / 1024 / elapsed,
               write_KiB_s=(last['write_bytes'] - first['write_bytes']) / 1024 / elapsed,
               written_MiB=(last['write_bytes'] - first['write_bytes']) / MIB,
               major_faults=last['major_faults'] - first['major_faults'])
    return {key: round(value, 5) for key, value in row.items()}


def analyze(run, trial):
    """Build five-second chart series, exact load-window summaries, and guest pressure context."""
    state = json.loads((run / 'window.json').read_text())
    samples = [json.loads(line) for line in (run / 'samples.jsonl').read_text().splitlines()]
    if len(samples) < 2 or any('resources' not in s or 'guest' not in s for s in samples):
        raise ValueError(f'{run} needs a new run with per-node resource sampling enabled')
    start = state['start_ns']
    duration = state['duration_seconds']
    end = start + duration * NS
    if samples[-1]['ns'] < end:
        raise ValueError(f'{run} did not capture the full offered load window')
    times = timelines(run)
    summaries, series = [], []
    # Keep the load/drain boundary exact for custom durations. Skip a partial
    # final bin shorter than a sampling interval because rates would be unstable.
    cuts = sorted(set(range(0, duration, 5)) | set(range(duration, (samples[-1]['ns']-start)//NS + 1, 5)))
    final_ns = samples[-1]['ns'] - start
    if final_ns - cuts[-1]*NS >= NS:
        cuts.append(final_ns / NS)
    if len(cuts) < 2:
        raise ValueError(f'{run} has insufficient samples for a resource chart')
    for node, name in enumerate(NAMES, 1):
        common = dict(trial=trial, node=name)
        for begin, finish in zip(cuts, cuts[1:]):
            series.append(dict(**common, begin_s=begin, end_s=finish,
                               **measure_node(node, times, samples, start + begin * NS,
                                              start + finish * NS, state['tick_hz'])))
        summaries.append(dict(**common, **measure_node(node, times, samples, start, end, state['tick_hz'])))
    # End-node output must reconcile exactly with the existing end-to-end audit.
    result = json.loads((run / 'result.json').read_text())
    if sum(count(times[n, 'output'], start, end) for n in range(7, 11)) != result['delivered_in_window']:
        raise ValueError(f'{run} MOC throughput differs from the delivery audit')
    last = min(range(len(samples)), key=lambda i: abs(samples[i]['ns'] - end))
    guest = [s['guest'] for s in samples[:last + 1]]
    context = {k: state[k] for k in ('kernel', 'logical_cpus', 'guest_memory_bytes', 'transport', 'duration_seconds',
                                     'per_source_offers_per_second')}
    context.update(min_available_memory_MiB=min(g['available_memory_bytes'] for g in guest)/MIB,
                   min_free_disk_GiB=min(g['available_disk_bytes'] for g in guest)/(1024*MIB))
    for key in ('cpu', 'memory', 'io'):
        field = key + '_stall_us'
        if field in guest[0] and field in guest[-1]:
            context[key + '_some_pressure_pct'] = (guest[-1][field] - guest[0][field]) * 100_000 / (
                samples[last]['ns'] - samples[0]['ns'])
    guest_series = []
    for a, b in zip(samples, samples[1:]):
        elapsed = b['ns'] - a['ns']
        if elapsed <= 0:
            raise ValueError(f'{run} has unordered resource samples')
        current, previous = b['guest'], a['guest']
        row = dict(trial=trial, elapsed_s=round((b['ns'] - start)/NS, 4),
                   available_memory_MiB=current['available_memory_bytes']/MIB,
                   available_disk_GiB=current['available_disk_bytes']/(1024*MIB))
        for resource in ('cpu', 'memory', 'io'):
            field = resource + '_stall_us'
            row[resource + '_some_pressure_pct'] = (
                (current[field]-previous[field])*100_000 / elapsed if field in current and field in previous else None)
        guest_series.append(row)
    return summaries, series, context, guest_series


def end_storage(run, trial):
    """Measure app data and log files after shutdown, excluding directory entries and installed binaries."""
    rows = []
    for node, name in enumerate(NAMES, 1):
        root = run / f'node{node}'
        groups = {key: list((root / key).rglob('*')) for key in ('input', 'output', 'receipts', 'bundle-reports')}
        groups['sqlite'] = [root / ('bplib-storage.db' + suffix) for suffix in ('', '-wal', '-shm')]
        groups['log'] = [run / f'node{node}.log']
        for category, paths in groups.items():
            # Account regular files only; follow neither instrumented symlinks nor installed images.
            sizes = [p.stat() for p in paths if not p.is_symlink() and p.is_file()]
            rows.append(dict(trial=trial, node=name, category=category, files=len(sizes),
                             logical_bytes=sum(s.st_size for s in sizes),
                             allocated_bytes=sum(s.st_blocks*512 for s in sizes)))
    return rows


def write_csv(path, rows):
    """Write portable, unit-labelled measurements suitable for independent plotting."""
    with path.open('w', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def interactive(path, rows, trial, context):
    """Write an offline, node-selectable chart with synchronized throughput and resource time axes."""
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    panels = [
        ('Bundles/s', [('input_bundles_s', 'Unique input'), ('output_bundles_s', 'Useful output'),
                       ('repeat_input_bundles_s', 'Repeat ingress')]),
        ('% of one core', [('cpu_pct', 'CPU')]),
        ('MiB', [('rss_peak_MiB', 'Resident memory')]),
        ('MiB', [('sqlite_peak_MiB', 'SQLite allocated'), ('custody_peak_MiB', 'Retained custody')]),
        ('KiB/s', [('write_KiB_s', 'Storage writes'), ('read_KiB_s', 'Storage reads')]),
        ('KiB', [('contact_tx_peak_KiB', 'Contact TX queue'), ('contact_rx_peak_KiB', 'Contact RX queue')]),
    ]
    colors = ['#036d60', '#195ab1', '#bc4e13', '#7446a9', '#b44c68', '#126194', '#b07018', '#22675a', '#8c5840', '#8d4576', '#335069']
    fig = make_subplots(rows=len(panels), cols=1, shared_xaxes=True, vertical_spacing=.045)
    traces = sum(len(metrics) for _, metrics in panels)
    for node in NAMES:
        data = [r for r in rows if r['node'] == node]
        color = iter(colors)
        for panel, (label, metrics) in enumerate(panels, 1):
            for key, legend in metrics:
                fig.add_trace(go.Scatter(x=[r['begin_s'] for r in data] + [data[-1]['end_s']],
                                         y=[r[key] for r in data] + [data[-1][key]],
                                         line=dict(shape='hv', color=next(color)), name=legend,
                                         visible=node == 'Orbiter',
                                         hovertemplate='%{y:.3f}<extra>%{fullData.name}</extra>'), row=panel, col=1)
            fig.update_yaxes(title_text=label, rangemode='tozero', row=panel, col=1)
    buttons = [dict(label=n, method='update', args=[{'visible': [j//traces == i for j in range(len(fig.data))]}])
               for i, n in enumerate(NAMES)]
    fig.add_vline(x=context['duration_seconds'], line_dash='dot', line_color='#777777')
    fig.update_xaxes(title_text='Seconds since first scheduled offer', row=len(panels), col=1)
    rate = context['per_source_offers_per_second']
    fig.update_layout(title=f'{trial.capitalize()} · {rate} offers/s per LUN', height=1140, hovermode='x unified',
                      template='plotly_white', margin=dict(t=132), legend=dict(orientation='h', y=1.10),
                      updatemenus=[dict(buttons=buttons, active=4, x=0, xanchor='left', y=1.175)])
    fig.write_html(path, include_plotlyjs=True, config={'displaylogo': False})


def overview(path, data):
    """Compare both trials by node over the offered-load window in a printable four-panel figure."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 4, figsize=(13, 5.3), sharey=True)
    for ax, (key, title) in zip(axes, [('output_bundles_s', 'Useful output\n[bundles/s]'), ('cpu_pct', 'Mean CPU\n[% of one core]'),
                                       ('rss_peak_MiB', 'Peak resident memory\n[MiB]'), ('sqlite_peak_MiB', 'Peak SQLite allocation\n[MiB]')]):
        for trial, delta, color in [('control', -.19, '#799fa6'), ('flood', .19, '#184d7c')]:
            ax.barh([i + delta for i in range(len(NAMES))], [r[key] for r in data if r['trial'] == trial],
                    height=.36, color=color, label=trial.capitalize())
        ax.set_title(title, loc='left', fontsize=11)
        ax.grid(axis='x', alpha=.22)
        ax.set_axisbelow(True)
        ax.spines[['right', 'top']].set_visible(False)
    axes[0].set_yticks(range(len(NAMES)), NAMES)
    axes[0].invert_yaxis()
    fig.suptitle('Ten-node lunar DTN during the offered load', x=.07, ha='left', fontsize=17)
    fig.legend(*axes[0].get_legend_handles_labels(), loc='upper right', ncol=2, frameon=False)
    fig.tight_layout(rect=[0, 0, 1, .91], w_pad=1.4)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main():
    """Export comparable summaries, complete five-second bins and offline charts for two sequential trials."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('control', 'flood', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--csv-only', action='store_true', help='skip plots and their optional dependencies')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    summary, series, contexts, guests, storage = [], [], {}, [], []
    for trial in ('control', 'flood'):
        rows, bins, contexts[trial], guest_rows = analyze(getattr(args, trial), trial)
        summary.extend(rows)
        series.extend(bins)
        guests.extend(guest_rows)
        storage.extend(end_storage(getattr(args, trial), trial))
        if not args.csv_only:
            interactive(args.out / (trial + '-nodes.html'), bins, trial, contexts[trial])
    write_csv(args.out / 'node-summary.csv', summary)
    write_csv(args.out / 'node-series.csv', series)
    write_csv(args.out / 'guest-series.csv', guests)
    write_csv(args.out / 'final-storage.csv', storage)
    (args.out / 'guest.json').write_text(json.dumps(contexts, indent=2) + '\n')
    if not args.csv_only:
        overview(args.out / 'node-overview.png', summary)


if __name__ == '__main__':
    main()
