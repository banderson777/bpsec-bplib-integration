"""Reduce single-host orbital traces using Linux monotonic timestamps and BP custody identities."""
import argparse
import base64
import csv
import io
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
import re
import zipfile

from lunar_load_metrics import native_record

NS = 10**9
TRACE = re.compile(r'^BPTRACE (\d+) (\w+) ((?:\w+=[\w.-]+ ?)+)$')


def events(run):
    """Merge both process traces by event timestamp rather than log write order."""
    merged = []
    for node in (5, 6):
        count = 0
        with (run / f'node{node}.log').open(errors='replace') as f:
            for line in f:
                match = TRACE.fullmatch(native_record(line, 'BPTRACE '))
                if match:
                    fields = dict(item.split('=', 1) for item in match[3].split())
                    merged.append((int(match[1]), node, match[2], fields))
                    count += 1
        if not count:
            raise ValueError(f'no diagnostic records at node {node}')
    return sorted(merged, key=lambda event: event[0])


def percentiles(values):
    """Return nearest-rank microsecond durations from monotonic nanosecond measurements."""
    data = sorted(values)
    return dict(count=len(data), **{name: round(data[math.ceil(q*len(data))-1]/1000, 3) if data else None
                for name, q in [('p50_us', .5), ('p95_us', .95), ('p99_us', .99), ('max_us', 1)]})


def analyze(run, out, port_base):
    """Export first-close chronology, per-ID custody transitions, and full-run and local wait distributions."""
    state = json.loads((run/'window.json').read_text())
    result = json.loads((run/'result.json').read_text())
    trace = events(run)
    start = state['start_ns']
    port = str(port_base+5)
    with (run/'samples.jsonl').open() as samples:
        for line in samples:
            last_sample = json.loads(line)['ns']
    # Exclude process teardown. The final regular sample can precede a timeout
    # by one polling interval; end-of-run file and custody audits are independent.
    stop = state.get('drained_ns', last_sample)
    trace = [e for e in trace if start <= e[0] <= stop]
    closes = [e for e in trace if e[2]=='close' and port in (e[3]['local'], e[3]['peer']) and e[0]>=start]
    first = closes[0][0] if closes else None
    db = defaultdict(list)
    reasons = Counter()
    counts = Counter()
    ids = defaultdict(lambda: defaultdict(list))
    out.mkdir(parents=True, exist_ok=True)
    with (out/'first-close.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['monotonic_ns','relative_to_close_ms','node','event','fields'])
        for stamp, node, kind, fields in trace:
            counts[node,kind] += 1
            near = first is not None and abs(stamp-first)<=2*NS
            if near:
                writer.writerow([stamp, round((stamp-first)/1e6,6), node, kind, json.dumps(fields,sort_keys=True)])
            if kind in ('db_wait','db_custody'):
                key = f'{node}/{kind}/{fields["op"]}'
                db['all/'+key].append(int(fields['ns']))
                db[f'all/{node}/{kind}/combined'].append(int(fields['ns']))
                if near:
                    db['first_close_2s/'+key].append(int(fields['ns']))
                    db[f'first_close_2s/{node}/{kind}/combined'].append(int(fields['ns']))
            if kind == 'close' and port in (fields['local'],fields['peer']):
                reasons[node,fields['reason']] += 1
            if 'id' in fields:
                ids[int(fields['id'])][node,kind].append((stamp,fields))
    with (out/'custody-by-id.csv').open('w', newline='') as f:
        writer=csv.writer(f)
        columns = ['accept','assignment','signal_queue','signal_received','db_custody','release']
        writer.writerow(['bundle_id','src_node','creation','primary_sequence']+
                        [f'n{node}_{kind}_{metric}' for node in (5,6) for kind in columns
                         for metric in ('count','first_ns','last_ns')])
        for bid, stages in sorted(ids.items()):
            accept = stages.get((5,'accept')) or stages.get((6,'accept'))
            identity = accept[0][1] if accept else {}
            row = [bid, identity.get('src',''),identity.get('created',''),identity.get('seq','')]
            for node in (5,6):
                for kind in columns:
                    stage = stages.get((node,kind), [])
                    row.extend([len(stage), stage[0][0] if stage else '', stage[-1][0] if stage else ''])
            writer.writerow(row)
    def first_at(node):
        """Return this peer's first orbital close with its socket endpoint and time."""
        return next((dict(ns=t, elapsed_s=round((t-start)/NS,6), **fields)
                     for t,n,_,fields in closes if n==node),None)
    summary = dict(kernel=state['kernel'], logical_cpus=state['logical_cpus'],
                   guest_memory_bytes=state['guest_memory_bytes'], tick_hz=state['tick_hz'],
                   offered=result['offered'], rate=state['per_source_offers_per_second'],
                   feed_batch=state['feed_batch'], admitted_at_cutoff=result['admitted_in_window'],
                   delivered_at_cutoff=result['delivered_in_window'], delivered=result['delivered_final'],
                   verified=result['verified'], latency_p95_ms=result['offer_to_delivery_ms']['p95'],
                   route_final=[v['verified_files'] for v in result['payload_audit'].values()],
                   payload_audit=result['payload_audit'], sources=result['sources'],
                   first_close={str(n):first_at(n) for n in (5,6)},
                   close_counts={f'{n}/{r}':v for (n,r),v in sorted(reasons.items())},
                   event_counts={f'{n}/{k}':v for (n,k),v in sorted(counts.items())},
                   db={k:percentiles(v) for k,v in db.items()},
                   orbital_link=result['links'].get('5->6'), final_rows=[result['nodes'][str(n)]['final_custody'] for n in (5,6)])
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps({k:summary[k] for k in ('verified','delivered','offered','feed_batch','first_close','final_rows')}))
    return summary


def emit_evidence(out):
    """Send only the three measurement files through the job log, with no uploaded artifact or cache."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in ('first-close.csv','custody-by-id.csv','summary.json'):
            archive.write(out/name, name)
    encoded = base64.b64encode(data.getvalue()).decode('ascii')
    for offset in range(0,len(encoded),4096):
        print('ORBIT_EVIDENCE', offset//4096, encoded[offset:offset+4096])


def main():
    """Read one completed trace, including timeout runs whose final audit was saved."""
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path)
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--port-base',required=True,type=int)
    parser.add_argument('--emit-log',action='store_true')
    args=parser.parse_args()
    analyze(args.run,args.out,args.port_base)
    if args.emit_log:
        emit_evidence(args.out)


if __name__=='__main__':
    main()
