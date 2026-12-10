"""Attribute backlog and ACK tails for one completed ten-node lab run."""
import csv
from bisect import bisect_left, bisect_right
import json
import math
from pathlib import Path
import sys

from lunar_load_metrics import read_events
from orbital_egress import read_events as trace_events


def percentile(values, p):
    """Select the nearest rank in a nonempty population."""
    return sorted(values)[math.ceil(len(values) * p) - 1]


def forwarding_backlogs(snapshots):
    """Count admitted data still short of each next ingress at 40, 80 and 120 s.

    Aggregate shared edges across sources. The incoming rate is measured at
    the preceding boundary, so a source admission backlog cannot trigger the
    forwarding test. A positive result localizes a forwarding stage, including
    its storage, scheduling, transport and receiver work.
    """
    edges = {}
    for source in snapshots.values():
        for seconds in (40, 80, 120):
            stages = source[seconds]
            preceding = stages['admit']
            for edge, received in stages.items():
                if '->' not in edge:
                    continue
                series = edges.setdefault(edge, {})
                counts = series.setdefault(seconds, [0, 0])
                counts[0] += preceding
                counts[1] += received
                preceding = received
    result = {}
    for edge, series in edges.items():
        pending = {sec: entered - received for sec, (entered, received) in series.items()}
        rate = series[120][0] / 120
        sustained = (rate > 0 and pending[120] >= 5 * rate and
                     pending[80] - pending[40] > rate and pending[120] - pending[80] > rate)
        result[edge] = dict(pending=pending, input_per_second=rate, sustained=sustained)
    return result


def hop_arrivals(records, source, file_count):
    """Return first arrival times for distinct primary identities including completion.

    BP creation sequences can skip after a refused local ingress. Only the
    application indexes are dense. The harness releases the completion after
    the offer window, so it never enters the 40/80/120-second snapshots.
    """
    first = {}
    for stamp, origin, created, sequence, _ in records:
        if origin == source:
            key = (created, sequence)
            first[key] = min(stamp, first.get(key, stamp))
    if len(first) != file_count + 1:
        raise ValueError(f'incomplete forwarding observations for BP source {source}')
    return list(first.values())


def summarize(run):
    """Count data at successive route boundaries and partition the same slow ACKs."""
    state = json.loads((run / 'window.json').read_text())
    result = json.loads((run / 'result.json').read_text())
    start = state['start_ns']
    rate = state['per_source_offers_per_second']
    duration = state['duration_seconds']
    count = rate * duration
    if duration != 120:
        raise ValueError('the saturation comparison requires a 120-second offer window')
    end = start + duration * 10**9
    boundary, links, _ = read_events(run)
    offers = {n: [] for n in range(1, 5)}
    with (run / 'offers.csv').open() as stream:
        for row in csv.DictReader(stream):
            offers[int(row['source'])].append(int(row['offer_ns']))
    snapshots = {}
    for n in offers:
        route = [(n, 5), (5, 6), (6, n + 6)] if n < 4 else [(4, 6), (6, 10)]
        # Completion records follow the files. Collapse repeated transport observations by identity.
        stages = {'offer': offers[n], 'admit': [v[0] for (src, seq), v in boundary['admit'].items()
                                                   if src == n and seq < count]}
        for edge in route:
            stages[f'{edge[0]}->{edge[1]}'] = hop_arrivals(links[edge], n + 9, count)
        stages['deliver'] = [v[0] for (src, seq), v in boundary['deliver'].items() if src == n and seq < count]
        if any(len(stages[stage]) != count for stage in ('offer', 'admit', 'deliver')):
            raise ValueError(f'incomplete stage observations for source {n}')
        series = {k: sorted(values) for k, values in stages.items()}
        snapshots[n] = {sec: {k: bisect_left(values, start + sec * 10**9) for k, values in series.items()}
                        for sec in range(10, duration + 1, 10)}
    with (run / 'orbital-egress.csv').open() as stream:
        rows = [{k: int(v) for k, v in r.items()} for r in csv.DictReader(stream)]
    rows = [r for r in rows if not r['admin'] and start <= r['send'] < end]
    cutoff = percentile([r['send_to_ack'] for r in rows], .95)
    slow = [r for r in rows if r['send_to_ack'] >= cutoff]
    ground = [(ns, f['active']) for ns, event, f in trace_events(run / 'node6.log', 'ground_') if event == 'ground_worker']
    starts = sorted(ns for ns, active in ground if active)
    def wake_to_read(row):
        """Measure the gap from the next ground worker entry to its first matching header."""
        idx = bisect_right(starts, row['send'])
        if idx == len(starts) or starts[idx] > row['ground_read']:
            return None
        return row['ground_read'] - starts[idx]

    wake_gaps = [wake_to_read(row) for row in slow]
    row95 = min(slow, key=lambda r: r['send_to_ack'])
    timing = ['send_to_ack', 'ground_inactive_before_read', 'send_to_ground_read', 'ground_read_to_ack']
    ack = dict(window_transfers=len(rows), slow_transfers=len(slow),
               p95_transfer_ms={k: row95[k] / 1e6 for k in timing},
               slow_worker_inactive_fraction=sum(r['ground_inactive_before_read'] for r in slow) / sum(r['send_to_ack'] for r in slow),
               slow_postread_p95_ms=percentile([r['ground_read_to_ack'] for r in slow], .95) / 1e6,
               slow_read_within_2ms_of_next_wake=sum(1 for gap in wake_gaps if gap is not None and gap <= 2_000_000),
               slow_duplex=sum(r['duplex'] for r in slow))
    samples = [json.loads(line) for line in (run / 'samples.jsonl').read_text().splitlines()]
    window = [sample for sample in samples if start <= sample['ns'] < end]
    audit = json.loads((run / 'custody-release-audit.json').read_text())
    if not (result['verified'] and result['delivered_final'] == 4 * count and
            len(audit) == 10 and all(node['passed'] for node in audit.values()) and
            all(node['final_custody'] == 0 for node in result['nodes'].values())):
        raise ValueError('delivery or custody verification failed')
    # The publisher timestamps before renaming the file. Compare with the
    # native feeder's next sequence and live custody count on the same clock.
    gate = {}
    for node in range(1, 5):
        full = ready = 0
        for ns, _, fields in trace_events(run / f'node{node}.log', 'source_gate'):
            seq = fields['record']
            if start <= ns < end and seq < count and offers[node][seq] <= ns:
                ready += 1
                if fields['allowance'] == 0:
                    full += 1
        if not ready:
            raise ValueError(f'no source gate observations with published input at node {node}')
        gate[node] = dict(ready=ready, blocked=full)
    backlog = {sec: sum(snap[sec]['offer'] - snap[sec]['deliver'] for snap in snapshots.values())
               for sec in (40, 80, 120)}
    offered_rate = rate * 4
    sustained = (backlog[120] >= 5 * offered_rate and
                 all(backlog[b] - backlog[a] > offered_rate for a, b in ((40, 80), (80, 120))))
    return dict(rate=rate, backlog=backlog, sustained=sustained,
                delivered_by_cutoff=result['delivered_in_window'],
                committed_releases=sum(node['committed_releases'] for node in audit.values()),
                snapshots=snapshots, forwarding=forwarding_backlogs(snapshots),
                ack=ack, samples=len(window), source_gate=gate,
                windows=state['source_custody_windows'])


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    report = summarize(folder)
    (folder / 'saturation.json').write_text(json.dumps(report, indent=2) + '\n')
    print('rate',report['rate'],'backlog',report['backlog'],'sustained',report['sustained'],'ACK',report['ack'])
