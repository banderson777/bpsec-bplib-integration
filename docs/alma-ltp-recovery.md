# CPU cost of restoring an encrypted LTP contact

24 December 2026 UTC · [12 transfers](alma-ltp-recovery.csv) · [Matched controls](alma-ltp-recovery-control.csv) · [Worker CPU](alma-ltp-recovery-workers.csv)

**Rust used 61.0% less CPU time to recover** than the prior Rust
binary, dropping from 5.014 to 1.956 CPU seconds. Median recovery
took 3.945 s, down from 6.525 s. The relay now spaces out attempts
when a downstream UDP port explicitly refuses a transfer.

Rust recovered 49.0% sooner than C and used 7.9% fewer CPU seconds
after relaunch. Its average CPU utilization during that shorter window
was still higher. With continuous contact C led by 0.302 Mbit/s
and used less CPU per MiB. Rust used substantially less memory.

## Five-node results

| Contact | Build | Mbit/s | Range | First ms | Complete s | Drain s | Drain Mbit/s | Recovery s | CPU % | CPU s/MiB | PSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 5.764 | 5.250–5.854 | 132.7 | 5.821 | 5.875 | 5.712 | — | 50.7 | 0.756 | 104.67 / 119.40 |
| live | Rust | 5.462 | 5.331–5.820 | 125.3 | 6.143 | 6.146 | 5.459 | — | 64.5 | 0.956 | 13.26 / 22.53 |
| gap | C | 1.849 | 1.831–1.867 | 125.8 | 18.144 | 18.196 | 1.844 | 7.733 | 23.9 | 1.083 | 104.67 / 116.11 |
| gap | Rust | 2.390 | 2.330–2.398 | 79.5 | 14.040 | 14.097 | 2.380 | 3.945 | 28.1 | 0.987 | 13.25 / 25.19 |

| Build | Runs | Pre-restore CPU s | Recovery CPU s | Recovery CPU % | Recovery s | Total CPU s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | 3 | 2.212 | 2.123 | 27.4 | 7.733 | 4.331 |
| Rust | 3 | 1.994 | 1.956 | 48.5 | 3.945 | 3.950 |

The first table covers the whole transfer. The second splits CPU time
at relaunch of node 4. Pre-restore includes the first delivery and
the outage. Recovery includes the replacement node's startup and ends
when the sink has EOF and every file at the expected length. Each CPU
percentage is calculated within its own time window, with 100% equal
to one busy vCPU. A shorter recovery can use fewer CPU seconds while
occupying a larger fraction of one core.

The controller reads the Linux CPU clocks of all five processes. It
accounts for terminated generations before stopping them and charges
new generations from zero. It subtracts the accumulated time just
before relaunch from total CPU to obtain recovery CPU. Samples are
sequential, so the boundary has a small sampling skew. The controller
itself is excluded. Older CSVs report only total CPU and cannot be
used to reconstruct recovery CPU.

These are medians of three alternating rounds, except for the
throughput range and maximum sampled peak PSS. Individual medians
need not add up. Goodput counts the 4 MiB of application data once.
Gap goodput includes the outage. First measures record zero and drain
adds the wait for empty custody stores. PSS is aggregate proportional
memory in MiB at readiness and peak, sampled about every 50 ms.
Short peaks can be missed. See the [measurement method](alma-ltp-five.md).

## What changed on relay 3

In the [previous run](alma-ltp-paired.md) Rust spent 1.869 CPU s/MiB
during the interrupted transfer. The relay continued to select fresh
records after the connected UDP socket reported a refusal from the
unavailable successor. A one-second retry deadline applied to the
record just attempted. Other records for that same successor were
immediately eligible. Each attempted transmission required a durable
retry and peer association. On restoration the sender repeatedly
searched a large queue for the next eligible frame, and verified
custody responses had to check a large set of outstanding offers.

In a diagnostic run, at 9.76 s after source release, all 1,024
pending records at node 3 had retry rows and peer associations.
The relay logged 1,426 refusals. A pilot that paced the next attempt
after a refusal reduced this to 93 and reduced the retry set to 85
at 9.80 s. Both runs still held all 1,024 pending records at those
samples. Unsent records remained durable.

