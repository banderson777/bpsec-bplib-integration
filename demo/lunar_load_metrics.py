"""Reduce native ten-node load traces into window throughput, latency, congestion and drain evidence."""
import csv
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

NS = 1_000_000_000
EVENT = re.compile(r'^BPLOAD (admit|deliver|rx) (\d+) (\d+) (\d+) (\d+) (\d+)$')


def native_record(line, marker):
    """Extract a native probe after any partial cFS console write on the same line.

    Probe writers append their own newline in one write. Keep the complete
    suffix for the caller's anchored parser; malformed fields still fail.
    """
    offset = line.find(marker)
    return line[offset:].rstrip() if offset >= 0 else ''


def distribution(values):
    """Return nearest-rank percentiles and maximum, retaining null for a missing observation."""
    data = sorted(values)
    return {name: round(data[math.ceil(p * len(data))-1], 3) if data else None
            for name, p in [('p50', .50), ('p95', .95), ('p99', .99), ('max', 1)]}


def read_events(run):
    """Collect native first-admission and first-delivery boundaries plus every protected ingress observation."""
    boundaries = {'admit': {}, 'deliver': {}}
    links = defaultdict(list)
    starts = Counter()
    for node in range(1, 11):
        with (run / f'node{node}.log').open(errors='replace') as log:
            for line in log:
                if line.startswith(f'DEMO node={node} contact='):
                    start = re.fullmatch(r'DEMO node=\d+ contact=(\d+) started', line.rstrip())
                    if start:
                        starts[node, int(start[1])] += 1
                match = EVENT.fullmatch(native_record(line, 'BPLOAD '))
                if not match:
                    continue
                stage = match[1]
                src, created, seq, size, stamp = map(int, match.groups()[1:])
                if stage == 'rx':
                    peer = src - 9 if node == 5 or (node == 6 and src == 13) else (5 if node == 6 else 6)
                    links[(peer, node)].append((stamp, src, created, seq, size))
                else:
                    if node != src - 9 + (6 if stage == 'deliver' else 0):
                        raise ValueError(f'unexpected {stage} endpoint {node} for BP source {src}')
                    key = (src - 9, seq)
                    existing = boundaries[stage].get(key)
                    if existing is None or stamp < existing[0]:
                        boundaries[stage][key] = (stamp, size)
    return boundaries, links, starts


