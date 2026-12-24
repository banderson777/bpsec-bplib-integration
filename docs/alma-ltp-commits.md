# Durable writes and CPU cost on five encrypted LTP nodes

24 December 2026 UTC · [12 measured transfers](alma-ltp-commits.csv) · [Prior-build controls](alma-ltp-commits-control.csv) · [Worker profiles](alma-ltp-commits-workers.csv)

**All 12 transfers passed byte verification and stable custody drain.**
C led sustained throughput at 5.723 Mbit/s. Rust delivered 4.199 Mbit/s
and reached the sink sooner on the first record. Recovery after the
ten-second outage was close at 7.751 s for Rust and 7.779 s for C.
A 28 ms difference across three runs is too small to establish a
winner on this shared VM. C consumed less CPU per MiB in both cases,
especially during recovery. Rust used less proportional memory.

Against the [previous series](alma-ltp-relay.md), Rust live goodput
rose 29.0% from 3.254 Mbit/s and CPU cost fell 31.5% from 1.449 to
0.992 CPU s/MiB. C's unchanged live rate also rose from 4.658 to
5.723 Mbit/s. The full difference cannot be attributed to the patch.

A fresh uninstrumented run of the previous Rust binary on this VM
delivered 3.863 Mbit/s at 1.170 CPU s/MiB. The updated median was
8.7% faster at 15.2% less CPU per MiB. The prior interrupted control
recovered in 7.647 s at 2.300 CPU s/MiB. The updated median took
0.105 s longer and used 1.965 CPU s/MiB. These two controls preceded
the main series and provide only one observation per scenario.

| Contact | Build | Mbit/s | Range | First ms | Complete s | Drain s | Drain Mbit/s | Recovery s | CPU % | CPU s/MiB | PSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 5.723 | 4.922–5.854 | 123.5 | 5.863 | 5.917 | 5.671 | — | 52.6 | 0.753 | 104.66 / 119.47 |
| live | Rust | 4.199 | 4.061–4.312 | 57.9 | 7.992 | 7.996 | 4.196 | — | 49.4 | 0.992 | 13.21 / 22.02 |
| gap | C | 1.847 | 1.684–1.851 | 124.6 | 18.171 | 18.224 | 1.841 | 7.779 | 24.0 | 1.088 | 104.68 / 116.10 |
| gap | Rust | 1.883 | 1.877–1.912 | 52.8 | 17.821 | 17.824 | 1.883 | 7.751 | 44.1 | 1.965 | 13.20 / 25.27 |

The controller counts the 4 MiB file once, from source release to
EOF and every output file at full length. It then compares bytes.
Each cell shows the median of three runs except for the goodput range
and maximum sampled peak PSS. First measures record zero. Drain adds
the time to observe all custody stores empty. Every trial also had to
stay empty and alive for six seconds excluded from timing. Gap times
include the outage. Recovery runs from relaunch of node 4 through
complete output. The [original method](alma-ltp-five.md) defines
the full validation and measurement boundaries.

CPU is aggregate process time across all five nodes and replacement
generations until complete output, excluding the controller. One
busy vCPU is 100%. CPU seconds per MiB measures work per delivered
byte. PSS is summed proportional memory in MiB at readiness and the
highest sample during delivery, approximately every 50 ms. Short
peaks can be missed.

## What changed

