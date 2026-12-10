"""Match the orbiter's ground-facing queue attempts to final TCPCLv4 ACKs on one monotonic clock."""
from bisect import bisect_right
from collections import defaultdict, deque
import csv
import json

from lunar_load_metrics import native_record
from orbit_contact_trace import TRACE, percentiles


class Intervals:
    """Integrate time spent in nonoverlapping half-open intervals without scanning the trace per bundle."""

    def __init__(self, spans):
        """Build cumulative durations and reject overlapping or reversed spans."""
        self.starts, self.ends, self.before = [], [], []
        total = 0
        for start, end in sorted(spans):
            if end < start or (self.ends and start < self.ends[-1]):
                raise ValueError('overlapping or reversed service intervals')
            self.starts.append(start)
            self.ends.append(end)
            self.before.append(total)
            total += end - start

    def until(self, instant):
        """Return cumulative interval time strictly before the given timestamp."""
        i = bisect_right(self.starts, instant) - 1
        return self.before[i] + min(instant, self.ends[i]) - self.starts[i] if i >= 0 else 0

    def overlap(self, start, end):
        """Count only time inside both the observation window and the measured intervals."""
        return self.until(end) - self.until(start)


def read_events(log, prefix='orb_'):
    """Read only orbital egress probes, retaining numeric keys and nanosecond timestamps."""
    with log.open(errors='replace') as stream:
        for line in stream:
            if ' ' + prefix not in line:
                continue
            match = TRACE.fullmatch(native_record(line, 'BPTRACE '))
            if not match:
                raise ValueError(f'malformed orbital event: {line[:180]}')
            fields = dict(field.split('=') for field in match[3].split())
            yield int(match[1]), match[2], {k: int(v) for k, v in fields.items()}


def correlate(events):
    """Join queue attempts by primary identity and local ID, then sender thread and transfer ID."""
    queued, outstanding = defaultdict(deque), {}
    rows, worker_spans, send_spans = [], [], []
    active = None
    last = 0
    for ns, event, f in sorted(events, key=lambda e: e[0]):
        last = ns
        if event == 'orb_worker':
            if f['active'] == 1 and active is None:
                active = ns
            elif f['active'] == 0 and active is not None:
                worker_spans.append((active, ns))
                active = None
            else:
                raise ValueError('inconsistent worker entry/exit sequence')
            continue
        thread = f['thread']
        if event in ('orb_enqueue', 'orb_dequeue'):
            key = tuple(f[k] for k in ('src', 'created', 'seq', 'id', 'admin'))
            if event == 'orb_enqueue':
                if f['ready'] > ns or f['depth'] < 1:
                    raise ValueError('invalid enqueue boundary')
                queued[key].append(dict(zip(('src', 'created', 'seq', 'id', 'admin'), key),
                                        eligible=f['ready'], enqueue=ns, depth=f['depth']))
            else:
                if active is None or not queued[key] or thread in outstanding:
                    raise ValueError('dequeue without a unique queued attempt and active worker')
                row = queued[key].popleft()
                row['dequeue'] = ns
                outstanding[thread] = row
        elif event == 'orb_send':
            row = outstanding.get(thread)
            if row is None or 'send' in row:
                raise ValueError('TCPCL send without a unique dequeue')
            row.update(send=ns, xfer=f['xfer'])
        elif event == 'orb_ack':
            row = outstanding.pop(thread, None)
            if row is None or row.get('xfer') != f['xfer'] or active is None:
                raise ValueError('final ACK without a matching transfer')
            row['ack'] = ns
            send_spans.append((row['send'], ns))
            rows.append(row)
        else:
            raise ValueError(f'unknown orbital probe {event}')
    if outstanding or any(queued.values()):
        raise ValueError('incomplete orbital egress attempts')
    if active is not None:
        worker_spans.append((active, last))
    active_time, transport_time = Intervals(worker_spans), Intervals(send_spans)
    for row in rows:
        start, end = row['enqueue'], row['dequeue']
        busy = active_time.overlap(start, end)
        transport = transport_time.overlap(start, end)
        if transport > busy:
            raise ValueError('transfer outside the egress worker service interval')
        row.update(producer_wait=start-row['eligible'], queue=end-start, worker_inactive=end-start-busy,
                   prior_transfer=transport, other_active=busy-transport,
                   dequeue_to_send=row['send']-end, send_to_ack=row['ack']-row['send'],
                   total=row['ack']-row['eligible'])
    return rows


