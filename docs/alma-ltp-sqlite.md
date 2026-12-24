# Reducing SQLite writes in encrypted single-hop LTP

24 December 2026 UTC · AlmaLinux 10.3 · [Prior experiment](alma-ltp-isolation.md) · [Baseline files](alma-ltp-sqlite-base.csv) · [Updated files](alma-ltp-sqlite-current.csv) · [Page controls](alma-ltp-sqlite-probes.csv)

**Both applications wrote substantially less data while retaining durable
custody.** In the final series a 4 MiB file generated 104.17 → 54.05 MiB
of process writes in C (48.1% less) and 103.69 → 79.25 MiB in Rust
(23.6% less). These are Linux write charges through source drain, including
database, file and trace I/O. They are a proxy for write amplification,
not measurements at the flash controller.

| XFS, median of three | C baseline | C updated | Rust baseline | Rust updated |
| --- | ---: | ---: | ---: | ---: |
| File completion Mbps | 8.132 | 7.962 | 9.811 | 10.143 |
| Writes per useful byte | 26.04 | 13.51 | 25.92 | 19.81 |
| CPU seconds per useful MiB | 0.260 | 0.285 | 0.278 | 0.273 |

Throughput moved **−2.1% for C and +3.4% for Rust**. The ranges overlap.
Every paired XFS transfer reduced write volume. The initial series below
also shows why CPU and throughput deltas merit caution on this shared host.
Small synchronous transactions still incur a durability wait even when the
WAL frames shrink. The changes reduce work within transactions. They do
not remove required commits.

## Storage changes and custody invariants

* [C BPLib](https://github.com/banderson777/bplib/commit/5a2b0ef29bdd7c735d89bf6d664d93e695b69f21) sets the
  page hint before WAL initialization. The previous 4,096-byte hint came
  after WAL. New queues default to 1,024 bytes. The named bundle-ID
  index enforces uniqueness without creating a second implicit unique
  index. The recovery insert is prepared once per batch before acquiring
  the writer transaction and reset after each row. The direct mission
  uses one-record inserts, so it benefits from moving preparation out
  of the transaction but cannot amortize preparation over multiple rows.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/commit/3e35cc30ba205d9e0e774f20d91fc644b2569740)
  changes the uncapped LTP creation default from 2,048 to 1,024 bytes.
  Dispatch reuses statements across a prefix and skips a retry update
  if the deadline is unchanged. For one actual dispatch with no earlier
  published offer to that peer, an already verified matching custody
  response can release the staged record directly in the same transaction.
  This avoids inserting and deleting peer and timer index entries. The
  source checks the peer, ID, digest, pending payload and signal. A
  nonmatch publishes normally. Multi-record or outstanding peer offers
  use the ordered batch logic. A suppressed direct release rolls back.
* Both keep SQLite WAL and FULL synchronization. Admission still precedes
  acknowledgment. The sender retains its retry state until validated
  custody acceptance. No timer, encryption, custody scope or logging
  setting was relaxed. Existing databases keep their page sizes and
  indexes. No startup conversion or VACUUM is performed.

## Native application results

Four vCPUs with inherited affinity, XFS under /var/tmp and tmpfs at
/dev/shm. The two processes shared one VM. Every transfer used IPv4
UDP loopback, all-red LTP with 1,024-byte segment data, 1,024 useful
records of 4,096 bytes plus headers and EOF, and **1,000 ms** checkpoint,
report and custody timers. Source `ipn:10.1` encrypts each payload once
with AES-256-GCM. Destination `ipn:50.1` alone opens it. Custody signals
have separate hop authentication. No intermediate router participates
in this test. C uses the cFS mission and overlapping sync. Rust uses
the CPU host, 64 reply slots, individual responses and up to eight
subscriber deliveries per wake. The C receiver aggregated replies.

The rate to use for file planning is **Both Mbps**. Its clock starts at
application release and ends when both the destination records and EOF
are visible and the source has cleared custody. Drain Mbps uses just
the latter event. Final byte verification is outside the timer. Rates
count the 4 MiB once. Resource counters end at source drain and exclude
any later subscriber work. The tmpfs runs move the entire runtime to
volatile memory and are diagnostic only.

### Baseline