The [Rust change](https://github.com/banderson777/bpsec-bplib-rust/commit/dc49c10ae78c451187e28500e4867012c21ba814)
addresses three costs observed after [the FIFO writer change](alma-ltp-relay.md).

* **Relay copies.** Each new record previously incurred separate
  durable commits for admission, outbox copy, inbox retirement,
  transmission arming and verified release. The first handoff
  after idle still wakes on commit. Subsequent passes can group up
  to eight ready handoffs under one outbox commit and one inbox
  retirement commit. They retain sequence order and the original
  receipt times. No upstream custody response precedes admission.
  An interruption between commits leaves a replayable identity.
* **Serialized receive work.** One relay thread handled both
  downstream responses and upstream data. On Unix the automatic
  profile now assigns the existing downstream socket and outbox
  connection to one extra thread per relay. Independent databases
  can commit concurrently. Sources and sinks also wait on readiness
  or protocol deadlines. No extra payload queue is needed.
* **Source confirmation and CPU.** A verified signed response can
  now publish the actually dispatched source prefix and retire the
  first 32 matching offers in one FULL transaction. An unsent prefix
  member remains ineligible. A failed release rolls back publication.
  Larger sets continue in bounded batches. Reused statements reduce
  repeated SQL parsing. Unfiltered packet selection limits sorted
  output to the head or source prefix, retaining retry fairness.
  Large backlogs can still require scanning many rows.

The default productive interval is 24 ms on automatically paced LTP
relays with a custody retry of at least one second. Elapsed work
counts against it. Full batches and workspace or storage limits
bypass the extra coalescing delay. A later record can wait longer at
each hop. Set `RUST_BPNODE_LTP_HANDOFF_MS=0` for shared reception
and the original automatic handoff cadence. Values 1–50 select
milliseconds. Omit the variable on other roles, with shorter custody
retries or explicit worker sleep. The independent `handoff-batching`
Cargo feature remains off here. See the [operating instructions](https://github.com/banderson777/bpsec-bplib-rust/blob/dc49c10ae78c451187e28500e4867012c21ba814/docs/ltp-custody.md#relay-scheduling-and-sqlite-writers).

## Worker measurements and design checks

One instrumented live run per Rust revision counted fsync and
fdatasync calls through complete delivery. Per-thread CPU came from
Linux schedstat. The [profile](alma-ltp-commits-workers.csv) groups
all three relays together. The receive row includes the separate
response worker on the updated build. The final two rows include
other workers and overlap the rows above.

| Worker group | Prior syncs | Updated syncs | Prior CPU ms | Updated CPU ms |
| --- | ---: | ---: | ---: | ---: |
| Source custody responses | 1,841 | 1,055 | 371 | 303 |
| Relay handoff | 6,253 | 1,609 | 795 | 237 |
| Relay receive and responses | 6,287 | 6,284 | 1,425 | 1,256 |
| Relay transmit | 3,118 | 3,124 | 654 | 813 |
| All relay threads | 15,658 | 11,017 | 3,060 | 2,469 |
| All five nodes | 20,834 | 15,505 | 4,440 | 3,713 |

Across 3,075 relay record visits, handoff syncs fell 74.3% and
overall relay syncs fell from 5.09 to 3.58 per record. The source
response worker issued 42.7% fewer syncs. Admission, transmission
arming and release still incur individual relay writes. Relay
transmit CPU increased in this sample, despite lower total CPU.
The counts include checkpoints and other file syncs. They cannot
be interpreted as exact transaction counts. The instrumented runs
are separate from the 12 performance trials.

A pilot with grouped copies and shared reception reduced relay handoff
sync calls to 1,852, but delivered only 3.921 Mbit/s versus 3.894 in
the instrumented baseline. A separate experiment also grouped relay
transmission arming. Two variants delivered 3.304 and 3.418 Mbit/s.
We kept individual relay arming. These were exploratory single runs,
with changing host load and instrumentation. They establish neither
a universal optimum nor the contribution of each change.

## Custody and recovery

C retained 15, 20 and 20 IDs across relay restarts. Rust retained
6, 7 and 6. No measured run logged a database lock error. The third
Rust live run logged two `operation would block` messages, which
do not identify the cause of backpressure. No run was excluded.
Rust still had 963, 169 and 122 incomplete records at the first
scan after interrupted EOF. The controller included the remaining
7.285, 1.107 and 0.793 seconds before crediting delivery. The other
nine runs already had all full-length records at that scan.

For each interruption the controller waited for delivery and drain of
one record, stopped node 4, resumed input and waited for four or more
committed custody IDs on node 3. It stopped and restarted node 3 on its
SQLite files. Every retained ID had to survive restart and remain
present until the outage reached at least ten seconds. The next record
could not reach the sink during the outage. This exercises process
restart on persistent storage, without simulating power loss.

A separate wrong-neighbor run changed relay 20's expected successor
from 30 to 40. All nine records arrived intact. All nine offers
remained pinned to 40 with retries across checks 1.2 seconds apart.
The valid signature from 30 did not authorize release. That run is
excluded from throughput.

## Reproduction

Use integration cb0f8a9 or this report revision with recursive
submodules (BPNode 228c576, BPLib 1dc6597, BSL 6dd7aea) and Rust
dc49c10. The measured build reused the native mission and rebuilt
the release Rust host with the same file gates. The host ran outside
the cFE Software Bus. C ran native cFS with synchronization overlap.
Each file followed ipn:10 → 20 → 30 → 40 → 50 over four IPv4 loopback
LTP/UDP contacts, one implementation throughout. The 1,024 records
of 4,096 bytes plus EOF used fresh endpoint AES-256-GCM protection
and independent per-hop HMAC-SHA-512 custody signals. The LTP segment
limit was 1,024 bytes. Custody retry, checkpoint and report timers
were all 1,000 ms. The driver checked 64 default pending replies at
all 30 Rust receiving-node startups.

AlmaLinux 10.3 x86-64, four vCPUs, XFS in /var/tmp, kernel FIPS flag
1 and SELinux enforcing. The guest account ran in unconfined_t.
These shared-machine measurements outside the dedicated domain do
not qualify a cryptographic provider or predict physical link speed.
Guest one-minute load ranged from 0.54 to 2.00 before the main
trials. The guest could not measure contention from other host projects.

Follow the [AlmaLinux prerequisites](alma-ltp-mixed.md#reproduce-on-almalinux).
Set QCBOR, MLIB and any required JANSSON_HEADER and JANSSON_LIB.
Allow private user and IPC namespaces, child smaps_rollup reads and
free loopback ports. Run from the integration root.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/commits.XXXXXXXX)
mkdir "$lab/base"
OUT="$lab/base" LTP_FIVE=1 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$QCBOR/lib"
python3 scripts/compare_ltp_five.py --build "$lab/base" --port 35800 --records 1024 --trials 3
python3 scripts/compare_ltp_five.py --build "$lab/base" --port 36700 --check-peer
python3 scripts/compare_ltp_five.py --csv docs/alma-ltp-commits.csv
python3 scripts/test_compare_ltp.py
```

For the two old-build controls build Rust 1b28da1 in a separate
directory. Add the build's src/BSL/build/default/src to LD_LIBRARY_PATH.
Prefix the comparison command with
`unshare --user --map-current-user --ipc --` and use `--index 1 --port 34300`
for Rust live, then `--index 2 --port 34400` for the interruption.
Use a different directory for the [sync profiling procedure](alma-ltp-sync-probe.md).

Ubuntu tests passed for the Rust library (71), custody (27), memory
(12), the native host with LTP (15), EPP (20), both (22), LTP with
handoff batching (15) and default features plus EPP and LTP (80).
The combined software release example passed 22 tests on AlmaLinux.
The supervisor exercised the ignored file fixture. Constellation
and old-WAL scenarios were outside this run. Clippy passed. Tests
cover rollback, unauthorized or undispatched offers, 33-member release,
saturated and memory-limited handoffs, fair selection after restart
and invalid relay configuration. The integration checks validate the
published table against raw results and check the controls separately.