The [Rust fix](https://github.com/banderson777/bpsec-bplib-rust/commit/43f7b754fc18c9d79d8de376463210f580c1930b)
adds a 100 ms minimum wait before the next attempt on that relay's
single downstream connection after `ConnectionRefused`. It reuses
the interruptible worker wait outside SQLite. Handoffs cannot bypass
the wait, shutdown can interrupt it, and the next iteration resumes
normal scheduling. Upstream admission and response verification
continue. No custody release follows from a socket error. Durable
retry deadlines, contact and lifetime checks, authentication and
LTP timers are unchanged.

Set `RUST_BPNODE_LTP_REFUSED_MS` to 0–250 on automatically paced
protected LTP relays with zero configured one-way light time and a
custody retry of at least 1,000 ms. Zero restores prior pacing. Omit
the variable on all other profiles. The wait can delay a newly
restored contact by up to one configured pacing interval in addition
to existing scheduling costs. A silent drop, timeout, local
backpressure or receiver cancellation does not trigger it. Results
on loopback with explicit refusals cannot predict a silent outage.

## Matched Rust controls

| Build | Runs | Pre-restore CPU s | Recovery CPU s | Recovery CPU % | Recovery s | Total CPU s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Prior Rust | 3 | 2.759 | 5.014 | 76.8 | 6.525 | 7.801 |
| Rust with 0 ms | 1 | 3.074 | 4.881 | 71.9 | 6.791 | 7.955 |

The baseline used Rust 0fcc0b8, with two interrupted trials before
the main series and one afterward. At the same eight-delivery limit,
median recovery CPU utilization fell from 76.8% to 48.5% of one core.
Median logged refusals fell from 1,359 to 95. Total CPU time over the
whole interrupted transfer fell 49.4%, including the outage. Gap
goodput improved 18.2%. Disabling the new wait on the updated binary
produced 1,296 refusals and returned recovery cost close to baseline
in one additional run.

The two baseline live controls bracketed the comparison and averaged
5.762 Mbit/s at 3.556 CPU seconds per file. The updated live median
was 5.2% slower at 3.826 CPU seconds per file. No live transfer
logged a refusal. The new pacing wait did not activate. Guest
one-minute load before the main trials ranged from 0.71 to 1.65.
Other projects sharing the host can affect scheduling and storage
without appearing in guest load.

In a [separate live check](alma-ltp-recovery-live.csv), the order
was current, prior, prior, current. The difference in two-run means
shrank to 0.2%. The current build produced both the fastest and
slowest transfers. Its mean CPU cost remained 4.2% higher. These
small samples do not establish a repeatable live throughput change.

| Build | Live Mbit/s | CPU s/file | CPU % |
| --- | ---: | ---: | ---: |
| prior | 5.652 | 3.627 | 61.075 |
| current | 5.641 | 3.779 | 63.154 |

Separate instrumented interrupted runs measured relay 3's individual
threads. Times are CPU milliseconds. The sender column includes paired
custody commits. The signal worker handles verified responses.

| Build | Sender before restore | Signal before restore | Sender in recovery | Signal in recovery |
| --- | ---: | ---: | ---: | ---: |
| prior | 958 | 9 | 1,303 | 1,954 |
| current | 69 | 13 | 857 | 151 |

At 9.72 s in the final worker profile the relay had all 1,024
records pending and only 84 retry rows and peer associations.
The two workers together used 1,008 ms during recovery, down from
3,257 ms. This profile logged one would-block event, no database
lock error and 91 refusals. It passed byte and drain checks in
spite of the transient backpressure.

These profiles used the first field of Linux
`/proc/PID/task/TID/schedstat` at source release, before each stop,
just before relaunch of node 4 and at completion. We subtracted
per-thread baselines, charged new threads from zero and summed by
node and kernel thread name, rounding to milliseconds. In the worker
CSV, `down` covers release through the pre-restore snapshot and
`recover` the rest of delivery. The probe also sampled node 3's
outbound SQLite counts read-only during the memory sampling loop.
These two diagnostic runs are separate from the process-clock
comparisons. Log counts track the literal text `Connection refused`
across generations. They depend on logging and locale. A zero in C
does not establish that no attempts failed.

## Validation

All twelve trials passed. C retained 8, 18 and 29 identities through
the restarts. Rust retained 7, 4 and 7. No main run logged a database
lock or would-block error. After interrupted EOF, Rust still had
55, 64 and 65 incomplete records at the first scan. Completion
included the remaining 0.173, 0.206 and 0.190 seconds. The other
nine scans found all expected records at full length.

Every interruption began after delivery and custody drain of the
first record. With node 4 stopped, the controller resumed input and
waited for at least four durable IDs at node 3. It restarted node 3
on the same XFS storage, checked the IDs after restart and again
before restoring node 4 at least ten seconds into the outage. The
next record had to remain absent while disconnected. All runs required
byte verification and six additional seconds of stable drain with
all nodes alive, outside the timed interval. This exercises process
restart, without simulating power loss.

A separate wrong-neighbor control delivered all nine records but
required relay 20 to retain all nine offers across retries. An
authenticated response from node 30 could not release offers pinned
to node 40.

Rust checks passed on Ubuntu for the library (73), custody (27),
memory (12), LTP host (18), EPP host (22), combined host (25),
LTP with handoff batching (18), default plus EPP and LTP (83) and
Clippy on the combined software host. AlmaLinux release checks passed
64 library and 25 combined host tests. The supervisor runs the ignored
file fixture explicitly. The constellation and old-WAL tests were
outside this comparison. New tests cover eligibility, bounds, opt-out,
error propagation, unaffected outcomes, pacing despite queued arrivals
and stop handling. The integration suite checks CPU accounting,
trial order, the control builds and the published tables.

## Reproduction

Use this integration revision with recursive submodules (BPNode
228c576, BPLib 1dc6597, BSL 6dd7aea) and Rust 43f7b75. The timed
build used integration f60893e with the CPU and refusal counters
in this driver. The final offline table formatting and validation
do not change trial execution. The native C mission ran in cFS with
LTP sync overlap. Rust ran the CPU release host outside the cFE
Software Bus with up to eight file deliveries per subscriber wake
for both revisions.

The guest was AlmaLinux 10.3 x86-64 with four vCPUs, inherited
affinity, XFS in /var/tmp, kernel FIPS flag 1 and SELinux enforcing.
The guest account ran in unconfined_t outside the dedicated BPNode
domain. This is a performance test and does not qualify a crypto provider.
Each homogeneous path used ipn:10 → 20 → 30 → 40 → 50 over four
IPv4 loopback LTP/UDP hops, fresh endpoint AES-256-GCM protection,
per-hop HMAC-SHA-512 custody signals and persistent storage.
Each file consisted of 1,024 records of 4,096 bytes plus authenticated
EOF. The LTP segment limit was 1,024 bytes. Custody, checkpoint and
report timers were 1,000 ms. The driver checked the default 64 reply
slots on all 30 Rust receiver starts.

Follow the [AlmaLinux prerequisites](alma-ltp-mixed.md#reproduce-on-almalinux).
Set QCBOR, MLIB and any required JANSSON_HEADER and JANSSON_LIB.
Allow private user and IPC namespaces and child smaps_rollup reads.
Use free loopback ports outside the guest ephemeral range.
Start at the integration checkout.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/ltpcpu.XXXXXXXX)
mkdir "$lab/updated"
OUT="$lab/updated" LTP_FIVE=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$QCBOR/lib"
python3 scripts/compare_ltp_five.py --build "$lab/updated" --port 26000 --records 1024 --trials 3
python3 scripts/compare_ltp_five.py --build "$lab/updated" --port 26500 --check-peer
python3 scripts/compare_ltp_five.py --csv docs/alma-ltp-recovery.csv
python3 scripts/test_compare_ltp.py
```

For matched controls, build Rust 0fcc0b8 at `$lab/base` using the
same options. Run indices 2, 1, 2 before the series and 1, 2 after.
Index 1 is live and 2 interrupted. For the last control, use a
fresh build of 43f7b75 at `$lab/disabled`. The driver strips inherited
mission settings. Use a disposable copy to set zero on relays only.

```bash
control() {
    local build=$1 driver=$2 port=$3 index
    shift 3
    for index in "$@"; do
        LD_LIBRARY_PATH="$build/src/BSL/build/default/src:$QCBOR/lib" \
            unshare --user --map-current-user --ipc -- python3 "$driver" \
            --build "$build" --records 1024 --port "$port" --index "$index"
        port=$((port+100))
    done
}
control "$lab/base" scripts/compare_ltp_five.py 25400 2 1 2
# Run the main series and the wrong-neighbor control here.
control "$lab/base" scripts/compare_ltp_five.py 26600 1 2
export PYTHONPATH="$PWD/scripts${PYTHONPATH:+:$PYTHONPATH}"
python3 - "$lab" <<'PY'
from pathlib import Path
import sys
source = Path("scripts/compare_ltp_five.py").read_text()
where = '        if role == "relay":'
assert source.count(where) == 1
edit = where + '\n            env["RUST_BPNODE_LTP_REFUSED_MS"] = "0"'
(Path(sys.argv[1])/"disabled.py").write_text(source.replace(where, edit))
PY
control "$lab/disabled" "$lab/disabled.py" 26800 2
```

For the separate live controls run index 1 four times with the same
mission and eight-delivery builds, selecting Rust 43f7b75, 0fcc0b8,
0fcc0b8 and 43f7b75 in that order with port bases 27000, 27100,
27200 and 27300. Keep the output separate from the main CSV.