| Stack | Medium | Drain Mbps | Both Mbps | Tx / Rx CPU % | CPU s/MiB | Ready / peak MiB | Useful % | Writes MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | xfs | 8.132 | 8.132 | 13.0 / 12.3 | 0.260 | 42.71 / 47.77 | 91.60 | 104.17 |
| C | tmpfs | 39.420 | 39.420 | 36.4 / 26.1 | 0.133 | 42.69 / 47.77 | 91.68 | 0.00 |
| Rust | xfs | 9.815 | 9.811 | 19.5 / 13.9 | 0.278 | 6.89 / 10.67 | 87.27 | 103.69 |
| Rust | tmpfs | 101.258 | 45.983 | 109.5 / 52.6 | 0.135 | 6.87 / 12.15 | 87.27 | 0.00 |

| Stack | Medium | Page B | Mbps range | Checkpoint ACK ms | Traces | Writes / payload |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | tmpfs | 4096 | 39.356–40.507 | 0.197 | 3/3 | 0.00 |
| C | xfs | 4096 | 7.498–8.180 | 3.053 | 3/3 | 26.04 |
| Rust | tmpfs | 2048 | 43.422–46.355 | 0.123 | 3/3 | 0.00 |
| Rust | xfs | 2048 | 9.484–10.055 | 2.431 | 3/3 | 25.92 |

### Updated

| Stack | Medium | Drain Mbps | Both Mbps | Tx / Rx CPU % | CPU s/MiB | Ready / peak MiB | Useful % | Writes MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | xfs | 7.962 | 7.962 | 13.5 / 13.0 | 0.285 | 42.42 / 47.81 | 91.60 | 54.05 |
| C | tmpfs | 40.482 | 40.482 | 36.4 / 26.2 | 0.132 | 42.41 / 47.26 | 91.66 | 0.00 |
| Rust | xfs | 10.175 | 10.143 | 20.2 / 13.3 | 0.273 | 6.63 / 10.48 | 87.27 | 79.25 |
| Rust | tmpfs | 93.744 | 45.904 | 106.4 / 52.4 | 0.140 | 6.69 / 12.26 | 87.27 | 0.00 |

| Stack | Medium | Page B | Mbps range | Checkpoint ACK ms | Traces | Writes / payload |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | tmpfs | 1024 | 39.284–40.498 | 0.199 | 3/3 | 0.00 |
| C | xfs | 1024 | 7.779–8.113 | 3.097 | 3/3 | 13.51 |
| Rust | tmpfs | 1024 | 44.653–45.985 | 0.130 | 3/3 | 0.00 |
| Rust | xfs | 1024 | 9.848–10.374 | 2.406 | 3/3 | 19.81 |

### Reading the measurements

1. **CPU** is process CPU divided by elapsed time at each endpoint. One
   busy core is 100%. CPU per MiB adds both processes.
2. **Adjacent latency** measures the outgoing data checkpoint through
   the ACK of its returning LTP report. Values are medians of per-run
   medians. Repeated sessions prevent unique phase assignment, so the
   trace count identifies coverage. All validated transfers count for
   throughput. Forward admission timing appears separately below.
3. **Bandwidth** counts successful UDP payload bytes in both directions
   including LTP reports, custody, BP and security overhead. Useful %
   excludes lower layer headers from the denominator. LTP/UDP was the
   only CLA. On XFS, updated C sent 17–18 custody checkpoints and Rust
   sent 1,025. Both receivers recorded zero would-block events there.
4. **Memory** shows median combined ready proportional set size and the
   largest sum of endpoint sample maxima across trials. Peaks may be
   asynchronous and sampling can miss brief allocations. Per-endpoint
   PSS and RSS are in the native CSVs.
5. **Processing and I/O** are quantified by CPU per MiB, checkpoint
   timing, charged writes divided by useful bytes, and the controlled
   store timings below. A zero tmpfs write charge still costs CPU and RAM.
6. **Security and durability** checks are detailed below.
7. **Deployment** considerations include WAL space, memory caps,
   storage latency, write endurance and return-channel capacity.

## Isolating page size

The 24 diagnostic transfers use the same updated probe binary for both
sizes. Each path uses its own LTP and security implementation with the
shared Rust BP codec and SQLite Store. Each row differs from the next
within a pair only in the explicitly requested page size. The C-labeled
control tests C transport with the common store. Only the native tables
above measure BPLib storage. All controls encrypt the payload and use
XFS. Custody 0 retains reliable LTP without BP custody. Custody 1 uses
one authenticated response per record. The two clocks around Store
calls include waiting. The forward p50 and p95 start before LTP send
and end after validation and admission. They exclude source encryption
and reverse traffic. Source data and comparison fixtures are preloaded.

