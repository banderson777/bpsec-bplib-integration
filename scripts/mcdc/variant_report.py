# SPDX-License-Identifier: Apache-2.0
"""Reconstruct the variant and rule contributions using the measured GCC objects."""
import csv
import gzip
import io
from pathlib import Path
import sys

import deltas
import flight_report as previous
import security_report as prior
import variant_cases
from report import check
from score import aggregate, encode


def component(results):
    """Reconcile each operand with the immediately preceding, independently measured layer."""
    def rows(label):
        """Read the component-only operand ledger in object and decision order."""
        raw = gzip.decompress(results[label+'-effects.csv.gz']).decode()
        return csv.DictReader(io.StringIO(raw))

    names = variant_cases.GROUPS
    summary = {name:[0,0,0] for name in names}
    paired = added = total = 0
    for a,b in zip(rows('flight'),rows('variant'),strict=True):
        check(all(a[k]==b[k] for k in ['object','file','line','function','ordinal','operand'])
              and a['after']==b['before'],'operand drift')
        initial,final = int(a['after']),int(b['after'])
        check(0<=initial<=final<=3 and (final & initial)==initial,'outcome loss')
        total += 1
        paired += initial==3
        added += initial!=3 and final==3
        merged = initial
        contributors = {}
        for token in b['new_outcomes'].split():
            name,bits = token.split(':')
            mask = int(bits)
            check(name in names and name not in contributors and 0<mask<=3 and not mask&initial,token)
            contributors[name] = mask
            merged |= mask
        check(merged==final,'missing evidence')
        for name,mask in contributors.items():
            other = initial
            for label,bits in contributors.items():
                if label!=name:
                    other |= bits
            counts = summary[name]
            counts[0] += 1
            counts[1] += (initial|mask)==3
            counts[2] += final==3 and other!=3
    check((total,paired)==(11021,1404) and added>0,'component baseline')
    counts = list(csv.DictReader(io.StringIO(results['variant-gains.csv'].decode())))
    row, = [r for r in counts if r['configuration']=='bsl' and r['scope']=='all']
    check(int(row['gain'])==added and int(row['open'])==total-paired-added,'gain reconciliation')
    return encode([['case','operands_with_new_bits','paired_if_added_alone','pairs_lost_if_removed'],
                   *[[name,*values] for name,values in sorted(summary.items())]])


def tables(folder):
    """Load the complete preceding campaign again before applying the eight new cases."""
    results = previous.tables(folder)
    base = deltas.read(folder/'data/bsl-security.json.gz')
    active = aggregate(base,base['tests'])
    for group in ('extra','security','mission_cases'):
        deltas.merge(deltas.read(folder/group/'bsl.json.gz'),active,base)
    data = deltas.read(folder/'variant_cases/bsl.json.gz')
    names = variant_cases.GROUPS
    check(len(set(names))==len(names)==8,'incomplete case plan')
    prior.controls(folder,data,'variant_cases',names)
    sources = prior.collect(data,base,names)
    results.update(prior.score_cases(folder,base,active,sources,'variant'))
    results['case-effects.csv'] = component(results)
    results['remaining.csv'] = previous.outstanding(results['variant-effects.csv.gz'])
    return results


def verify(folder,write=False):
    """Recheck every previous test, the independent contributions and the campaign manifest."""
    for name,raw in tables(folder).items():
        file = folder/name
        if write:
            file.write_bytes(raw)
        decode = gzip.decompress if name.endswith('.gz') else bytes
        check(decode(raw)==decode(file.read_bytes()),name)
    deltas.replay(folder,write)


if __name__=='__main__':
    verify(Path(sys.argv[1]),sys.argv[2:]==['--write'])
