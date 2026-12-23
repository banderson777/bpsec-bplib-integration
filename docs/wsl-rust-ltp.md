# Rust LTP throughput with signed custody on Ubuntu WSL

23 December 2026 UTC · [Prior CSV](wsl-rust-ltp-prior.csv) · [Updated CSV](wsl-rust-ltp.csv) · [C baseline and metric definitions](wsl-ltp.md)

**Rust CPU to Rust CPU improved from 2.112 to 3.696 Mbit/s** of useful
file data through custody clearance. The biggest improvement came at
the receiver. Even the unchanged C sender reached 6.630 Mbit/s against
the updated Rust receiver, up from 3.768. Comparing senders against
the same updated peer, Rust remained 44.3% behind C with the Rust
receiver and 30.3% behind with the C receiver.

Rust to C improved in all three pairs, from a median 2.049 to 2.294
Mbit/s. Treat the size of that gain cautiously. The unchanged C to C
control rose 17.2% by median while winning only one of three pairs.
Scheduling and storage variability matter on this host. Comparing
Rust to Rust against C to C alone would hide the sender gap.

See the [source admission and session timing follow-up](wsl-ltp-source.md)
for the next paired comparison with unchanged C code.

## What slowed Rust down

* **Receive scheduling.** The native worker could sleep after each
  incomplete segment or control. A typical record takes five data
  segments. The new worker drains up to 32 queued datagrams on both
  the forward and custody paths, stopping at the first admission,
  idle socket, suspension or error. Invalid packets count toward the
  budget. Existing report deadlines, admission checks and replay
  handling still apply. C sending to Rust isolates the receiver change.
  Time from checkpoint to outgoing report ACK fell from 7.34 to 2.57 ms.
* **Sender pacing.** A preliminary trace against the same prior Rust
  peer showed 3.57 ms from Rust's report ACK to its next data send
  versus 0.81 ms for C. The default protected LTP worker now shares
  one pacing delay across up to eight sequential successful offers.
  It rechecks stop, time, contact and eligibility between offers.
  Explicit `BPNODE_WORKER_SLEEP_MS` retains per-offer pacing. Direct
  EPP also keeps its previous cadence.
* **Durable writes.** The source previously committed the sequence and
  frame separately. A single SQLite FULL transaction now commits both
  or rolls both back. The separate pre-send commit still records the
  peer, retry and exact ciphertext. For a verified custody signal the
  common native handler now selects up to 32 matching offers for its
  authorized peer at once. Each group rechecks IDs and digests and
  commits the releases and cleanup together. Later groups can remain
  pending for replay. These shared custody changes also affect other
  native users of the same paths.

Temporary wall-clock probes around Rust offers helped separate local
work from waiting on the peer. In one baseline run against Rust the
median selection and preparation times were 62 and 38 microseconds.
Arming the offer took 4.01 ms including database wait, and sending
through the LTP report took 7.03 ms. With receive bursts alone the
latter fell to 2.45 ms. With all changes, arming took 1.11 ms and
sending through the report took 2.42 ms in a probe run. These probes
include scheduling time and concurrent writers. They do not isolate
disk service time. The timed binaries exclude these probes.

**Remaining delays.** Rust still waits longer between sessions with
both peers. With a C sink, Rust's median release to first data also
increased from 168 to 229 ms, versus 28 ms for the updated C control.
The clock includes source admission and contention with the sending
worker. The traces cannot attribute all of that delay to SQLite.
The runs do not establish a benefit from enlarging the reply queue.
The default remains eight.

## Measurement and results

