# Five-node CPU cost, adjacent latency and deployment resources

24 December 2026 UTC · AlmaLinux 10.3 · [Unpinned trials](alma-ltp-cost.csv) · [Pinned trials](alma-ltp-cost-pinned.csv) · [Bracketing controls](alma-ltp-cost-control.csv)

**The socket change saved sender CPU, but the continuous-contact CPU gap remains.**
C used 0.810 CPU seconds per delivered MiB and Rust used 0.964 with inherited
affinity, a 19.0% premium for Rust. The [previous run](alma-ltp-live.md) measured
6.8%. C delivered 5.670 Mbit/s and Rust 5.565, with overlapping ranges.
Rust used about one sixth as much peak proportional memory and recovered
from the interruption in 4.283 s versus 8.708 for C. During recovery Rust
used more CPU per second, but 27.4% fewer CPU seconds to finish.

## Continuous contact and interrupted contact

| Contact | Build | Mbit/s | Range | First ms | Complete s | Drain s | Drain Mbit/s | Recovery s | CPU % | CPU s/MiB | PSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 5.670 | 4.795–5.804 | 92.1 | 5.918 | 5.971 | 5.620 | — | 54.8 | 0.810 | 104.65 / 119.46 |
| live | Rust | 5.565 | 5.040–5.632 | 63.5 | 6.030 | 6.033 | 5.562 | — | 64.7 | 0.964 | 12.30 / 21.28 |
| gap | C | 1.759 | 1.717–1.770 | 118.7 | 19.071 | 19.072 | 1.759 | 8.708 | 29.1 | 1.379 | 104.65 / 116.43 |
| gap | Rust | 2.331 | 2.221–2.376 | 53.2 | 14.394 | 14.397 | 2.331 | 4.283 | 29.8 | 1.072 | 12.30 / 26.14 |

| Build | Runs | Pre-restore CPU s | Recovery CPU s | Recovery CPU % | Recovery s | Total CPU s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | 3 | 2.536 | 3.078 | 35.3 | 8.708 | 5.516 |
| Rust | 3 | 2.053 | 2.234 | 52.0 | 4.283 | 4.287 |

**How to read the tables.** Medians of three alternating rounds, except
the throughput range and maximum sampled peak PSS. Goodput counts the
4 MiB application file once, from release through authenticated EOF
and all expected output lengths. First measures delivery of record zero.
Drain extends to observed empty custody stores. A further six seconds
of stable drain are checked outside timing. Recovery begins at relaunch
of the missing neighbor. The gap includes at least ten seconds offline.

CPU covers all five endpoint processes through complete delivery, including
replaced generations, excluding the controller. One busy vCPU is 100%.
CPU s/MiB measures work for the same useful output. PSS is total proportional
resident memory at readiness and peak sampled about every 50 ms. Allow for
unseen transient peaks and separate kernel memory. Results here apply to the
whole deployment of five processes, not an individual flight node.

### Fixed CPU placement

| Contact | Build | Mbit/s | Range | First ms | Complete s | Drain s | Drain Mbit/s | Recovery s | CPU % | CPU s/MiB | PSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 5.369 | 5.196–5.387 | 106.8 | 6.250 | 6.303 | 5.323 | — | 51.2 | 0.798 | 104.63 / 118.75 |
| live | Rust | 5.403 | 4.786–5.658 | 69.2 | 6.210 | 6.214 | 5.400 | — | 58.5 | 0.908 | 12.28 / 20.56 |
| gap | C | 1.541 | 1.484–1.751 | 100.3 | 21.770 | 21.771 | 1.541 | 11.427 | 19.1 | 1.078 | 104.61 / 116.48 |
| gap | Rust | 2.279 | 2.233–2.291 | 68.5 | 14.725 | 14.728 | 2.278 | 4.641 | 26.6 | 0.980 | 12.31 / 22.30 |

| Build | Runs | Pre-restore CPU s | Recovery CPU s | Recovery CPU % | Recovery s | Total CPU s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | 3 | 1.694 | 2.373 | 22.1 | 11.427 | 4.310 |
| Rust | 3 | 1.964 | 1.985 | 43.9 | 4.641 | 3.920 |

