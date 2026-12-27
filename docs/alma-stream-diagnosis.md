# Why Rust trailed C in some uncapped CLA trials

The [event-driven follow-up](alma-readiness.md) tests native vectored transmission and bounded socket readiness against these original settings. Use integration `9cae187` and Rust `ee7238ea` to rebuild this historical fixture.

**The reproducible gap was BP/EPP.** In three matched rounds Rust
trailed C by 14% at 4 KiB and 55% at 16 KiB. Most of the larger gap
came from how often the benchmark receiver went to sleep. A second,
smaller difference came from how the sender assembled each EPP datagram.
The earlier LTP/UDP and TCPCLv4 differences did not consistently recur.

This follow-up covers all seven cases where Rust-to-Rust delivered
less useful payload per second than C-to-C in the [uncapped comparison](alma-uncapped.md).
Rates below are decimal payload Mbit/s on AlmaLinux 10.3 loopback.
They do not predict encrypted, disk-backed throughput or a physical
interface's capacity. See the [20-node encrypted run](alma-priority.md)
for the separate custody and priority experiment.

## BP/EPP at 16 KiB

* **Waiting for input.** Both implementations share a fixture that
  requests a 50 µs sleep whenever a poll returns no complete frame.
  The actual median trial-average wait was about 112 µs for each.
  Rust-to-Rust slept 120 times per 1,000 frames versus 45 for C-to-C.
  That amounts to roughly 13.5 versus 5.1 µs waiting per frame. This
  accounts for about 8.4 µs of the 9.1 µs difference in elapsed time
  per frame. Timing and pacing of both endpoints matter. C → Rust
  reached 8.52 Gbit/s and Rust → C reached 8.00, both far below the
  17.43 Gbit/s C → C median. Changing only one endpoint retained the gap.
* **Remove the wait.** With continuous polling, C → Rust reached 67.00
  Gbit/s versus 68.49 for C → C. Rust → C reached 59.82 and Rust → Rust
  57.76. The remaining deficit followed the sender. At 4 KiB active
  Rust → Rust slightly exceeded C → C.
* **Remove the sender copy.** C sends a header and borrowed body with
  scatter/gather I/O. The normal Rust channel constructs a contiguous
  buffer. A fixture-only Rust variant builds the same header and uses
  a small C `sendmsg` bridge on its socket to submit both slices together.
  With active polling, this raised Rust → Rust to **66.80 Gbit/s**,
  within 2.5% of C. CPU time fell from 3.90 to 3.34 µs per frame
  (C 3.21). With sleeps still enabled it reached only 8.22 Gbit/s.
  This isolates the send path as a contributor without attributing
  every cycle to allocation.

Active polling consumed 172% of one CPU for the Rust pair versus 31%
with sleeps. For resource-constrained systems the next experiment should
use socket readiness plus bounded draining, then compare native vectored
sends under the same CPU budget. These switches are restricted to the
test fixture. No production receive loop or EPP default was changed.

## LTP/UDP and TCPCLv4

The three LTP default medians differed by at most 0.33%. At one session
both peers slept almost once per record, falling to about once per four
records with four sessions. Active polling at 16 KiB increased Rust from
973 to 3,629 Mbit/s at roughly five times the CPU. C reached 3,848 Mbit/s
in that variant. The residual active-mode difference needs profiling
before assigning a specific internal cause.

Rust led in all six paired TCPCLv4 baseline trials. Both implementations
paid for segmentation and cumulative acknowledgments. A 16 KiB payload
plus BP headers occupies at least 33 segments at 512 bytes but only one
at 17,000. The wider setting reduced Rust p95 from 4,519 to 138 µs and
raised throughput from 119 to 3,724 Mbit/s. Small differences from the
earlier sweep are sensitive to scheduling and shared platform load.
Three repeats cannot establish a universal ranking.

## Matched medians

Each of 40 combinations ran once in each of three shuffled rounds,
two seconds per trial, sequentially after the orbital sweep. Each column
uses the median of the corresponding trial metrics. Wins compare same-round
pairs. CPU sums endpoint work as percent of one core. Sleep is actual
receiver backoff time divided by elapsed time. An empty LTP read can
include processing control without delivering a complete bundle.
`active` removes sleeping, `vector` changes the EPP sender and
`wide` raises the TCPCLv4 segment size to 17,000 bytes.

