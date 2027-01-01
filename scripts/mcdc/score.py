# SPDX-License-Identifier: Apache-2.0
"""Independently reconstruct GCC condition coverage by module and execution context."""
from collections import Counter,defaultdict
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
from report import PROFILES,check,component


def encode(rows):
    """Generate stable CSV independent of platform newline handling."""
    output=io.StringIO()
    csv.writer(output,lineterminator='\n').writerows(rows)
    return output.getvalue().encode()


def expected(profile):
    """Enumerate the required five-node cases independently of the acquisition code."""
    names={'transfer','restart','storage','wrong-key','missing-bcb','tamper','lost-ccs','source-restart'}
    if profile in ('ltp','packet','full','pq'):
        names.update(['ltp','delayed-ltp','signed-ltp'])
    if profile in ('packet','epp','spp','full','pq'):
        names.update(['epp','signed-epp'])
    if profile in ('packet','full','pq'):
        names.add('ltp-epp')
    if profile in ('spp','full','pq'):
        names.add('signed-spp')
    if profile=='pq':
        names.add('signed-pq')
    return names


def inventory(data):
    """Reject omissions, stray masks and cross-suite identities before scoring."""
    profile,suite=data['profile'],data['suite']
    tests=data['tests']
    if suite=='native':
        check(set(tests)=={'startup','commands'} and set(data['images'])=={'bpnode.so','bplib.so'},profile)
    elif suite=='module':
        required={'eid','tcp_cla_regression','tcp_cla_smoke'}
        for mode,profiles in [('epp',('epp','packet','spp','full')),('ltp',('packet','ltp','full')),
                              ('spp_api_test',('spp','full'))]:
            if profile.removeprefix('mission-') in profiles:
                required.add(mode)
        check(set(tests)==required,(profile,set(tests)))
    elif suite=='flight':
        check(set(tests)==expected(profile),(profile,tests.keys()))
        check(len(data['images'])==10,'module inventory')
    else:
        required=dict(security=16,unit=39,abi=1,
                      integration=dict(zip(PROFILES,[0,47,52,51,49,51,54,54]))[profile])
        check(len(tests)==required[suite],(profile,suite,len(tests)))
    for name,test in tests.items():
        check((test['profile'],test['suite'],test['test'])==(profile,suite,name)
              and test['valid'] and test['exit']==0 and test['elapsed_us']>0,name)
        for index,entry in test['effects'].items():
            check(0<=int(index)<len(data['objects']),index)
            sites=data['objects'][int(index)]['sites']
            check(len({k for k,m in entry['masks']})==len(entry['masks']),name)
            for k,m in entry['masks']:
                check(0<=k<len(sites) and 0<m<4**sites[k][-1],(index,k,m))
    return tests


def tally(mask,width):
    """Count complete independent pairs and GCC outcomes separately."""
    return sum((mask>>(2*i))&3==3 for i in range(width)),mask.bit_count()


def aggregate(data,names):
    """Combine effects only for one precise build object and source record."""
    totals=defaultdict(int)
    for name in names:
        for key,item in data['tests'][name]['effects'].items():
            obj=data['objects'][int(key)]
            for index,value in item['masks']:
                totals[obj['object'],obj['sha256'],index]|=value
    return totals


def summarize(folder):
    """Keep the narrower flight metric and the exact shared-object supplement distinct."""
    summary=[['profile','suite','component','decisions','operands','baseline_pairs','paired',
              'percent','unpaired','outcomes','possible_outcomes','same_object_supplemented']]
    tests=[['profile','suite','case','files','elapsed_us','log_sha256','record_sha256']]
    gaps=[['profile','suite','component','object_index','file','line','function','ordinal',
           'operands','mask','supplemented_mask']]
    runs={}
    for file in sorted((folder/'data').glob('*.json.gz')):
        data=json.loads(gzip.decompress(file.read_bytes()))
        key=(data['profile'],data['suite'])
        check(file.name=='-'.join(key)+'.json.gz' and key not in runs,file)
        for name,item in inventory(data).items():
            tests.append([*key,name,item['files'],item['elapsed_us'],item['log_sha256'],item['metadata']])
        runs[key]=data
    needed={('bsl','security')}|{(p,s) for p in PROFILES[1:] for s in ('abi','flight','integration','unit')}
    needed.update(('mission-'+p,s) for p in PROFILES[1:-1] for s in ('native','module'))
    check(set(runs)==needed,needed^set(runs))
    for (profile,suite),data in sorted(runs.items()):
        base=aggregate(data,['transfer'] if suite=='flight' else ['startup']) \
            if suite in ('native','flight') else Counter()
        active=aggregate(data,data['tests'])
        extra=defaultdict(int)
        if suite=='native':
            other=runs[profile,'module']
            check(other['images']==data['images'] and other['objects']==data['objects'],profile)
            extra.update(aggregate(other,other['tests']))
        if suite=='flight':
            for key in [('bsl','security'),(profile,'integration'),(profile,'abi')]:
                other=runs[key]
                for filename,identity in other['images'].items():
                    check(identity==data['images'][filename],filename)
                for identity,bits in aggregate(other,other['tests']).items():
                    extra[identity]|=bits
        groups=defaultdict(Counter)
        for i,obj in enumerate(data['objects']):
            for j,site in enumerate(obj['sites']):
                name,line,function,ordinal,width=site
                key=obj['object'],obj['sha256'],j
                comp=component(name)
                check(comp and 0<width<=64,(name,width))
                bits=active[key]
                merged=bits|extra[key]
                paired,outcomes=tally(bits,width)
                groups[comp].update(decisions=1,operands=width,baseline=tally(base[key],width)[0],
                                    paired=paired,outcomes=outcomes,supplement=tally(merged,width)[0])
                gaps.append([profile,suite,comp,i,name,line,function,ordinal,width,hex(bits),hex(merged)])
        if suite=='native':
            check(set(groups)=={'BPNode','BPLib','adapter'},profile)
        if suite=='flight':
            check(set(groups)=={'adapter','BPNode','BPLib','BSL'},profile)
        for comp,row in sorted(groups.items()):
            n,p=row['operands'],row['paired']
            summary.append([profile,suite,comp,row['decisions'],n,
                            row['baseline'] if suite in ('native','flight') else '',p,f'{100*p/n:.3f}',n-p,
                            row['outcomes'],2*n,row['supplement'] if suite in ('native','flight') else ''])
    return {'summary.csv':encode(summary),'tests.csv':encode(tests),
            'decisions.csv.gz':gzip.compress(encode(gaps),mtime=0)}


def verify(folder,write):
    """Replay all tables and check the publication manifest against the saved acquisition."""
    for name,content in summarize(folder).items():
        path=folder/name
        if write:
            path.write_bytes(content)
        read=gzip.decompress if name.endswith('.gz') else bytes
        check(read(path.read_bytes())==read(content),name)
    lines=[]
    for path in sorted(folder.rglob('*')):
        if path.is_file() and path.name!='SHA256SUMS':
            lines.append(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.relative_to(folder).as_posix())
    listing='\n'.join(lines)+'\n'
    if write:
        (folder/'SHA256SUMS').write_text(listing)
    check((folder/'SHA256SUMS').read_text()==listing,'checksum mismatch')


if __name__=='__main__':
    verify(Path(sys.argv[1]),sys.argv[2:]==['--write'])
