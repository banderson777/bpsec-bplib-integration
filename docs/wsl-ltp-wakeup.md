# Waking the C worker for custody signals

23 December 2026 UTC · [Earlier idle flush](wsl-ltp-ccs.md) · [BPLib change](https://github.com/banderson777/bplib/commit/84d8b1b4fe0a483fd7c680f218fa7e84d7d7f56d) · [Stage measurements](wsl-ltp-wakeup-stages.csv)

**The C receiver sent its final custody signal sooner in every one
of 42 paired transfers.** The generic worker checked the administrative
queue once and then slept on the normal queue. A compressed custody
signal (CCS) could arrive while the worker was waiting up to 100 ms
for unrelated traffic. Notifying the worker when either queue becomes
ready removed about 60 ms of waiting at the end of a transfer.

## File delivery with a C receiver

Each row pools the three pairs in the first matrix, 15 focused pairs
and three pairs in the repeat matrix. Response time runs from the final
successful outbound data segment at the sender to the final reverse
CCS checkpoint send at the receiver. The two processes share the
Linux monotonic clock. Rates count the 512 KiB file once through
verified source custody drain. The two timing boundaries are different.

| Sender | Median response ms, prior → updated | Response wins | Median file Mbit/s, prior → updated | Rate wins | Median paired rate change |
| --- | ---: | ---: | ---: | ---: | ---: |
| C | 117.54 → 54.05 | 21/21 | 3.908 → 3.951 | 14/21 | +3.74% |
| Rust CPU | 116.37 → 49.58 | 21/21 | 3.974 → 3.766 | 14/21 | +7.36% |

**File throughput varied much more than response latency.** The last column
takes the median of 100 × (updated / prior − 1) within matched trials.
The two absolute rate columns take separate medians across each build.
Rust-to-C illustrates how these can move in opposite directions.
Its median release-to-last-data time increased from 0.933 to 1.054 s,
more than the time saved on the response. No sustained rate improvement
can be inferred for every sender and host load.

In the 15 focused pairs per sender, C-to-C response time fell from
118.07 to 56.90 ms and Rust-to-C from 117.27 to 47.79 ms. Median file
rates increased 1.2% and 2.7%, respectively. In each direction 11 of
15 pairs were faster. Reverse checkpoint totals across those 15 runs
were 68 → 72 for C and 76 → 76 for Rust.

The first three-pair C-to-C rate declined 7.4%. Two updated trials
had sender gaps of 107.5 and 135.7 ms between the report ACK and
next data. Sender sync calls accounted for 99.3 and 3.4 ms in those
gaps, respectively. The rest is unattributed. A component build ran
during part of the first series. A separate repeat after the other
builds and tests finished showed C-to-C up 19.4% and Rust-to-C down
22.8%. Even the byte-identical Rust-to-Rust control changed by −7.7%
in that repeat. Both matrices and all outliers are retained.

## Where the delay went

The native [trace driver](../scripts/ltp_stages.py) ran six additional
pairs per sender. Each cell gives a median in milliseconds. Columns
measure consecutive intervals, with the total calculated per trial.
These diagnostic transfers are separate from the throughput trials.

| Sender | C build | To collection | To submission | To egress | Egress wait | To send | Total |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rust CPU | prior | 12.418 | 39.828 | 59.754 | 3.834 | 0.152 | 117.232 |
| Rust CPU | updated | 12.435 | 29.282 | 0.011 | 0.039 | 0.109 | 42.218 |
| C | prior | 12.544 | 40.230 | 59.373 | 1.305 | 0.138 | 114.570 |
| C | updated | 11.944 | 39.265 | 0.011 | 0.020 | 0.109 | 51.418 |

* **To collection** starts at the last data checkpoint and ends at
  the last successful addition to the C custody collection. This
  includes admission and durable acceptance.
* **To submission** ends after the CCS job is submitted. The
  25 ms idle threshold, maintenance cadence, absolute deadline and
  size triggers still apply. Earlier absolute or size deadlines can
  make this interval shorter than 25 ms.
* **To egress** ends when the worker enqueues the administrative
  bundle for the contact. It includes dispatch and processing.
  This interval fell from roughly 59–60 ms to 0.011 ms. The change
  isolates the wait for administrative work.
* **Egress wait** ends when the CLA takes the bundle. **To send**
  covers final processing, signing and the reverse checkpoint send.
  Source verification and persistent release occur after that send.

In an initial diagnostic trace the final record entered the collection
15.47 ms after the last data send. The CCS was submitted at 51.08 ms,
queued for egress at 115.50 ms and dequeued at 126.92 ms. It went on
the wire at 127.04 ms. The generic worker had returned to the empty
normal queue after the last data job. BPNode sets its wait to
1,000 / 10 = 100 ms. The queue trace and blocked-worker regression
independently identify the missing notification. The final traces
show that most remaining time is now spent reaching the collection
and waiting for the configured aggregation check.

## Implementation and validation

[BPLib's dispatcher](https://github.com/banderson777/bplib/blob/84d8b1b4fe0a483fd7c680f218fa7e84d7d7f56d/ci/qm/src/bplib_qm.c) now waits for
either priority. [Queue handling](https://github.com/banderson777/bplib/blob/84d8b1b4fe0a483fd7c680f218fa7e84d7d7f56d/ci/qm/src/bplib_qm_waitqueue.c)
uses the normal queue mutex to protect the transition into the wait.
The worker checks the administrative queue first under its own lock
while holding the normal mutex. The administrative producer releases
its queue lock before taking the normal mutex and signaling. This
avoids a missed notification without holding both locks while waiting
for space. Spurious wakes recheck both queues against the same
deadline. Active jobs retain their current state transitions.
The idle checks now account for queued administrative work.

The [Linux regression](https://github.com/banderson777/bplib/blob/84d8b1b4fe0a483fd7c680f218fa7e84d7d7f56d/ci/qm/unit-test/bplib_qm_wakeup.c)
synchronizes with the actual timed wait and posts an administrative
job with no normal job. The original dispatcher timed out on that
case. The updated test passed 100 consecutive runs, including priority,
full-queue rejection, empty and timed waits, idle detection and 1,024
unique jobs per run through two producers and two consumers. The
custody component test passed. All 41 ordinary integration tests
passed with LTP and EPP enabled in a separate build.

## Benchmark method

Ubuntu WSL, one hop, loopback UDP, 128 × 4,096 application bytes
plus EOF, 1,024-byte all-red LTP segments, one-second custody and
LTP timers, AES-256-GCM payloads, HMAC-SHA-512 signed CCS and
persistent SQLite custody. No retry, durability, cryptographic
or aggregation policy changed. Native C runs cFS. Rust uses the
same CPU-only binaries in both builds. The enlarged Rust reply
queue is a separate receiver control. See the [metric definitions](wsl-ltp.md#reading-the-rates).

The two 36-transfer matrices and two 30-transfer focused series
passed all 132 content and stable custody-drain checks with exactly
129 data checkpoints each. Each prior and updated transfer is paired
by position within the same CSV series, alternating build order by
round or focused pair. The tables list **receiver first**. Changes in
the individual series compare their separate median rates. The
24 traced transfers also passed. The trace driver checks administrative
identities across enqueue and dequeue, counts, ordering and agreement
with send timestamps. It rejects incomplete or ambiguous samples.

## Full matrix

[Prior CSV](wsl-ltp-wakeup-prior.csv) · [Updated CSV](wsl-ltp-wakeup.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.282 | 3.960 | 3.689–4.151 | 0.906 | 1.059 | 5.49 | 0 |
| C | Rust CPU | 4.348 | 4.045 | 2.926–4.449 | 0.920 | 1.037 | 5.89 | 0 |
| Rust CPU | C | 8.189 | 7.508 | 6.638–7.511 | 0.547 | 0.559 | 3.49 | 0 |
| Rust CPU | Rust CPU | 8.318 | 7.671 | 6.989–7.991 | 0.535 | 0.547 | 3.17 | 0 |
| Rust CPU enlarged reply queue | C | 5.283 | 4.844 | 4.041–7.530 | 0.839 | 0.866 | 3.31 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.984 | 7.363 | 4.108–7.636 | 0.558 | 0.570 | 3.19 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.967 | 3.669 | 3.442–4.497 | 1.066 | 1.143 | 5.59 | 0 |
| C | Rust CPU | 5.006 | 4.658 | 3.766–4.802 | 0.840 | 0.901 | 5.39 | 0 |
| Rust CPU | C | 7.895 | 7.238 | 6.616–7.874 | 0.565 | 0.579 | 2.88 | 0 |
| Rust CPU | Rust CPU | 8.602 | 7.933 | 6.758–7.975 | 0.520 | 0.529 | 3.27 | 0 |
| Rust CPU enlarged reply queue | C | 6.720 | 6.161 | 4.339–6.890 | 0.668 | 0.681 | 2.92 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.708 | 7.108 | 6.969–7.579 | 0.575 | 0.590 | 3.31 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -7.4% | 1/3 | 30.51 → 11.21 | 4.70 → 4.78 | 0.76 → 0.77 | 2.39 → 2.55 | 8.81 → 107.45 |
| C | Rust CPU | +15.1% | 2/3 | 15.68 → 19.02 | 5.65 → 5.20 | 0.11 → 0.09 | 3.05 → 2.76 | 8.89 → 5.24 |
| Rust CPU | C | -3.6% | 2/3 | 13.57 → 33.23 | 2.38 → 2.01 | 0.79 → 0.73 | 3.98 → 6.50 | 7.67 → 26.70 |
| Rust CPU | Rust CPU | +3.4% | 1/3 | 9.48 → 14.15 | 2.89 → 2.95 | 0.10 → 0.10 | 6.48 → 6.35 | 8.98 → 10.06 |
| Rust CPU enlarged reply queue | C | +27.2% | 1/3 | 28.73 → 12.20 | 2.08 → 1.98 | 0.80 → 0.80 | 8.40 → 12.27 | 15.36 → 23.38 |
| Rust CPU enlarged reply queue | Rust CPU | -3.5% | 1/3 | 16.85 → 9.64 | 2.95 → 3.07 | 0.10 → 0.12 | 7.04 → 6.78 | 13.41 → 12.15 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 130 → 129 | 75.76 → 78.47 | 1.59 → 3.43 |
| C | Rust CPU | 17 → 17 | 33 → 33 | 37.95 → 32.58 | 3.09 → 2.36 |
| Rust CPU | C | 128 → 127 | 129 → 129 | 92.79 → 77.33 | 1.21 → 0.00 |
| Rust CPU | Rust CPU | 21 → 21 | 24 → 26 | 27.06 → 28.27 | 2.21 → 1.71 |
| Rust CPU enlarged reply queue | C | 127 → 127 | 128 → 128 | 103.88 → 98.00 | 3.03 → 2.93 |
| Rust CPU enlarged reply queue | Rust CPU | 22 → 21 | 26 → 26 | 42.19 → 30.20 | 3.15 → 2.49 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 6.00 | 120.39 → 44.61 | 29.78 → 32.98 | 153.17 → 77.59 | 169.15 → 95.24 |
| C | Rust CPU | 4.00 → 4.00 | 113.22 → 55.32 | 4.82 → 3.66 | 116.67 → 60.26 | 122.94 → 60.53 |
| Rust CPU | C | 129.00 → 129.00 | 2.71 → 1.62 | 10.18 → 12.67 | 11.66 → 14.77 | 27.44 → 18.43 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 8.60 → 6.13 | 2.75 → 2.93 | 11.35 → 8.49 | 13.52 → 15.20 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 2.15 → 1.75 | 25.22 → 11.00 | 27.37 → 12.75 | 28.86 → 13.51 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 8.79 → 9.64 | 2.84 → 3.42 | 11.98 → 13.06 | 12.80 → 27.22 |

## Rust to C

[Prior CSV](wsl-ltp-wakeup-focus-prior.csv) · [Updated CSV](wsl-ltp-wakeup-focus.csv)

### Rust to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.885 | 3.614 | 2.599–4.459 | 1.026 | 1.161 | 5.38 | 0 |

### Rust to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.990 | 3.712 | 2.916–4.943 | 1.091 | 1.130 | 5.40 | 0 |

### Rust to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | +2.7% | 11/15 | 13.78 → 13.04 | 5.23 → 5.22 | 0.09 → 0.10 | 2.86 → 2.73 | 7.18 → 11.70 |

### Rust to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 36.10 → 38.23 | 4.18 → 4.81 |

### Rust to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.00 → 5.00 | 117.27 → 47.79 | 10.90 → 4.32 | 125.79 → 51.60 | 137.66 → 65.16 |

## C to C

[Prior CSV](wsl-ltp-wakeup-cc-prior.csv) · [Updated CSV](wsl-ltp-wakeup-cc.csv)

### C to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.225 | 3.908 | 2.913–4.353 | 0.935 | 1.073 | 5.47 | 0 |

### C to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.277 | 3.955 | 3.022–4.712 | 0.959 | 1.061 | 5.36 | 0 |

### C to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +1.2% | 11/15 | 17.87 → 28.39 | 4.67 → 4.65 | 0.70 → 0.69 | 2.50 → 2.85 | 7.87 → 12.87 |

### C to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 75.82 → 72.44 | 1.86 → 1.47 |

### C to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 5.00 | 118.07 → 56.90 | 40.72 → 44.22 | 156.88 → 89.61 | 175.44 → 114.92 |

## Repeat matrix

[Prior CSV](wsl-ltp-wakeup-check-prior.csv) · [Updated CSV](wsl-ltp-wakeup-check.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.327 | 3.076 | 2.897–4.024 | 1.208 | 1.363 | 5.55 | 0 |
| C | Rust CPU | 4.417 | 4.109 | 3.092–4.284 | 0.899 | 1.021 | 5.96 | 0 |
| Rust CPU | C | 8.636 | 7.918 | 5.908–8.217 | 0.506 | 0.530 | 3.25 | 0 |
| Rust CPU | Rust CPU | 5.666 | 5.225 | 5.116–5.565 | 0.776 | 0.803 | 3.67 | 0 |
| Rust CPU enlarged reply queue | C | 8.552 | 7.842 | 5.683–7.892 | 0.526 | 0.535 | 3.41 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 6.777 | 6.249 | 5.471–7.776 | 0.660 | 0.671 | 3.42 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.971 | 3.673 | 3.314–4.605 | 1.061 | 1.142 | 5.46 | 0 |
| C | Rust CPU | 3.411 | 3.173 | 3.031–4.090 | 1.262 | 1.322 | 6.45 | 0 |
| Rust CPU | C | 6.931 | 6.354 | 5.489–7.537 | 0.631 | 0.660 | 3.28 | 0 |
| Rust CPU | Rust CPU | 5.232 | 4.825 | 3.631–6.783 | 0.864 | 0.869 | 3.76 | 0 |
| Rust CPU enlarged reply queue | C | 7.531 | 6.905 | 6.659–7.858 | 0.580 | 0.607 | 3.40 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 5.739 | 5.293 | 4.522–6.812 | 0.774 | 0.792 | 3.75 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +19.4% | 2/3 | 30.41 → 32.11 | 4.79 → 4.75 | 0.77 → 0.73 | 4.12 → 3.78 | 8.93 → 12.73 |
| C | Rust CPU | -22.8% | 1/3 | 17.99 → 17.82 | 5.73 → 5.77 | 0.12 → 0.11 | 2.75 → 3.61 | 5.84 → 10.78 |
| Rust CPU | C | -19.7% | 1/3 | 11.59 → 37.48 | 2.03 → 2.24 | 0.76 → 0.74 | 3.60 → 8.27 | 7.54 → 21.91 |
| Rust CPU | Rust CPU | -7.7% | 1/3 | 13.53 → 14.50 | 3.14 → 3.27 | 0.11 → 0.13 | 8.04 → 7.21 | 28.38 → 31.68 |
| Rust CPU enlarged reply queue | C | -11.9% | 1/3 | 35.04 → 26.33 | 2.27 → 2.24 | 0.82 → 0.77 | 3.21 → 6.11 | 7.38 → 20.39 |
| Rust CPU enlarged reply queue | Rust CPU | -15.3% | 1/3 | 21.23 → 20.15 | 3.05 → 3.29 | 0.11 → 0.15 | 6.58 → 8.87 | 12.50 → 31.87 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 130 → 132 | 91.36 → 95.69 | 2.89 → 1.10 |
| C | Rust CPU | 17 → 17 | 33 → 34 | 34.37 → 48.13 | 2.37 → 6.25 |
| Rust CPU | C | 128 → 128 | 128 → 129 | 84.71 → 92.93 | 1.74 → 1.07 |
| Rust CPU | Rust CPU | 23 → 21 | 30 → 25 | 50.07 → 43.07 | 3.90 → 4.11 |
| Rust CPU enlarged reply queue | C | 128 → 127 | 129 → 128 | 91.43 → 85.72 | 1.13 → 0.51 |
| Rust CPU enlarged reply queue | Rust CPU | 20 → 23 | 23 → 25 | 27.01 → 41.95 | 1.29 → 1.64 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.00 → 4.00 | 113.10 → 50.71 | 27.44 → 44.65 | 140.54 → 81.33 | 155.16 → 95.36 |
| C | Rust CPU | 4.00 → 5.00 | 117.91 → 55.70 | 7.13 → 4.12 | 121.29 → 59.82 | 141.34 → 69.10 |
| Rust CPU | C | 129.00 → 129.00 | 1.93 → 1.93 | 20.53 → 25.96 | 21.89 → 28.27 | 23.69 → 28.82 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 9.01 → 10.07 | 2.78 → 3.73 | 11.80 → 12.90 | 26.51 → 22.66 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.84 → 1.80 | 3.99 → 21.35 | 5.60 → 23.10 | 10.44 → 27.59 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 8.96 → 15.28 | 2.69 → 3.58 | 11.66 → 18.64 | 11.68 → 28.95 |

## Reproduce

Use the [Ubuntu WSL prerequisites](wsl-ltp.md#reproduce-on-ubuntu-wsl),
Python 3.10+, this integration checkout with recursively initialized
submodules, and an adjacent Rust checkout at 8b588d6. Set QCBOR and
MLIB to absolute installation paths and provide the Jansson overrides
if required. Ensure BPLib has the prior and updated commits locally.
BPNode remains at 97ab0982. Use free ports and no inherited trace
settings. Run builds and benchmarks sequentially on an idle host.

```bash
set -euo pipefail
umask 077
export RUSTUP_TOOLCHAIN=1.96.0 RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = 8b588d6315bae7ec7d18e9dfe789cbc6d82d3264
lab=$(mktemp -d /tmp/ccs-stages.XXXXXXXX)
unshare --user --map-current-user --ipc -- true
for version in base qual; do
    root="$lab/$version-export"
    mkdir "$root" "$lab/$version" "$lab/$version-trace"
    git archive HEAD | tar -xf - -C "$root"
    tar --exclude=.git -cf - cfs-bundle | tar -xf - -C "$root"
    for repo in BSL bpnode bplib; do
        rev=$(git rev-parse "HEAD:$repo")
        if [[ $repo = bplib && $version = base ]]; then
            rev=5148962ecf0d5fd914b217f69a28154078b4c1ba
        fi
        git -C "$repo" archive "$rev" | tar -xf - -C "$root/$repo"
    done
    OUT="$lab/$version" LTP_DIRECT=1 bash "$root/scripts/build_secure.sh"
    OUT="$lab/$version-trace" LTP_DIRECT=1 CCS_TRACE=1 bash "$root/scripts/build_secure.sh"
done
export LD_LIBRARY_PATH="$QCBOR/lib"
pair=(--previous "$lab/base" --build "$lab/qual")
python3 scripts/compare_ltp.py "${pair[@]}"
python3 scripts/compare_ltp.py "${pair[@]}" --rust-to-c --port 22200
python3 scripts/compare_ltp.py "${pair[@]}" --c-to-c --port 23000
python3 scripts/ltp_stages.py "$lab/stages.csv" --previous "$lab/base-trace" --build "$lab/qual-trace"
for version in base qual; do
    mkdir "$lab/$version-check"
    for item in native src rust rust.commit rust-host rust-wide meter.so; do
        ln -s "$lab/$version/$item" "$lab/$version-check/$item"
    done
done
python3 scripts/compare_ltp.py --port 26500 --previous "$lab/base-check" --build "$lab/qual-check"
python3 scripts/test_compare_ltp.py
python3 scripts/ltp_stages.py docs/wsl-ltp-wakeup-stages.csv
```

The two builds each produce ltp.csv, rust-c.csv and c-c.csv.
The repeat directories reuse the binaries and store a new ltp.csv.
Use `--previous PRIOR.csv --csv UPDATED.csv` with the corresponding
direction option for offline rate reports. The offline suite checks
the archived timing tables and rejects inconsistent stage times,
counts and mismatched egress identities.

For [component builds](review-2026-12-14.md), configure the generated
mission with ENABLE_UNIT_TESTS=ON. Build targets bplib_qm_wakeup and
coverage-bplib_ct-testrunner in the generated native/default directory.
Run `ctest --test-dir "$arch/apps/bplib" -R 'bplib_qm_wakeup|coverage-bplib_ct' --output-on-failure`.
Use `--repeat until-fail:100` for the queue test. The Linux test uses
the linker's pthread condition wait wrapper. Keep the ordinary
[integration test tree](build-and-test.md) separate from the direct
route fixtures.
