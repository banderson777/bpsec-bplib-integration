# Single-hop LTP timing between Rust offers

23 December 2026 UTC · [Earlier stalls](wsl-ltp-source.md) · [Diagnostic samples](wsl-ltp-gaps-probe.csv) · [Rust implementation](https://github.com/banderson777/bpsec-bplib-rust/commit/8b588d6315bae7ec7d18e9dfe789cbc6d82d3264)

**The Rust source waited for a filesystem sync between every pair of
sessions.** In a reproduction, a single sync on the outbound thread
occupied 98.996 ms of a 99.244 ms pause. Grouping durable writes reduced
the number of Rust-to-C gaps containing a sender sync from 128 to a
median of 17 per transfer. The longest Rust-to-C gap across 18 updated
trials was 9.29 ms. These results do not establish an upper bound.

The standard matrix showed an 8.0% Rust-to-C file rate improvement,
from 3.461 to 3.738 Mbit/s, and an 11.3% Rust-to-Rust improvement,
from 6.446 to 7.175 Mbit/s. **The larger Rust-to-C sample found no
consistent gain in throughput through custody drain.** Across 15
additional pairs the file rate changed from 3.544 to 3.528 Mbit/s.
The updated build won eight pairs. Median time through last data fell
from 968 to 872 ms. The median of each trial's remaining wait for
custody clearance rose from 218 to 316 ms, offsetting the earlier
completion of sending.

## Evidence and limits

The gap starts at the sender's type 9 report ACK and ends at the first
data send of the next LTP session. It excludes waiting for the
preceding type 8 report. The [original trials](wsl-ltp-source.csv)
retained gap summaries only, so the individual 100.634 and 124.513 ms
events cannot be reconstructed exactly.

Temporary worker probes timed selection, queue acquisition, arming and
submission. Initial runs did not reproduce the stalls. A lighter probe
around sync system calls with the unmodified prior Rust binary caught
one in trial 14 of 15, after ACK 46. The call began about 0.17 ms after
the ACK. That leaves about 0.25 ms of the gap outside the call. The
diagnostic CSV records each trial's largest gap and any outbound-thread
sync longer than 4 ms starting in that gap. Blank sync cells indicate
no qualifying event. A separate 21-run probe identified WAL syncs on
the offer thread and occasional database checkpoint syncs. The
99 ms probe did not record a filename. The trace establishes a
blocking sync in the sending path. It cannot identify the underlying
host storage or scheduling cause of the long syscall.

Previously, each protected offer required a new SQLite FULL commit
after the preceding session. A slow sync directly delayed the next
send. The worker's 100 ms acquisition budget bounds waiting for the
writer. It cannot bound the subsequent commit. The reproduced pause
required no one-second LTP timeout. No timer or SQLite durability
setting was relaxed.

In the 15 additional pairs, the median of per-trial median gaps fell
from 1.30 to 0.12 ms, while the median 95th percentile rose from
2.44 to 2.90 ms. The writes now concentrate at burst boundaries.
Median per-trial maxima also rose, from 4.26 to 5.39 ms. The worst
prior gap in that sample was 11.18 ms, so neither release reproduced
a 100 ms gap in the paired Rust-to-C runs. Across the 18 updated
Rust-to-C transfers the sender synced in 307 of 2,304 gaps. The
prior sender synced in all 2,304.

One updated Rust-to-Rust run had a **94.18 ms** gap with only 1.92 ms
in the sending thread's own sync calls. Its remaining delay is
unattributed. The meter excludes syncs on other threads, including
writes that can hold a turn ahead of the sender. A slow commit can
still delay a burst. The measurements support a reduction in exposure
to sync stalls, with no guarantee of eliminating them.

## Custody and failure handling

* [The protected LTP source](https://github.com/banderson777/bpsec-bplib-rust/blob/8b588d6315bae7ec7d18e9dfe789cbc6d82d3264/docs/ltp-custody.md#durable-source-bursts)
  prepares two to eight eligible first offers together within the
  existing burst and memory limits. This applies with zero configured
  one-way propagation, default worker pacing and a BP retry of at least
  one second. Explicit pacing, delayed contacts, short retries, relays,
  direct EPP and individual retransmissions retain separate commits.
* One FULL transaction pins the exact protected images, intended
  peers and retry deadlines. A stale member rolls back the group.
  Sessions still run serially. The sender checks contact, lifetime,
  pending state, peer, ciphertext and retry before each handoff.
* A staged peer has no new authority to release a record. After the
  first successful data send of each session, the worker records its
  ID, digest and individual retry deadline. It publishes started
  entries at burst completion or when processing a verified custody
  signal. Receipt matching still requires the correct peer, scope,
  freshness and subject. A link ACK cannot release custody.
* An interruption can leave staged records that are retried from
  their durable images at the original deadline. Loss of an in-memory
  dispatch notification can cause a duplicate transfer. A provisional
  record remains in custody until authorized release or expiry.

## Trial design

[Prior matrix](wsl-ltp-gaps-prior.csv) · [Updated matrix](wsl-ltp-gaps.csv) · [Prior focused trials](wsl-ltp-gaps-focus-prior.csv) · [Updated focused trials](wsl-ltp-gaps-focus.csv)

Ubuntu 22.04.5 WSL2, GCC 11.4 `-O2` and Rust 1.96 CPU-only release.
The integration baseline was `023c25d` with C BPNode `97ab098`
and this report's meter in both builds. Rust changed from
[9e53a1c](https://github.com/banderson777/bpsec-bplib-rust/tree/9e53a1cc73cc38f979d386c13ec611d20d2e5de6)
to [8b588d6](https://github.com/banderson777/bpsec-bplib-rust/tree/8b588d6315bae7ec7d18e9dfe789cbc6d82d3264).
The [direct mission](wsl-ltp.md#workload-and-test-boundaries) sent
128 deterministic 4 KiB files plus EOF from IPN 10 to 50 on all-red
LTP over IPv4 UDP loopback. Data segments were at most 1,024 bytes.
Checkpoint, report and BP custody retransmission timers were each
one second. Each trial used persistent SQLite custody, AES-256-GCM,
signed HMAC-SHA-512 custody responses, fresh keys, stores and an
isolated IPC namespace. There was no injected loss, I/O delay or
network delay.

The matrix pairs each current trial with a prior trial against the same
receiver, rotating endpoints over three rounds. The prior build runs
first in rounds one and three. The enlarged queue changes the diagnostic
Rust receiver from eight to 256 waiting replies. A separate Rust-to-C
series alternates build order across 15 pairs. All **66 transfers**
delivered exact data and cleared custody. Each build produced 4,257
checkpoints and 4,257 report ACKs. Neither had extra checkpoints, gaps
between checkpoints over 950 ms or receiver queue warnings.

File Mbit/s counts the original 524,288 bytes once. UDP Mbit/s counts
all successful outbound UDP payloads including security, controls and
retries, excluding IP/UDP headers and inbound traffic. Both measure
release of prepared files through observed source custody clearance
after EOF submission. Startup and independent verification are outside
the interval. Last data and drain are seconds from release. These are
warm loopback results. CPU utilization and physical link capacity were
not measured.

Tables give independent medians except for ranges and pair counts.
Arrows show prior → updated. First data measures release to first
send. Checkpoint to ACK includes peer processing. Each clean trial
has 128 ACK-to-next-data gaps. The 95th percentile uses rank 122.
The maximum column is the median of the per-trial maxima. Repeated
sessions suppress ambiguous timing summaries.

The Linux meter timestamps `fsync` and `fdatasync` on the thread
that sent each ACK and executes the original system call. It records
times only. The sync table counts gaps with at least one complete
call, total calls, cumulative call duration and time in those calls
within each trial's longest gap. Measurements include scheduler
delays during the calls. The meter itself adds some recording overhead.

### Prior Rust build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.750 | 3.468 | 3.256–4.244 | 0.953 | 1.209 | 5.52 | 0 |
| C | Rust CPU | 3.720 | 3.461 | 3.383–3.512 | 0.971 | 1.212 | 6.70 | 0 |
| Rust CPU | C | 7.565 | 6.936 | 5.716–7.863 | 0.582 | 0.605 | 3.38 | 0 |
| Rust CPU | Rust CPU | 6.990 | 6.446 | 5.326–6.782 | 0.646 | 0.651 | 4.38 | 0 |
| Rust CPU enlarged reply queue | C | 8.245 | 7.560 | 5.936–7.577 | 0.546 | 0.555 | 3.31 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 5.533 | 5.102 | 5.012–6.121 | 0.815 | 0.822 | 4.61 | 0 |

### Updated Rust build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.670 | 3.395 | 3.386–4.359 | 0.872 | 1.236 | 5.62 | 0 |
| C | Rust CPU | 4.018 | 3.738 | 3.549–4.509 | 0.855 | 1.122 | 5.56 | 0 |
| Rust CPU | C | 7.894 | 7.237 | 7.215–7.895 | 0.571 | 0.580 | 3.62 | 0 |
| Rust CPU | Rust CPU | 7.780 | 7.175 | 5.891–7.537 | 0.575 | 0.585 | 3.45 | 0 |
| Rust CPU enlarged reply queue | C | 7.852 | 7.199 | 5.719–7.886 | 0.571 | 0.583 | 3.30 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.340 | 6.769 | 5.899–7.052 | 0.606 | 0.620 | 3.61 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -2.1% | 2/3 | 31.65 → 28.50 | 4.74 → 4.83 | 0.75 → 0.76 | 2.39 → 2.48 | 7.45 → 7.07 |
| C | Rust CPU | +8.0% | 3/3 | 11.51 → 11.70 | 5.39 → 5.39 | 1.29 → 0.11 | 2.23 → 3.17 | 5.81 → 7.73 |
| Rust CPU | C | +4.3% | 3/3 | 29.84 → 28.67 | 2.32 → 2.54 | 0.81 → 0.82 | 3.76 → 2.91 | 9.68 → 6.53 |
| Rust CPU | Rust CPU | +11.3% | 3/3 | 8.00 → 7.34 | 2.77 → 2.94 | 1.52 → 0.11 | 4.02 → 6.84 | 5.46 → 11.94 |
| Rust CPU enlarged reply queue | C | -4.8% | 1/3 | 26.59 → 31.07 | 2.22 → 2.17 | 0.81 → 0.79 | 3.08 → 3.65 | 8.24 → 6.28 |
| Rust CPU enlarged reply queue | Rust CPU | +32.7% | 3/3 | 8.05 → 6.44 | 2.75 → 3.29 | 1.50 → 0.11 | 8.03 → 6.63 | 13.06 → 11.15 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 80.94 → 77.54 | 3.71 → 1.13 |
| C | Rust CPU | 128 → 17 | 132 → 34 | 147.57 → 33.98 | 1.61 → 2.75 |
| Rust CPU | C | 128 → 127 | 129 → 129 | 84.64 → 87.74 | 1.27 → 1.09 |
| Rust CPU | Rust CPU | 128 → 22 | 131 → 22 | 149.51 → 31.14 | 2.03 → 1.92 |
| Rust CPU enlarged reply queue | C | 128 → 128 | 130 → 129 | 86.21 → 87.37 | 1.26 → 0.99 |
| Rust CPU enlarged reply queue | Rust CPU | 128 → 20 | 131 → 28 | 188.65 → 32.16 | 8.40 → 1.30 |

### Focused trials, prior rust build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.809 | 3.544 | 3.425–3.585 | 0.968 | 1.183 | 6.69 | 0 |

### Focused trials, updated rust build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.792 | 3.528 | 3.437–3.661 | 0.872 | 1.189 | 5.62 | 0 |

### Focused trials, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | -0.5% | 8/15 | 6.25 → 6.61 | 5.39 → 5.44 | 1.30 → 0.12 | 2.44 → 2.90 | 4.26 → 5.39 |

### Focused trials, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 128 → 17 | 132 → 33 | 148.09 → 35.06 | 3.14 → 2.65 |

## Regression checks

* Release workspace tests passed with `epp,ltp` (187 passed, two
  ignored) and defaults (176 passed, two ignored). The native example
  with `epp,ltp` passed 80 with three ignored. Software-only builds
  passed 59 library and 22 example tests with `software,epp,ltp`
  (one ignored), 20 EPP-only (one ignored) and 15 LTP-only.
  Formatting and strict Clippy passed on the software profile's
  all-targets build and the `epp,ltp` library and native example.
* New checks cover stale-member rollback, bounds, failed publication,
  database reopen, wrong peer and digest, exact retry images, per-item
  deadlines, cancellation before send and a mid-burst interruption
  with signed acceptance attempts against unsent records.
* The [mixed five-node driver](ltp-interop.md#repeat-the-tests) passed
  source and sink placements over both UDP and EPP. Both UDP roles
  also passed `--disrupt --restart` with the fault driver's delayed
  contact settings. Four offers survived selective repair and invalid
  custody signatures. Restart without new input drained custody.
  The delayed profile exercises the individual offer path.
* Offline tests verify sync attribution, timing and counter bounds
  and recreate the archived tables. The diagnostic samples are
  separate from the two qualification datasets.

## Reproduce on Ubuntu WSL

Use this integration revision with pinned submodules, the
[Linux dependencies](wsl-ltp.md#reproduce-on-ubuntu-wsl) and an adjacent
Rust checkout with both revisions. Set absolute `QCBOR` and `MLIB` paths.
Start in the integration root with free ports and no tracing or GPU
overrides. Keep temporary trees private.

```bash
set -euo pipefail
umask 077
export RUSTUP_TOOLCHAIN=1.96.0
lab="$(mktemp -d /tmp/ltp-pair.XXXXXXXX)"
rust="$(realpath ../bpsec-bplib-rust)"
unshare --user --map-current-user --ipc -- true
for version in prior updated; do
    rev=9e53a1cc73cc38f979d386c13ec611d20d2e5de6
    if [[ $version = updated ]]; then
        rev=8b588d6315bae7ec7d18e9dfe789cbc6d82d3264
    fi
    git clone --local --no-checkout "$rust" "$lab/$version"
    git -C "$lab/$version" checkout --detach "$rev"
    mkdir "$lab/$version-out"
    OUT="$lab/$version-out" RUST_REPO="$lab/$version" LTP_DIRECT=1 bash scripts/build_secure.sh
done
export LD_LIBRARY_PATH="$QCBOR/lib"
python3 scripts/compare_ltp.py --previous "$lab/prior-out" --build "$lab/updated-out"
python3 scripts/compare_ltp.py --rust-to-c --port 22200 --previous "$lab/prior-out" --build "$lab/updated-out"
```

Each output tree receives `ltp.csv` and `rust-c.csv`. To validate the archived
data and regenerate the tables without building either endpoint, run

```bash
python3 scripts/compare_ltp.py --previous docs/wsl-ltp-gaps-prior.csv --csv docs/wsl-ltp-gaps.csv
python3 scripts/compare_ltp.py --rust-to-c --previous docs/wsl-ltp-gaps-focus-prior.csv --csv docs/wsl-ltp-gaps-focus.csv
python3 scripts/test_compare_ltp.py
python3 docs/check_documentation.py
```
