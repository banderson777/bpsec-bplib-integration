# SPDX-License-Identifier: Apache-2.0
"""Drive signed per-hop CCS on packet contacts and a separate endpoint BPK1 trial."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
from run import SRC,mission,run,PROFILES


def execute(mode):
    """Reuse the five-node oracle and issue each process only its own adjacent keys."""
    sys.path.insert(0,str(SRC/'demo'))
    import test_five_node as driver
    popen=subprocess.Popen
    prepare=driver.prepare
    directory=Path(sys.argv[sys.argv.index('--run-dir')+1])
    pq=mode=='pq'

    def setup(runtime,*args):
        """Install fresh public pins and private endpoint material for the BPK1 profile."""
        prepare(runtime,*args)
        if pq:
            for alg,node,key in [('ML-DSA-65',1,'sign'),('ML-KEM-768',5,'kem')]:
                private=runtime/f'node{node}'/(key+'.pem')
                public=runtime/f'node{6-node}'/(key+'.pub')
                (private.parent/'video.key').unlink()
                subprocess.run(['openssl','genpkey','-algorithm',alg,'-out',private],check=True)
                subprocess.run(['openssl','pkey','-in',private,'-pubout','-out',public],check=True)

    def spawn(command,*args,**opts):
        """Supply one unique signing key per edge without modifying the mission code."""
        if '--node' in command:
            number=int(command[command.index('--node')+1])
            env=opts['env']
            if pq:
                env.update(BPNODE_DEMO_PQ='1',BPNODE_DEMO_SECURITY_PROFILE='experimental-combined')
            else:
                prefix='BPNODE_DEMO_'+mode.upper()
                env[prefix]='123' if mode=='spp' else '1'
                if mode=='spp':
                    env[prefix+'_TYPE']='0'
                if number>1:
                    env[prefix+'_UPSTREAM_BIB_KEY_FILE']=str(keys/str(number-1))
                if number<5:
                    env[prefix+'_DOWNSTREAM_BIB_KEY_FILE']=str(keys/str(number))
        return popen(command,*args,**opts)

    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir=directory.parent) as folder:
        keys=Path(folder)
        for n in range(1,5):
            (keys/str(n)).write_bytes(os.urandom(64))
        with patch.object(driver,'prepare',setup),patch.object(subprocess,'Popen',spawn):
            driver.main()
    for node in range(1,6):
        log=(directory/f'node{node}.log').read_text(errors='replace')
        if pq:
            if ('installed ML-KEM-768 ML-DSA-65' in log)!=(node in (1,5)):
                raise ValueError(('BPK1 endpoints',node))
        else:
            prefix='DEMO '+mode.upper()
            if (prefix+' authenticated custody enabled' not in log or
                (node>1 and prefix+' signed CCS' not in log) or
                (node<5 and prefix+' verified CCS' not in log) or prefix+' rejected' in log):
                raise ValueError(('custody verification',node))
    print('PASS: verified native security mode',mode)


def qualify(root,profile,port):
    """Challenge each supported mode in its own IPC namespace and runtime tree."""
    _,_,template,_=next(mission(root,profile,port))
    modes=[]
    if profile in ('spp','full','pq'):
        modes.append('spp')
    if profile=='pq':
        modes.append('pq')
    if profile in ('packet','full','pq','epp','spp'):
        modes.append('epp')
    if profile in ('packet','full','pq','ltp'):
        modes.append('ltp')
    for mode in modes:
        name='signed-'+mode
        command=template.copy()
        index=command.index('demo/test_five_node.py')
        command[index:index+1]=[__file__,mode]
        command[command.index('--run-dir')+1]=str(root/'runtime'/profile/name)
        if not run(root,profile,'flight',name,command,{}):
            raise ValueError((profile,name))


if __name__=='__main__':
    if sys.argv[1] in ('spp','epp','ltp','pq'):
        execute(sys.argv.pop(1))
    elif sys.argv[2] in PROFILES[1:]:
        qualify(Path(sys.argv[1]).resolve(),sys.argv[2],int(sys.argv[3]))
    else:
        raise ValueError('invalid build')
