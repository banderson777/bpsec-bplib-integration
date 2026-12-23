# Rust source admission and LTP session timing

23 December 2026 UTC · [Prior trials](wsl-ltp-source-prior.csv) · [Updated trials](wsl-ltp-source.csv) · [Earlier receiver work](wsl-rust-ltp.md)

**Rust to Rust rose from 3.240 to 5.763 Mbit/s of useful file data**
through custody drain. The updated source was faster in all three
pairs. C to the same Rust receiver stayed nearly flat at 6.373 and
6.360 Mbit/s. The gap between the Rust and C senders against that
peer narrowed from 49.2% to 9.4%.

The biggest difference was fewer long pauses. In the two clean prior
Rust-to-Rust traces, the longest waits from a report ACK to the next
data send were 138 and 206 ms. In all three updated runs they were
6.6 to 13.9 ms. Typical gaps stayed around 1.6 ms. One prior transfer
had a repeated checkpoint. All three count toward the throughput
median, but that repeat prevents a full timing comparison.

**Against C, the result was inconclusive.** Rust sent its first data
sooner (110 to 22 ms) but file throughput rose only 2.0% to 2.728
Mbit/s. The unchanged C-to-C control varied by 22.7% between medians.
The updated Rust sender was still 20.8% slower than C to this peer.
Two updated Rust-to-C transfers had maximum inter-session gaps of
100.6 and 124.5 ms. Five additional instrumented transfers to C
had maxima of 3.1 to 9.9 ms and no mid-transfer empty or failed offer
cycles. They did not reproduce those two stalls. The cause remains
unresolved. Three measured trials per pairing are insufficient to
estimate rare stall frequency or a general speedup.

The [follow-up sync measurements](wsl-ltp-gaps.md) investigate the
long sender gaps and compare the grouped source writes.

## Where the sender waited

A file record used to open a SQLite connection, check the schema and
install storage policy on every admission. The admission worker then
competed with the worker arming the next offer and the one processing
a signed custody signal. Only one connection can write the WAL at a
time. Repeated admission could reacquire the writer while another
connection was still sleeping in SQLite's busy handler. Short median
acquisition times hid the stalls. The sender also added a full default
sleep after every eight successful LTP sessions even when those
sessions had already taken longer than the interval.

In temporary diagnostic builds, monotonic timers measured the source
admission call, the immediate transaction acquisition and commit, the
offer path and the custody handler. Each entry below describes one
512 KiB transfer with a Rust source and a standard Rust receiver.
Probe output included elapsed times only. The paired runs below
used release binaries without these probes.

| Source observation | Prior | Updated |
| --- | ---: | ---: |
| Median synchronous admission call | 1.85 ms | 2.25 ms |
| Longest SQLite acquisition for arming | 53.87 ms | 0.21 ms |
| Sum of SQLite acquisition times for arming | 218.82 ms | 1.28 ms |
| Longest custody handler call | 334.25 ms | 8.39 ms |
| Longest LTP submission | 1,007.03 ms | 12.38 ms |

The acquisition probe starts just before SQLite's immediate transaction.
The custody probe spans the release path after verification, including
any turn wait. The updated arm first waits in the local queue, so the
SQLite column alone overstates time saved. Some delay moved to admission
and to the queue. The prior diagnostic transfer had 130 checkpoints
instead of 129. The diagnostic samples are illustrative and excluded
from the measured matrix.

## Changes and safeguards

* Each active protected LTP source reuses a serialized admission
  connection for that egress generation. Failed writes discard it.
  Calls before startup and direct EPP keep per-call connections.
* A FIFO orders source admission, arming and authenticated release.
  The sender shares its 100 ms acquisition budget across this queue
  and SQLite. A timed-out writer removes itself. The source refreshes
  time after waiting and checks contact state before arming.
  No turn spans network I/O. Maintenance and external processes
  still use SQLite's own locking.
* Default source pacing credits time spent completing eight serial
  sessions. Explicit `BPNODE_WORKER_SLEEP_MS` retains per-offer
  sleeps. Failed and idle cycles restore the pacing delay.
* Sequence assignment and frame admission still commit synchronously.
  A separate FULL commit pins the peer, protected image and retry
  before send. Link ACKs cannot release custody. Signed CCS validation,
  scope, expiry and digest checks remain in force.

