# SPDX-License-Identifier: Apache-2.0
"""Run additional native missions without mixing decisions from different builds."""
from pathlib import Path
import sys
from run import mission,run,PROFILES


def challenge(root,profile,port):
    """Check source IV uniqueness across restart, a lost final CCS, and delayed LTP."""
    _,_,template,_=next(mission(root,profile,port))
    scenarios=[('source-restart',['--audit-ivs-across-node1-restart'],{}),
               ('lost-ccs',['--drop-ccs-node','5'],{})]
    if profile in ('ltp','packet','full','pq'):
        scenarios.append(('delayed-ltp',['--ltp-delay-ms','20'],{'BPNODE_DEMO_LTP':'1'}))
    for name,args,env in scenarios:
        command=template.copy()
        command[command.index('--run-dir')+1]=str(root/'runtime'/profile/name)
        command[command.index('--bundles')+1]='12'
        if not run(root,profile,'flight',name,command+args,env):
            raise ValueError((profile,name))


if __name__=='__main__':
    if sys.argv[2] not in PROFILES[1:]:
        raise ValueError('expected mission build')
    challenge(Path(sys.argv[1]).resolve(),sys.argv[2],int(sys.argv[3]))
