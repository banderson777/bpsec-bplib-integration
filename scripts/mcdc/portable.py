# SPDX-License-Identifier: Apache-2.0
"""Replay identical C libraries, test executables and inputs using a private Linux loader."""
import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from expand import prepare
from report import check
from run import digest, PROFILES

PROFILES95 = [*PROFILES, *['mission-'+p for p in PROFILES[1:-1]]]


def bundle(root, dest, profile):
    """Keep libraries read-only to the test and make caller dependencies relocatable."""
    work = dest/profile
    if profile == 'bsl':
        shutil.copytree(root/'extra/bsl', work, ignore=shutil.ignore_patterns('Testing','*.cmake','*.log'))
        for lib in [*(root/'bsl/src').glob('libbsl_*.so.0'), root/'bsl/test/libbsl_test_utils.so.0']:
            shutil.copyfile(lib, work/lib.name)
    else:
        prepare(root,profile,work,portable=True)
        shutil.copyfile(root/profile/'cfs/native/default/apps/bplib/bplib.so',work/'bplib.so')
    inputs = {p.name:digest(p) for p in work.iterdir() if p.is_file()}
    (work/'hashes.json').write_text(json.dumps(inputs,sort_keys=True)+'\n')


def replay(dest, runtime, output):
    """Require local dependencies, validate input digests and check every caller's exit status."""
    lib = runtime/'lib64'
    rows = []
    for profile in PROFILES95:
        work = dest/profile
        manifest = work/'hashes.json'
        inputs = json.loads(manifest.read_bytes())
        for name, sha in inputs.items():
            check(Path(name).name==name and digest(work/name)==sha, name)
        jobs = json.loads((work/'jobs.json').read_bytes())
        loader = [lib/'ld-linux-x86-64.so.2','--inhibit-rpath','','--preload','libqcbor.so.1','--inhibit-cache','--library-path',f'{work}:{lib}']
        seen = set()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for f in work.glob('*.json'):
                shutil.copyfile(f,base/f.name)
            for key,(cmd,*args) in sorted(jobs.items()):
                env = dict(LC_ALL='C',PATH='/usr/bin:/bin',GCOV_PREFIX=str(base/key))
                if cmd not in seen:
                    paths = subprocess.check_output([*loader,'--list',work/cmd],env=env,text=True)
                    for line in paths.splitlines():
                        if ' => ' in line:
                            loaded = Path(line.split(' => ')[1].split()[0])
                            check(loaded.parent in (lib,work), line)
                    check(str(work/('libbsl_sample_pp.so.0' if profile=='bsl' else 'bplib.so')) in paths,
                          'wrong object')
                    seen.add(cmd)
                subprocess.run([*loader,work/cmd,*args],cwd=tmp,env=env,timeout=40,check=True,
                               stdout=subprocess.DEVNULL)
                check(any((base/key).rglob('*.gcda')),key)
                rows.append([profile,key,digest(manifest),inputs[cmd],0])
    with output.open('x') as dest:
        writer = csv.writer(dest,lineterminator='\n')
        writer.writerow(['profile','case','inputs_sha256','caller_sha256','exit'])
        writer.writerows(rows)


if __name__=='__main__':
    if sys.argv[1]=='pack':
        bundle(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve(), sys.argv[4])
    elif sys.argv[1]=='test':
        replay(*(Path(v).resolve() for v in sys.argv[2:]))
    else:
        raise ValueError(sys.argv[1])
