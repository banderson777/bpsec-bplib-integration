# Rust relay scheduling on four encrypted LTP/UDP hops

24 December 2026 UTC · [12 measured transfers](alma-ltp-relay.csv) · [Four additional interruption checks](alma-ltp-relay-backlog.csv)

**All 12 transfers passed.** The six Rust transfers logged no SQLite
lock errors. The [previous series](alma-ltp-five.md) logged 13.
Median Rust live goodput increased **11.3%**, from 2.923 to
3.254 Mbit/s. C led at 4.658 Mbit/s in this run. Rust delivered
the first record sooner and used less peak memory, while C spent
less CPU time per MiB. These comparisons use the entire file.

**Interrupted recovery was slower in the main series.** Rust took
9.446 s after restoration versus 8.621 s for C. Rust previously
took 7.957 s. Host conditions varied between series. Even with
the same C code, median live throughput fell from 5.429 to
4.658 Mbit/s. Three runs per cell cannot isolate the contribution
of each change.

| Contact | Build | Mbit/s | Range | First ms | Complete s | Drain s | Drain Mbit/s | Recovery s | CPU % | CPU s/MiB | PSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 4.658 | 4.621–5.293 | 122.8 | 7.204 | 7.257 | 4.624 | — | 49.8 | 0.883 | 104.67 / 119.47 |
| live | Rust | 3.254 | 3.019–3.648 | 58.5 | 10.312 | 10.315 | 3.253 | — | 57.0 | 1.449 | 12.81 / 21.39 |
| gap | C | 1.769 | 1.761–1.791 | 112.5 | 18.969 | 19.021 | 1.764 | 8.621 | 23.8 | 1.127 | 104.66 / 116.15 |
| gap | Rust | 1.720 | 1.611–1.812 | 54.6 | 19.509 | 19.512 | 1.720 | 9.446 | 52.3 | 2.478 | 12.83 / 26.26 |

Every retained custody ID survived restart. C retained 17, 18 and 23
records at the restart snapshot, Rust four in each run. The Rust
interrupted trials still had 982, 805 and 337 records outstanding
at the first scan after EOF. Transfer completion followed EOF by
8.991, 7.940 and 2.592 seconds. The other nine runs had all records
at the first scan. One interrupted Rust trial logged a single
`operation would block`. That string alone does not identify queue
saturation. C logged neither diagnostic. No slow trial was excluded.

## Matched recovery checks

To check the slower recovery separately, four more Rust transfers
used the same workload and timers in old/new/new/old order.
The [backlog CSV](alma-ltp-relay-backlog.csv) labels 304b21e as
`base` and 1b28da1 as `checked`. All four had **1,024 pending
outbox records** on node 3 just before node 4 returned. This later
snapshot is distinct from the much smaller restart snapshot.

| Order | Build | Recovery s | CPU s | Locked messages | Missing at EOF |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | Prior | 8.671 | 8.433 | 2 | 318 |
| 2 | Updated | 8.162 | 9.066 | 0 | 868 |
| 3 | Updated | 7.957 | 8.439 | 0 | 852 |
| 4 | Prior | 8.787 | 8.164 | 5 | 350 |

Both updated transfers recovered sooner here, despite publishing EOF
earlier relative to the data. The two extra runs per revision do
not establish a consistent recovery advantage. The lock counts
and delivery checks provide stronger evidence of improved writer
coordination. CPU seconds span the whole transfer.

To repeat, build both revisions in separate directories, then run
the Rust gap job (`--index 2 --records 1024`) under
`unshare --user --map-current-user --ipc --` with the build's BSL and
QCBOR libraries on LD_LIBRARY_PATH. Use base ports 37300 through
37600 in steps of 100. The disposable driver added one read-only
`len(held())` immediately before `restore = clock()`, recorded
as `restore_backlog` along with the build directory name. Each
invocation selects round one. The CSV preserves execution order.

## Workload and interpretation

