# SPDX-License-Identifier: Apache-2.0
"""Read GCC 14 condition counters, including zero-hit objects from linked native images."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from run import SRC, PROFILES, digest


def check(valid,label):
    """Reject unexpected counter shapes and incomplete evidence even under python -O."""
    if not valid:
        raise ValueError(label)


def mask(condition):
    """Encode the independent false and true outcomes in successive bits per operand."""
    total=condition['count']
    check(total>0 and total%2==0,condition)
    bits=(1<<total)-1
    for side,field in enumerate(('not_covered_false','not_covered_true')):
        for index in condition[field]:
            check(0<=index<total//2 and bits&(1<<(2*index+side)),condition)
            bits^=1<<(2*index+side)
    check(bits.bit_count()==condition['covered'],condition)
    return total//2,bits


def component(path):
    """Identify production sources, keeping the mission security bridge separately visible."""
    if path.startswith('bpnode/fsw/'):
        return 'BPNode'
    if path.startswith('bplib/') and '/unit-test/' not in path:
        return 'BPLib'
    if path.startswith('BSL/src/'):
        return 'BSL'
    if path.startswith('integration/bplib_'):
        return 'adapter'
    return None


def decode(data):
    """Keep distinct compiler records on one line and in each translation unit."""
    check(data['format_version']=='2',data['format_version'])
    values={}
    for source in data['files']:
        path=Path(source['file'])
        if not path.is_relative_to(SRC):
            continue
        name=path.relative_to(SRC).as_posix()
        if not component(name):
            continue
        for line in source['lines']:
            for ordinal,condition in enumerate(line['conditions']):
                width,bits=mask(condition)
                key=(name,line['line_number'],line.get('function_name',''),ordinal,width)
                check(key not in values,('duplicate decision',key))
                values[key]=bits
    return values


def read_gcno(note,counts=None):
    """Use a private note/data pair. Missing counter files are allowed only for inventory."""
    with tempfile.TemporaryDirectory() as work:
        obj=Path(work)/'input.gcno'
        obj.symlink_to(note)
        if counts is not None:
            obj.with_suffix('.gcda').symlink_to(counts)
        child=subprocess.run(['gcov','-jgt',str(obj)],capture_output=True,text=True,check=True)
        if counts is None:
            check(child.stderr.strip()==str(obj.with_suffix('.gcda'))+
                  ':cannot open data file, assuming not executed',child.stderr)
        else:
            check(not child.stderr,child.stderr)
        return decode(json.loads(child.stdout))


def library_objects(root,profile,images):
    """Use GCC registrations embedded in the actual shared libraries, never only hit files."""
    libs=sorted((root/'bsl/src').glob('libbsl_*.so'))
    check(len(libs)==7,'incomplete BSL library set')
    native=profile.startswith('mission-')
    if native:
        libs=[]
    if profile!='bsl':
        build=root/profile
        apps=build/'cfs/native/default/apps'
        libs.extend([apps/n/(n+'.so') for n in ('bpnode','bplib')])
        if not native:
            libs.append(build/'integration/libbplib_bsl_security.so')
    objects=set()
    for lib in libs:
        names=re.findall(rb'(/[a-zA-Z0-9_./+-]+\.gcda)\0',lib.read_bytes())
        check(names,lib)
        images[lib.name]=dict(sha256=digest(lib),units=len(names))
        for name in names:
            note=Path(name.decode()).with_suffix('.gcno')
            check(note.is_relative_to(root) and note.is_file(),note)
            objects.add(note)
    return objects


def acquire(root,profile,suite):
    """Capture the entire linked inventory and every passing test independently."""
    images={}
    if suite in ('flight','security','abi','native','module'):
        notes=library_objects(root,profile,images)
        if suite=='abi':
            notes={n for n in notes if '/apps/bplib/' in str(n)}
            images={'bplib.so':images['bplib.so']}
    elif suite=='integration':
        notes=set((root/profile/'integration').rglob('*.gcno'))
        notes.update(library_objects(root,'bsl',images))
    else:
        build=root/profile/'cfs/native/default/apps'
        notes={p for p in build.rglob('*.gcno') if '/unit-test/' in str(p)
               and ('/utobj_bplib' in str(p) or '-object.dir/' in str(p))}
    check(notes,'no object inventory')
    tests={}
    paths=sorted((root/'cases'/profile/suite).glob('*/record.json'))
    check(paths,(profile,suite))
    for path in paths:
        entry=json.loads(path.read_bytes())
        check((entry['test'],entry['profile'],entry['suite'])==(path.parent.name,profile,suite)
              and entry['valid'] and entry['exit']==0 and digest(path.parent/'log')==entry['log_sha256'],path)
        files=entry.pop('counters')
        for file,sha in files.items():
            check(digest(path.parent/'counters'/file)==sha,file)
            if suite in ('flight','abi','native','module'):
                check((root/file).with_suffix('.gcno') in notes,('unlisted flight object',file))
        entry.update(metadata=digest(path),files=len(files),effects={})
        tests[entry['test']]=entry
        entry['files_by_path']=files
    objects=[]
    for note in sorted(notes):
        key=str(note.relative_to(root).with_suffix('.gcda'))
        name=key.replace(str(SRC).lstrip('/'),'SOURCE')
        check('/home/' not in name,name)
        inventory=read_gcno(note)
        check(not any(inventory.values()),key)
        index=len(objects)
        objects.append(dict(object=name,sha256=digest(note),sites=list(inventory)))
        cache={}
        for path in paths:
            case=tests[path.parent.name]
            token=case['files_by_path'].get(key)
            if token and inventory:
                if token not in cache:
                    seen=read_gcno(note,path.parent/'counters'/key)
                    check(inventory.keys()==seen.keys(),('changed site inventory',name))
                    cache[token]=[(i,seen[k]) for i,k in enumerate(inventory) if seen[k]]
                case['effects'][index]=dict(sha256=token,masks=cache[token])
    for case in tests.values():
        del case['files_by_path']
    return dict(profile=profile,suite=suite,images=images,objects=objects,tests=tests,
                compiler=(root/profile/'compiler.txt').read_text().splitlines()[0],
                gcov=subprocess.check_output(['gcov','--version'],text=True).splitlines()[0])


def main():
    """Write one path-independent result per execution context and build."""
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('profile',choices=PROFILES+tuple('mission-'+p for p in PROFILES[1:-1]))
    parser.add_argument('suite',choices=('flight','integration','unit','security','abi','native','module'))
    args=parser.parse_args()
    result=acquire(args.root.resolve(),args.profile,args.suite)
    args.output.mkdir(exist_ok=True)
    file=args.output/(args.profile+'-'+args.suite+'.json.gz')
    data=json.dumps(result,sort_keys=True,separators=(',',':')).encode()
    with file.open('xb') as out:
        out.write(gzip.compress(data,mtime=0))
    print(file.name,len(result['tests']),len(result['objects']),
          sum(len(item['sites']) for item in result['objects']),flush=True)


if __name__=='__main__':
    main()
