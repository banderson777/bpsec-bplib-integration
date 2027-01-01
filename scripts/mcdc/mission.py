# SPDX-License-Identifier: Apache-2.0
"""Exercise six non-demo BPNode/BPLib link configurations under the real cFE core."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time
from run import run, SRC, digest


def boot(root,profile,commands):
    """Stage fresh tables and terminate only the test's core after observing its events."""
    arch=root/profile/'cfs/native/default/apps'
    work=root/'runtime'/profile/commands
    shutil.copytree(SRC/'build/native/install/cpu1',work)
    for name in ('bpnode','bplib'):
        module=arch/name/(name+'.so')
        target=work/'cf'/module.name
        shutil.copyfile(module,target)
        if digest(target)!=digest(module):
            raise ValueError(name)
    if commands=='commands':
        flags=(arch/'bpnode/CMakeFiles/bpnode.dir/flags.make').read_text().splitlines()
        args=[arg for line in flags if line.startswith(('C_DEFINES =','C_INCLUDES ='))
              for arg in shlex.split(line.split('=',1)[1])]
        subprocess.run(['gcc','-std=c99','-Wall','-Werror','-fPIC','-shared',*args,
                        str(SRC/'scripts/mcdc/emitter.c'),'-o',str(work/'cf/probe.so')],check=True)
        with (work/'cf/cfe_es_startup.scr').open('a') as f:
            f.write('\nCFE_APP, probe, Probe_Main, PROBE, 30, 262144, 0x0, 0;\n')
    log=work/'console'
    env=dict(os.environ,CFE_RAM_MOUNT='/ram1')
    with log.open('xb') as out,subprocess.Popen(
            ['stdbuf','-oL','-eL','./core-cpu1','-C','1','-N','node1'],cwd=work,env=env,
            stdout=out,stderr=subprocess.STDOUT) as proc:
        try:
            end=time.monotonic()+12
            while proc.poll() is None and time.monotonic()<end:
                text=log.read_text(errors='replace')
                ready='BPNode Initialized' in text and 'entering OPERATIONAL state' in text
                if ready and (commands=='startup' or ('PROBE sent 21 commands' in text and
                        'No-op command.' in text and 'Invalid ground command code: CC = 127' in text
                        and text.count('Invalid Msg length:')==10)):
                    if 'Startup Sync failed' in text or 'called CFE_ES_ExitApp' in text:
                        raise ValueError('unexpected lifecycle')
                    break
                time.sleep(.025)
            else:
                raise ValueError('missing cFE outcome')
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    raise
    print('PASS: native cFE',profile,commands,digest(log))


def collect(root,profile):
    """Exercise real startup and then a second full startup with command dispatch."""
    for name in ('startup','commands'):
        command=['unshare','--user','--map-current-user','--ipc',sys.executable,
                 '-B',__file__,str(root),profile,name]
        if not run(root,profile,'native',name,command,{}):
            raise ValueError((profile,name))


if __name__=='__main__':
    base=Path(sys.argv[1]).resolve()
    if len(sys.argv)==4:
        boot(base,sys.argv[2],sys.argv[3])
    else:
        collect(base,'mission-'+sys.argv[2])
