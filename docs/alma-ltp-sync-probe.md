# Measuring Linux sync calls by BPNode worker

This diagnostic accompanies the [five-node durable write comparison](alma-ltp-commits.md).
Use an isolated, disposable Linux fixture. Its `five.csv` gets an extra
row, so keep it separate from a measured series. The shim calls Linux
fsync and fdatasync directly and preserves the return code and errno.
Only timestamps and thread IDs go into the node-local trace. Trace
writes and scheduling changes can affect timing. Use the clean binary
without this instrumentation for performance comparisons.

Build the five-node host as in the comparison, then run this block
from the integration root with `lab` pointing to the private directory
containing `base`. Repeat with a fresh directory for the other revision.
Use integration cb0f8a9 for both. The script below creates a temporary
instrumented driver, keeping the original driver unchanged.

```bash
set -euo pipefail
umask 077
repo=$PWD
cd "${lab:?set lab to the private workspace}"
export LD_LIBRARY_PATH="$lab/base/src/BSL/build/default/src:$QCBOR/lib"
export PYTHONPATH="$repo/scripts${PYTHONPATH:+:$PYTHONPATH}"
cat >sync.c <<'PROBE_C'
#define _GNU_SOURCE
#include <sys/syscall.h>
#include <errno.h>
#include <unistd.h>
#include <stdint.h>
#include <fcntl.h>
#include <time.h>
static __thread int output=-1;
static uint64_t now(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC,&ts); return ts.tv_sec*1000000000ULL+ts.tv_nsec; }
static int measure(int fd, int kind) {
    uint64_t begin=now();
    int rc=syscall(kind,fd);
    int saved=errno;
    uint64_t entry[]={begin,now(),(uint64_t)syscall(SYS_gettid)};
    if(output<0) output=open("syncs",O_WRONLY|O_CREAT|O_APPEND|O_CLOEXEC,0600);
    if(write(output,entry,sizeof(entry))!=sizeof(entry))_exit(89);
    errno=saved;return rc;
}
int fdatasync(int fd){return measure(fd,SYS_fdatasync);}
int fsync(int fd){return measure(fd,SYS_fsync);}
PROBE_C
cc -Wall -Wextra -shared -O2 -fPIC -o sync.so sync.c
python3 - "$repo/scripts/compare_ltp_five.py" <<'PROBE_PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text().replace('        if wrong_peer and i == 2:', '''        env["LD_PRELOAD"]=str(Path.cwd()/"sync.so")
        if wrong_peer and i == 2:''')
s=s.replace('        begin = clock()', '''        import struct,collections
        def stats():
            tasks={}
            for i,pr in nodes.items():
                for task in Path(f'/proc/{pr.pid}/task').iterdir():
                    tasks[int(task.name)]=(i,(task/"comm").read_text().strip(),int((task/"schedstat").read_text().split()[0]))
            return tasks
        before=stats()
        begin = clock()''')
s=s.replace('        started = False\n        if wrong_peer:', '''        started = False
        after=stats()
        costs=collections.defaultdict(lambda: [0,0,0])
        for tid,(i,name,ns) in after.items():
            group='relay' if 2<=i<=4 else str(i)
            costs[group,name][0]+=ns-before.get(tid,(0,0,0))[2]
        for i in nodes:
            group='relay' if 2<=i<=4 else str(i)
            for a,b,tid in struct.iter_unpack('QQQ',(dirs[i]/"syncs").read_bytes()):
                if begin*1e9 <= a < end*1e9:
                    job=costs[group,after.get(tid,(0,"other",0))[1]]
                    job[1]+=1
                    job[2]+=b-a
        for (group,name),(cpu_ns,n,dur) in sorted(costs.items()):
            print('SYNC',group,name,round(cpu_ns/1e6),n,round(dur/1e6))
        if wrong_peer:''')
assert 'env["LD_PRELOAD"]' in s and 'before=stats()' in s and 'after=stats()' in s
Path('measure.py').write_text(s)
PROBE_PY
unshare --user --map-current-user --ipc -- python3 measure.py \
    --build "$lab/base" --records 1024 --index 1 --port 33400 | tee profile.log
```

Use only the uninterrupted Rust job for this procedure. It samples
threads at two boundaries and assumes they survive the measurement.
The columns after SYNC are node group, Linux thread name, CPU ms,
sync calls and summed elapsed sync ms. Linux shortens thread names.
The relay group combines nodes 2, 3 and 4. The 1 and 5 groups are
the endpoints. The sum of thread CPU times may differ slightly from
the controller's process CPU total because of rounding and snapshot
timing. Without per-thread schedstat support this CPU breakdown is
unavailable.

Every sync that starts during the measurement and returns in time
for the final snapshot counts, including WAL checkpoints. An operation
still in flight may be absent. Counts are process-wide file syncs,
not exact transaction counts. Durations from different threads can
overlap. Treat a timing outlier or one run of either build as a
diagnostic observation.
