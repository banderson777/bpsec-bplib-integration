# SPDX-License-Identifier: Apache-2.0
"""Correlate completed forward transfers and audit the full signed return route."""
from collections import Counter
import re

import cbor2

from confined_orbit import check_domain
from test_ion import require
from test_mixed_cla import NODES, relay_counts


def queue_stats(path, slots, count, width=1):
    """Require ordered, complete forwarding and measure active plus queued frames."""
    log = path.read_text()
    admissions = re.findall(r'^arrival (\d+) (\d+)$', log, re.M)
    sends = re.findall(r'^forward (\d+) (\d+) (\d+)$', log, re.M)
    summary = re.findall(r'^queue (\d+) (\d+)$', log, re.M)
    expected = [str(i) for i in range(count)]
    require([a[0] for a in admissions] == [s[0] for s in sends] == expected, 'incomplete FIFO')
    require(len(summary) == 1 and int(summary[0][0]) == slots, 'queue configuration')
    stalls = int(summary[0][1])
    require(stalls <= max(0, count-slots), 'credit accounting')
    arrivals = [int(a[1]) for a in admissions]
    starts = [int(s[1]) for s in sends]
    done = [int(s[2]) for s in sends]
    require(arrivals == sorted(arrivals), 'receive order')
    batches = [tuple(map(int, values)) for values in
               re.findall(r'^sessions (\d+) (\d+) (\d+) (\d+)$', log, re.M)]
    require(bool(batches) == (width > 1), 'session mode')
    cursor = 0
    for first, bound, size, repeats in batches:
        require(first == cursor and bound == width and 1 <= size <= width and
                (first or size == 1) and first+size <= count and repeats <= 2*size, 'session window')
        cursor += size
        require((not first or done[first-1] <= starts[first]) and
                len(set(starts[first:cursor])) == len(set(done[first:cursor])) == 1, 'window barrier')
    require(not batches or cursor == count, 'missing session')
    peak = 0
    for i, (arrival, start, end) in enumerate(zip(arrivals, starts, done)):
        require(arrival <= start <= end and (batches or not i or done[i-1] <= start), 'send order')
        require(i < slots or done[i-slots] <= arrival, 'capacity exceeded')
        peak = max(peak, 1+sum(t > arrival for t in done[:i]))
    result = dict(peak=peak, stalls=stalls, wait_ns=[s-a for s, a in zip(starts, arrivals)],
                send_ns=[t-s for t, s in zip(done, starts)])
    if batches:
        result.update(windows=[b[2] for b in batches], repeats=[b[3] for b in batches])
    return result


def queues(work, slots, count, width=1):
    """Check all four LTP and LTP/EPP senders in each direction after draining."""
    return {direction: {node: queue_stats(root/str(node)/'console.log', slots, count, width)
                        for node in range(first, first+4)}
            for direction, root, first in [('data', work, 19), ('return', work/'back', 20)]}


def domains(meter, work, level, peers):
    """Require both directions, every process and every logical identity."""
    cohort = Counter()
    for pid, folder in meter.samples.targets.items():
        check_domain(pid, level)
        cohort[folder] += 1
    result = {}
    for node in NODES:
        normal = cohort[work/str(node)]
        back = cohort[work/'back'/str(node)]
        minimum = 5 if peers[node] == 'ION' else 1
        require(normal >= minimum and (back >= minimum if node not in (10, 50) else back == 0),
                f'incomplete confined cohort at {node}: {normal}/{back}')
        result[node] = [normal, back]
    require(sum(map(sum, result.values())) == meter.samples.ready['processes'], 'cohort changed')
    return result


def protected(wire):
    """Extract exactly one BIB and its protected payload, leaving mutable hop metadata out."""
    primary, *blocks = cbor2.loads(wire)
    bib = [b for b in blocks if b[0] == 11]
    data = [b for b in blocks if b[0] == 1]
    require(len(bib) == len(data) == 1 and primary[3:5] == [[2, [10, 0]], [2, [50, 0]]],
            'wrong administrative path')
    return primary, bib, data


def audit(work, peers, count, result):
    """Check each signed receipt before and after transit, plus both native counters."""
    back = work/'back'
    result['return_hdtn'], result['return_ion'] = relay_counts(back, count, udp=True)
    checked = 0
    for i in range(count):
        original = protected((work/'50'/f'signed-{17+i}').read_bytes())
        for node in NODES[1:-1]:
            if peers[node] in ('C', 'Rust'):
                require(protected((back/str(node)/f'wire-{i}').read_bytes()) == original,
                        f'changed signed acceptance {node}')
                checked += 1
        require(protected((work/'10'/f'received-{17+i}').read_bytes()) == original,
                'changed acceptance at source')
        checked += 1
    result['bib_checks'] = checked


def boundary(records, frames, node=None):
    """Find the last ciphertext octets across stream reads at native and sink inducts."""
    stream = b''.join(data for _, data in records)
    result = []
    for frame in frames:
        marker = cbor2.loads(frame)[-1][4][-24:]
        require(len(marker) == 24 and stream.count(marker) == 1,
                f'node {node} frame {len(result)} ciphertext count {stream.count(marker)}, bytes {len(stream)}')
        end = stream.index(marker)+len(marker)
        for stamp, data in records:
            end -= len(data)
            if end <= 0:
                result.append(stamp)
                break
    return result


def progression(work, meter, frames, sent, links):
    """Time each payload from a common source clock, retaining all individual arrivals."""
    previous = [sent]*len(frames)
    for link in links:
        node = link['dst']
        if node in meter.observed:
            arrivals = boundary(meter.observed.pop(node), frames, node)
        else:
            console = (work/str(node)/'console.log').read_text()
            pairs = re.findall(r'^arrival (\d+) (\d+)$', console, re.M)
            require([int(i) for i, _ in pairs] == list(range(len(frames))), 'arrival series')
            arrivals = [int(value) for _, value in pairs]
        require(len(arrivals) == len(frames) and arrivals == sorted(arrivals)
                and all(n >= p for p, n in zip(previous, arrivals)), f'clock order at {node}')
        link['arrival_ns'] = [t-sent for t in arrivals]
        link['hop_ns'] = [n-p for p, n in zip(previous, arrivals)]
        link['prefix_kbps'] = len(frames)*4096*8e6/link['arrival_ns'][-1]
        total = link['tx_ip']+link['rx_ip']+link['ccs_tx_ip']+link['ccs_rx_ip']
        require(link['ccs_tx_ip'] > 0, f'missing return traffic {node}')
        link['duplex_efficiency'] = len(frames)*4096/total
        previous = arrivals
