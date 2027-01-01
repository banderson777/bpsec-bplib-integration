# SPDX-License-Identifier: Apache-2.0
"""Run adapter and EID checks through the actual non-demo shared objects."""
import ctypes as ct
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import tempfile
from unittest.mock import patch
import eid
from run import SRC,run


def exercise(root,profile,test):
    """Use native exported symbols. No replacement implementations or cFE stubs are linked."""
    arch=root/profile/'cfs/native/default/apps'
    library=arch/'bplib/bplib.so'
    app=arch/'bpnode/bpnode.so'
    libs=[ct.CDLL(str(p),mode=os.RTLD_LAZY|os.RTLD_GLOBAL) for p in (library,app)]
    if test=='eid':
        eid.exercise(library)
    elif test in ('ltp','epp'):
        # cFE resolves framework symbols at load time. Use lazy binding for the standalone
        # adapter tests, which never dispatch to those facilities outside of a real core.
        def opened(path):
            """Use the loaded BPNode object only for this script's single named input."""
            if path!=str(app):
                raise ValueError(path)
            return libs[1]
        target=SRC/'integration'/('test_'+test+'.py')
        with patch.object(ct,'CDLL',opened),patch.object(sys,'argv',[str(target),str(app)]):
            try:
                runpy.run_path(str(target),run_name='__main__')
            except SystemExit as result:
                if result.code!=0:
                    raise
            else:
                raise ValueError('unit runner did not exit')
    else:
        driver=SRC/'integration'/(test+'.c')
        flags=(arch/'bpnode/CMakeFiles/bpnode.dir/flags.make').read_text().splitlines()
        args=[arg for line in flags if line.startswith(('C_DEFINES =','C_INCLUDES ='))
              for arg in shlex.split(line.split('=',1)[1])]
        with tempfile.TemporaryDirectory() as work:
            output=Path(work)/'challenge.so'
            subprocess.run(['gcc','-std=gnu11','-shared','-fPIC',*args,'-UNDEBUG',
                            '-Dmain=challenge','-Iintegration',driver,'-o',output],check=True)
            harness=ct.CDLL(str(output))
            harness.challenge.argtypes=[]
            harness.challenge.restype=ct.c_int
            if harness.challenge()!=0:
                raise ValueError(test)
    print('PASS: module exports',test)


def collect(root,profile):
    """Keep each test in a separate process and counter directory."""
    tests=['eid','tcp_cla_regression','tcp_cla_smoke']
    if profile in ('ltp','packet','full'):
        tests.append('ltp')
    if profile in ('spp','epp','packet','full'):
        tests.append('epp')
    if profile in ('spp','full'):
        tests.append('spp_api_test')
    for test in tests:
        name='mission-'+profile
        command=[sys.executable,'-B',__file__,str(root),name,test]
        if not run(root,name,'module',test,command,{}):
            raise ValueError((name,test))


if __name__=='__main__':
    if len(sys.argv)==4:
        exercise(Path(sys.argv[1]),sys.argv[2],sys.argv[3])
    else:
        collect(Path(sys.argv[1]).resolve(),sys.argv[2])
