# Single-hop file throughput with signed LTP custody

22 December 2026 UTC · [Prior trials](wsl-ltp-before.csv) · [Updated trials](wsl-ltp-after.csv) · [C BPNode changes](https://github.com/banderson777/bp/commit/97ab0982a8df8246e84cde9219759abaaaca1bcb) · [LTP interoperability](ltp-interop.md)

**C to C delivered 3.528 Mbit/s of file data**, up from 0.212 in
the earlier session. C to a stock Rust CPU receiver delivered 3.857
Mbit/s, up from 0.339. The unchanged Rust CPU pair delivered 2.464
Mbit/s versus 2.467 previously. Compare senders against the same peer.
These are small, warm-start loopback transfers with one sender and
one receiver. They do not establish a network interface limit.

See the [paired Rust follow-up](wsl-rust-ltp.md) for the subsequent
sender and receiver changes with the same C pin.

## Reading the rates

The clock starts when the controller releases prepared files after
both endpoints start. It stops when the sender has submitted all
129 records, including EOF, and the controller observes no outstanding
custody obligations. The driver checks the store after a minimum
packet count, then samples for drain at nominal 1 ms intervals.
Observation, host scheduling and file admission contribute to the
elapsed time. Startup, file preparation and the final independent
output comparison are outside this interval.

* **UDP Mbit/s** equals eight times the sum of successful sender UDP
  payload bytes divided by elapsed seconds and one million. This
  includes BP, security, LTP segmentation, repeats and outgoing link
  controls, including reports on reverse custody sessions. It excludes
  inbound traffic, UDP/IP headers and link framing. The separate IPv4
  estimate adds 28 bytes per datagram assuming no options or fragmentation.
* **File Mbit/s** uses the same denominator and counts the original
  524,288 bytes exactly once. For example, the median C to C transfer
  carried 4.194304 megabits in 1.189 seconds. This measure of goodput
  is useful for planning file delivery under these lab conditions.
* **Last data** measures release through the final outbound data segment,
  including retries. **Drain** measures release through custody clearance.
  File rate through last data is also in the CSV. Subtract these two
  times within a trial to estimate the remaining wait for release.
* **Checkpoint gap** is the median interval between consecutive type 3
  checkpoints. **Extra checkpoints** counts those above the expected
  129. This can include both LTP retries and fresh BP attempts. The CSV
  includes counts of report ACKs, reports, checkpoint intervals longer
  than 950 ms and receiver log messages indicating backpressure. The
  measurements do not assign a separate byte cost to each retry.

## Results

Each row contains independent medians of three trials and the observed
file rate range in decimal Mbit/s. The last two rows use a diagnostic
Rust receiver with 256 waiting replies instead of eight. All Rust
senders use the original queue configuration.

### Updated

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.814 | 3.528 | 3.522–4.459 | 0.828 | 1.189 | 5.28 | 0 |
| C | Rust CPU | 2.588 | 2.407 | 2.394–2.563 | 1.501 | 1.742 | 7.52 | 0 |
| Rust CPU | C | 4.207 | 3.857 | 3.524–3.945 | 1.061 | 1.087 | 7.94 | 0 |
| Rust CPU | Rust CPU | 2.672 | 2.464 | 2.325–2.490 | 1.697 | 1.702 | 10.24 | 0 |
| Rust CPU enlarged reply queue | C | 4.116 | 3.773 | 3.449–3.860 | 1.085 | 1.112 | 7.96 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 2.509 | 2.314 | 2.230–2.398 | 1.808 | 1.813 | 10.30 | 0 |

### Prior session

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 0.231 | 0.212 | 0.210–0.213 | 19.542 | 19.739 | 152.06 | 0 |
| C | Rust CPU | 0.226 | 0.210 | 0.206–0.213 | 19.661 | 20.020 | 152.33 | 0 |
| Rust CPU | C | 0.371 | 0.339 | 0.336–0.339 | 12.135 | 12.383 | 8.20 | 11 |
| Rust CPU | Rust CPU | 2.675 | 2.467 | 1.551–2.527 | 1.696 | 1.700 | 10.20 | 0 |
| Rust CPU enlarged reply queue | C | 1.976 | 0.642 | 0.642–0.643 | 6.178 | 6.532 | 8.10 | 240 |
| Rust CPU enlarged reply queue | Rust CPU | 2.666 | 2.459 | 2.412–2.510 | 1.700 | 1.706 | 10.16 | 0 |

All 18 updated transfers delivered the expected file data and drained
source custody. Each run had exactly 512 non-checkpoint data packets.
All 2,322 expected data checkpoints and 2,322 sender
report ACKs were observed. There were no extra checkpoints, gaps
over 950 ms or receiver queue warnings. The earlier C to Rust runs
each logged 11 queue warnings and 11 long gaps. Increasing the
receiver queue alone had allowed repeated offers to inflate UDP bytes
without a corresponding improvement in file rate. The updated C sender
worked with the stock queue.

These are separate sessions. The original matrix used successive
groups of trials. The new driver rotates receivers and changes sender
order, uses a common release marker and checks C contact startup.
The Rust control stayed close to its earlier median. Three trials
per pairing are insufficient to characterize rare stalls or quantify
a general speedup on other hosts. The extra active checks can increase
CPU wakeups. CPU utilization and energy were not measured.

## What changed in C

The previous poll returned zero both on an empty socket and after
consuming one incomplete segment, report ACK or ignored datagram.
The native worker then returned to the scheduler. At the lab's 25 ms
cadence a five-segment block and the previous report ACK could consume
six wakes. Both senders showed about 152 ms between checkpoints when
sending to C. On the return path the same delay could leave a Rust
peer waiting on C to respond to one signed acceptance while more
responses filled the queue.

The new `BP_LtpPollBurst` drains at most 32 queued datagrams per call,
counting controls and rejected input. It stops at the first complete
block, empty socket, error or limit. The original single-datagram API
is preserved. The worker still charges admitted bytes to the existing
per-cycle budget. Following successful block admission the C worker
allows up to 12 additional idle rechecks spaced by a requested 1 ms,
outside the lifecycle lock. A new accepted block refreshes the budget.
An idle first call returns immediately. Define
`BPNODE_LTP_BURST_RECHECKS=0` to disable the extra waits.

The same scheduling serves data and reverse compressed custody signals
(CCS). The receiver still calls `BP_LtpFinish` only after deciding
admission. Only an authenticated matching acceptance releases BP custody.
The LTP report alone cannot release it. CCS aggregation, the 25 ms
lab scheduler wake, cryptography, SQLite and retry policy are unchanged
between the two measurements. These trials evaluate both scheduling
changes together.

## Workload and test boundaries

Ubuntu 22.04.5 WSL2, GCC 11.4 with the native mission built at `-O2`,
Rust 1.96 release, CPU only. The previous integration revision was
`f70733a` with BPNode `fc8cba2`. The updated pin is `97ab098`.
Both runs use [Rust c0b9e00](https://github.com/banderson777/bpsec-bplib-rust/tree/c0b9e00f8aad520b1ce5e020f4ec85db5f37c11b).
No Rust production changes were required.

* IPN 10 to 50, no relay. Raw IPv4 loopback UDP, all-red LTP service
  1, 1,024-byte data segments, one-second checkpoint and report
  timers, one-second BP retries, no injected delay or loss.
* 128 deterministic 4 KiB files, one 40-byte application header each
  and one EOF. Per-trial keys, AES-256-GCM payloads, signed HMAC-SHA-512
  custody responses on independent reverse LTP sessions. Each run
  uses a private working directory and its own Linux IPC namespace.
* The temporary C fixture maps the endpoints directly, pins CCS
  source 50 and destination 10 and selects 1,000 ms BP retries in
  the benchmark copy. The five-node demo normally uses 30 seconds.
  Rust runs native custody workers through its test file adapter
  expanded to 129 records. C output is checked against manifest sizes
  and SHA-256 digests. Rust output is compared record by record.
* A Linux interposer loaded only on the sender records monotonic
  timestamps, lengths, LTP types and destination ports on successful
  writes. The benchmark includes its overhead. A first launch exited
  before release because both the launcher and the child opened the
  meter output. The fixed meter opens the private file for append with
  symlink following disabled. No timed trial was discarded.
* Trusted local test network only. Neither physical propagation nor
  actual interface counters, IP loss, external routing, multi-sender
  contention or flight hardware are modeled.

## Reproduce on Ubuntu WSL

Use the [Linux build prerequisites](wsl-gpu-segments.md#reproduce-on-ubuntu-wsl)
and initialized submodules. CUDA is unnecessary. Provide QCBOR and
m-lib paths, plus `JANSSON_HEADER` and `JANSSON_LIB` if installed
outside the system paths. Use a clean shell with no tracing, GPU or
large-segment overrides and free UDP ports. The build copies C sources
and archives the Rust checkout's committed HEAD. Keep the build tree
private. A complete run writes `$OUT/ltp.csv`.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = c0b9e00f8aad520b1ce5e020f4ec85db5f37c11b
export RUSTUP_TOOLCHAIN=1.96.0
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
export OUT="$(mktemp -d /tmp/ltp-direct.XXXXXXXX)"
unshare --user --map-current-user --ipc -- true
LTP_DIRECT=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib"
python3 scripts/compare_ltp.py --build "$OUT"
cmake --build "$OUT/native/integration" --target bplib_ltp_cla
python3 integration/test_ltp.py "$OUT/native/integration/libbplib_ltp_cla.so"
python3 scripts/compare_ltp.py --csv docs/wsl-ltp-before.csv
python3 scripts/compare_ltp.py --csv docs/wsl-ltp-after.csv
python3 scripts/test_compare_ltp.py
python3 docs/check_documentation.py
```

## Regression evidence

* Six raw LTP tests passed. The burst fixture queues an empty datagram,
  invalid packets, a partial block and checkpoints. It checks the
  32-packet boundary, pending admission, refusal without a report,
  successful retry and an ACK followed by another complete block.
* All 19 native BPNode component targets passed in the LTP build.
  Separate idle and post-admission cases verify zero initial delay
  and the exact retry budget. The two CLA targets passed with LTP
  disabled. See the [component build procedure](review-2026-12-14.md).
* In separate five-node builds with the normal neighbor map and
  mission timers, raw LTP and EPP regressions passed. The
  [mixed driver](ltp-interop.md#repeat-the-tests) passed Rust source
  and sink cases in both modes. Raw UDP `--case sink --disrupt`
  forced selective repair and corrupted return signatures. C held
  all four offers until valid signals arrived and custody drained.
* A clean rebuild passed three more direct trials covering all three
  receiver profiles. These checks are outside the timed comparison.
  The offline tests regenerate both published tables, check the
  measurement interval and reject inconsistent rates and counters.