## Comparison method

The [direct mission](wsl-ltp.md#workload-and-test-boundaries) ran on
Ubuntu 22.04.5 WSL2, GCC 11.4 `-O2` and Rust 1.96 CPU-only release.
We held integration `9e88cc3` and C BPNode `97ab098` fixed and used
this report's timing driver with [prior Rust](https://github.com/banderson777/bpsec-bplib-rust/tree/5fd557c50fcdeb796655a24bf414016b140b3b56)
and [updated Rust](https://github.com/banderson777/bpsec-bplib-rust/commit/9e53a1cc73cc38f979d386c13ec611d20d2e5de6).
The new connection reuse, write queue and pacing apply to Rust sources. C senders are
controls. Each sender and receiver combination ran in adjacent pairs,
prior first in rounds one and three, updated first in round two.
The driver rotated receivers and alternated senders. Each run used
fresh keys, stores and an isolated IPC namespace.

One source at IPN 10 sent 128 deterministic 4 KiB files plus EOF to
IPN 50 over all-red LTP on IPv4 UDP loopback. LTP data segments were
at most 1,024 bytes. The checkpoint, report and BP custody retry timers
were each one second. AES-256-GCM protected payloads. HMAC-SHA-512
authenticated custody signals over reverse LTP. No loss or delay was
injected. The enlarged reply queue is a diagnostic receiver with
256 waiting replies. The standard Rust receiver holds eight.

**File Mbit/s** counts the 524,288 original bytes once. **UDP Mbit/s**
counts all successful outbound UDP payloads at the source, including
security overhead, controls and repeats. It excludes inbound traffic,
UDP/IP headers and link framing. Both use the interval from release of
prepared files through the first observed source custody drain after
all 129 submissions. This includes admission. Startup and independent
file checks are outside the clock. Last data and drain are elapsed
from release. These small transfers measure application and protocol
performance on loopback. CPU cost and physical link capacity were
not measured.

All 36 transfers delivered the expected content and cleared custody.
The 18 updated trials had 2,322 checkpoints and 2,322 report ACKs,
no gaps over 950 ms and no receiver queue warnings. The prior set
had 2,323 checkpoints and 2,322 report ACKs. The first prior standard
Rust-to-Rust transfer had one extra checkpoint, one long gap and
one receiver queue warning. The median extra count below is zero
even for that group.

Each cell is a median across three trials except file ranges and
paired win counts. File change compares the two medians. Timing
arrows show prior → updated. First data is measured from release.
Within a clean trial the driver times each type 3 checkpoint to its
outbound type 9 report ACK, then each ACK to the next session's first
data send. Type 8 reverse reports can interleave. The last two columns
use the nearest-rank 95th percentile (rank 122 of 128) and the maximum
within each trial, then take the median across trials. Ambiguous or
repeated sessions suppress the paired phase estimates for that row.

### Prior Rust build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.035 | 2.807 | 2.205–2.812 | 1.235 | 1.494 | 6.72 | 0 |
| C | Rust CPU | 2.874 | 2.674 | 2.430–2.845 | 1.390 | 1.568 | 7.86 | 0 |
| Rust CPU | C | 6.951 | 6.373 | 5.922–6.901 | 0.651 | 0.658 | 4.11 | 0 |
| Rust CPU | Rust CPU | 3.514 | 3.240 | 1.731–4.385 | 1.289 | 1.294 | 4.97 | 0 |
| Rust CPU enlarged reply queue | C | 7.549 | 6.921 | 6.358–7.184 | 0.594 | 0.606 | 3.27 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 5.029 | 4.638 | 4.459–4.655 | 0.900 | 0.904 | 4.56 | 0 |

### Updated Rust build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.724 | 3.445 | 2.917–3.521 | 0.966 | 1.218 | 6.76 | 0 |
| C | Rust CPU | 2.933 | 2.728 | 2.429–2.829 | 1.314 | 1.537 | 8.18 | 0 |
| Rust CPU | C | 6.937 | 6.360 | 4.352–7.173 | 0.641 | 0.659 | 3.60 | 0 |
| Rust CPU | Rust CPU | 6.250 | 5.763 | 5.033–5.914 | 0.722 | 0.728 | 5.01 | 0 |
| Rust CPU enlarged reply queue | C | 6.998 | 6.416 | 5.701–6.600 | 0.630 | 0.654 | 3.81 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 6.328 | 5.835 | 5.602–5.844 | 0.713 | 0.719 | 4.96 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +22.7% | 3/3 | 29.66 → 12.12 | 5.99 → 6.06 | 0.73 → 0.70 | 2.88 → 2.71 | 11.64 → 7.61 |
| C | Rust CPU | +2.0% | 2/3 | 109.84 → 21.78 | 6.33 → 6.70 | 1.47 → 1.44 | 2.76 → 3.04 | 81.25 → 100.63 |
| Rust CPU | C | -0.2% | 2/3 | 40.09 → 14.54 | 2.95 → 2.62 | 0.78 → 0.79 | 3.49 → 5.52 | 9.83 → 9.14 |
| Rust CPU | Rust CPU | +77.9% | 3/3 | — | — | — | — | — |
| Rust CPU enlarged reply queue | C | -7.3% | 1/3 | 36.30 → 16.68 | 2.39 → 2.71 | 0.74 → 0.82 | 3.50 → 3.94 | 8.38 → 6.74 |
| Rust CPU enlarged reply queue | Rust CPU | +25.8% | 3/3 | 108.08 → 12.18 | 2.75 → 3.04 | 1.50 → 1.63 | 5.63 → 4.99 | 137.17 → 6.84 |

## Checks and reproduction

* Both release workspace suites passed, 185 tests with `epp,ltp` and
  174 with defaults, two ignored in each. The native `epp,ltp` example
  passed 79 with three ignored. Software-only `software,epp,ltp` passed
  57 library and 21 native example tests with one ignored. Software
  EPP-only passed 19 with one ignored and LTP-only passed 15.
* New tests cover FIFO ordering after timeout, connection reuse and
  recovery after failure, and pacing credit. Offline tests cover
  percentile boundaries and regenerate all tables from the CSVs.
  Formatting and strict release Clippy passed for the native example
  and library with `epp,ltp` and all targets with `software,epp,ltp`
  and default features disabled for that software profile.
* With the [normal five-node mission](ltp-interop.md#repeat-the-tests),
  `--case source` and `--case sink` passed with both `--ltp udp` and
  `--ltp epp`. Both raw roles also passed `--disrupt --restart` using
  the fault driver's timers. After selective repair and invalid return
  signatures, four offers stayed pending. Restart with the original
  databases and no fresh input ended in exact delivery and drain.

Use the [WSL prerequisites](wsl-ltp.md#reproduce-on-ubuntu-wsl) and
initialized integration submodules at the report revision. Export
absolute `QCBOR` and `MLIB` paths. Use a clean environment with free
loopback ports, no GPU or trace overrides and an adjacent Rust checkout
containing both commits. Keep temporary trees private.

```bash
set -euo pipefail
umask 077
export RUSTUP_TOOLCHAIN=1.96.0
lab="$(mktemp -d /tmp/ltp-pair.XXXXXXXX)"
rust="$(realpath ../bpsec-bplib-rust)"
unshare --user --map-current-user --ipc -- true
for version in prior updated; do
    rev=5fd557c50fcdeb796655a24bf414016b140b3b56
    if [[ $version = updated ]]; then
        rev=9e53a1cc73cc38f979d386c13ec611d20d2e5de6
    fi
    git clone --local --no-checkout "$rust" "$lab/$version"
    git -C "$lab/$version" checkout --detach "$rev"
    mkdir "$lab/$version-out"
    OUT="$lab/$version-out" RUST_REPO="$lab/$version" LTP_DIRECT=1 bash scripts/build_secure.sh
done
export LD_LIBRARY_PATH="$QCBOR/lib"
python3 scripts/compare_ltp.py --previous "$lab/prior-out" --build "$lab/updated-out"
```

Each output tree receives its own `ltp.csv`. To validate the archived
data and regenerate the tables without building either endpoint, run

```bash
python3 scripts/compare_ltp.py --previous docs/wsl-ltp-source-prior.csv --csv docs/wsl-ltp-source.csv
python3 scripts/test_compare_ltp.py
python3 docs/check_documentation.py
```