The second series assigned logical CPUs **1, 1, 2, 2, 3** in route order,
including restarted processes. The controller retained its inherited affinity.
This tests sharing a core between adjacent workers and limiting migration.
It does not reserve the cores. The driver accepts `--cpus` with five
available CPU numbers. Without it, all processes inherit scheduler placement.

Rust used 5.9% fewer live CPU seconds per MiB with this placement,
but delivered 2.9% less data per second and recovered 0.358 s later.
Its CPU premium relative to C was 13.8%. C recovery took 2.719 s longer.
The extra pinned [prior](alma-ltp-cost-old.csv) and
[updated](alma-ltp-cost-new.csv) Rust controls yielded 3.405 versus
3.617 CPU s per file and 5.727 versus 5.533 Mbit/s. With two observations
per revision the new median was 6.2% higher in CPU and 3.4% lower in
goodput. These results argue against claiming a system-wide saving.
Keep CPU placement optional and retest it under mission load.

### Where time goes

In a prior-build continuous transfer the three Rust relay transmit workers
accounted for about 830 CPU ms, the receive workers 620 ms and the relay
signal workers 308 ms. About 1.76 of 3.43 CPU seconds were system time
(100 Hz ticks). The old path created, bound, connected, configured and
closed one UDP socket per LTP session. This occurred for the forward block
and again for the signed reverse response. The raw sender also allocated a
header vector and grew it to include each payload fragment.