| CLA | KiB | Sessions | C Mbit/s | Rust Mbit/s | Rust vs C | Rust wins | C / Rust sleep % | C / Rust CPU % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BP/EPP | 4 | — | 3,306.2 | 2,835.0 | -14.25% | 0/3 | 73.3 / 74.5 | 34.9 / 32.7 |
| BP/EPP | 16 | — | 17,425.0 | 7,891.8 | -54.71% | 0/3 | 65.0 / 81.3 | 57.0 / 31.2 |
| LTP/UDP | 4 | 1 | 248.0 | 247.7 | -0.13% | 1/3 | 84.0 / 84.0 | 18.5 / 19.4 |
| LTP/UDP | 4 | 4 | 770.3 | 770.9 | +0.08% | 2/3 | 64.5 / 64.6 | 40.8 / 42.0 |
| LTP/UDP | 16 | 1 | 975.8 | 972.5 | -0.33% | 1/3 | 83.0 / 82.7 | 20.5 / 21.7 |
| TCPCLv4 | 4 | — | 104.7 | 107.2 | +2.41% | 3/3 | 0.0 / 0.0 | 36.0 / 35.6 |
| TCPCLv4 | 16 | — | 115.2 | 118.7 | +3.08% | 3/3 | 0.0 / 0.0 | 35.8 / 35.5 |

### Controlled changes

| CLA | KiB | Sessions | Source → sink | Configuration | Mbit/s | CPU % | Sleep % | Empty reads per 1,000 | p95 µs |
|---|---:|---:|---|---|---:|---:|---:|---:|---:|
| BP/EPP | 4 | — | C → C | active | 25,685.5 | 163.9 | 0.0 | 823.9 | 5 |
| BP/EPP | 4 | — | C → C | sleep | 3,306.2 | 34.9 | 73.3 | 65.6 | 138 |
| BP/EPP | 4 | — | C → Rust | active | 26,006.9 | 164.3 | 0.0 | 941.3 | 5 |
| BP/EPP | 4 | — | C → Rust | sleep | 3,121.5 | 34.4 | 73.3 | 69.7 | 144 |
| BP/EPP | 4 | — | Rust → C | active | 25,640.2 | 164.5 | 0.0 | 924.5 | 5 |
| BP/EPP | 4 | — | Rust → C | sleep | 2,985.5 | 33.4 | 74.1 | 74.0 | 142 |
| BP/EPP | 4 | — | Rust → Rust | active | 26,118.6 | 164.9 | 0.0 | 950.9 | 5 |
| BP/EPP | 4 | — | Rust → Rust | sleep | 2,835.0 | 32.7 | 74.5 | 77.5 | 150 |
| BP/EPP | 4 | — | Rust → Rust | vector | 3,086.8 | 33.9 | 73.8 | 69.2 | 150 |
| BP/EPP | 4 | — | Rust → Rust | vector-active | 25,959.0 | 163.9 | 0.0 | 888.9 | 5 |
| BP/EPP | 16 | — | C → C | active | 68,494.2 | 167.7 | 0.0 | 143.3 | 13 |
| BP/EPP | 16 | — | C → C | sleep | 17,425.0 | 57.0 | 65.0 | 45.3 | 236 |
| BP/EPP | 16 | — | C → Rust | active | 67,000.0 | 170.1 | 0.0 | 197.4 | 9 |
| BP/EPP | 16 | — | C → Rust | sleep | 8,521.7 | 30.9 | 80.6 | 110.6 | 235 |
| BP/EPP | 16 | — | Rust → C | active | 59,821.3 | 172.9 | 0.0 | 779.0 | 10 |
| BP/EPP | 16 | — | Rust → C | sleep | 7,996.1 | 32.1 | 80.3 | 118.1 | 236 |
| BP/EPP | 16 | — | Rust → Rust | active | 57,759.6 | 172.2 | 0.0 | 1,758.8 | 10 |
| BP/EPP | 16 | — | Rust → Rust | sleep | 7,891.8 | 31.2 | 81.3 | 120.3 | 236 |
| BP/EPP | 16 | — | Rust → Rust | vector | 8,222.8 | 33.8 | 78.2 | 108.1 | 252 |
| BP/EPP | 16 | — | Rust → Rust | vector-active | 66,798.7 | 170.4 | 0.0 | 209.8 | 9 |
| LTP/UDP | 4 | 1 | C → C | active | 1,017.0 | 101.6 | 0.0 | 49,135.8 | 124 |
| LTP/UDP | 4 | 1 | C → C | sleep | 248.0 | 18.5 | 84.0 | 994.5 | 523 |
| LTP/UDP | 4 | 1 | Rust → Rust | active | 1,005.4 | 103.7 | 0.0 | 51,794.7 | 125 |
| LTP/UDP | 4 | 1 | Rust → Rust | sleep | 247.7 | 19.4 | 84.0 | 994.8 | 523 |
| LTP/UDP | 4 | 4 | C → C | active | 1,698.1 | 108.6 | 0.0 | 15,950.5 | 82 |
| LTP/UDP | 4 | 4 | C → C | sleep | 770.3 | 40.8 | 64.5 | 245.3 | 172 |
| LTP/UDP | 4 | 4 | Rust → Rust | active | 1,726.2 | 110.1 | 0.0 | 16,662.5 | 73 |
| LTP/UDP | 4 | 4 | Rust → Rust | sleep | 770.9 | 42.0 | 64.6 | 244.8 | 173 |
| LTP/UDP | 16 | 1 | C → C | active | 3,847.7 | 103.7 | 0.0 | 49,986.2 | 132 |
| LTP/UDP | 16 | 1 | C → C | sleep | 975.8 | 20.5 | 83.0 | 993.0 | 533 |
| LTP/UDP | 16 | 1 | Rust → Rust | active | 3,629.4 | 106.5 | 0.0 | 56,937.6 | 150 |
| LTP/UDP | 16 | 1 | Rust → Rust | sleep | 972.5 | 21.7 | 82.7 | 992.9 | 537 |
| TCPCLv4 | 4 | — | C → C | 512 B | 104.7 | 36.0 | 0.0 | 0.0 | 1,283 |
| TCPCLv4 | 4 | — | C → C | wide | 912.9 | 45.2 | 0.0 | 0.0 | 137 |
| TCPCLv4 | 4 | — | Rust → Rust | 512 B | 107.2 | 35.6 | 0.0 | 0.0 | 1,240 |
| TCPCLv4 | 4 | — | Rust → Rust | wide | 929.8 | 44.0 | 0.0 | 0.0 | 136 |
| TCPCLv4 | 16 | — | C → C | 512 B | 115.2 | 35.8 | 0.0 | 0.0 | 4,671 |
| TCPCLv4 | 16 | — | C → C | wide | 3,581.3 | 48.8 | 0.0 | 0.0 | 142 |
| TCPCLv4 | 16 | — | Rust → Rust | 512 B | 118.7 | 35.5 | 0.0 | 0.0 | 4,519 |
| TCPCLv4 | 16 | — | Rust → Rust | wide | 3,724.3 | 47.1 | 0.0 | 0.0 | 138 |