The [comparison driver](../scripts/compare_ltp_five.py)
alternated homogeneous C and Rust runs in three rounds on AlmaLinux
10.3, four vCPUs, XFS in /var/tmp, SELinux enforcing and kernel FIPS
flag 1. The guest ran in unconfined_t. This measures the software on a
shared VM outside the dedicated BPNode domain. It does not qualify a
cryptographic provider. One-minute guest load ranged from 0.85 to 3.16.
Host contention outside the guest was unmeasured.

* The file traversed ipn:10 → 20 → 30 → 40 → 50 over four loopback
  LTP/UDP hops. Each transfer carried 1,024 records of 4,096 bytes plus
  authenticated EOF. Maximum LTP segment size was 1,024 bytes.
  Endpoints used a fresh AES-256-GCM key. Each adjacent pair had a
  separate HMAC-SHA-512 key for signed compressed custody signals.
  Custody retry, LTP checkpoint and report timers were each 1,000 ms.
* C ran native cFS with synchronization overlap. Rust ran release CPU
  software workers with the file fixture outside the cFE Software Bus.
  The controller checked the default 64 pending Rust replies at all
  30 receiving-node startups. No explicit worker pacing or optional
  handoff batching was enabled.
* In each interruption, after one delivered and drained record,
  node 4 stopped. Node 3 accumulated at least four outbound custody
  IDs, stopped and restarted on its original SQLite files. The
  controller checked the retained set after restart and before
  restoring node 4 at least ten seconds into the outage. The next
  data record had to remain absent until restoration. This exercises
  process restart on persistent storage.
* Each table entry is the median of three trials except the throughput
  range and the highest sampled aggregate peak PSS. Goodput counts
  4 MiB once over time from source release until EOF and every output
  file at full length, including any outage. The driver subsequently
  verifies the bytes. Recovery starts just before restarting node 4.
  Drain includes observation of empty custody state. Another six
  seconds of stable drain are required and excluded from timing.
* CPU covers all five nodes and replacement processes until complete
  output, excluding the controller. One busy vCPU is 100%. PSS shows
  median idle and maximum sampled proportional memory, summed over
  running nodes. Sampling roughly every 50 ms can miss short peaks.
  See [the original method](alma-ltp-five.md) for the validation details.

## Diagnosis

Three relay connections competed for the outbox WAL writer. One copied
a committed handoff, one armed a transmission and one applied a verified
downstream custody response. SQLite could repeatedly put a waiting
writer to sleep while another connection acquired the next turn.
Admission and retirement also wrote to the same inbox. A live trace
on Rust 304b21e reproduced a database-locked error at relay 20 during
offer arming, followed by successful delivery. The sender had 100 ms
to acquire the writer. The code bounded SQLite acquisition, while
the observed call duration also included statement and commit work.

The following timings use one additional instrumented live file
per revision. In disposable release builds, monotonic timestamps
bracketed `accept`, nonempty handoff, `arm_transmission`, `transmit`
and `signal`. A trace line after each call recorded elapsed microseconds
and error status. The controller ran the same Rust live trial and
pooled nodes 2–4 before removing the fixture. The p95 is the sorted
sample at zero-based index floor(0.95 × count). These are elapsed
call times, including any scheduling delay. Instrumentation can
perturb timings. The comparison above used uninstrumented binaries.

| Relay stage | Prior p95 ms | Updated p95 ms | Prior maximum ms | Updated maximum ms |
| --- | ---: | ---: | ---: | ---: |
| Incoming admission | 5.214 | 4.831 | 20.614 | 39.399 |
| Handoff | 13.754 | 10.736 | 134.544 | 125.454 |
| Arm SQLite call | 10.557 | 3.975 | 105.178 | 117.241 |
| LTP transmit | 10.672 | 8.361 | 132.452 | 123.922 |
| Verified signal processing | 12.038 | 8.219 | 131.157 | 121.600 |

