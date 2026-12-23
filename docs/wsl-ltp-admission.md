# Faster durable acceptance and custody responses over LTP

23 December 2026 UTC · [Previous worker wakeup results](wsl-ltp-wakeup.md) · [BPNode](https://github.com/banderson777/bp/commit/bc8928495d2f3b5c0aefda66819745f58bf486b5) · [BPLib](https://github.com/banderson777/bplib/commit/4e2e4b6704b43ae2d677e675114971bd20226279)

**The C receiver returned its final signed custody signal in about
20 ms.** In the original four series, the updated receiver responded
sooner in all 42 matched transfers. The largest gain came from submitting
the final partial collection when the LTP receive burst ended. Reusing
receipts and comparing file contents in blocks also shortened the
time to durable acceptance.

## C receiver results

Each sender has 21 pairs from the full matrix, its focused run and the
repeat matrix (3 + 15 + 3). Each cell shows the prior and updated medians.
Response runs from the last successful source data send to the receiver's
last reverse compressed custody signal (CCS) checkpoint send. Drain
includes the remaining source work until verified persistent release.
The file rate counts the 512 KiB application file once from release to
drain. The [metric definitions](wsl-ltp.md#reading-the-rates) also
cover UDP payload rate and checkpoint gaps.

| Sender | Response ms | Reduction | Last data to drain ms | File Mbit/s | Faster file transfers |
| --- | ---: | ---: | ---: | ---: | ---: |
| C | 49.52 → 19.56 | 60.5% | 81.86 → 57.52 | 4.354 → 3.670 | 9/21 |
| Rust CPU | 53.18 → 19.93 | 62.5% | 57.51 → 23.00 | 3.973 → 3.999 | 10/21 |

**Throughput remains variable.** C-to-C median file throughput fell
15.7%. The median of the 21 paired percentage changes was −5.3%.
Median time from release through the last data send rose from 0.895
to 1.072 s, more than the final response saved. C source processing
after the last CCS took 31.59 → 35.76 ms. For Rust the file rate rose
0.6% by separate medians and the median paired change was −0.01%.
The Rust source took 3.79 → 3.37 ms after the last CCS. Last-data-to-drain
time improved in 17/21 C and 21/21 Rust pairs.

There is a cost to treating a pause as a burst boundary. C-to-C median
reverse checkpoint count rose from four to five, with totals of 115 → 110.
Rust-to-C stayed at four by median but rose from 98 to 168 in total.
Three updated Rust transfers took 2.81–3.61 s to send their data and
accounted for 87 checkpoints (21, 27 and 39). Quiet periods within
a slow transfer can split collections. The send meter cannot attribute
individual splits to a particular trigger. Budget for that extra
reverse traffic on constrained links.

## C-to-C confirmation

After seeing the lower C file rate, we ran 15 additional pairs on the
same binaries. Response improved in all 15, from 46.56 to 20.14 ms by
median. Median file rates again declined (3.960 → 3.534 Mbit/s, −10.7%).
Ten of 15 individual transfers were faster and the median paired change
was +5.36%. Reverse checkpoints totaled 72 in each build. The rate
distribution shifted unevenly. Sorting the two builds separately can
give a different direction from comparing adjacent matched runs.

Across **all 36 C-to-C pairs**, response fell from 48.54 to 20.06 ms
and last-data-to-drain from 83.35 to 62.12 ms. Median file throughput
was 4.10 → 3.64 Mbit/s (−11.2%) with 19/36 faster pairs and a median
paired change of +2.36%. The unchanged Rust-to-Rust control also varied
substantially across runs. These measurements support a latency gain
and leave the cause of the lower C median file rate unresolved.

## Where the time went

The [24 separate traces](wsl-ltp-admission-stages.csv) contain six
pairs per sender. Each column gives a median interval in ms. The total
comes from each complete transfer before taking the median.

| Sender | C build | To collection | To submission | To egress | Egress wait | To send | Total |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rust CPU | prior | 13.353 | 33.929 | 0.019 | 0.079 | 0.130 | 46.713 |
| Rust CPU | updated | 6.021 | 13.130 | 0.028 | 0.407 | 0.137 | 19.350 |
| C | prior | 12.176 | 33.178 | 0.015 | 0.021 | 0.128 | 45.190 |
| C | updated | 5.602 | 13.176 | 0.030 | 0.220 | 0.120 | 19.302 |

**To collection** includes transport, authentication, delivery and
durable admission from the final data checkpoint through the final
successful custody addition. This interval fell by 6.6–7.3 ms. It
does not isolate SQLite. At EOF the demo sink used to probe every
receipt and reopen each segment's first part after reading it to find
the part count. It now validates those same bytes under the file lock.
The common loop checks part identity, session, lengths, ordering and
counts. Multipart delivery can still wait for missing data before EOF.
Existing segments and video archives are compared in blocks of up to
1 KiB with exact-length, stream and close checks. File and directory
syncs, persistent custody and the order of acceptance are unchanged.

**To submission** measures the wait for the CCS job to enter the
administrative queue. It fell by about 20 ms. Previously the last
partial collection usually waited for 25 ms of quiet and then the next
maintenance check. The LTP input task already waits for more traffic
with twelve bounded 1 ms rechecks after nonempty input. A final empty
timeout now requests submission for that contact. With the custody
lock held, BPLib requires a nonempty collection armed by a successful
short-retry LTP addition (1–1,000 ms) and at least 8 ms of quiet since
that addition. The second check covers late admission by a worker.
A new burst restarts the rechecks. No application EOF hint is required.

A successful submission wakes the shared child tasks, including
egress and maintenance. There is no additional idle polling. Failed
submissions retain the collection for retry. The ordinary 25 ms idle
check, range and size limits, absolute deadline (250 ms in this
profile) and elapsed one-second full maintenance interval remain.
Longer retry settings and other CLAs keep the existing aggregation
policy. LTP-enabled BPNode builds need the updated BPLib.

**To egress** ends at administrative enqueue for the contact.
**Egress wait** ends at dequeue. **To send** ends at the reverse
checkpoint send. The extra wake can occur before the worker finishes.
Median egress wait rose slightly and stayed under half a millisecond.
The two builds combine the file and scheduling changes. The traces
localize the gains but cannot separate the effect of each edit.

## Test coverage and conditions

Ubuntu WSL, two processes on loopback UDP, native C cFS and Rust
CPU-only, 128 × 4,096 bytes plus EOF, all-red LTP with 1,024-byte
segments, AES-256-GCM payloads, HMAC-SHA-512 signed custody signals,
persistent SQLite custody and one-second LTP and custody retry timers.
The Rust executables matched byte for byte. The enlarged Rust reply
queue is a separate receiver control. This test measures a local
single-hop link. It does not predict long-delay link performance.

The two 36-transfer matrices and three 30-transfer focused series
passed byte comparison and stable source custody drain in all **162**
timed transfers. The 24 traced transfers also passed. All timed
C-receiver trials had 129 data checkpoints. One prior Rust-to-Rust
control in the repeat matrix recorded 130, a gap over 950 ms and a
receiver would-block event. The trial is retained. The stage driver
checks counts, order, matched administrative identities and send times.

All 48 integration cases passed with LTP and EPP enabled. The new
tests check single-read EOF, mismatched, short and extended output,
4,097-byte replay, archive identity and final-byte corruption. The
custody test simulates 7 and 8 ms boundaries, rollback, disabled
and empty collections, contact isolation, failed submission, periodic
retry and duplicate suppression. Four component targets passed for
queue wakeup, custody, CLA input and maintenance. Input tests check
idle behavior, bounded rechecks and notification only on submission.

The following tables list **receiver first**. Prior and updated trials
alternate order by round or focused pair. Match rows by position
within each series. Rate changes in the tables compare separate
medians. For the paired statistic above, take the median of
100 × (updated / prior − 1) over corresponding file rates.

## Full matrix

[Prior CSV](wsl-ltp-admission-prior.csv) · [Updated CSV](wsl-ltp-admission.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.122 | 4.738 | 4.628–4.875 | 0.828 | 0.885 | 5.38 | 0 |
| C | Rust CPU | 4.426 | 4.118 | 3.358–4.941 | 0.969 | 1.019 | 5.70 | 0 |
| Rust CPU | C | 8.210 | 7.528 | 6.940–7.555 | 0.546 | 0.557 | 2.75 | 0 |
| Rust CPU | Rust CPU | 5.788 | 5.338 | 4.675–8.004 | 0.775 | 0.786 | 4.04 | 0 |
| Rust CPU enlarged reply queue | C | 7.887 | 7.231 | 6.935–7.539 | 0.568 | 0.580 | 2.93 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.609 | 7.017 | 5.237–8.115 | 0.583 | 0.598 | 3.50 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.121 | 4.737 | 3.777–5.162 | 0.849 | 0.885 | 5.59 | 0 |
| C | Rust CPU | 4.995 | 4.647 | 3.568–4.909 | 0.881 | 0.903 | 5.63 | 0 |
| Rust CPU | C | 7.495 | 6.872 | 6.360–7.232 | 0.600 | 0.610 | 2.87 | 0 |
| Rust CPU | Rust CPU | 6.165 | 5.686 | 5.034–6.079 | 0.708 | 0.738 | 4.19 | 0 |
| Rust CPU enlarged reply queue | C | 5.806 | 5.323 | 4.716–6.361 | 0.782 | 0.788 | 4.34 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.109 | 6.556 | 4.628–7.450 | 0.631 | 0.640 | 3.49 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -0.0% | 2/3 | 28.38 → 25.99 | 4.64 → 4.80 | 0.71 → 0.76 | 2.30 → 3.36 | 9.72 → 7.92 |
| C | Rust CPU | +12.8% | 2/3 | 9.39 → 6.66 | 5.45 → 5.38 | 0.14 → 0.14 | 3.71 → 3.13 | 6.91 → 5.43 |
| Rust CPU | C | -8.7% | 0/3 | 28.02 → 27.28 | 1.90 → 1.96 | 0.75 → 0.77 | 5.85 → 8.16 | 25.83 → 32.22 |
| Rust CPU | Rust CPU | +6.5% | 2/3 | 10.83 → 7.28 | 3.67 → 3.43 | 0.15 → 0.16 | 7.65 → 7.64 | 15.65 → 15.92 |
| Rust CPU enlarged reply queue | C | -26.4% | 0/3 | 26.01 → 5.61 | 2.08 → 2.89 | 0.80 → 1.10 | 6.95 → 10.32 | 29.87 → 21.77 |
| Rust CPU enlarged reply queue | Rust CPU | -6.6% | 1/3 | 6.58 → 6.61 | 3.09 → 3.17 | 0.12 → 0.12 | 7.24 → 7.77 | 9.84 → 20.70 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 128 → 129 | 67.69 → 73.26 | 0.95 → 0.95 |
| C | Rust CPU | 17 → 17 | 33 → 33 | 42.35 → 36.27 | 3.37 → 2.29 |
| Rust CPU | C | 127 → 127 | 129 → 128 | 82.20 → 82.52 | 0.54 → 1.17 |
| Rust CPU | Rust CPU | 22 → 19 | 27 → 24 | 35.49 → 42.56 | 2.49 → 1.21 |
| Rust CPU enlarged reply queue | C | 127 → 127 | 129 → 128 | 80.88 → 107.98 | 0.00 → 1.01 |
| Rust CPU enlarged reply queue | Rust CPU | 21 → 20 | 25 → 21 | 27.50 → 34.39 | 1.06 → 3.03 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.00 → 3.00 | 44.78 → 18.87 | 25.82 → 28.55 | 70.60 → 47.42 | 78.37 → 60.42 |
| C | Rust CPU | 5.00 → 4.00 | 45.80 → 19.59 | 3.54 → 2.84 | 49.34 → 21.98 | 58.25 → 30.67 |
| Rust CPU | C | 129.00 → 129.00 | 1.50 → 1.74 | 17.81 → 20.39 | 19.02 → 22.13 | 24.69 → 27.28 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 6.66 → 6.79 | 3.25 → 4.16 | 10.33 → 10.94 | 10.91 → 29.87 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.77 → 2.00 | 9.85 → 22.42 | 11.74 → 25.04 | 27.81 → 26.91 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 10.91 → 5.87 | 4.64 → 3.40 | 14.48 → 9.27 | 39.51 → 35.98 |

## Rust to C

[Prior CSV](wsl-ltp-admission-focus-prior.csv) · [Updated CSV](wsl-ltp-admission-focus.csv)

### Rust to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 4.271 | 3.973 | 2.985–4.484 | 0.987 | 1.056 | 6.53 | 0 |

### Rust to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 4.298 | 3.999 | 1.156–4.660 | 1.024 | 1.049 | 6.86 | 0 |

### Rust to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | +0.6% | 7/15 | 7.57 → 8.44 | 6.04 → 6.33 | 0.18 → 0.20 | 3.48 → 3.56 | 7.99 → 8.45 |

### Rust to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 40.44 → 42.01 | 3.43 → 4.08 |

### Rust to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 4.00 → 4.00 | 52.69 → 19.97 | 3.79 → 3.39 | 57.31 → 23.53 | 158.96 → 26.46 |

## C to C

[Prior CSV](wsl-ltp-admission-cc-prior.csv) · [Updated CSV](wsl-ltp-admission-cc.csv)

### C to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.384 | 4.054 | 1.620–4.736 | 0.928 | 1.035 | 5.75 | 0 |

### C to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.968 | 3.670 | 2.238–4.883 | 1.072 | 1.143 | 6.24 | 0 |

### C to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -9.5% | 6/15 | 29.08 → 26.33 | 4.90 → 5.30 | 0.82 → 0.90 | 3.07 → 3.63 | 13.19 → 16.66 |

### C to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 130 | 77.59 → 88.91 | 1.18 → 1.57 |

### C to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 5.00 | 49.52 → 19.56 | 31.19 → 35.81 | 81.86 → 57.52 | 113.50 → 72.16 |

## Repeat matrix

[Prior CSV](wsl-ltp-admission-check-prior.csv) · [Updated CSV](wsl-ltp-admission-check.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.246 | 3.927 | 3.075–4.487 | 0.970 | 1.068 | 6.41 | 0 |
| C | Rust CPU | 3.247 | 3.020 | 2.021–4.385 | 1.310 | 1.389 | 6.72 | 0 |
| Rust CPU | C | 6.027 | 5.526 | 5.525–7.539 | 0.733 | 0.759 | 3.96 | 0 |
| Rust CPU | Rust CPU | 4.053 | 3.738 | 1.806–4.505 | 1.097 | 1.122 | 6.18 | 0 |
| Rust CPU enlarged reply queue | C | 6.021 | 5.521 | 1.521–7.196 | 0.755 | 0.760 | 3.89 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 6.700 | 6.179 | 6.049–7.447 | 0.674 | 0.679 | 3.78 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.729 | 3.449 | 3.290–3.609 | 1.153 | 1.216 | 6.73 | 0 |
| C | Rust CPU | 3.234 | 3.008 | 1.481–4.591 | 1.371 | 1.394 | 6.52 | 0 |
| Rust CPU | C | 7.537 | 6.911 | 6.629–7.217 | 0.583 | 0.607 | 2.98 | 0 |
| Rust CPU | Rust CPU | 6.889 | 6.353 | 4.810–7.178 | 0.649 | 0.660 | 3.52 | 0 |
| Rust CPU enlarged reply queue | C | 4.418 | 4.051 | 2.301–6.613 | 1.027 | 1.035 | 6.08 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 4.272 | 3.940 | 3.932–6.509 | 1.027 | 1.065 | 4.43 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -12.2% | 1/3 | 28.79 → 31.70 | 5.43 → 5.72 | 0.90 → 0.96 | 3.80 → 4.45 | 9.59 → 14.51 |
| C | Rust CPU | -0.4% | 1/3 | 15.86 → 11.42 | 6.14 → 6.08 | 0.21 → 0.21 | 3.43 → 3.12 | 8.78 → 10.13 |
| Rust CPU | C | +25.1% | 2/3 | 32.43 → 28.98 | 2.81 → 2.08 | 1.02 → 0.78 | 7.39 → 5.88 | 31.41 → 26.21 |
| Rust CPU | Rust CPU | +70.0% | 3/3 | — | — | — | — | — |
| Rust CPU enlarged reply queue | C | -26.6% | 2/3 | 10.38 → 30.89 | 2.82 → 3.90 | 1.01 → 1.23 | 10.85 → 9.50 | 32.23 → 16.45 |
| Rust CPU enlarged reply queue | Rust CPU | -36.2% | 0/3 | 8.94 → 10.91 | 3.41 → 3.76 | 0.15 → 0.25 | 7.77 → 14.72 | 16.77 → 19.19 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 130 → 130 | 83.20 → 97.60 | 1.45 → 1.75 |
| C | Rust CPU | 17 → 17 | 32 → 32 | 45.87 → 44.38 | 5.94 → 6.47 |
| Rust CPU | C | 127 → 127 | 128 → 128 | 114.28 → 80.96 | 0.00 → 0.50 |
| Rust CPU | Rust CPU | — | — | — | — |
| Rust CPU enlarged reply queue | C | 127 → 127 | 129 → 128 | 111.24 → 155.09 | 2.75 → 0.77 |
| Rust CPU enlarged reply queue | Rust CPU | 21 → 24 | 24 → 28 | 30.28 → 59.38 | 2.51 → 2.40 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 5.00 | 55.60 → 22.52 | 39.71 → 40.70 | 95.28 → 63.22 | 97.89 → 69.96 |
| C | Rust CPU | 6.00 → 7.00 | 63.38 → 19.03 | 3.96 → 3.24 | 67.34 → 22.83 | 78.65 → 23.00 |
| Rust CPU | C | 129.00 → 129.00 | 2.19 → 2.50 | 16.50 → 20.13 | 18.92 → 23.60 | 26.41 → 24.16 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 4.78 → 6.78 | 3.26 → 3.87 | 8.16 → 10.71 | 24.88 → 13.68 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.78 → 5.51 | 16.85 → 4.16 | 22.99 → 8.30 | 29.76 → 21.92 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 12.29 → 18.28 | 2.96 → 3.64 | 15.29 → 21.73 | 16.67 → 39.66 |

## C to C confirmation

[Prior CSV](wsl-ltp-admission-confirm-prior.csv) · [Updated CSV](wsl-ltp-admission-confirm.csv)

### C to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.281 | 3.960 | 2.513–4.883 | 0.978 | 1.059 | 6.01 | 0 |

### C to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.822 | 3.534 | 2.757–4.871 | 1.124 | 1.187 | 6.21 | 0 |

### C to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -10.7% | 10/15 | 30.16 → 27.73 | 5.06 → 5.29 | 0.90 → 0.91 | 3.49 → 3.35 | 10.13 → 10.95 |

### C to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 78.54 → 92.33 | 1.16 → 1.34 |

### C to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 5.00 | 46.56 → 20.14 | 37.03 → 42.90 | 84.84 → 64.33 | 110.53 → 67.76 |

## Reproduce

Use the [Ubuntu WSL prerequisites](wsl-ltp.md#reproduce-on-ubuntu-wsl),
Python 3.10+, this integration checkout with recursively initialized
submodules, and an adjacent Rust checkout at 8b588d6. Set QCBOR and
MLIB to absolute installation paths and provide the Jansson overrides
if required. Fetch both versions of BPLib and BPNode locally.
Use this report’s integration revision. Use free ports and no inherited trace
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
            rev=84d8b1b4fe0a483fd7c680f218fa7e84d7d7f56d
        elif [[ $repo = bpnode && $version = base ]]; then
            rev=97ab0982a8df8246e84cde9219759abaaaca1bcb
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
for version in base qual; do
    mkdir "$lab/$version-confirm"
    for item in native src rust rust.commit rust-host rust-wide meter.so; do
        ln -s "$lab/$version/$item" "$lab/$version-confirm/$item"
    done
done
python3 scripts/compare_ltp.py --c-to-c --port 27600 --previous "$lab/base-confirm" --build "$lab/qual-confirm"
python3 scripts/test_compare_ltp.py
python3 scripts/ltp_stages.py docs/wsl-ltp-admission-stages.csv
```

The two builds each produce ltp.csv, rust-c.csv and c-c.csv.
The repeat directories reuse the binaries and store a new ltp.csv.
The confirmation directories store a second c-c.csv.
Use `--previous PRIOR.csv --csv UPDATED.csv` with the corresponding
direction option for offline rate reports. The offline suite checks
the archived timing tables and rejects inconsistent stage times,
counts and mismatched egress identities.

For the component tests, use the generated mission from the updated
build and the [native dependencies](review-2026-12-14.md). The
following assumes the Jansson and MLIB headers are on the compiler
include path. Set CPATH as needed.

```bash
(
    cd "$lab/qual/src"
    export CMAKE_PREFIX_PATH="$QCBOR" CMAKE_POLICY_VERSION_MINIMUM=3.5
    export CFS_APP_PATH="$PWD:$PWD/bpnode/psp_mod:$PWD/cfs-bundle/apps:$PWD/cfs-bundle/libs:$PWD/cfs-bundle/psp/fsw/modules:$PWD/cfs-bundle/cfe/modules"
    cmake -S cfs-bundle/cfe -B "$lab/components" -DENABLE_UNIT_TESTS=ON \
        -DSIMULATION=native -DMISSIONCONFIG=five_node -DMISSION_DEFS="$lab/qual/native/mission"
    arch="$lab/components/native/default"
    cmake --build "$arch" -j6 --target bplib_qm_wakeup coverage-bplib_ct-testrunner \
        coverage-bpnode-bpnode_cla_in-testrunner coverage-bpnode-bpnode_maint-testrunner
    ctest --test-dir "$arch/apps/bplib" -R 'bplib_qm_wakeup|^coverage-bplib_ct' --no-tests=error --output-on-failure
    ctest --test-dir "$arch/apps/bpnode" -R 'coverage-bpnode-bpnode_(cla_in|maint)' --no-tests=error --output-on-failure
)
mkdir -p "$lab/stock/bpnode"
git archive HEAD integration client-test demo scripts | tar -xf - -C "$lab/stock"
git -C bpnode archive "$(git rev-parse HEAD:bpnode)" | tar -xf - -C "$lab/stock/bpnode"
for repo in BSL bplib; do ln -s "$lab/qual/src/$repo" "$lab/stock/$repo"; done
export LD_LIBRARY_PATH="$lab/qual/src/BSL/build/default/src:$QCBOR/lib"
CFLAGS='-O2 -Wno-error=maybe-uninitialized -Wno-error=array-bounds -Wno-error=stringop-overread' \
    cmake -S "$lab/stock/integration" -B "$lab/stock/build" -DCMAKE_PREFIX_PATH="$QCBOR" \
        -DCFS_BUILD="$lab/qual/native/cfs" -DBPNODE_ENABLE_LTP=ON -DBPNODE_ENABLE_EPP=ON
cmake --build "$lab/stock/build" -j6
ctest --test-dir "$lab/stock/build" --output-on-failure
```