| Path | Custody | Page B | Mbps | Store Tx / Rx ms | CPU ms/MiB | p50 / p95 µs | Useful % | Ready / peak MiB | Writes MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | 0 | 4096 | 9.631 | 2168.2 / 1087.9 | 107.53 | 1094.2 / 1479.9 | 94.02 | 13.46 / 18.20 | 83.83 |
| C | 0 | 1024 | 9.572 | 2172.3 / 1100.9 | 102.05 | 1108.3 / 1474.8 | 94.02 | 13.44 / 18.40 | 41.66 |
| C | 1 | 4096 | 6.958 | 3357.8 / 1112.0 | 173.80 | 1114.2 / 1532.0 | 88.76 | 13.47 / 19.76 | 141.02 |
| C | 1 | 1024 | 6.843 | 3401.8 / 1123.1 | 178.56 | 1134.9 / 1524.4 | 88.76 | 13.42 / 18.62 | 62.64 |
| Rust | 0 | 2048 | 9.980 | 2111.6 / 1084.3 | 86.98 | 1077.6 / 1400.9 | 94.02 | 13.16 / 18.06 | 55.41 |
| Rust | 0 | 1024 | 9.899 | 2118.4 / 1106.5 | 85.14 | 1080.4 / 1415.0 | 94.02 | 13.15 / 18.18 | 41.66 |
| Rust | 1 | 2048 | 7.116 | 3374.2 / 1099.5 | 147.62 | 1095.5 / 1447.7 | 88.76 | 13.19 / 18.49 | 88.55 |
| Rust | 1 | 1024 | 7.048 | 3405.9 / 1112.3 | 144.52 | 1098.9 / 1512.3 | 88.76 | 13.15 / 18.59 | 62.70 |

With BP custody enabled, the common store wrote 141.02 → 62.64 MiB
on the C path and 88.55 → 62.70 MiB on the Rust path. Source storage
still took about 3.4 seconds per file and sink storage about 1.1 seconds.
Neither path demonstrated lower elapsed store time in this control.
The next target is the number of durability waits. Any future grouping
must keep uncommitted records ineligible for positive responses.

## Repeatability and checks

The final series contains three rounds of paired transfers with the
build order reversed in the middle round. The guest's one-minute load
average at native trial start ranged from 1.20 to 1.92. Other work on
the development host was uncontrolled. A separate development series
([baseline](alma-ltp-sqlite-initial-base.csv), [update](alma-ltp-sqlite-initial-current.csv),
[controls](alma-ltp-sqlite-initial-probes.csv)) used the same C build and
the Rust page and dispatch changes before direct release. Its XFS
medians moved from 7.793 to 8.179 Mbps for C and 10.675 to 10.546 for
Rust. The initial series started at guest loads of 0.47–0.90. Do not
attribute differences across these two series to direct release alone.

A preliminary tmpfs C transfer passed byte comparison but lacked complete
in-window LTP evidence. That pilot stopped and was excluded. Both complete
series required enough data checkpoints and report ACKs including EOF
plus reverse traffic before stopping the source timer. The added trace
check runs after observing an empty source, with the same clock for both
builds. Database headers confirmed WAL mode and the expected page size
on both endpoints in every included run.

The final series passed 24 native transfers and 24 encrypted controls.
The earlier development series also passed 48 trials. Native checks
require byte-identical output, signed custody and stable source drain.
The diagnostics require rejection of a modified encrypted bundle and,
with custody, a modified authenticated reply. They reopen both XFS
queues and require zero pending at the source and 1,024 at the sink.

All 25 selected C integration tests passed with the normal neighbor
map, including admission rollback, durable recovery, storage ownership,
parallel access, custody, LTP and endpoint security. The standard EPP
peer fixture initially failed against the direct 10-to-50 benchmark
adapter, which pins different neighbors. Rebuilding with the normal
adapter restored the expected peer checks. The new queue test checks
WAL, FULL, foreign keys, duplicate rejection and retaining a prior
4,096-byte page size on reopen. It also passed builds with explicit
2,048 and 4,096-byte overrides.

The Rust release run passed 132 tests across the library, custody,
host custody, retention and cFS example suites. The ignored file-node
fixture ran under the native driver. The separate upgrade driver
recovered open WALs from writer `6660fa6` (SQLite 3.46.0) with the
new reader (3.54.1), verified integrity, pending retries, replay
protection and handoff, and resumed a TCPCL custody exchange from
a snapshot. Dispatch tests cover a wrong peer or digest, an unsent
suffix, unchanged and later retry deadlines, suppression, rollback
and a nonmatching response.

The guest reported FIPS mode enabled and SELinux enforcing. Tests ran
under `unconfined_t`. This exercise does not establish validation of a
cryptographic module, enforcement by a dedicated BPNode domain, survival
of physical power loss, or recovery under radio interruptions.