The original trace counted 3,076 arm attempts for 3,075 relay
transmissions, including the one failed attempt. The updated trace
counted 3,075 calls per stage and no errors. From the start of the
sender's budget, including its FIFO turn, rechecks and SQLite call,
the updated p95 was 6.829 ms and maximum 122.019 ms. A successful
commit can finish after 100 ms. Long individual stalls remain.
The signal median rose from 3.429 to 4.489 ms even as its tail fell.
The two traces do not separate storage, scheduling and queue time.

The default inbound loop also slept at least 1 ms before every poll,
even with queued traffic. Handoff had another 1 ms floor. The relay
sender paid an extra interval after eight successful sessions even
if that burst already took longer than 1 ms.

The [Rust revision](https://github.com/banderson777/bpsec-bplib-rust/commit/1b28da152e74cb10eb8b3a40dd79e20c8603c55b)
coordinates local writers in FIFO order per database. The handoff
drops its outbox turn before acquiring an inbox turn. A failure in
between preserves the staged identity for replay. The sender shares
the existing 100 ms acquisition budget between its turn and SQLite.
It rechecks time and contact and drops its turn before transmission.
SQLite FULL commits, exact-frame checks, expiry, signature verification
and downstream peer binding remain in place. External processes and
maintenance still rely on SQLite arbitration.

With default pacing, Unix relays wait on both inducts with a 10 ms cap
shortened by either receiver's protocol deadlines. They service
responses first, then data, up to 32 datagrams and one admission per
socket per pass. Handoff and sender credit elapsed work and wake
directly from idle on notifications. Explicit
`BPNODE_WORKER_SLEEP_MS=1` restores the former pacing while retaining
writer coordination. See the [deployment guide](https://github.com/banderson777/bpsec-bplib-rust/blob/1b28da152e74cb10eb8b3a40dd79e20c8603c55b/docs/ltp-custody.md)
for resource limits and fallback behavior.

## Reproduce and verify

Use integration 6310da5 or this report revision with its recursive
submodules (BPNode 228c576, BPLib 1dc6597, BSL 6dd7aea), Rust 1b28da1
and the [AlmaLinux dependencies](alma-ltp-mixed.md#reproduce-on-almalinux).
Set QCBOR, MLIB and any needed JANSSON_HEADER and JANSSON_LIB.
Enable private user and IPC namespaces, access to child smaps_rollup
and free loopback ports. The measured series reused the previous native
mission and rebuilt the Rust host in a disposable copy with the same
fixture changes. A fresh equivalent build from the report revision uses

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/relay.XXXXXXXX)
mkdir "$lab/base"
OUT="$lab/base" LTP_FIVE=1 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$QCBOR/lib"
python3 scripts/compare_ltp_five.py --build "$lab/base" --port 35800 --records 1024 --trials 3
python3 scripts/compare_ltp_five.py --build "$lab/base" --port 36700 --check-peer
python3 scripts/compare_ltp_five.py --csv docs/alma-ltp-relay.csv
python3 scripts/test_compare_ltp.py
```

The separate wrong-neighbor check passed. With relay 20 provisioned
to expect 40 instead of 30, all nine records arrived intact. All nine
outbound offers remained pinned to 40 with retry state across two
checks 1.2 s apart. The legitimate response from 30 could not release
those offers. This intentionally undrained trial is outside the table.

On Ubuntu, 69 Rust library, 26 custody and 12 memory tests passed.
The host example passed 15 tests with software and LTP, 20 with
software and EPP, 22 with both and 15 with LTP and handoff batching.
The default features plus EPP and LTP passed 80 example tests.
The combined release example passed 22 tests on AlmaLinux. The
ignored file fixture ran under the five-node supervisor. Separate
constellation and old-WAL scenarios were outside this run. Clippy
passed on the combined software example and tests. Regression coverage
includes readiness on either socket, suspension, the second socket's
retry deadline, FIFO timeout ordering and failure on either side of
handoff commit. The integration checks regenerate both published tables. Shared
row validation checks trial order, timers, retention and rates for
the full series and the Rust-only controls without requiring C rows
in a Rust-only file.