The [Rust change](https://github.com/banderson777/bpsec-bplib-rust/commit/e0bb4637bac2c3136a2dfe24e440a7cae7e81803)
keeps one connected socket per serial outduct after a successful report
and ACK. It drops the active socket on failed exchanges and reuses one
raw segment buffer per block. Peer and engine stay fixed. Session and
checkpoint IDs remain fresh. The one-shot API retains no socket.
A regression sends a previous-session cancellation during a new block,
checks source port reuse and verifies socket disposal on interruption.

[Isolated control](alma-ltp-cost-micro.csv) on the updated binary alternated
one-shot, reuse, reuse, one-shot three times. Each run checked 4,096 blocks
alternating 4,300 and 200 bytes. Median sending-thread CPU fell **32.9%**
from 19.66 to 13.19 µs per session. Wall time per session fell from 65.18
to 51.79 µs. Both paths used the new segment buffer. This control excluded
BP, crypto and storage. At 8,200 sessions the difference would be about
53 CPU ms, just over 1% of the measured Rust file cost. The control cannot
explain the full gap.

The unchanged C controls used 3.044 CPU s per file at 5.673 Mbit/s. Prior
Rust aad3adb used 3.458 s at 5.501 Mbit/s. Two controls per build preceded
the main series and two followed it. Their order was C, Rust, Rust, C then
Rust, C, C, Rust. Both C and Rust used more CPU in the main series than in
those controls. Guest one-minute load at main trial starts ranged from
0.56 to 2.09. Other development projects shared the host. Guest load cannot
measure host scheduling delays, clock rate or storage competition. Keep the
slow trials. These samples do not establish an end-to-end CPU improvement
from socket reuse alone.

## What crossed each link

[Hop data](alma-ltp-cost-hops.csv) and [process I/O](alma-ltp-cost-io.csv)
come from one additional continuous transfer each for C, prior Rust
(`prev`) and current Rust. A separate Linux probe recorded successful
loopback sends using monotonic timestamps at syscall entry. It recorded
length, destination port, segment type and LTP identifiers, without logging
keys or payloads. The first outgoing data segment and the first report
sent back by the next node are matched by engine and session. These times
include scheduling, reassembly and work that precedes the report. They
exclude return propagation and later BP custody release. The C and Rust
inducts can report at different stages of processing. In particular Rust
waits for durable admission. Do not equate these values with RF propagation
or authenticated delivery.

| Forward hop | C p50 / p95 ms | Rust p50 / p95 ms | C useful % | Rust useful % | C / Rust reverse sessions |
| --- | ---: | ---: | ---: | ---: | ---: |
| 10 → 20 | 0.087 / 0.152 | 2.459 / 5.079 | 91.35 | 87.31 | 14 / 1025 |
| 20 → 30 | 0.079 / 0.147 | 2.403 / 4.346 | 91.32 | 87.27 | 19 / 1025 |
| 30 → 40 | 0.075 / 0.148 | 2.362 / 4.141 | 86.42 | 87.23 | 32 / 1025 |
| 40 → 50 | 3.404 / 8.381 | 2.820 / 5.071 | 91.26 | 87.23 | 22 / 1025 |

Useful fraction on one link is 4 MiB divided by all submitted UDP bytes in
both directions, including BP and security overhead, LTP reports, report
ACKs, custody signals, repeated data and EOF. Across four links, useful
byte-hops divided by all bytes gave **90.04% C and 87.26% Rust**. Counting
the file just once per network expenditure gives 22.51% and 21.81%.
This is socket accounting. IP, UDP, link framing, coding and physical
retransmissions require counters at lower layers.

C sent 4,169 forward sessions including 69 above the 4,100 minimum,
and just **87** reverse sessions with aggregated custody signals.
Rust used 4,100 in each direction. Rust spent more work on separate signed
responses and their transport. C's longest report latency was on the
sink hop. A change to aggregate Rust replies would need separate checks
of destination and peer scope, refusal semantics, memory bounds and crash
replay. This run kept per-record Rust replies and all durable barriers intact.

### Storage and scheduler cost

| Build | Read MiB | Written MiB | Read calls | Write calls | Accounted storage writes MiB | Voluntary / involuntary switches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | 110.78 | 341.45 | 32,499 | 192,322 | 378.34 | 87,134 / 6,460 |
| Prior Rust | 401.57 | 244.20 | 202,615 | 276,128 | 301.62 | 107,879 / 7,062 |
| Rust | 365.35 | 243.45 | 184,052 | 275,721 | 300.66 | 107,496 / 6,948 |

These are release-to-completion deltas of Linux process I/O counters
(rchar, wchar, syscr, syscw, write_bytes) and summed live thread context
switches. The probe itself adds trace writes and socket checks. All
read_bytes deltas were zero with a warm cache. The Rust source accounted
for 69,485 read calls. Rust made many more small I/O calls even while
accounting for fewer storage writes in bytes. The next storage question
is how much repeated work the SQLite connections can avoid while preserving
independent snapshots and FULL synchronization. A shared-cache pilot lost
the source before first delivery and was excluded from deployment.
These counters include the test fixture and logging. They do not measure
device wear, power or required persistent capacity.

## Matched convergence layers

[All 75 observations](alma-ltp-cost-pairs.csv) cover every supported
C/Rust adapter direction using the same CLA for data and reverse custody.
This is a complementary two-endpoint test. The C labels identify transport
adapters. Both ends share the Rust BP, crypto and store implementation in
two threads with independent stores in one process. LTP uses the one-shot
adapter API with a one-second timeout. The native five-node hosts above
use a different workload. See the [cross-CLA grid](alma-cla-pairs.md)
for earlier tests with different forward and return protocols.

| Pair | CLA | Useful % | p50 µs | p95 µs | Mbit/s | CPU % | RSS MiB | HWM MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C → C | udp | 93.69 | 1139.54 | 1439.63 | 6.14 | 23.71 | 6.46 | 11.35 |
| C → C | stcp | 93.52 | 1140.09 | 1326.28 | 6.06 | 22.82 | 6.48 | 11.38 |
| C → C | v4 | 86.24 | 1458.34 | 2300.99 | 5.74 | 23.61 | 6.43 | 11.42 |
| C → C | epp | 93.56 | 1165.37 | 1709.61 | 6.14 | 26.12 | 6.62 | 11.45 |
| C → C | ltp | 90.22 | 1228.53 | 1438.30 | 5.91 | 26.22 | 6.63 | 11.49 |
| C → C | ltpepp | 89.94 | 1258.90 | 1578.68 | 5.84 | 25.16 | 6.64 | 11.52 |
| C → Rust | udp | 93.69 | 1121.59 | 1709.83 | 6.24 | 22.91 | 6.44 | 11.39 |
| C → Rust | stcp | 93.52 | 1214.53 | 1651.53 | 5.60 | 21.88 | 6.47 | 11.37 |
| C → Rust | v4 | 86.24 | 1430.59 | 1886.31 | 5.70 | 23.73 | 6.46 | 11.32 |
| C → Rust | epp | 93.56 | 1169.09 | 1944.79 | 5.90 | 26.21 | 6.59 | 11.38 |
| C → Rust | ltp | 90.22 | 1242.42 | 1515.93 | 5.89 | 26.54 | 6.62 | 11.46 |
| C → Rust | ltpepp | 89.94 | 1297.30 | 1497.59 | 5.76 | 25.38 | 6.52 | 11.43 |
| Rust → C | udp | 93.69 | 1166.33 | 2565.20 | 5.53 | 21.66 | 6.51 | 11.42 |
| Rust → C | stcp | 93.52 | 1156.15 | 1614.75 | 5.88 | 22.90 | 6.48 | 11.31 |
| Rust → C | v4 | 86.24 | 1551.92 | 3849.60 | 5.08 | 24.48 | 6.50 | 11.38 |
| Rust → C | epp | 93.56 | 1214.11 | 2893.22 | 6.02 | 25.21 | 6.58 | 11.38 |
| Rust → C | ltp | 90.22 | 1269.76 | 2914.47 | 5.34 | 23.96 | 6.59 | 11.46 |
| Rust → C | ltpepp | 89.95 | 1241.38 | 2075.02 | 5.88 | 26.03 | 6.62 | 11.54 |
| Rust → Rust | udp | 93.69 | 1163.24 | 1531.84 | 5.91 | 22.55 | 6.46 | 11.35 |
| Rust → Rust | stcp | 93.52 | 1137.10 | 1593.22 | 6.19 | 23.25 | 6.46 | 11.30 |
| Rust → Rust | v4 | 86.24 | 1449.61 | 1836.02 | 5.79 | 24.96 | 6.44 | 11.28 |
| Rust → Rust | epp | 93.56 | 1184.30 | 1387.21 | 6.02 | 24.68 | 6.46 | 11.38 |
| Rust → Rust | ltp | 90.22 | 1284.23 | 2094.99 | 5.71 | 26.02 | 6.51 | 11.40 |
| Rust → Rust | ltpepp | 89.95 | 1253.14 | 2349.05 | 5.90 | 25.76 | 6.45 | 11.47 |
| Rust → Rust | tls | 66.01 | 1562.13 | 2534.87 | 6.44 | 15.98 | 13.36 | 13.68 |

Each case sent 16 distinct 4 KiB payloads and verified plaintext, bundle
metadata, custody acceptance, full-scope BIB, release and both stores on
reopen. TLS was available only for Rust TCPCLv4. Here v4 means TCPCLv4,
epp is direct BP over EPP and ltpepp wraps LTP in EPP. Setup and teardown
bytes, including the two TLS sessions, count towards overhead. Setup
time is excluded from the goodput and CPU intervals. The small file
therefore penalizes TLS byte efficiency more than a long-lived session
would. No IP headers, kernel TCP retries or lower-layer traffic are counted.

Useful % divides 65,536 by all successful loopback socket send/write
bytes, including reverse traffic. Latency runs from just before each
protected send to verified, durable sink acceptance. These are medians
of three run-level estimates. With 16 records the nearest-rank p95 is
the slowest record in each run. CPU is combined process CPU over transfer
wall time. RSS is measured at readiness and HWM is the highest lifetime
resident peak including setup across runs. Profiling adds overhead.
Compare within this table separately from the five-process PSS series.

## Security and correctness checks

* All 24 main and placement trials required byte-for-byte output and
  stable custody drain. Each gap stopped node 4 after record zero drained,
  released the rest, waited for at least four committed IDs on node 3,
  restarted node 3 and rechecked those IDs before restoring node 4.
  No second record could arrive during the outage. This exercises
  process restart on XFS. Power-cut recovery needs its own test.
* In the inherited-affinity gaps, C retained 24, 21 and 22 IDs. Rust
  retained 7, 8 and 6. Rust logged 97, 97 and 94 refused connections
  while the neighbor was offline. There was one would-block log and no
  database-lock logs in the main series. Rust still had 58, 61 and 62
  records outstanding at EOF in those gaps. Timing includes them all.
  Pinned gaps retained 36, 35 and 42 C IDs and 6, 5 and 7 Rust IDs.
  Neither pinned build logged a database lock or would-block event.
* A separate wrong-neighbor test delivered nine records but kept all
  nine offers at relay 20 across the retry interval. Only the authorized
  downstream identity changed. The key and LTP peer remained correct.
  Neither the socket nor the transport report authorizes release.
* AlmaLinux release tests passed 67 Rust library and 25 host cases.
  The supervisor invoked the ignored file fixture explicitly. Ubuntu
  checks passed the default plus LTP/EPP library (76), host custody (27),
  memory (12), default plus LTP/EPP host (83), software LTP host (18),
  EPP host (22), combined host (25), LTP with handoff batching (18)
  and Clippy with warnings denied. SQLite 3.54.1 recovered the 3.46.0
  writer fixtures with a 2 KiB creation hint. Other ignored scenarios
  remain outside this comparison.
* Kernel FIPS flag 1 and SELinux Enforcing were verified. The guest
  shell ran in unconfined_t. The runs used a software Rust provider.
  Provider validation, bpnode_t confinement, flight certification and
  hostile-link testing are outside this evidence.

## Deployment decisions to track for each build

Preserve the commit, features, compiler, timers, payload distribution,
CPU topology and affinity, background load, filesystem, security provider
and link profile alongside the seven measurement areas. Keep CPU seconds
per useful MiB alongside utilization. Report adjacent p50/p95 with named
start and stop events, bytes per CLA in both directions, idle/peak memory,
queue and storage pressure, correctness and negative security results.
Record unavailable measurements explicitly. Repeat on the intended target
before selecting a deployment configuration.

| Target | Sizing and verification priorities |
| --- | --- |
| Small satellite | Measure peak per-node RAM including stack, buffers and queues, executable and dependency footprint, joules per delivered MiB, thermal throttling, flash program/erase load, watchdog margin and power-cut replay. Test smaller reply queues and bounded receive turns before reducing headroom. |
| Lunar vehicle | Replay asymmetric delayed links and antenna handovers. Size contact windows for handshake, acknowledgments and backlog. Choose timers from measured round trip, processing and jitter. Test clock uncertainty, loss, power transitions and interrupted writes. |
| Moonbase | Model simultaneous senders, long disconnected periods, local delivery and priority traffic. Budget queue and WAL space, free-space reserve and catch-up capacity. Exercise key rollover during a partition and durable restart under backpressure. |
| Ground station | Measure burst ingest, reverse channel occupancy, packet drops, MTU, real wire overhead, storage sync p95/p99 and time to drain before loss of contact. Test parallel passes and competing radio streams. |
| Cloud | Record vCPU quota, steal and throttled time, memory limits, restart churn, storage IOPS and sync latency, egress bytes and cost per delivered GiB. Repeat on isolated and shared hosts. |
| Mission Operations Center | Track concurrent flows, tail latency under priority load, audit log growth, monitoring overhead, redundant-store failover, backup restoration, custodian identity and key service availability. |

A first backlog estimate is peak admitted bytes/s times the longest
unserved interval, plus existing backlog. Add measured protocol,
metadata, WAL, retry, checkpoint and recovery headroom. Validate drain
against net available useful rate after new arrivals. The 64-slot Rust
reply queue is configurable through
[the deployment settings](https://github.com/banderson777/bpsec-bplib-rust/blob/e0bb4637bac2c3136a2dfe24e440a7cae7e81803/docs/ltp-custody.md).
Each active Rust outduct can retain one socket and its kernel buffers.
Persistent storage used WAL and FULL synchronization in Rust. Include
the SQLite implementation, crypto provider, OS services and cFS runtime
where applicable.
For this lab build the C cpu1 install files and integration security
library occupied 1,589,248 allocated bytes (1,530,583 logical). The Rust
test host occupied 4,632,576 allocated bytes (4,632,128 logical).
Sum regular-file stat blocks times 512 for allocated size. The C paths
are native/install/cpu1 and native/integration/libbplib_bsl_security.so.
These partial footprints exclude external shared libraries, queues and
runtime data. C also loads BSL libraries, QCBOR, SQLite and zlib. Rust
includes the test harness and bundled SQLite and loads libssl and
libcrypto. The numbers do not compare complete flight installations.
Energy, thermal margin, RF efficiency, cloud
cost and platform-specific limits were not measured on this VM. One-second
loopback timers should not be carried over to delayed lunar links without
recalculation.

## Reproduce

AlmaLinux 10.3 x86-64, kernel 6.12.0-264.24.1.el10_3.x86_64, four vCPUs,
XFS under /var/tmp, rustc 1.100.1. Integration base e48b171 with BPNode
228c576, BPLib 1dc6597, BSL 6dd7aea and cFS bundle 38dc973. Use this
report's integration revision for the updated drivers and Rust e0bb463
for the tested sources. The benchmark rebuilt the Rust release host in
the disposable export and reused the identical native C build. Native C
ran in cFS with LTP sync overlap. Rust CPU ran outside the cFE Software
Bus with software, EPP, LTP and up to eight file deliveries per wake.

Each path used five nodes of one implementation at ipn:10 → 20 → 30 →
40 → 50. The four contacts used IPv4 loopback LTP/UDP. Payloads were
1,024 records of 4,096 bytes plus authenticated EOF. Each file had fresh
endpoint AES-256-GCM protection and each link had an independent key for
HMAC-SHA-512 custody signals. SQLite custody was persistent. Maximum data
segment 1,024 bytes. Custody retry, checkpoint and report timers were all
1,000 ms. Every Rust receiver startup checked the 64-slot default.

Follow the [AlmaLinux prerequisites](alma-ltp-mixed.md#reproduce-on-almalinux).
Set QCBOR, MLIB and any necessary JANSSON_HEADER and JANSSON_LIB.
Use free loopback ports, private user and IPC namespaces, child procfs
reads, taskset and a disposable workspace. Start at the integration root.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/ltpcost.XXXXXXXX)
mkdir "$lab/updated" "$lab/pinned"
OUT="$lab/updated" LTP_FIVE=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$lab/updated/src/BSL/build/default/src:$QCBOR/lib"
for item in native src rust rust.commit rust-host five.enabled; do
    ln -s "$lab/updated/$item" "$lab/pinned/$item"
done
python3 scripts/compare_ltp_five.py --build "$lab/updated" --port 26000 --records 1024 --trials 3
python3 scripts/compare_ltp_five.py --build "$lab/updated" --port 26500 --check-peer
python3 scripts/compare_ltp_five.py --build "$lab/pinned" --port 32000 --records 1024 --trials 3 --cpus 1,1,2,2,3
```

For the bracketing controls build the same configuration with Rust aad3adb
in a separate base directory. Use a fresh output directory per schedule.
Invoke the driver under `unshare --user --map-current-user --ipc --`
with `--index 0` for C or `--index 1` for Rust, changing port base by
40 each time. The pinned controls used Rust only in old, new, new, old order
with the CPU list above, after the pinned series. Use the corresponding
build's BSL library directory for each run.

Run the probes separately. The Linux send meter is scoped to disposable
benchmark children only. It depends on the adapters using dynamically
linked send, sendto, sendmsg, write or writev. Revalidate coverage if
the networking API changes. Use fresh output names for each run.

```bash
export PYTHONPATH="$PWD/scripts${PYTHONPATH:+:$PYTHONPATH}"
cc -O2 -Wall -Wextra -Werror -shared -fPIC scripts/cla_meter.c -o "$lab/meter.so"
for arm in C Rust; do
    unshare --user --map-current-user --ipc -- python3 demo/profile_cla.py "$lab/$arm.csv" \
        --meter "$lab/meter.so" --build "$lab/updated" --arm "$arm" --label "$arm" --port 31000
done
mkdir "$lab/probes"
cp -r scripts demo bplib integration "$lab/probes/"
cp -r "$lab/updated/rust" "$lab/probes/rust"
cp scripts/ltp_outduct.rs "$lab/probes/rust/examples/"
bash "$lab/probes/scripts/build_cla_pairs.sh"
python3 demo/profile_cla.py "$lab/pairs.csv" --meter "$lab/meter.so" --binary "$lab/probes/pair-build/cla_pair"
(cd "$lab/probes/rust" && cargo run --release --locked --no-default-features --features software,ltp --example ltp_outduct) > "$lab/micro.csv"
python3 demo/profile_cla.py docs/alma-ltp-cost-pairs.csv
python3 scripts/compare_ltp_five.py --csv docs/alma-ltp-cost.csv
python3 scripts/compare_ltp_five.py --csv docs/alma-ltp-cost-pinned.csv
python3 scripts/test_compare_ltp.py
```

Repeat the hop probe with the prior build and `--arm Rust --label prev`.
The published hop and I/O CSVs concatenate C, prev and Rust with a single
header. For worker attribution group /proc/PID/task/TID/schedstat CPU
nanoseconds and field 15 of stat by thread name at release and completion.
Keep disposable keys and stores private and remove the lab after review.