Ubuntu 22.04.5 WSL2, CPU only, GCC 11.4 `-O2` and Rust 1.96 release.
The integration source was `3922bf1` with [C BPNode 97ab098](https://github.com/banderson777/bp/commit/97ab0982a8df8246e84cde9219759abaaaca1bcb)
in both builds. The [prior Rust source](https://github.com/banderson777/bpsec-bplib-rust/tree/c0b9e00f8aad520b1ce5e020f4ec85db5f37c11b)
and [updated Rust source](https://github.com/banderson777/bpsec-bplib-rust/commit/5fd557c50fcdeb796655a24bf414016b140b3b56)
ran in adjacent pairs, prior first in rounds one and three, updated
first in round two. The driver rotates receiver order and alternates
senders. Each trial uses a fresh store, keys and IPC namespace.

One sender at IPN 10 sent 128 deterministic 4 KiB files plus EOF to
IPN 50 over IPv4 UDP loopback. The [direct fixture](wsl-ltp.md#workload-and-test-boundaries)
uses all-red LTP with 1,024-byte segments, one-second checkpoint,
report and BP custody retransmission timers, AES-256-GCM and signed
HMAC-SHA-512 custody responses on reverse LTP sessions. No injected
loss or delay. The enlarged queue control changes only the disposable
Rust receiver to 256 waiting replies.

**File Mbit/s** counts 524,288 original bytes once, multiplied by eight
and divided by elapsed seconds and one million. **UDP Mbit/s** counts
all successful outbound UDP payload bytes from the source, including
overhead and link controls, excluding inbound traffic and UDP/IP
headers. Both run from the release of prepared files through the
first observed source custody drain after all 129 submissions.
Startup and independent output checks fall outside that interval.
Last data and drain are both elapsed from release. These are warm
loopback measurements. Physical link capacity, CPU cost and energy
were not measured.

All 36 runs delivered the expected content and cleared custody. Each
had 512 non-checkpoint data datagrams, 129 checkpoints and 129 report
ACKs. Across both builds there were zero extra checkpoints, gaps over
950 ms or receiver queue warnings. These tables use independent
medians from three trials per row. The final table shows the relative
change in median file rate and how often the updated build was faster
in matched pairs.

The phase columns show prior → updated. First data is measured from
release. For each trial we take median intervals from type 3 checkpoint
to type 9 report ACK, then from ACK to the next session's first data
send. The former includes peer work and report handling. A report ACK
alone does not release BP custody. Reverse reports can interleave.
Ambiguous or repeated sessions suppress phase estimates for the pair
of groups. Individual medians need not add up.

### Prior Rust build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.036 | 2.808 | 2.015–3.519 | 1.232 | 1.494 | 7.49 | 0 |
| C | Rust CPU | 2.203 | 2.049 | 1.527–2.109 | 1.822 | 2.047 | 8.69 | 0 |
| Rust CPU | C | 4.110 | 3.768 | 3.381–3.868 | 1.099 | 1.113 | 8.36 | 0 |
| Rust CPU | Rust CPU | 2.290 | 2.112 | 1.638–2.119 | 1.982 | 1.986 | 12.63 | 0 |
| Rust CPU enlarged reply queue | C | 3.847 | 3.527 | 3.454–3.609 | 1.173 | 1.189 | 8.35 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 2.013 | 1.856 | 1.791–2.049 | 2.250 | 2.260 | 13.55 | 0 |

### Updated Rust build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.558 | 3.290 | 1.983–3.386 | 1.122 | 1.275 | 5.73 | 0 |
| C | Rust CPU | 2.466 | 2.294 | 1.831–2.618 | 1.598 | 1.828 | 8.33 | 0 |
| Rust CPU | C | 7.231 | 6.630 | 5.021–7.222 | 0.624 | 0.633 | 3.81 | 0 |
| Rust CPU | Rust CPU | 4.008 | 3.696 | 3.571–3.909 | 1.124 | 1.135 | 5.50 | 0 |
| Rust CPU enlarged reply queue | C | 5.837 | 5.351 | 4.235–6.897 | 0.765 | 0.784 | 3.59 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 3.942 | 3.635 | 2.303–3.925 | 1.148 | 1.154 | 5.13 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | +17.2% | 1/3 | 8.97 → 27.76 | 6.26 → 4.93 | 1.01 → 0.78 |
| C | Rust CPU | +12.0% | 3/3 | 167.80 → 229.10 | 5.79 → 6.34 | 2.77 → 1.75 |
| Rust CPU | C | +76.0% | 3/3 | 33.06 → 31.41 | 7.34 → 2.57 | 0.91 → 0.95 |
| Rust CPU | Rust CPU | +75.0% | 3/3 | 48.86 → 63.70 | 7.10 → 3.05 | 5.35 → 1.97 |
| Rust CPU enlarged reply queue | C | +51.7% | 3/3 | 30.33 → 30.06 | 7.32 → 2.39 | 0.97 → 0.86 |
| Rust CPU enlarged reply queue | Rust CPU | +95.9% | 3/3 | 136.75 → 74.46 | 7.32 → 2.99 | 5.74 → 1.78 |

## Regression checks

* Rust release workspace passed with `epp,ltp` (185 passed, two
  ignored) and default features (174 passed, two ignored). The
  `cfs_bpnode_app` example with `epp,ltp` passed 76 with three ignored.
  Software-only `software,epp,ltp` passed 57 library and 18 example
  tests with one ignored. The software LTP-only and EPP-only example
  builds passed 15 and 16 respectively, with one EPP case ignored.
* New tests exercise the receive limit, malformed input, suspension,
  refusal and replay, failed sequence/frame rollback and reopen,
  peer filtering, multi-group release and rollback on a trigger error.
* With the normal five-node mission, Rust as source and as sink passed
  [mixed C/Rust tests](ltp-interop.md#repeat-the-tests) over both raw
  UDP and EPP. Both UDP roles also passed `--disrupt --restart`.
  Selective repair recovered dropped data, invalid custody signatures
  left four offers pending, and restart with the same databases and
  no new input ended in exact delivery and drain. Those separate
  fault tests use the mixed driver's timers.
* Formatting and strict release Clippy passed for the library and
  native example with `epp,ltp` and for all targets with the software
  profile. A broader workspace all-targets lint still reports
  `clippy::unnecessary_literal_unwrap` at `examples/full_endpoint.rs:731`
  in the existing CPU-only STCP path. That path was left unchanged.

## Reproduce on Ubuntu WSL

Use a clean checkout of this report's integration revision with pinned
submodules, the [Linux dependencies](wsl-ltp.md#reproduce-on-ubuntu-wsl),
QCBOR and MLIB exported as absolute paths and the adjacent Rust repository
with both commits. Use free loopback ports and no GPU or tracing overrides.
Run from the integration root. Keep the temporary trees private.

```bash
set -euo pipefail
umask 077
export RUSTUP_TOOLCHAIN=1.96.0
lab="$(mktemp -d /tmp/ltp-pair.XXXXXXXX)"
rust="$(realpath ../bpsec-bplib-rust)"
unshare --user --map-current-user --ipc -- true
for version in prior updated; do
    rev=c0b9e00f8aad520b1ce5e020f4ec85db5f37c11b
    if [[ $version = updated ]]; then
        rev=5fd557c50fcdeb796655a24bf414016b140b3b56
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
python3 scripts/compare_ltp.py --previous docs/wsl-rust-ltp-prior.csv --csv docs/wsl-rust-ltp.csv
python3 scripts/test_compare_ltp.py
python3 docs/check_documentation.py
```
