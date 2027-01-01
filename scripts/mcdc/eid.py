# SPDX-License-Identifier: Apache-2.0
"""Exhaustively challenge small EID and range boundaries against each actual BPLib .so."""
import ctypes as c
from itertools import product
import os
from pathlib import Path
import sys

from run import PROFILES,run


class Eid(c.Structure):
    """Five consecutive uint64_t fields in bplib_eid.h."""
    _fields_=[(key,c.c_uint64) for key in ('scheme','form','allocator','node','service')]


class Pattern(c.Structure):
    """Bounds in maximum, minimum order as declared in bplib_eid.h."""
    _fields_=[(key,c.c_uint64) for key in ('scheme','form','amax','amin','nmax','nmin','smax','smin')]


def exercise(file):
    """Check positive and negative cases including single-field changes and malformed ranges."""
    lib=c.CDLL(str(file),mode=os.RTLD_LAZY|os.RTLD_LOCAL)
    checks=0

    def verify(name,expected,*args):
        """Compare the native result with the independent test oracle."""
        nonlocal checks
        function=getattr(lib,'BPLib_EID_'+name)
        function.restype=c.c_bool
        if function(*(c.byref(x) if x is not None else None for x in args))!=expected:
            raise ValueError((name,expected,checks))
        checks+=1

    example=Eid(2,3,1,1,1)
    for key in ['IsMatch','NodeIsMatch']:
        for a,b in [(None,example),(example,None),(None,None)]:
            verify(key,False,a,b)
    verify('IsValid',False,None)
    verify('PatternIsValid',False,None)
    verify('PatternIsMatch',False,example,None)
    verify('PatternIsMatch',False,None,Pattern())
    for scheme,form,a,n,s in product(range(3),(0,2,3),range(3),range(3),range(3)):
        eid=Eid(scheme,form,a,n,s)
        valid=(scheme==1 and form==2 and a==n==s==0) or (
            scheme==2 and (form==3 or (form==2 and a==0)) and (n>0 or a==s==0))
        verify('IsValid',valid,eid)
        same=(scheme,form,a,n)==(2,3,1,1)
        verify('NodeIsMatch',same,eid,example)
        verify('IsMatch',same and s==1,eid,example)
    for scheme,form in product(range(3),(0,2,3)):
        for bounds in product(range(3),repeat=6):
            p=Pattern(scheme,form,*bounds)
            ranges=[range(lo,hi+1) for hi,lo in zip(bounds[::2],bounds[1::2])]
            valid=not any(bounds) or (all(ranges) and scheme==2 and p.nmax>0 and
                     ((form==3 and p.amax>0) or (form==2 and p.amax==0)))
            verify('PatternIsValid',valid,p)
            for endpoint in [example,Eid(2,2,0,1,1)]:
                match=valid and scheme==2 and form==endpoint.form and all(
                    value in r for value,r in zip([endpoint.allocator,1,1],ranges))
                verify('PatternIsMatch',match,endpoint,p)
    print('PASS: EID assertions',checks)


def collect(root,profile):
    """Use a private process and the same counter relocation as the five-node trials."""
    library=root/profile/'cfs/native/default/apps/bplib/bplib.so'
    cmd=[sys.executable,'-B',__file__,str(library)]
    if not run(root,profile,'abi','eid',cmd,{}):
        raise ValueError(profile)


if __name__=='__main__':
    if len(sys.argv)==2:
        exercise(Path(sys.argv[1]).resolve())
    elif sys.argv[2] in PROFILES[1:]:
        collect(Path(sys.argv[1]).resolve(),sys.argv[2])
    else:
        raise ValueError('provide a native BPLib object or a campaign root and profile')
