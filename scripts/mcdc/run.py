# SPDX-License-Identifier: Apache-2.0
"""Acquire isolated GCC condition profiles from CTest and real five-node cFE processes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

SRC=Path(__file__).resolve().parents[2]
PROFILES=('bsl','plain','packet','ltp','epp','spp','full','pq')


def digest(path):
    """Bind logs, profile data and published metadata to exact file bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def suites(root,profile):
    """Keep the component, integration and BSL unit runners distinct."""
    directory=root/profile
    if profile=='bsl':
        yield 'security',directory,'.*',16
    else:
        yield 'unit',directory/'cfs/native/default','^coverage-(bpnode|bplib)',39
        yield 'integration',directory/'integration','.*',None


def inventory(root,profile):
    """Read CTest's own names and fail if a component suite disappears."""
    for group,build,pattern,expected in suites(root,profile):
        command=['ctest','--test-dir',str(build),'--no-tests=error']
        items=json.loads(subprocess.check_output(command+['--show-only=json-v1','-R',pattern]))['tests']
        names=[t['name'] for t in items]
        if len(set(names))!=len(names) or len(names)!=(expected or len(names)) or not names:
            raise ValueError((profile,group,names))
        if group=='integration' and 'crc_regression' not in names:
            raise ValueError('missing native C regression integration')
        for name in names:
            if not re.fullmatch(r'[\w.-]+',name):
                raise ValueError(name)
            yield group,name,command+['-V','--timeout','120','-R','^'+re.escape(name)+'$'],{}


def mission(root,profile,port):
    """Use the actual instrumented shared objects with the native CPU and mission tables."""
    build=root/profile
    arch=build/'cfs/native/default/apps'
    install=build/'install'
    if not install.exists():
        shutil.copytree(SRC/'build/native/install',install)
    for name in ('bpnode','bplib'):
        src=arch/name/(name+'.so')
        dst=install/'cpu1/cf'/src.name
        if dst.is_symlink():
            raise ValueError(dst)
        shutil.copyfile(src,dst)
        if digest(src)!=digest(dst):
            raise ValueError('different flight image')
    runs=[('transfer',[],{}),('wrong-key',['--wrong-key'],{}),
          ('tamper',['--tamper-ciphertext'],{}),('missing-bcb',['--omit-bcb'],{}),
          ('storage',['--storage-fail-node','3'],{}),('restart',['--restart-node5-after-receipt'],{})]
    if profile in ('epp','packet','spp','full','pq'):
        runs.append(('epp',[],{'BPNODE_DEMO_EPP':'1'}))
    if profile in ('ltp','packet','full','pq'):
        runs.append(('ltp',[],{'BPNODE_DEMO_LTP':'1'}))
        if profile!='ltp':
            runs.append(('ltp-epp',[],{'BPNODE_DEMO_LTP':'1','BPNODE_DEMO_EPP':'1'}))
    for name,args,env in runs:
        runtime=root/'runtime'/profile/name
        yield 'flight',name,['unshare','--user','--map-current-user','--ipc',sys.executable,
            '-B','demo/test_five_node.py','--build-dir',str(build),'--run-dir',str(runtime),
            '--port-base',str(port),'--bundles','3',*args],env


def run(root,profile,group,name,cmd,overrides):
    """Run one case in a new profile directory and retain failures before any scoring."""
    path=root/'cases'/profile/group/name
    path.mkdir(parents=True)
    prefix=path/'counters'
    prefix.mkdir()
    env={k:v for k,v in os.environ.items() if not k.startswith(('GCOV_', 'BPNODE_DEMO_'))}
    env.update(GCOV_PREFIX=str(prefix),GCOV_PREFIX_STRIP=str(len(root.parts)-1),
               GCOV_ERROR_FILE=str(path/'profiler-errors'),LC_ALL='C',**overrides)
    env['LD_LIBRARY_PATH']=str(root/'bsl/src')+':'+str(root/profile/'integration')+':'+env.get('LD_LIBRARY_PATH','')
    start=time.monotonic_ns()
    with (path/'log').open('xb') as log:
        result=subprocess.run(cmd,cwd=SRC,env=env,stdout=log,stderr=subprocess.STDOUT)
    elapsed=(time.monotonic_ns()-start)//1000
    data=(path/'log').read_text(errors='replace')
    if group=='flight':
        data+='\n'.join(p.read_text(errors='replace') for p in
                       (root/'runtime'/profile/name).glob('node*.log'))
    counters=list(prefix.rglob('*.gcda'))
    valid=result.returncode==0 and 'libgcov profiling error' not in data and \
        not (path/'profiler-errors').exists()
    if group=='module':
        valid=valid and 'PASS: module exports '+name in data and bool(counters)
    elif group=='native':
        valid=valid and 'PASS: native cFE' in data and all(any('/apps/'+n+'/' in str(f)
                       for f in counters) for n in ('bpnode','bplib'))
    elif group=='abi':
        valid=valid and 'PASS: EID assertions 20422' in data and bool(counters)
    elif group!='flight':
        valid=valid and '100% tests passed, 0 tests failed out of 1' in data
    else:
        valid=valid and 'PASS:' in data and all(any('/apps/'+n+'/' in str(f)
                       for f in counters) for n in ('bpnode','bplib'))
    record=dict(profile=profile,suite=group,test=name,exit=result.returncode,valid=valid,
                elapsed_us=elapsed,log_sha256=digest(path/'log'),
                counters={p.relative_to(prefix).as_posix():digest(p) for p in sorted(counters)})
    (path/'record.json').write_text(json.dumps(record,sort_keys=True)+'\n')
    print(profile,group,name,len(counters),'pass' if valid else 'FAIL',flush=True)
    return valid


def main():
    """Drive either the CTest cases or the separate flight workload for a single profile."""
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('profile',choices=PROFILES)
    parser.add_argument('--flight',action='store_true')
    parser.add_argument('--port',type=int,default=35200)
    a=parser.parse_args()
    root=a.root.resolve()
    jobs=mission(root,a.profile,a.port) if a.flight else inventory(root,a.profile)
    passed=[run(root,a.profile,*case) for case in jobs]
    if not passed or not all(passed):
        raise SystemExit('failed or missing cases')


if __name__=='__main__':
    main()