def ground_timing(rows, events):
    """Split each send at the ground dispatcher's first segment header using the same host clock."""
    reads = defaultdict(deque)
    spans = []
    active = None
    for ns, event, fields in sorted(events, key=lambda e: e[0]):
        if event == 'ground_read':
            reads[fields['xfer']].append((ns, fields['duplex']))
        elif event == 'ground_worker' and fields['active'] == 1 and active is None:
            active = ns
        elif event == 'ground_worker' and fields['active'] == 0 and active is not None:
            spans.append((active, ns))
            active = None
        else:
            raise ValueError('inconsistent ground ingress trace')
    if active is not None:
        spans.append((active, max(active, rows[-1]['ack'])))
    if not spans:
        raise ValueError('missing ground worker intervals')
    work = Intervals(spans)
    for row in rows:
        if not reads[row['xfer']]:
            raise ValueError('missing ground segment header')
        read, duplex = reads[row['xfer']].popleft()
        if not row['send'] <= read <= row['ack']:
            raise ValueError('ground header outside its matched TCPCL transfer')
        index = bisect_right(work.starts, read) - 1
        if duplex not in (0, 1) or (not duplex and (index < 0 or read > work.ends[index])):
            raise ValueError('ground header inconsistent with ingress worker')
        before = read - row['send']
        row.update(ground_read=read, duplex=duplex, send_to_ground_read=before,
                   ground_inactive_before_read=before-work.overlap(row['send'], read),
                   ground_read_to_ack=row['ack']-read)
    if any(reads.values()):
        raise ValueError('unmatched ground transfer')


def summarize_egress(run, per_source):
    """Write per-attempt evidence and require every lunar orbital bundle identity to reach ground."""
    rows = correlate(read_events(run / 'node5.log'))
    data = [r for r in rows if not r['admin']]
    identities = {(r['src'], r['created'], r['seq']) for r in data}
    received = set()
    with (run / 'node6.log').open(errors='replace') as stream:
        for line in stream:
            line = native_record(line, 'BPLOAD ')
            if line.startswith('BPLOAD rx '):
                source, created, seq = map(int, line.split()[2:5])
                if source in (10, 11, 12):
                    received.add((source, created, seq))
    if identities != received or any(sum(key[0] == n for key in identities) != per_source + 1
                                      for n in (10, 11, 12)) or {key[0] for key in identities} != {10, 11, 12}:
        raise ValueError('orbital final ACK identities disagree with expected data/completions or ground ingress')
    ground_timing(rows, read_events(run / 'node6.log', 'ground_'))
    with (run / 'orbital-egress.csv').open('w', newline='') as output:
        writer = csv.DictWriter(output, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    stages = ('producer_wait', 'queue', 'worker_inactive', 'prior_transfer', 'other_active',
              'dequeue_to_send', 'send_to_ack', 'send_to_ground_read', 'ground_inactive_before_read',
              'ground_read_to_ack', 'total')
    report = dict(unique=len(identities), attempts=len(data), administrative=len(rows)-len(data),
                  stages={k: dict(percentiles([r[k] for r in data]), total_ns=sum(r[k] for r in data))
                          for k in stages},
                  empty_queue_arrivals=sum(r['depth'] == 1 for r in data),
                  max_enqueue_depth=max(r['depth'] for r in data))
    (run / 'orbital-egress.json').write_text(json.dumps(report, indent=2) + '\n')
    return report
