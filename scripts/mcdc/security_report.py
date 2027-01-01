# SPDX-License-Identifier: Apache-2.0
"""Score new security cases on the exact BSL objects in the current C qualification."""
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys
import deltas
from report import PROFILES, check
from run import digest, SRC
from score import aggregate, encode, inventory
from security_cases import GROUPS


def controls(folder, data, caller='security', groups=GROUPS):
    """Require the same inputs, executable and seven module hashes on both systems."""
    sec = folder/caller
    check((sec/'alma.csv').read_bytes()==(sec/'wsl.csv').read_bytes(),'portable results')
    files = json.loads((sec/'hashes.json').read_bytes())
    check(hashlib.sha256(json.dumps({g:[caller,g] for g in groups},sort_keys=True).encode()
                         ).hexdigest()==files['jobs.json'],'group arguments')
    for image, details in data['images'].items():
        check(files[image+'.0']==details['sha256'],image)
    with (sec/'alma.csv').open() as f:
        tests = list(csv.DictReader(f))
    with (sec/'memory.csv').open() as f:
        logs = list(csv.DictReader(f))
    for rows in [tests,logs]:
        check(Counter(r['case'] for r in rows)==Counter(groups),'control inventory')
    for row in tests:
        check(row['exit']=='0' and row['caller_sha256']==files[caller]
              and row['inputs_sha256']==digest(sec/'hashes.json') and row['profile']=='bsl',row)
    for row in logs:
        check(row['errors']=='0' and row['caller_sha256']==files[caller]
              and len(bytes.fromhex(row['log_sha256']))==32,row)
    driver = 'security_cases' if caller=='security' else caller
    for source in [driver+'.c',driver+'.py']:
        check(digest(SRC/'scripts/mcdc'/source)==(sec/(source+'.sha256')).read_text().strip(),source)


def collect(data, baseline, groups=GROUPS):
    """Bind mask indices to the measured compiler inventory before computing any delta."""
    check(data['profile']=='bsl' and data['suite']=='security' and
          set(data['tests'])==set(groups),'incomplete security acquisition')
    sources = defaultdict(list)
    for name,row in sorted(data['tests'].items()):
        check(row['test']==name and row['profile']=='bsl' and row['suite']=='security' and
              row['valid'] and row['exit']==0 and row['files']>0 and row['effects'],name)
        for index, masks in row['effects'].items():
            check(str(int(index))==index and 0<=int(index)<len(data['objects']),index)
            obj = data['objects'][int(index)]
            check(len(dict(masks['masks']))==len(masks['masks']),name)
            for site,bits in masks['masks']:
                check(0<=site<len(obj['sites']) and 0<bits<4**obj['sites'][site][-1],name)
                sources[obj['object'],obj['sha256'],site].append((name,bits))
    deltas.merge(data,defaultdict(int),baseline)
    return sources


def tables(folder):
    """Retain partial outcomes, paired operands and exact case contributions for every build."""
    base = deltas.read(folder/'data/bsl-security.json.gz')
    inventory(base)
    current = deltas.read(folder/'security/bsl.json.gz')
    controls(folder,current)
    sources = collect(current,base)
    prior = aggregate(base,base['tests'])
    deltas.merge(deltas.read(folder/'extra/bsl.json.gz'),prior,base)
    return score_cases(folder,base,prior,sources,'security')


def score_cases(folder,base,prior,sources,label):
    """Apply one set of new outcomes to each matching build without pooling profiles."""
    table = [['configuration','scope','operands','before','after','gain','open','percent']]
    ledger = [['object','file','line','function','ordinal','operand','before','after','new_outcomes']]
    for profile in PROFILES:
        active = defaultdict(int,prior)
        if profile!='bsl':
            for suite in ('integration','flight'):
                record = deltas.read(folder/'data'/f'{profile}-{suite}.json.gz')
                check(all(record['images'][k]==v for k,v in base['images'].items()),profile)
                check(all(o in record['objects'] for o in base['objects']),profile)
                for key,bits in aggregate(record,record['tests']).items():
                    active[key] |= bits
        counts = defaultdict(Counter)
        for obj in base['objects']:
            for site,(path,line,function,ordinal,width) in enumerate(obj['sites']):
                key = obj['object'],obj['sha256'],site
                combined = active[key]
                for _,mask in sources[key]:
                    combined |= mask
                for i in range(width):
                    lo,hi = [(m>>(2*i))&3 for m in (active[key],combined)]
                    for scope in ['all',path]:
                        counts[scope].update(total=1,before=int(lo==3),after=int(hi==3))
                    if profile=='bsl':
                        details = ' '.join(f'{n}:{b}' for n,bits in sources[key]
                                           if (b:=(bits>>(2*i))&hi&~lo))
                        ledger.append([obj['object'],path,line,function,ordinal,i+1,lo,hi,details])
        for scope,count in sorted(counts.items()):
            n,a,b = [count[k] for k in ['total','before','after']]
            if scope=='all':
                check(a<b<=n,profile)
            table.append([profile,scope,n,a,b,b-a,n-b,f'{100*b/n:.3f}'])
    return {label+'-gains.csv':encode(table),label+'-effects.csv.gz':gzip.compress(encode(ledger),mtime=0)}


def startup(folder):
    """Keep the original packet startup warning distinct from the scored run and ten repeats."""
    with (folder/'packet-repeats.csv').open() as f:
        records = list(csv.DictReader(f))
    images = deltas.read(folder/'data/mission-packet-native.json.gz')['images']
    check([row['trial'] for row in records]==['initial','scored',*map(str,range(1,11))],
          'startup observations')
    for i,row in enumerate(records):
        check(row['core_sha256']=='e66f6bf686830de913edb3031806a82555e14b812d205fc2aef75f969b700c43'
              and all(row[n+'_sha256']==images[n+'.so']['sha256'] for n in ('bplib','bpnode')),
              'startup binary')
        check(row['startup_warning']==('2' if i==0 else '0') and row['exit_app']=='0'
              and row['ready']==row['operational']=='1' and len(bytes.fromhex(row['log_sha256']))==32,
              'packet lifecycle')
    excerpt = (folder/'first-packet.txt').read_text()
    check(records[0]['log_sha256'] in excerpt and excerpt.count('Startup Sync failed')==2
          and 'BPNode Initialized' in excerpt,'initial packet evidence')


def verify(folder,write=False):
    """Replay the added tables, the original qualification gates and the complete manifest."""
    startup(folder)
    for name,raw in tables(folder).items():
        file = folder/name
        if write:
            file.write_bytes(raw)
        decode = gzip.decompress if name.endswith('.gz') else bytes
        check(decode(raw)==decode(file.read_bytes()),name)
    deltas.replay(folder,write)


if __name__=='__main__':
    verify(Path(sys.argv[1]),sys.argv[2:]==['--write'])