## Platform implications

* On small satellites and lunar vehicles, measure durability latency,
  write endurance, energy and peak memory on the flight storage. The
  fresh-store defaults reduce host writes but smaller pages can cost
  more system calls per blob. Budget SQLite WAL and shared memory
  separately from the main database.
* For a lunar base or ground station, provision for the longest contact
  gap, the slowest sustained commit rate and the return path for
  authenticated acceptance. The loopback trial has no propagation delay.
* For cloud and mission operations deployments, measure under concurrent
  load on the intended volume. Include destination publication time.
  The C CPU1 install tree plus security library used 1,593,344 allocated
  bytes. The Rust host used 4,681,728. These partial footprints exclude
  databases, shared dependencies and tooling. Both need SQLite and
  OpenSSL. C additionally uses cFS, BSL and QCBOR.
* Set C `BPLIB_SQL_CREATE_PAGE_BYTES` at compile time or Rust
  `RUST_BPNODE_DB_CREATE_PAGE_BYTES` in the process environment to
  1024, 2048 or 4096. Rust page-capped queues keep the SQLite default
  unless explicitly configured. Inspect the real page size before
  calculating a page budget. Avoid deleting or recreating live queues
  to adopt the new defaults.

## Reproduce

Start with this recursive integration checkout and a sibling
`bpsec-bplib-rust` clone containing both Rust revisions. Use the
[AlmaLinux dependencies](alma-ltp-mixed.md#reproduce-on-almalinux)
with Rust 1.100.1, user and IPC namespaces, executable tmpfs and
free loopback ports 24000–24240 and 26000–26096. Set QCBOR, MLIB,
and any private Jansson paths as in that setup. Use a clean shell.
The baseline integration tree was `142671f`. The two builds share
unchanged BPNode, BSL and recursive cFS sources. Only BPLib and
the Rust checkout need to differ for these builds. The current
measurement scripts control both. Use a fresh directory per run.

```bash
set -euo pipefail
umask 077
lab=$(mktemp -d /var/tmp/ltpsql.XXXXXXXX)
rust=$(realpath ../bpsec-bplib-rust)
for build in base current; do
    tree="$lab/src-$build"
    export OUT="$lab/$build" RUST_REPO="$lab/rust-$build"
    mkdir "$tree" "$OUT"
    tar --exclude=.git --exclude=BSL/build --exclude=BSL/testroot -cf - \
        BSL bpnode cfs-bundle cfs-buildconfig demo integration scripts | tar xf - -C "$tree"
    if [[ $build == base ]]; then
        lib=1dc659787f2b4eb36c824e43d3bf370df3cc26dc
        rev=b3a81b2acfaaf76ec0d397c39d9ebf4e3a30b67a
    else
        lib=5a2b0ef29bdd7c735d89bf6d664d93e695b69f21
        rev=3e35cc30ba205d9e0e774f20d91fc644b2569740
    fi
    git -C bplib archive --prefix=bplib/ "$lib" | tar xf - -C "$tree"
    git clone --quiet --no-checkout "$rust" "$RUST_REPO"
    git -C "$RUST_REPO" checkout --quiet --detach "$rev"
    LTP_DIRECT=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash "$tree/scripts/build_secure.sh"
done
export LD_LIBRARY_PATH="$OUT:$OUT/native/integration:$OUT/src/BSL/build/default/src:$QCBOR/lib"
bash "$tree/scripts/build_ltp_cost.sh"
python3 scripts/compare_ltp_sqlite.py "$lab"
mkdir "$lab/report"
for build in base current; do
    cp "$lab/$build/native-controls.csv" "$lab/report/alma-ltp-sqlite-$build.csv"
done
cp "$lab/sqlite-probes.csv" "$lab/report/alma-ltp-sqlite-probes.csv"
PYTHONPATH=scripts python3 -c 'from pathlib import Path
import sys, report_ltp_sqlite
report_ltp_sqlite.report(Path(sys.argv[1]))' "$lab/report"
```

Rebuild the published tables offline with
`python3 scripts/report_ltp_sqlite.py` and check the trial order,
profile, counters and document with `python3 scripts/test_compare_ltp.py`.
Run the [C integration regressions](build-and-test.md) in the ordinary
neighbor configuration. In the Rust repository run
`cargo test --release --locked --no-default-features --features software,epp,ltp --lib --example cfs_bpnode_app --test host_custody --test custody --test retention`
and `bash examples/check_sqlite_upgrade.sh` with the historical writer
commit available locally.