def link_metrics(links, starts, samples, start, end):
    """Measure protected traffic, duplicate ingress and matched forwarding intervals on each lab link."""
    first_seen = defaultdict(dict)
    for (_, node), records in links.items():
        for stamp, source, created, seq, _ in records:
            key = (source, created, seq)
            first_seen[node][key] = min(first_seen[node].get(key, stamp), stamp)
    path_stats = {}
    for (peer, node), records in sorted(links.items()):
        window = [r for r in records if start <= r[0] < end]
        offset = peer if peer < 6 else node - 1
        sender_slot = 0 if peer < 5 else (3 if peer == 5 else node - 5)
        distinct = {(src, creation, seq) for _, src, creation, seq, _ in records}
        # First arrival at adjacent nodes bounds forwarding plus transport time;
        # matching primary identities avoids counting retransmissions as new data.
        spans = [(first_seen[node][key] - first_seen[peer][key]) / 1e6
                 for key in distinct if key in first_seen[peer]]
        # Count data already seen at the sending relay but not yet observed
        # at the next node at cutoff. This differs from durable custody, which
        # may continue after forwarding while a custody signal is outstanding.
        routed = {key: arrival for key, arrival in first_seen[peer].items()
                  if peer == 5 or key[0] == node + 3}
        waiting = [key for key, arrival in routed.items()
                   if arrival < end and first_seen[node].get(key, end) >= end]
        path_stats[f'{peer}->{node}'] = dict(
            attempts_in_window=len(window), protected_bytes_in_window=sum(r[4] for r in window),
            min_wire_bytes_in_window=min((r[4] for r in window), default=None),
            max_wire_bytes_in_window=max((r[4] for r in window), default=None),
            active_receive_seconds=len({(r[0]-start)//NS for r in window}),
            forwarding_to_next_ingress_ms=distribution(spans), matched_forwarding_spans=len(spans),
            relay_arrivals_waiting_for_next_ingress_at_cutoff=len(waiting) if peer >= 5 else None,
            relay_arrivals_never_seen_at_next_ingress=len(routed.keys()-first_seen[node].keys()) if peer >= 5 else None,
            additional_sender_contact_starts=max(0, starts[peer, sender_slot] - 1),
            unique_primary_identities=len(distinct), unique_by_source=dict(Counter(key[0] for key in distinct)),
            repeat_ingresses_total=len(records) - len(distinct),
            peak_sampled_tcp_tx_bytes=max(s['sockets'][offset-1][0] for s in samples),
            peak_sampled_tcp_rx_bytes=max(s['sockets'][offset-1][1] for s in samples))
    return path_stats


def write_throughput(run, start, duration, offers, admitted, delivered):
    """Export one-second application throughput separately for offer, admission and verified persistence."""
    # Tally each boundary on its own native timestamp. Intervals after the
    # offer window show queued work progressing without any new offered load.
    buckets = defaultdict(Counter)
    for label, records in [('offered', offers), ('admitted', admitted), ('delivered', delivered)]:
        for stamp, size in records.values():
            bucket = buckets[(stamp - start) // NS]
            bucket[label] += 1
            bucket[label + '_bytes'] += size
    with (run / 'throughput.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        columns = ['offered', 'admitted', 'delivered', 'offered_bytes', 'admitted_bytes', 'delivered_bytes']
        writer.writerow(['second', *columns])
        for second in range(max(duration, max(buckets, default=0) + 1)):
            writer.writerow([second, *(buckets[second][name] for name in columns)])


def audit_outputs(run):
    """Verify every received file, including partial runs, and list undelivered or unexpected records."""
    segments = json.loads((run / 'manifest.json').read_text())['segments']
    audit = {}
    details = {}
    for source in range(1, 5):
        root = run / f'node{source + 6}'
        expected = {s['segment']: s for s in segments if s['source'] == source + 9}
        outputs = {p.name for p in (root / 'output').glob('ground-*.ts')}
        receipts = {p.name for p in (root / 'receipts').glob('*.adu')}
        missing, corrupt = [], []
        for seq, entry in expected.items():
            name = f'ground-{seq:06}.ts'
            if name not in outputs:
                missing.append(seq)
                continue
            data = (root / 'output' / name).read_bytes()
            if len(data) != entry['size'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
                corrupt.append(seq)
        expected_receipts = {f'{seq:06}-00000.adu' for seq in expected}
        extra = sorted(outputs - {f'ground-{seq:06}.ts' for seq in expected})
        details[f'MOC{source}'] = dict(missing_segments=missing, corrupt_segments=corrupt,
                                     extra_outputs=extra, extra_receipts=sorted(receipts-expected_receipts))
        audit[f'MOC{source}'] = dict(expected=len(expected), verified_files=len(expected)-len(missing)-len(corrupt),
                                    missing=len(missing), corrupt=len(corrupt), unexpected=len(extra),
                                    receipts=len(receipts))
    (run / 'delivery-audit.json').write_text(json.dumps(details, indent=2) + '\n')
    return audit


def summarize(run):
    """Write raw per-bundle latencies and summaries for the exact offer window and subsequent drain."""
    state = json.loads((run / 'window.json').read_text())
    start = state['start_ns']
    duration = state['duration_seconds']
    end = start + duration * NS
    samples = [json.loads(line) for line in (run / 'samples.jsonl').read_text().splitlines()]
    with (run / 'offers.csv').open() as f:
        offers = {(int(r['source']), int(r['sequence'])): (int(r['offer_ns']), int(r['size']))
                  for r in csv.DictReader(f)}
    events, links, starts = read_events(run)
    delivered, admitted = events['deliver'], events['admit']
    route_stats, delay, after_admit, before_admit = {}, [], [], []
    size_delays = defaultdict(list)
    for source in range(1, 5):
        subset = [key for key in offers if key[0] == source]
        route_delays = [(delivered[k][0] - offers[k][0]) / 1e6 for k in subset if k in delivered]
        route_stats[f'LUN{source}-MOC{source}'] = dict(
            offered=len(subset), admitted_by_cutoff=sum(k in admitted and admitted[k][0] < end for k in subset),
            delivered_by_cutoff=sum(k in delivered and delivered[k][0] < end for k in subset),
            delivered_final=len(route_delays), offer_to_delivery_ms=distribution(route_delays))
    with (run / 'latency.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(('source', 'sequence', 'payload_bytes', 'offer_ns', 'admission_ns', 'delivery_ns'))
        for key, (offered, size) in offers.items():
            admission, ingress_bytes = admitted.get(key, (None, None))
            arrival, received_bytes = delivered.get(key, (None, None))
            if admission is not None:
                if admission < offered or ingress_bytes != size:
                    raise ValueError(f'inconsistent source boundary for {key}')
                before_admit.append((admission - offered) / 1e6)
            if arrival is not None:
                if received_bytes != size or arrival < offered:
                    raise ValueError(f'inconsistent receiver boundary for {key}')
                delay.append((arrival - offered) / 1e6)
                size_delays[size].append(delay[-1])
                if admission is not None:
                    after_admit.append((arrival - admission) / 1e6)
            writer.writerow((*key, size, offered, admission, arrival))
    window_deliveries = [value for value in delivered.values() if start <= value[0] < end]
    closest = min(samples, key=lambda s: abs(s['ns'] - end))
    elapsed = (closest['ns'] - samples[0]['ns']) / NS
    nodes = {}
    for i in range(10):
        nodes[str(i+1)] = dict(
            cpu_percent_one_core=round(100 * (closest['cpu_ticks'][i] - samples[0]['cpu_ticks'][i])
                                       / state['tick_hz'] / elapsed, 2) if elapsed else None,
            custody_near_cutoff=closest['custody'][i], peak_custody=max(s['custody'][i] for s in samples),
            final_custody=samples[-1]['custody'][i])
    path_stats = link_metrics(links, starts, samples, start, end)
    write_throughput(run, start, duration, offers, admitted, delivered)
    size_counts = Counter(size for _, size in offers.values())
    window_sizes = Counter(size for _, size in window_deliveries)
    last_delivery = max((t for t, _ in delivered.values()), default=start)
    offer_lag = [(stamp - start - seq * NS // state['per_source_offers_per_second']) / 1e6
                 for (_, seq), (stamp, _) in offers.items()]
    result = dict(verified=state['verified'], window_seconds=duration, offered=len(offers),
                  offered_bytes=sum(size for _, size in offers.values()), offer_schedule_lag_ms=distribution(offer_lag),
                  offered_payload_KiB_s=round(sum(size for _, size in offers.values())/duration/1024, 3),
                  start_to_last_delivery_goodput_KiB_s=round(sum(size for _, size in delivered.values())
                                                            * NS / (last_delivery-start) / 1024, 3)
                  if last_delivery > start else None,
                  admitted_in_window=sum(start <= t < end for t, _ in admitted.values()),
                  delivered_in_window=len(window_deliveries), delivered_final=len(delivered),
                  delivered_payload_bytes_in_window=sum(r[1] for r in window_deliveries),
                  window_goodput_KiB_s=round(sum(r[1] for r in window_deliveries)/duration/1024, 3),
                  window_bundles_s=round(len(window_deliveries)/duration, 3),
                  offer_to_delivery_ms=distribution(delay), admission_to_delivery_ms=distribution(after_admit),
                  offer_to_admission_ms=distribution(before_admit),
                  last_data_seconds_after_cutoff=round(max(0, max((t for t, _ in delivered.values()), default=end)-end)/NS, 3),
                  custody_drain_seconds_after_cutoff=round((state['drained_ns']-end)/NS, 3) if 'drained_ns' in state else None,
                  custody_sample_offset_seconds=round((closest['ns']-end)/NS, 3),
                  sources=route_stats, nodes=nodes, links=path_stats,
                  payload_sizes={size: dict(offered=n, delivered=len(size_delays[size]), delivered_in_window=window_sizes[size],
                                            latency_ms=distribution(size_delays[size])) for size, n in size_counts.items()})
    metrics_complete = set(offers) == set(admitted) == set(delivered) and len(links) == 9
    if state['verified']:
        # Every source emits one completion bundle on its own path after the
        # window. Require timing records across every traversed link as well.
        counts = Counter(src for src, _ in offers)
        for (peer, node) in links:
            origins = ([peer] if peer <= 4 else [1, 2, 3] if peer == 5 else [node - 6])
            expected = sum(counts[src] + 1 for src in origins)
            metrics_complete &= path_stats[f'{peer}->{node}']['unique_primary_identities'] == expected
    if 'release_audit_passed' in state:
        result['release_audit_passed'] = state['release_audit_passed']
    result['payload_audit'] = audit_outputs(run)
    result['verified'] = state['verified'] and metrics_complete
    (run / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    if state['verified'] and not metrics_complete:
        raise AssertionError('native timestamps missing or unexpected for verified deliveries; rebuild with timing probes')
    print(f'{len(delivered)}/{len(offers)} delivered, {len(window_deliveries)} within {duration}s; {run / "result.json"}')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path, help='completed run with native logs, samples and offers')
    summarize(parser.parse_args().run)