## Evidence and reproduction

[All 120 observations](alma-stream-diagnosis.jsonl) and the
[per-trial CSV](alma-stream-diagnosis.csv) include interval rates,
bidirectional IP counts or rates, useful fraction, submission-to-verified
receive latency, CPU, ready and peak RSS, load, and backoff counters.
See the [stream measurement definitions](alma-uncapped.md#workload-counters-and-reproduction).
Both endpoints run in one process in a private network namespace on
a shared four-vCPU VM. Frames are prebuilt with CRC32C and compared
byte for byte in sequence. These tests omit authentication, encryption,
custody and persistent storage. They exercise no line rate cap. LTP
retains one-second timers. Serial checkpoint repeats are unavailable.

Use the [priority build revisions](alma-priority.md#reproduction),
a fresh directory on XFS, the same dependencies as the uncapped sweep
and a clean Rust checkout. The script creates the output file exclusively.

```bash
set -euo pipefail
umask 077
cd "$C"
dir="$T/diagnosis"
mkdir -p "$dir/scripts" "$dir/rust"
ln -s "$C"/{integration,bplib} "$dir/"
cp scripts/{build_cla_pairs.sh,cla_pair.c,cla_pair.rs} "$dir/scripts/"
git -C "$RUST_REPO" archive HEAD | tar -xf - -C "$dir/rust"
bash "$dir/scripts/build_cla_pairs.sh"
unshare --user --map-root-user --fork python3 demo/diagnose_stream.py \
    "$dir/pair-build/cla_pair" "$dir/alma-stream-diagnosis.jsonl"
python3 demo/report_stream_diagnosis.py "$dir"
```

For offline validation run `python3 demo/report_stream_diagnosis.py docs`
and `python3 demo/test_priority_report.py`. The report checks the trial
plan, elapsed times, backoff mode, frame accounting and repeat coverage.

New code and measurements are available under Apache-2.0.
Third-party dependencies retain their licenses.
