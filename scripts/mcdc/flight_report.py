# SPDX-License-Identifier: Apache-2.0
"""Reconstruct the incremental flight caller results on the exact baseline BSL objects."""
from collections import Counter
import csv
import gzip
import io
from pathlib import Path
import sys

import deltas
import mission_cases
import security_report as prior
from report import check
from score import aggregate, inventory


def tables(folder):
    """Require all prior callers and compare against the remeasured 9,936 open conditions."""
    results = prior.tables(folder)
    base = deltas.read(folder/'data/bsl-security.json.gz')
    inventory(base)
    active = aggregate(base,base['tests'])
    for group in ['extra','security']:
        deltas.merge(deltas.read(folder/group/'bsl.json.gz'),active,base)
    groups = mission_cases.GROUPS
    check(len(set(groups))==len(groups)==10,'flight case count')
    data = deltas.read(folder/'mission_cases/bsl.json.gz')
    prior.controls(folder,data,'mission_cases',groups)
    sources = prior.collect(data,base,groups)
    results.update(prior.score_cases(folder,base,active,sources,'flight'))
    before,after = [list(csv.DictReader(io.StringIO(results[stage+'-gains.csv'].decode())))
                    for stage in ['security','flight']]
    check(len(before)==len(after),'scope')
    for a,b in zip(before,after):
        check(all(a[k]==b[k] for k in ('configuration','scope','operands'))
              and a['after']==b['before'],b)
        if b['configuration']=='bsl' and b['scope']=='all':
            check((b['operands'],b['before'])==('11021','1085'),'remeasured baseline')
    results['remaining.csv'] = outstanding(results['flight-effects.csv.gz'])
    return results


def outstanding(ledger):
    """Index the current component ledger without pooling any translation units."""
    # Keep repeated header instantiations separate in the ledger. This index
    # groups outstanding work by source and function without deduplicating it.
    raw = gzip.decompress(ledger).decode()
    gaps = Counter((r['file'],r['function'],r['after']) for r in csv.DictReader(io.StringIO(raw))
                   if r['after']!='3')
    counts = Counter()
    for (path,func,_),num in gaps.items():
        counts[path,func] += num
    index = [['file','function','open','no_outcome','mask_1_only','mask_2_only']]
    for (path,func),n in sorted(counts.items(),key=lambda x:(-x[1],x[0])):
        index.append([path,func,n,*[gaps[path,func,m] for m in ('0','1','2')]])
    return prior.encode(index)


def verify(folder,write=False):
    """Validate the three evidence layers and include every file in the manifest."""
    for name,raw in tables(folder).items():
        file = folder/name
        if write:
            file.write_bytes(raw)
        decode = gzip.decompress if name.endswith('.gz') else bytes
        check(decode(raw)==decode(file.read_bytes()),name)
    deltas.replay(folder,write)


if __name__=='__main__':
    verify(Path(sys.argv[1]),sys.argv[2:]==['--write'])
