# SPDX-License-Identifier: Apache-2.0
"""Replay same-object GCC contributions without combining profiles or counting stubs."""
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys
from expand import MODES
from report import check, PROFILES
from run import SRC
from stage import check_evidence
from score import aggregate, encode, inventory, tally, verify


def read(path):
    """Read a compressed, path-independent acquisition."""
    return json.loads(gzip.decompress(path.read_bytes()))


def expected(profile):
    """Require complete sets of caller invocations on each build."""
    if profile == 'bsl':
        return {'policy_'+k for k in ('params','roles','schema','fields','bits','tree')}
    return {name+('_'+mode if mode else '') for name, modes in MODES.items() for mode in modes}


def merge(data, active, base):
    """Require identical image hashes and notes before adding any effects."""
    for key in ('objects','images','compiler','gcov','profile'):
        check(data[key]==base[key], (base['profile'],key))
    for key, mask in aggregate(data, data['tests']).items():
        active[key] |= mask


def compare_hosts(root):
    """Recheck the two case ledgers against package digests, including all deployed libraries."""
    check((root/'alma.csv').read_bytes()==(root/'parity.csv').read_bytes(), 'different host results')
    public = read(root/'portable.json.gz')
    pairs = set()
    with (root/'parity.csv').open() as stream:
        for row in csv.DictReader(stream):
            profile, case = row['profile'], row['case']
            files, jobs = public[profile]
            raw = (json.dumps(files,sort_keys=True)+'\n').encode()
            check(hashlib.sha256(raw).hexdigest()==row['inputs_sha256'], 'portable inputs')
            check(hashlib.sha256(json.dumps(jobs,sort_keys=True).encode()).hexdigest()==files['jobs.json'],
                  'case arguments')
            check((profile,case) not in pairs and files[jobs[case][0]]==row['caller_sha256']
                  and row['exit']=='0',case)
            pairs.add((profile,case))
    for profile,(files,jobs) in public.items():
        check(set(jobs)==expected(profile),profile)
        images = read(root/'extra'/(profile+'.json.gz'))['images']
        for name in (images if profile=='bsl' else ['bplib.so']):
            check(files[name+('.0' if profile=='bsl' else '')]==images[name]['sha256'],name)
    return pairs


def linked_security(root):
    """Count the one common BSL build in each demo separately, with and without policy tests."""
    lines = [['profile','operands','five_node','plus_unit_and_integration','plus_new_policy','gain']]
    added = read(root/'extra/bsl.json.gz')
    policies = aggregate(added,added['tests'])
    units = read(root/'data/bsl-security.json.gz')
    for p in PROFILES[1:]:
        flight = read(root/'data'/(p+'-flight.json.gz'))
        integration = read(root/'data'/(p+'-integration.json.gz'))
        active = aggregate(flight,flight['tests'])
        supplemented = defaultdict(int,active)
        for source in [integration,units]:
            for key, value in aggregate(source,source['tests']).items():
                supplemented[key] |= value
        for name, image in added['images'].items():
            check(flight['images'][name]==image==integration['images'][name],name)
        initial = prior = final = total = 0
        for obj in added['objects']:
            check(obj in flight['objects'] and obj in integration['objects'],'unmatched notes')
            for i,site in enumerate(obj['sites']):
                key = obj['object'], obj['sha256'], i
                width = site[-1]
                total += width
                initial += tally(active[key],width)[0]
                prior += tally(supplemented[key],width)[0]
                final += tally(supplemented[key]|policies[key],width)[0]
        lines.append([p,total,initial,prior,final,final-prior])
    return lines


