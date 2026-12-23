# Recovering C receiver throughput over LTP

23 December 2026 UTC · [Earlier admission measurements](wsl-ltp-admission.md) · [BPNode fix](https://github.com/banderson777/bp/commit/b56883aeea27c75bdfa3a977027f466eeeb30e13)

**C-to-C median file throughput rose 11.0% to 4.730 Mbit/s.**
The change shortened the wait for the C receiver to durably accept
each data record. It kept all four synchronization calls per record
and the roughly 19 ms final custody response. Rust CPU sending to the
same C receiver gained 16.7%.

## File rates with a C receiver

The admission row reprocesses the earlier experiment. Both barriers
rows compare the prior release with the new file ordering in this run.
Compare builds within a row because host timing differed across runs.
Each C series pools two matrices (three pairs apiece) and two focused
sets (15 pairs apiece). Rust uses the two matrices and one focused set.

| Series | Sender | Pairs | File Mbit/s | Change | Faster | Median paired change | Aggregate Mbit/s | Response ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| admission | C | 36 | 4.100 → 3.639 | -11.2% | 19 | +2.4% | 3.717 → 3.715 | 48.54 → 20.06 |
| barriers | C | 36 | 4.259 → 4.730 | +11.0% | 27 | +12.5% | 4.040 → 4.549 | 19.13 → 19.37 |
| barriers | Rust CPU | 21 | 4.427 → 5.166 | +16.7% | 20 | +20.0% | 4.165 → 5.016 | 19.72 → 19.43 |

File rates count each 512 KiB file once through verified persistent
source custody drain. Change compares separate medians. Faster counts
wins within matched pairs. Median paired change takes the median of
100 × (updated / prior − 1) per pair. Aggregate divides total file
bits by total measured time. Response measures last data send to last
reverse compressed custody signal (CCS) send on a shared monotonic clock.

For C-to-C, median checkpoint-to-report-ACK time fell from 4.84 to
3.89 ms. This interval improved in 35/36 pairs. Median release to last
data fell from 0.918 to 0.835 s. The C source took longer after the
last CCS (35.36 → 40.09 ms) and last data to drain rose from 53.91 to
59.68 ms. The faster data phase outweighed this tail. Aggregate C-to-C
throughput increased 12.6%. Reverse checkpoint totals were 177 → 164
for C and 91 → 68 for Rust.

C-to-C median rate improved in both matrices (+5.5% and +15.2%) and
both focused sets (+8.9% and +13.7%). The unchanged standard Rust-to-Rust
control moved −0.1% and +3.1% in the matrices. The enlarged Rust queue
control varied more, including a 25.6% Rust-to-Rust decline in the first
matrix. These small control groups illustrate run-to-run variation.
All 162 timed transfers had exactly 129 data checkpoints.

## Why the earlier median fell

The [previous experiment](wsl-ltp-admission.md#c-to-c-confirmation)
compared two sets of 36 files. Its 11.2% drop was reproducible from
the CSVs. The median release-to-last-data time rose from 0.921 to
1.082 s, more than the roughly 21 ms saved between the last data send
and drain. The files near the middle of the two sorted distributions
differed. Matching adjacent trials instead shows 19/36 faster and a
median paired gain of 2.36%. Total time for equal bytes was 40.6261
versus 40.6488 s, only 0.06% longer. The old evidence does not
establish a uniform 11.2% cost from the custody scheduling change.

The earlier meter captured sender syncs but could not separate receiver
storage waits from the rest of the checkpoint interval. Four exploratory
C-to-C transfers spent 543–702 ms each in receiver syncs across the
128 data records. With stop-and-wait LTP, the sender cannot advance
until the receiver has accepted the block and returned a report. The
C sink was asking the filesystem to complete the receipt rename before
it had even staged the output. The same four serialized syncs existed
in both previous versions, so either could be particularly sensitive
to journal latency.

## What changed

[BPNode](https://github.com/banderson777/bp/commit/b56883aeea27c75bdfa3a977027f466eeeb30e13)
still syncs both files and both directories on fresh single-part data.
It gives the filesystem a chance to commit the receipt rename with the
output file sync. Correctness does not depend on that optimization.

| Step | Prior | Updated |
| --- | --- | --- |
| 1 | Sync temporary receipt and rename | Same |
| 2 | Sync receipts directory | Validate receipt, stage and sync temporary output |
| 3 | Validate receipt, stage and sync temporary output | Sync receipts directory |
| 4 | Rename output and sync output directory | Same |

A receipt directory failure leaves the final output unpublished. The
temporary output may remain for replacement on retry. An output directory
failure can leave a visible final file. Replay must verify its bytes and
retry both directory barriers before success. Multipart records retain
the immediate receipt barrier because a record may be accepted while
parts are outstanding. EOF still syncs the receipts directory before
validating the set. The changes apply to the demo file sink shared by
the CLAs. The protocol, SQLite policy, authentication, custody scheduling
and Rust implementation did not change in this comparison.

## Receiver sync profile

The [diagnostic driver](../scripts/ltp_syncs.py) ran two sets of all six orders of
three C builds, one fresh C-to-C transfer per build in each round (36 additional verified transfers).
The original build predates the [custody optimization](wsl-ltp-admission.md),
the prior build includes it, and the updated build adds the new write
order. Each version ran twice in each position per set. The first set wrote sync events to the measured disk. The second used a private directory on tmpfs for those events. The UDP send meter stayed on disk in both sets.

Values below are medians of per-transfer totals in milliseconds, except
for the file rate. Each data checkpoint through its report ACK must
contain exactly two file and two directory fsync calls in the expected
order. Labels use that order and descriptor types. The meter does not
log paths, keys or data. It excludes EOF from the four-call breakdown.
Last data includes all sessions through the EOF send. Response runs
from there through the final reverse CCS checkpoint. Each aggregate
is computed per trial before taking medians.

### [Sync events on disk](wsl-ltp-barriers-disk.csv)

| C build | Receipt | Receipt dir | Output | Output dir | All syncs | Checkpoint to ACK | Last data | Response | Mbit/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| original | 220.709 | 174.754 | 200.677 | 173.924 | 816.365 | 948.166 | 1146.342 | 41.904 | 3.422 |
| prior | 199.263 | 160.365 | 168.613 | 165.846 | 741.521 | 870.611 | 1161.246 | 19.425 | 3.426 |
| updated | 196.137 | 146.475 | 164.538 | 149.946 | 654.069 | 799.212 | 1040.544 | 19.075 | 3.818 |

### [Sync events in memory](wsl-ltp-barriers-syncs.csv)

| C build | Receipt | Receipt dir | Output | Output dir | All syncs | Checkpoint to ACK | Last data | Response | Mbit/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| original | 175.128 | 146.874 | 162.994 | 146.803 | 643.577 | 774.100 | 1015.884 | 47.246 | 3.858 |
| prior | 178.042 | 138.742 | 156.587 | 138.293 | 611.576 | 744.710 | 951.952 | 19.518 | 4.167 |
| updated | 164.719 | 20.011 | 158.618 | 132.315 | 477.314 | 591.485 | 780.366 | 19.179 | 4.966 |

The in-memory trace isolates the biggest saving. Receipt directory
sync time fell from 138.742 to 20.011 ms per file, and total sync time
fell from 611.576 to 477.314 ms. The driver confirmed 256 file and
256 directory syncs per transfer before EOF. This is consistent with
shared journal work. The driver does not observe kernel transactions
directly. Logging to the measured disk between fsync calls reduced the
observed benefit and added variability. Both profiles are retained.
The first attempt to collect in-memory events hit a meter startup
error before any transfer. Opening the private trace for append lets
the launcher and endpoint initialize the shim on the same path.

Neither profile reproduced a consistent slowdown from original to
prior. The evidence identifies a receiver bottleneck and a measured
improvement. It cannot assign all of the earlier median shift to one
code change or reconstruct the host load during the historical trials.

## Qualification and interpretation

One hop over loopback UDP on Ubuntu WSL, native C cFS and Rust
CPU-only. The workload was 128 × 4,096 application bytes plus EOF,
all-red LTP with 1,024-byte segments, AES-256-GCM payloads,
HMAC-SHA-512 signed custody signals, persistent SQLite custody,
and one-second LTP and BP custody retransmission timers.
The standard and enlarged Rust receiver queues are separate controls.
The Rust binaries matched between timed builds. The driver now checks
that a changed C sink has a changed BPNode module while retaining
the BPLib checks when custody sources differ.

The 162 timed transfers comprise two full matrices of 36 transfers
each, two C-to-C series of 30 and one Rust-to-C series of 30.
Runs alternate build order by round or focused pair. All transfers
passed byte verification and stable source custody drain. The
[metric definitions](wsl-ltp.md#reading-the-rates) distinguish file
goodput, UDP payload rate and an estimate including IPv4 headers.
The two-node WSL workload cannot establish a rate for a physical
network, different filesystem or a long-delay link.

All 48 integration cases and four component targets passed. The
delivery regression injects failures at both file syncs, receipt
directory sync before publication and output directory sync after
rename. It checks failure, retry, retained file identity, unchanged
modification times and replay with an existing output. Multipart,
empty segment, corrupt receipt, archive and EOF tests remain active.
Component tests covered queue wakeup, custody, CLA input and maintenance.
Offline tests regenerate the paired, pooled and diagnostic tables and
reject missing, extra, reordered, overlapping and invalid timing data.

The detailed tables list **receiver first**. Each rate change compares
separate medians within that series. Sync timing in those tables refers
to the sender thread following a report ACK. The receiver profile above
is a separate measurement.

## Full matrix

[Prior CSV](wsl-ltp-barriers-prior.csv) · [Updated CSV](wsl-ltp-barriers.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.606 | 4.260 | 4.259–4.741 | 0.926 | 0.985 | 6.03 | 0 |
| C | Rust CPU | 4.077 | 3.793 | 3.723–4.745 | 1.084 | 1.106 | 5.69 | 0 |
| Rust CPU | C | 8.207 | 7.525 | 7.197–7.538 | 0.544 | 0.557 | 3.11 | 0 |
| Rust CPU | Rust CPU | 7.796 | 7.189 | 5.979–7.369 | 0.573 | 0.583 | 3.35 | 0 |
| Rust CPU enlarged reply queue | C | 6.477 | 5.938 | 5.360–6.393 | 0.695 | 0.706 | 3.16 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.930 | 7.313 | 5.857–7.444 | 0.569 | 0.574 | 3.56 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.860 | 4.495 | 4.248–5.027 | 0.872 | 0.933 | 4.61 | 0 |
| C | Rust CPU | 5.886 | 5.477 | 5.064–5.551 | 0.741 | 0.766 | 4.73 | 0 |
| Rust CPU | C | 7.862 | 7.208 | 6.909–7.834 | 0.562 | 0.582 | 3.34 | 0 |
| Rust CPU | Rust CPU | 7.792 | 7.185 | 5.892–7.721 | 0.574 | 0.584 | 3.24 | 0 |
| Rust CPU enlarged reply queue | C | 6.967 | 6.388 | 5.713–7.556 | 0.638 | 0.657 | 2.77 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 5.897 | 5.438 | 4.591–7.740 | 0.760 | 0.771 | 3.49 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +5.5% | 2/3 | 30.21 → 26.10 | 5.10 → 3.87 | 0.85 → 0.72 | 2.19 → 2.71 | 13.28 → 15.90 |
| C | Rust CPU | +44.4% | 3/3 | 12.81 → 15.82 | 5.51 → 4.46 | 0.10 → 0.12 | 3.13 → 3.10 | 8.60 → 5.68 |
| Rust CPU | C | -4.2% | 1/3 | 9.75 → 30.83 | 2.05 → 2.19 | 0.78 → 0.78 | 5.21 → 5.80 | 22.96 → 11.89 |
| Rust CPU | Rust CPU | -0.1% | 1/3 | 11.71 → 15.97 | 3.06 → 2.91 | 0.12 → 0.11 | 6.98 → 7.04 | 11.00 → 10.86 |
| Rust CPU enlarged reply queue | C | +7.6% | 2/3 | 29.19 → 27.33 | 2.22 → 1.89 | 0.79 → 0.77 | 10.81 → 5.97 | 22.20 → 30.17 |
| Rust CPU enlarged reply queue | Rust CPU | -25.6% | 1/3 | 9.24 → 16.78 | 3.19 → 3.06 | 0.11 → 0.13 | 6.71 → 7.39 | 9.49 → 20.17 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 130 | 72.94 → 78.03 | 1.06 → 2.77 |
| C | Rust CPU | 17 → 17 | 33 → 33 | 40.64 → 37.28 | 3.59 → 2.53 |
| Rust CPU | C | 128 → 127 | 128 → 128 | 79.94 → 84.80 | 1.03 → 1.10 |
| Rust CPU | Rust CPU | 21 → 22 | 24 → 24 | 34.30 → 32.66 | 3.18 → 1.37 |
| Rust CPU enlarged reply queue | C | 127 → 127 | 128 → 127 | 107.24 → 86.21 | 3.18 → 1.05 |
| Rust CPU enlarged reply queue | Rust CPU | 19 → 20 | 24 → 24 | 27.40 → 40.64 | 3.89 → 1.82 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.00 → 5.00 | 20.09 → 19.63 | 36.93 → 42.33 | 57.03 → 61.22 | 58.60 → 71.75 |
| C | Rust CPU | 5.00 → 3.00 | 19.72 → 19.43 | 2.76 → 4.71 | 22.48 → 24.67 | 25.11 → 24.79 |
| Rust CPU | C | 129.00 → 129.00 | 2.16 → 1.85 | 11.44 → 16.48 | 13.60 → 18.12 | 27.95 → 19.49 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 6.59 → 6.04 | 3.48 → 3.30 | 10.24 → 9.37 | 16.65 → 13.71 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.85 → 1.75 | 10.13 → 16.92 | 11.68 → 18.73 | 29.44 → 20.54 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 16.52 → 7.51 | 2.89 → 2.81 | 19.42 → 11.29 | 29.45 → 11.60 |

## Rust to C

[Prior CSV](wsl-ltp-barriers-focus-prior.csv) · [Updated CSV](wsl-ltp-barriers-focus.csv)

### Rust to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 4.758 | 4.427 | 2.896–4.698 | 0.924 | 0.947 | 6.03 | 0 |

### Rust to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.405 | 5.029 | 3.558–5.720 | 0.810 | 0.834 | 5.02 | 0 |

### Rust to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | +13.6% | 14/15 | 12.84 → 8.41 | 5.71 → 4.71 | 0.17 → 0.16 | 3.11 → 3.11 | 6.60 → 6.54 |

### Rust to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 38.42 → 37.80 | 2.78 → 2.87 |

### Rust to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 4.00 → 3.00 | 19.81 → 19.45 | 3.68 → 4.64 | 23.65 → 23.98 | 34.75 → 26.72 |

## C to C

[Prior CSV](wsl-ltp-barriers-cc-prior.csv) · [Updated CSV](wsl-ltp-barriers-cc.csv)

### C to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.979 | 4.605 | 2.957–4.867 | 0.858 | 0.911 | 5.65 | 0 |

### C to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.423 | 5.016 | 3.941–5.524 | 0.766 | 0.836 | 4.56 | 0 |

### C to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +8.9% | 12/15 | 31.75 → 29.18 | 4.85 → 3.84 | 0.75 → 0.71 | 2.70 → 3.31 | 12.86 → 12.56 |

### C to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 130 | 72.21 → 72.75 | 1.11 → 1.23 |

### C to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 4.00 | 19.23 → 19.24 | 32.32 → 33.46 | 52.14 → 53.86 | 68.46 → 70.18 |

## Repeat matrix

[Prior CSV](wsl-ltp-barriers-check-prior.csv) · [Updated CSV](wsl-ltp-barriers-check.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.860 | 4.495 | 4.255–4.852 | 0.880 | 0.933 | 5.33 | 0 |
| C | Rust CPU | 4.770 | 4.437 | 4.254–4.530 | 0.922 | 0.945 | 5.54 | 0 |
| Rust CPU | C | 6.959 | 6.380 | 5.511–6.913 | 0.639 | 0.657 | 3.41 | 0 |
| Rust CPU | Rust CPU | 7.748 | 7.145 | 7.139–7.453 | 0.575 | 0.587 | 3.60 | 0 |
| Rust CPU enlarged reply queue | C | 7.561 | 6.932 | 6.898–7.549 | 0.592 | 0.605 | 2.81 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.236 | 6.673 | 5.961–7.401 | 0.621 | 0.629 | 3.20 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.596 | 5.176 | 4.234–5.336 | 0.755 | 0.810 | 4.56 | 0 |
| C | Rust CPU | 5.872 | 5.463 | 5.166–5.556 | 0.744 | 0.768 | 4.89 | 0 |
| Rust CPU | C | 7.854 | 7.201 | 6.945–7.547 | 0.565 | 0.582 | 3.10 | 0 |
| Rust CPU | Rust CPU | 7.985 | 7.363 | 6.436–7.644 | 0.555 | 0.570 | 3.33 | 0 |
| Rust CPU enlarged reply queue | C | 6.679 | 6.123 | 5.519–6.874 | 0.677 | 0.685 | 2.96 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.260 | 6.696 | 6.145–7.580 | 0.608 | 0.626 | 3.40 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +15.2% | 2/3 | 29.07 → 11.31 | 4.63 → 3.79 | 0.70 → 0.72 | 2.65 → 4.90 | 15.59 → 11.68 |
| C | Rust CPU | +23.1% | 3/3 | 15.03 → 6.72 | 5.36 → 4.66 | 0.10 → 0.13 | 2.97 → 3.03 | 11.16 → 6.21 |
| Rust CPU | C | +12.9% | 3/3 | 30.44 → 32.50 | 2.36 → 2.02 | 0.80 → 0.76 | 11.42 → 6.85 | 32.06 → 25.71 |
| Rust CPU | Rust CPU | +3.1% | 1/3 | 7.11 → 6.35 | 3.21 → 2.95 | 0.12 → 0.12 | 6.14 → 7.01 | 9.43 → 11.08 |
| Rust CPU enlarged reply queue | C | -11.7% | 0/3 | 25.96 → 8.81 | 1.95 → 2.08 | 0.74 → 0.83 | 7.02 → 8.50 | 14.97 → 35.76 |
| Rust CPU enlarged reply queue | Rust CPU | +0.3% | 3/3 | 13.79 → 13.38 | 2.89 → 3.10 | 0.12 → 0.11 | 6.63 → 6.78 | 28.72 → 26.56 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 128 | 75.55 → 73.18 | 1.51 → 1.23 |
| C | Rust CPU | 17 → 17 | 33 → 33 | 38.34 → 35.48 | 2.65 → 2.36 |
| Rust CPU | C | 127 → 127 | 128 → 129 | 86.31 → 77.96 | 1.07 → 0.00 |
| Rust CPU | Rust CPU | 20 → 20 | 23 → 23 | 24.14 → 32.18 | 3.14 → 3.83 |
| Rust CPU enlarged reply queue | C | 127 → 127 | 127 → 129 | 85.87 → 93.52 | 0.53 → 4.77 |
| Rust CPU enlarged reply queue | Rust CPU | 20 → 21 | 28 → 22 | 33.85 → 31.50 | 3.06 → 1.19 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.00 → 3.00 | 18.72 → 18.92 | 48.82 → 43.13 | 67.53 → 61.69 | 69.63 → 65.33 |
| C | Rust CPU | 4.00 → 3.00 | 19.49 → 19.38 | 2.82 → 4.83 | 22.43 → 23.71 | 23.19 → 25.90 |
| Rust CPU | C | 129.00 → 129.00 | 5.13 → 1.68 | 20.07 → 15.74 | 25.20 → 17.33 | 29.47 → 27.15 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 8.34 → 11.60 | 3.39 → 3.37 | 11.99 → 14.96 | 12.43 → 19.46 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.67 → 1.79 | 9.41 → 9.52 | 10.99 → 11.75 | 12.67 → 15.78 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 5.02 → 4.04 | 2.96 → 2.91 | 7.50 → 8.00 | 13.22 → 18.67 |

## C to C confirmation

[Prior CSV](wsl-ltp-barriers-confirm-prior.csv) · [Updated CSV](wsl-ltp-barriers-confirm.csv)

### C to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.153 | 3.841 | 2.758–4.614 | 1.038 | 1.092 | 5.63 | 0 |

### C to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.724 | 4.368 | 3.010–5.184 | 0.899 | 0.960 | 4.83 | 0 |

### C to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +13.7% | 11/15 | 32.02 → 30.59 | 4.85 → 4.00 | 0.76 → 0.81 | 3.19 → 3.76 | 17.20 → 28.28 |

### C to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 130 | 81.45 → 80.50 | 2.21 → 1.62 |

### C to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.00 → 5.00 | 18.79 → 19.55 | 35.96 → 40.51 | 53.93 → 60.43 | 68.38 → 71.99 |

## Reproduce

Use this report's integration commit with recursive submodules, the
[Ubuntu WSL prerequisites](wsl-ltp.md#reproduce-on-ubuntu-wsl) and
Python 3.10 or newer. Export absolute QCBOR and MLIB paths and set
the Jansson overrides if necessary. Fetch the indicated BPNode and
BPLib commits locally. Use unused ports, a quiet machine and a local
Linux filesystem. All runs here used the WSL ext4 filesystem in
ordered mode. Other filesystems may have different sync costs.

```bash
set -euo pipefail
umask 077
export RUSTUP_TOOLCHAIN=1.96.0 RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = 8b588d6315bae7ec7d18e9dfe789cbc6d82d3264
lab=$(mktemp -d /tmp/ltp-rate.XXXXXXXX)
unset METER_SYNC_TRACE METER_SINK_SYNCS CCS_TRACE BPLIB_ORBIT_PROBE
unshare --user --map-current-user --ipc -- true
for version in base qual old; do
    root="$lab/$version-export"
    mkdir "$root" "$lab/$version"
    git archive HEAD | tar -xf - -C "$root"
    tar --exclude=.git -cf - cfs-bundle | tar -xf - -C "$root"
    for repo in BSL bpnode bplib; do
        rev=$(git rev-parse "HEAD:$repo")
        case "$version/$repo" in
            base/bpnode) rev=bc8928495d2f3b5c0aefda66819745f58bf486b5 ;;
            old/bpnode) rev=97ab0982a8df8246e84cde9219759abaaaca1bcb ;;
            old/bplib) rev=84d8b1b4fe0a483fd7c680f218fa7e84d7d7f56d ;;
        esac
        git -C "$repo" archive "$rev" | tar -xf - -C "$root/$repo"
    done
    OUT="$lab/$version" LTP_DIRECT=1 bash "$root/scripts/build_secure.sh"
done
export LD_LIBRARY_PATH="$QCBOR/lib"
pair=(--previous "$lab/base" --build "$lab/qual")
python3 scripts/compare_ltp.py "${pair[@]}" --c-to-c --port 23000
python3 scripts/compare_ltp.py "${pair[@]}" --port 21400
python3 scripts/compare_ltp.py "${pair[@]}" --rust-to-c --port 22200
for series in check confirm; do
    for version in base qual; do
        mkdir "$lab/$version-$series"
        for f in native src rust rust.commit rust-host rust-wide meter.so; do
            ln -s "$lab/$version/$f" "$lab/$version-$series/$f"
        done
    done
done
python3 scripts/compare_ltp.py --port 26500 --previous "$lab/base-check" --build "$lab/qual-check"
python3 scripts/compare_ltp.py --port 27600 --c-to-c --previous "$lab/base-confirm" --build "$lab/qual-confirm"
python3 scripts/ltp_syncs.py "$lab/disk.csv" --disk --original "$lab/old" --prior "$lab/base" --updated "$lab/qual"
python3 scripts/ltp_syncs.py "$lab/syncs.csv" --port 30100 --original "$lab/old" --prior "$lab/base" --updated "$lab/qual"
python3 scripts/ltp_syncs.py docs/wsl-ltp-barriers-disk.csv
python3 scripts/ltp_syncs.py docs/wsl-ltp-barriers-syncs.csv
PYTHONPATH=scripts python3 -c 'from pathlib import Path; import ltp_syncs; ltp_syncs.pooled(Path("docs"))'
python3 scripts/test_compare_ltp.py
```

The first two builds each produce c-c.csv, ltp.csv and rust-c.csv.
The check and confirm directories reuse the same binaries, producing a
second ltp.csv and c-c.csv respectively. To regenerate a single series
from the published data, run `python3 scripts/compare_ltp.py --previous
PRIOR.csv --csv UPDATED.csv` with the applicable direction option.
For the integration and component tests use the [previous instructions](wsl-ltp-admission.md#reproduce)
starting at the component build with this checkout and the same lab
directory. Run those tests separately from the transfer measurements.