def replay(root, write):
    """Show both operand witnesses and deficits by production file and build."""
    check_evidence(root,SRC,'44ae0313648390e6865106eac9da8221a117ac06',7842,31)
    with (root/'controls.csv').open() as handle:
        controls = list(csv.DictReader(handle))
    check(Counter(row['suite'] for row in controls)=={'nat-tests':52,'valgrind':16} and
          len({(row['suite'],row['test']) for row in controls})==68 and
          all(row['outcome']=='pass' and (row['suite']!='valgrind' or row['valgrind_errors']=='0')
              for row in controls),'control trials')
    table = [['profile','component','conditions','before','after','gain','open','percent']]
    ledger = [['profile','component','object_index','file','line','function','ordinal','operand',
               'before','after','new_case_contributors']]
    cases = [['profile','case','elapsed_us','counters','record_sha256','log_sha256']]
    profiles = [*PROFILES, *['mission-'+p for p in PROFILES[1:-1]]]
    check({p.name for p in (root/'extra').glob('*.json.gz')} == {p+'.json.gz' for p in profiles},
          'extra profile inventory')
    for profile in profiles:
        native = profile.startswith('mission-')
        suite = 'native' if native else 'security' if profile=='bsl' else 'flight'
        base = read(root/'data'/f'{profile}-{suite}.json.gz')
        inventory(base)
        before = aggregate(base,base['tests'])
        if native:
            other = read(root/'data'/f'{profile}-module.json.gz')
            inventory(other)
            merge(other,before,base)
        elif profile != 'bsl':
            # ABI covers the same BPLib, but its report omits the other libraries.
            other = read(root/'data'/f'{profile}-abi.json.gz')
            inventory(other)
            check(other['images']['bplib.so']==base['images']['bplib.so'], 'ABI mismatch')
            for key,value in aggregate(other,other['tests']).items():
                before[key] |= value
        extra = read(root/'extra'/(profile+'.json.gz'))
        check(extra['suite']=='security' and set(extra['tests'])==expected(profile),profile)
        contributors = defaultdict(list)
        for name,t in sorted(extra['tests'].items()):
            check(t['profile']==profile and t['test']==name and t['valid'] and t['exit']==0
                  and t['files']>0 and t['effects'] and t['suite']=='security',name)
            cases.append([profile,name,t['elapsed_us'],t['files'],t['metadata'],t['log_sha256']])
            for index,item in t['effects'].items():
                check(0<=int(index)<len(extra['objects']),index)
                obj = extra['objects'][int(index)]
                check(len(dict(item['masks']))==len(item['masks']),name)
                for i,bits in item['masks']:
                    check(0<=i<len(obj['sites']) and 0<bits<4**obj['sites'][i][-1],name)
                    contributors[obj['object'],obj['sha256'],i].append((name,bits))
        after = defaultdict(int,before)
        merge(extra,after,base)
        groups = defaultdict(Counter)
        for n,obj in enumerate(base['objects']):
            for j,(path,line,function,ordinal,width) in enumerate(obj['sites']):
                if profile=='bsl':
                    check(path.startswith('BSL/src/'),path)
                    component = 'BSL'
                elif path.startswith('bplib/bpa/stor/'):
                    component = 'storage'
                elif path.startswith('bplib/bpa/ct/'):
                    component = 'custody'
                else:
                    continue
                key = obj['object'],obj['sha256'],j
                groups[component].update(total=width, old=tally(before[key],width)[0],
                                         new=tally(after[key],width)[0])
                for i in range(width):
                    a,b = (mask[key] >> (2*i) & 3 for mask in (before,after))
                    delta = b & ~a
                    proofs = ' '.join(f'{case}:{(bits>>(2*i))&delta}' for case,bits in contributors[key]
                                      if (bits>>(2*i)) & delta)
                    ledger.append([profile,component,n,path,line,function,ordinal,i+1,a,b,proofs])
        check(set(groups)==({'BSL'} if profile=='bsl' else {'storage','custody'}),profile)
        for component,r in sorted(groups.items()):
            n,a,b = r['total'],r['old'],r['new']
            check(0<=a<b<=n,(profile,component,a,b,n))
            table.append([profile,component,n,a,b,b-a,n-b,f'{100*b/n:.3f}'])
    check(compare_hosts(root)=={(r[0],r[1]) for r in cases[1:]},'portable case inventory')
    for file, rows in [('security.csv',linked_security(root)),('gains.csv',table), ('supplement.csv',cases), ('effects.csv.gz',ledger)]:
        path = root/file
        content = encode(rows)
        compressed = file.endswith('.gz')
        if write:
            path.write_bytes(gzip.compress(content,mtime=0) if compressed else content)
        check((gzip.decompress(path.read_bytes()) if compressed else path.read_bytes())==content,file)
    verify(root,write)


if __name__=='__main__':
    replay(Path(sys.argv[1]),sys.argv[2:]==['--write'])
