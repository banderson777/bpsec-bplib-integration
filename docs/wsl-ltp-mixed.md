# Rust-to-C throughput over single-hop LTP/UDP on Ubuntu WSL

The **opt-in** C sink worker improved median Rust-to-C file throughput
**2.2%**, from 5.245 to 5.360 Mbit/s. It won 21 of 36 matched pairs.
The median of the individual paired changes was +4.9%. Aggregate
throughput **fell 4.4%**, from 4.596 to 4.393 Mbit/s. The previous
19.5% loss did not repeat consistently. These results do not demonstrate
a full recovery or a sustained throughput gain. **Serial sync remains the default.**

The first focused series improved 8.5% and both three-pair matrices
favored the change. The last focused series fell 15.8%, from 5.558 to
4.679 Mbit/s, winning only six of 15 pairs. Across all 36 pairs, median
release to last data fell from 779 to 761 ms. The median per-file
checkpoint-to-ACK time fell from 3.82 to 3.62 ms. Median C receiver
CPU time fell from 83.25 to 79.09 ms per file, while utilization rose
from 10.55% to 11.35% of a logical processor.

**Long transfers matter.** Total Rust-to-C time rose from 32.857 to
34.372 s. The slowest three transfers in each group took 6.170 and
7.489 s respectively. This comparison by rank accounts for 1.319 s
of the 1.516 s increase. The groups need not contain the same pairs.
All Rust-to-C files had 129 checkpoints and zero reported would-block
events. During the repeat matrix even the unchanged enlarged-queue
Rust receiver had a 4.87 s Rust transfer and a 5.15 s C transfer with
ten extra checkpoints on the latter. This makes it difficult to
separate host variability from code effects. All trials are retained.

C-to-C median file throughput rose 0.9% and aggregate rate rose 4.3%.
The C-to-C median checkpoint-to-ACK interval fell from 4.12 to 3.69 ms.
The six-pair Rust receiver controls should be interpreted cautiously.

## Paired results

Arrows compare a fresh baseline with the reusable worker. The first
table measures file throughput through observed custody release. The
second reports CPU and drain latency. The separate receiver profiles
below use additional instrumentation.

| Sender | Receiver | Pairs | CCS to drain ms | Faster drains | Data to drain ms | File Mbit/s | Faster files | Aggregate Mbit/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 36 | 3.39 → 3.46 | 20 | 21.76 → 21.29 | 4.906 → 4.952 | 20 | 4.216 → 4.400 |
| C | Rust CPU | 6 | 2.49 → 3.35 | 1 | 5.00 → 4.99 | 6.602 → 6.519 | 2 | 6.581 → 6.185 |
| C | Rust CPU enlarged reply queue | 6 | 3.39 → 3.04 | 5 | 5.04 → 4.76 | 6.143 → 5.956 | 4 | 2.947 → 4.097 |
| Rust CPU | C | 36 | 3.62 → 3.76 | 15 | 21.10 → 21.02 | 5.245 → 5.360 | 21 | 4.596 → 4.393 |
| Rust CPU | Rust CPU | 6 | 3.24 → 3.31 | 4 | 10.95 → 10.16 | 5.943 → 5.535 | 2 | 6.049 → 5.529 |
| Rust CPU | Rust CPU enlarged reply queue | 6 | 3.40 → 3.58 | 3 | 10.84 → 13.61 | 5.140 → 5.661 | 5 | 2.827 → 5.308 |

| Sender | Receiver | Sender ms | Sender % | Receiver ms | Receiver % | Drain p95 ms | Drain max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 136.19 → 127.77 | 15.75 → 15.61 | 100.31 → 96.96 | 11.23 → 11.97 | 7.53 → 5.88 | 8.03 → 7.92 |
| C | Rust CPU | 130.34 → 126.97 | 21.34 → 21.81 | 79.66 → 79.46 | 14.28 → 13.37 | 3.00 → 3.63 | 3.00 → 3.63 |
| C | Rust CPU enlarged reply queue | 164.56 → 151.27 | 21.61 → 21.01 | 110.37 → 98.99 | 13.56 → 13.22 | 18.31 → 12.94 | 18.31 → 12.94 |
| Rust CPU | C | 86.26 → 79.04 | 10.90 → 10.95 | 83.25 → 79.09 | 10.55 → 11.35 | 7.08 → 7.01 | 7.86 → 19.13 |
| Rust CPU | Rust CPU | 133.77 → 118.91 | 20.19 → 17.47 | 86.20 → 71.21 | 12.53 → 10.64 | 4.49 → 3.70 | 4.49 → 3.70 |
| Rust CPU | Rust CPU enlarged reply queue | 132.23 → 158.07 | 16.33 → 20.41 | 86.65 → 97.92 | 10.84 → 13.17 | 16.33 → 5.01 | 16.33 → 5.01 |

## Where time went

The [earlier comparison](wsl-ltp-tail.md) had 21 Rust-to-C pairs. Its
median dropped 19.5%, from 6.354 to 5.114 Mbit/s. The updated receiver
won five pairs. To reproduce that subset, filter the two matrices and
the Rust focus CSVs for sender `rust` and receiver `C`. The focused
series alone fell from 6.178 to 5.124 Mbit/s.

* Median release to the final forward checkpoint grew from 640 to 805 ms.
  The median interval from the final reverse custody signal (CCS) to
  observed drain rose by just 0.06 ms. Each file had 129 data checkpoints,
  with no extra checkpoints, gaps over 950 ms or receiver would-block counts.
* The median first send was slightly earlier (13.84 to 13.31 ms).
  Even measuring from first send leaves a drop from 6.435 to 5.233 Mbit/s.
  The median per-file ACK-to-next-send gap stayed around 0.14 ms.
  Sender syncs inside these gaps rose from 35.67 to 37.55 ms per file.
  The old data contain per-file session medians and maxima, with no
  record of individual receiver sync times. They cannot identify which
  calls stalled during those transfers.

In the direct Rust path the next session waits for the report exchange.
The C application used to synchronize a receipt, then build and
synchronize the output file, with two further directory barriers.
Those waits recur on **128 data records** and delay the report ACK.
The new receiver profiles measure just how much of each session this
consumes. End-to-end rate depends on both host scheduling and storage.
The experiments do not establish a specific regression in the Rust
sender or a single cause for all 165 ms.

### What the traces show

Across twelve balanced rounds the two historical builds each won six
files. The median within-round change was −1.5%. On the prior build,
receiver syncs occupied 586 of 657 ms in profile A and 525 of 581 ms in
profile B, comparing medians. The receiver spent about nine tenths of
the measured checkpoint-to-ACK time in durable writes.

The worker overlapped 225 and 189 ms respectively, but the directory
sync totals rose from 190 to 443 ms and from 170 to 366 ms. Parallel
file syncs can finish before the receipt rename, losing the serial
path's opportunity to include that rename in the output file sync.
The traces measure elapsed calls, not filesystem journal commits. Across
the twelve rounds the median paired change in sync wall time was
**+59.89 ms** and the worker won just three files. A fixed reduction
in wall time cannot be inferred from concurrent calls.

## Change and checks

[BPNode's reusable worker](https://github.com/banderson777/bp/commit/b8ccb6283eaa52ac314c735e69c5107cff60b9a9)
syncs a temporary output while the caller persists the receipt. This
only applies to the demo LTP sink for first delivery of a validated
single-part record fitting the receipt buffer with no existing output.
A failed thread start falls back to synchronous output I/O. One file
lock serializes delivery. The worker borrows one open descriptor, never
a payload pointer. The caller waits for completion even on receipt
failure. App exit disables new jobs and joins the helper.

The caller compares the retained record byte for byte, syncs the
receipt directory and checks output sync and close before renaming.
The output directory must sync before success. Replay, multipart
assembly and EOF still use the existing validation path. This preserves
both file syncs and both directory syncs. The change does not relax
authentication, persistence or custody release. The
[per-record thread experiment](ltp-mixed-initial/wsl-ltp-mixed.md)
explains the choice to reuse a worker.

The [final build switch](https://github.com/banderson777/bp/commit/5b420a13370e58ddd0a828d554a05a38e448c6bd)
keeps serial delivery by default. Set the CMake option
`BPNODE_LTP_OVERLAP_SYNC=ON` in an LTP demo build to evaluate the
worker. After adding the switch, both rebuilt BPNode modules matched
their respective timed builds byte for byte in the ELF `.text`,
`.rodata` and `.data` sections. Whole-file hashes differed. Four more
transfers covered C and Rust senders against each rebuilt receiver.
Each delivered all 128 segments with 129 checkpoints. These smoke
checks are excluded from the timing tables.

All 49 integration tests and eight targeted BPNode/BPLib tests passed.
The delivery regression exercises exhausted thread resources, independent
receipt and output I/O failures, stale temporary symlinks, both directory
barriers, replay, reuse and repeated shutdown. The measurement tests
exercise out-of-order completions, overlapping intervals, missing and
extra syncs, malformed timing rows and table regeneration.

## Measurement

Ubuntu 22.04.5 WSL2, Linux 6.18.58.1, ext4, GCC 11.4 and Rust 1.96.0.
Each transfer uses two local processes over UDP loopback, a 512 KiB
file, 128 encrypted records of 4096 bytes plus EOF, LTP segment data
up to 1024 bytes, authenticated persistent custody and one-second
retransmission timers. Every trial checks the delivered bytes and
source release. The one-second override belongs to the test build.
The Rust CPU executables are identical within the comparisons.

* Two matrices cover two senders and three receiver settings, with
  three pairs per setting per matrix. Two more series each add 15
  pairs per sender to C. This gives 96 pairs or 192 timed files per
  experiment. Focused pairs alternate order, matrices reverse order
  for the middle round. Each experiment has a fresh baseline.
* File rate divides 4,194,304 bits by time from release to first
  observed empty source store. Aggregate rate divides total file bits by
  total elapsed time. UDP rate counts outgoing UDP payload including
  protocol traffic. These loopback rates do not estimate link capacity.
  The CPU table gives process CPU milliseconds and percentages of one
  logical processor over the same live interval. Drain p95 is nearest
  rank from the last CCS checkpoint to the observed empty store.
* The two additional profiles each use every permutation of the three
  receivers once. Original is integration 1165d43, prior is bee7438,
  and updated uses the new BPNode. The Rust sender stays fixed.
  Receiver sync tracing is disabled for the timed matrices and focus
  series. Profiles use a separate in-memory trace and exclude EOF from
  the sync and checkpoint-to-ACK totals.
* In each profile, files and directories sum call durations in ms.
  Overlap counts concurrent time and sync wall counts the union of
  those intervals. Each data session must contain two file and two
  directory syncs. Last data runs from release to the final forward
  checkpoint. Response runs from there to the last CCS checkpoint.
  Each profile column is a median over six files.
* The paired receiver table uses within-round changes across both
  profiles. Other time is last data minus sync wall per file. Sync
  shorter counts rounds with less sync wall time. Each column uses
  its own median, so differences need not add up.

## Paired receiver traces

| Change | Pairs | Sync wall Δ ms | Other time to last data Δ ms | Last data Δ ms | Sync shorter | Faster files | Paired rate change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| original → prior | 12 | +11.71 | +2.00 | +8.13 | 4 | 6 | -1.5% |
| prior → updated | 12 | +59.89 | +20.12 | +72.58 | 5 | 3 | -9.7% |

## Receiver profile A

[Trace totals](wsl-ltp-mixed-sync-a.csv)

| C build | Files | Directories | Overlap | Sync wall | Checkpoint to ACK | Last data | Response | Mbit/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| original | 361.468 | 171.473 | 0.000 | 534.331 | 589.245 | 672.594 | 16.918 | 6.054 |
| prior | 396.609 | 190.072 | 0.000 | 585.781 | 656.837 | 763.097 | 16.848 | 5.343 |
| updated | 459.159 | 442.711 | 224.553 | 682.594 | 751.293 | 870.436 | 17.503 | 4.822 |

## Receiver profile B

[Trace totals](wsl-ltp-mixed-sync-b.csv)

| C build | Files | Directories | Overlap | Sync wall | Checkpoint to ACK | Last data | Response | Mbit/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| original | 376.482 | 176.710 | 0.000 | 553.192 | 609.318 | 705.440 | 17.545 | 5.770 |
| prior | 355.836 | 169.596 | 0.000 | 525.432 | 581.133 | 666.464 | 16.246 | 6.097 |
| updated | 394.238 | 365.813 | 189.342 | 604.295 | 666.250 | 761.252 | 16.708 | 5.390 |

## Full matrix

[Prior CSV](wsl-ltp-mixed-prior.csv) · [Updated CSV](wsl-ltp-mixed.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.161 | 5.699 | 3.634–6.063 | 0.715 | 0.736 | 4.27 | 0 |
| C | Rust CPU | 5.267 | 4.900 | 3.073–6.304 | 0.833 | 0.856 | 4.09 | 0 |
| Rust CPU | C | 7.186 | 6.588 | 5.581–7.576 | 0.632 | 0.637 | 2.94 | 0 |
| Rust CPU | Rust CPU | 7.993 | 7.371 | 5.536–7.490 | 0.558 | 0.569 | 3.46 | 0 |
| Rust CPU enlarged reply queue | C | 7.174 | 6.578 | 6.152–6.903 | 0.633 | 0.638 | 2.70 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 6.265 | 5.777 | 5.303–6.440 | 0.715 | 0.726 | 3.64 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.230 | 4.836 | 3.732–5.947 | 0.844 | 0.867 | 4.67 | 0 |
| C | Rust CPU | 6.336 | 5.896 | 3.182–6.071 | 0.690 | 0.711 | 4.38 | 0 |
| Rust CPU | C | 8.319 | 7.628 | 6.453–7.639 | 0.545 | 0.550 | 2.74 | 0 |
| Rust CPU | Rust CPU | 7.318 | 6.748 | 5.029–7.500 | 0.609 | 0.622 | 3.48 | 0 |
| Rust CPU enlarged reply queue | C | 7.012 | 6.429 | 6.360–7.694 | 0.648 | 0.652 | 2.83 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.033 | 6.486 | 4.054–6.637 | 0.637 | 0.647 | 4.00 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -15.1% | 2/3 | 27.89 → 33.30 | 3.49 → 3.74 | 0.74 → 0.90 | 2.45 → 4.31 | 17.61 → 19.03 |
| C | Rust CPU | +20.3% | 2/3 | 12.81 → 16.57 | 3.85 → 3.72 | 0.15 → 0.20 | 3.39 → 4.65 | 9.44 → 12.60 |
| Rust CPU | C | +15.8% | 2/3 | 29.71 → 34.24 | 2.03 → 1.89 | 0.74 → 0.74 | 7.08 → 5.46 | 27.97 → 19.19 |
| Rust CPU | Rust CPU | -8.5% | 2/3 | 13.08 → 13.88 | 2.90 → 3.07 | 0.12 → 0.11 | 6.73 → 6.68 | 8.73 → 29.01 |
| Rust CPU enlarged reply queue | C | -2.3% | 2/3 | 28.39 → 9.30 | 1.86 → 1.90 | 0.73 → 0.76 | 8.34 → 11.38 | 84.31 → 27.41 |
| Rust CPU enlarged reply queue | Rust CPU | +12.3% | 2/3 | 13.71 → 14.73 | 3.22 → 3.45 | 0.13 → 0.16 | 7.56 → 7.15 | 34.66 → 30.24 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 70.20 → 90.58 | 1.23 → 3.30 |
| C | Rust CPU | 17 → 18 | 34 → 34 | 36.72 → 44.15 | 3.27 → 5.87 |
| Rust CPU | C | 127 → 127 | 127 → 128 | 85.75 → 86.39 | 1.61 → 0.00 |
| Rust CPU | Rust CPU | 22 → 20 | 25 → 24 | 34.15 → 31.81 | 1.30 → 2.83 |
| Rust CPU enlarged reply queue | C | 127 → 127 | 128 → 127 | 92.31 → 105.03 | 1.47 → 1.10 |
| Rust CPU enlarged reply queue | Rust CPU | 22 → 21 | 27 → 25 | 49.29 → 38.19 | 2.56 → 4.62 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 6.00 | 17.57 → 18.72 | 3.36 → 3.67 | 23.35 → 22.38 | 24.75 → 23.62 |
| C | Rust CPU | 6.00 → 4.00 | 18.27 → 17.28 | 3.67 → 3.52 | 21.67 → 21.27 | 22.62 → 24.15 |
| Rust CPU | C | 129.00 → 129.00 | 2.13 → 1.65 | 2.85 → 2.88 | 5.01 → 4.54 | 5.13 → 4.66 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 6.46 → 6.23 | 3.41 → 3.31 | 10.94 → 9.47 | 10.96 → 12.05 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.75 → 1.63 | 3.34 → 2.70 | 5.00 → 4.28 | 5.09 → 4.50 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 6.93 → 9.27 | 3.37 → 3.22 | 10.52 → 12.40 | 11.15 → 13.38 |

## Rust to C

[Prior CSV](wsl-ltp-mixed-focus-prior.csv) · [Updated CSV](wsl-ltp-mixed-focus.csv)

### Rust to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.395 | 5.019 | 4.423–6.608 | 0.817 | 0.836 | 3.68 | 0 |

### Rust to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.854 | 5.447 | 4.861–6.779 | 0.749 | 0.770 | 3.77 | 0 |

### Rust to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | +8.5% | 11/15 | 18.60 → 16.15 | 3.49 → 3.41 | 0.11 → 0.11 | 2.97 → 2.87 | 14.75 → 8.64 |

### Rust to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 39.47 → 36.04 | 6.14 → 3.56 |

### Rust to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.00 → 3.00 | 16.50 → 16.41 | 2.84 → 3.12 | 19.73 → 19.55 | 23.47 → 21.45 |

## C to C

[Prior CSV](wsl-ltp-mixed-cc-prior.csv) · [Updated CSV](wsl-ltp-mixed-cc.csv)

### C to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.349 | 4.947 | 3.761–6.121 | 0.828 | 0.848 | 5.10 | 0 |

### C to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.423 | 5.015 | 2.163–6.138 | 0.818 | 0.836 | 4.37 | 0 |

### C to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +1.4% | 8/15 | 26.83 → 25.40 | 4.17 → 3.58 | 0.89 → 0.78 | 3.69 → 4.73 | 16.64 → 24.06 |

### C to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 130 | 85.56 → 83.52 | 1.36 → 1.55 |

### C to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 6.00 | 17.88 → 17.10 | 3.83 → 3.28 | 22.40 → 20.48 | 27.81 → 25.97 |

## Repeat matrix

[Prior CSV](wsl-ltp-mixed-check-prior.csv) · [Updated CSV](wsl-ltp-mixed-check.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.166 | 2.927 | 1.619–4.911 | 1.406 | 1.433 | 7.58 | 0 |
| C | Rust CPU | 5.436 | 5.058 | 3.806–5.388 | 0.804 | 0.829 | 5.37 | 0 |
| Rust CPU | C | 7.215 | 6.615 | 6.114–7.465 | 0.629 | 0.634 | 3.01 | 0 |
| Rust CPU | Rust CPU | 5.707 | 5.263 | 5.141–6.349 | 0.779 | 0.797 | 3.97 | 0 |
| Rust CPU enlarged reply queue | C | 5.917 | 5.425 | 0.814–6.134 | 0.769 | 0.773 | 3.88 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 4.436 | 4.091 | 0.862–4.977 | 1.010 | 1.025 | 5.38 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.760 | 4.402 | 3.733–5.756 | 0.930 | 0.953 | 5.72 | 0 |
| C | Rust CPU | 6.218 | 5.786 | 1.395–6.565 | 0.703 | 0.725 | 4.51 | 0 |
| Rust CPU | C | 5.677 | 5.204 | 4.784–6.585 | 0.801 | 0.806 | 3.44 | 0 |
| Rust CPU | Rust CPU | 5.485 | 5.058 | 4.154–6.013 | 0.821 | 0.829 | 4.38 | 0 |
| Rust CPU enlarged reply queue | C | 5.457 | 5.003 | 1.558–5.552 | 0.833 | 0.838 | 4.50 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 5.334 | 4.919 | 4.559–6.403 | 0.839 | 0.853 | 3.89 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +50.4% | 3/3 | 32.70 → 6.99 | 5.99 → 4.46 | 1.50 → 1.18 | 5.43 → 3.58 | 18.98 → 16.25 |
| C | Rust CPU | +14.4% | 2/3 | 9.96 → 18.12 | 4.70 → 4.07 | 0.25 → 0.21 | 4.28 → 3.21 | 13.92 → 11.10 |
| Rust CPU | C | -21.3% | 0/3 | 33.10 → 30.47 | 2.08 → 2.30 | 0.81 → 0.93 | 7.28 → 10.35 | 30.40 → 32.27 |
| Rust CPU | Rust CPU | -3.9% | 0/3 | 23.08 → 25.61 | 3.41 → 3.65 | 0.18 → 0.21 | 8.30 → 9.93 | 40.18 → 38.44 |
| Rust CPU enlarged reply queue | C | -7.8% | 2/3 | — | — | — | — | — |
| Rust CPU enlarged reply queue | Rust CPU | +20.2% | 3/3 | 26.98 → 20.58 | 4.14 → 3.45 | 0.24 → 0.19 | 16.68 → 11.77 | 60.74 → 35.51 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 131 → 129 | 142.10 → 103.10 | 3.36 → 1.41 |
| C | Rust CPU | 17 → 17 | 34 → 35 | 46.16 → 42.12 | 4.02 → 5.19 |
| Rust CPU | C | 127 → 127 | 128 → 128 | 94.53 → 131.18 | 1.08 → 5.37 |
| Rust CPU | Rust CPU | 21 → 21 | 25 → 27 | 43.33 → 46.27 | 2.46 → 5.38 |
| Rust CPU enlarged reply queue | C | — | — | — | — |
| Rust CPU enlarged reply queue | Rust CPU | 23 → 23 | 26 → 26 | 61.76 → 60.40 | 8.74 → 13.82 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 8.00 → 4.00 | 19.00 → 18.69 | 3.79 → 3.67 | 22.22 → 22.82 | 26.59 → 24.57 |
| C | Rust CPU | 3.00 → 3.00 | 17.88 → 17.06 | 5.72 → 6.02 | 22.82 → 22.87 | 24.82 → 73.19 |
| Rust CPU | C | 129.00 → 129.00 | 2.62 → 1.79 | 2.22 → 3.58 | 4.99 → 5.37 | 5.25 → 6.63 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 14.60 → 8.47 | 3.07 → 3.31 | 17.58 → 10.85 | 26.97 → 19.91 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 2.88 → 5.88 | 4.34 → 3.64 | 7.22 → 9.52 | 37.19 → 19.25 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 11.91 → 13.02 | 3.44 → 4.37 | 15.35 → 18.03 | 99.06 → 18.84 |

## C to C confirmation

[Prior CSV](wsl-ltp-mixed-confirm-prior.csv) · [Updated CSV](wsl-ltp-mixed-confirm.csv)

### C to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.072 | 4.691 | 2.629–5.581 | 0.875 | 0.894 | 4.61 | 0 |

### C to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.295 | 4.896 | 2.277–6.047 | 0.836 | 0.857 | 4.58 | 0 |

### C to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +4.4% | 7/15 | 29.64 → 29.50 | 3.81 → 3.72 | 0.82 → 0.83 | 4.53 → 6.10 | 25.55 → 17.57 |

### C to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 130 → 129 | 80.99 → 81.95 | 1.66 → 1.43 |

### C to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.00 → 6.00 | 17.85 → 18.20 | 3.06 → 3.70 | 21.32 → 21.52 | 27.12 → 25.42 |

## Rust to C confirmation

[Prior CSV](wsl-ltp-mixed-focus-confirm-prior.csv) · [Updated CSV](wsl-ltp-mixed-focus-confirm.csv)

### Rust to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.973 | 5.558 | 1.570–6.445 | 0.733 | 0.755 | 4.80 | 0 |

### Rust to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.029 | 4.679 | 1.704–6.798 | 0.871 | 0.896 | 5.46 | 0 |

### Rust to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | -15.8% | 6/15 | 15.93 → 11.45 | 4.27 → 5.13 | 0.19 → 0.21 | 3.59 → 4.18 | 8.32 → 8.88 |

### Rust to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 42.59 → 50.14 | 4.26 → 4.76 |

### Rust to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.00 → 4.00 | 17.25 → 18.30 | 4.13 → 4.29 | 22.18 → 23.33 | 61.27 → 39.81 |

## Reproduce

Use this integration revision and recursive submodules in a clean WSL
checkout. Follow the [WSL prerequisites](wsl-ltp.md#reproduce-on-ubuntu-wsl).
Use Python 3.10+, absolute paths for QCBOR and MLIB, the Jansson
overrides if needed and free loopback ports. Fetch the referenced versions of
BPLib and BPNode before exporting the builds. Keep the trial series
sequential and the temporary trees private on the Linux filesystem.

```bash
set -euo pipefail
umask 077
export RUSTUP_TOOLCHAIN=1.96.0 RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = 8b588d6315bae7ec7d18e9dfe789cbc6d82d3264
lab=$(mktemp -d /tmp/ltp-mixed.XXXXXXXX)
unset METER_LATE_CCS METER_SINK_SYNCS METER_SYNC_TRACE CCS_TRACE BPLIB_ORBIT_PROBE
unshare --user --map-current-user --ipc -- true
for version in old base qual; do
    root="$lab/$version-export"
    mkdir "$root" "$lab/$version"
    git archive HEAD | tar -xf - -C "$root"
    tar --exclude=.git -cf - cfs-bundle | tar -xf - -C "$root"
    for repo in BSL bpnode bplib; do
        rev=$(git rev-parse "HEAD:$repo")
        case "$version/$repo" in
            base/bpnode) rev=460407a5d2e7d890f5e53dc43df9b1e90e7ffee5 ;;
            base/bplib) rev=1dc659787f2b4eb36c824e43d3bf370df3cc26dc ;;
            old/bpnode) rev=97f36c5f0aecf1b081f3f1c6ce929a6ab0ac7384 ;;
            old/bplib) rev=18c3a89404cdb0d3392f4ba5598f708fc731b9d2 ;;
        esac
        git -C "$repo" archive "$rev" | tar -xf - -C "$root/$repo"
    done
    if [[ $version != qual ]]; then
        prior=bee743887202f64d01c22e90bdc475302753f52b
        if [[ $version == old ]]; then prior=1165d4379e3e5fdee37fbc4e3c5c52c965843ede; fi
        git archive "$prior" integration | tar -xf - -C "$root"
    fi
    overlap=0
    if [[ $version == qual ]]; then overlap=1; fi
    OUT="$lab/$version" LTP_DIRECT=1 LTP_OVERLAP_SYNC="$overlap" CCS_TRACE=0 bash "$root/scripts/build_secure.sh"
done
export LD_LIBRARY_PATH="$QCBOR/lib"
pair=(--previous "$lab/base" --build "$lab/qual")
python3 scripts/compare_ltp.py "${pair[@]}" --rust-to-c --port 22200
python3 scripts/compare_ltp.py "${pair[@]}" --port 21400
python3 scripts/compare_ltp.py "${pair[@]}" --c-to-c --port 23000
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
python3 scripts/compare_ltp.py --port 31100 --rust-to-c --previous "$lab/base-confirm" --build "$lab/qual-confirm"
for series in a b; do
    port=32600
    if [[ $series == b ]]; then port=33300; fi
    python3 scripts/ltp_syncs.py "$lab/sync-$series.csv" --mixed --port "$port" \
        --original "$lab/old" --prior "$lab/base" --updated "$lab/qual"
    python3 scripts/ltp_syncs.py "docs/wsl-ltp-mixed-sync-$series.csv" --mixed
done
PYTHONPATH=scripts python3 -c 'from pathlib import Path; import ltp_drain; ltp_drain.pooled(Path("docs"), "mixed")'
PYTHONPATH=scripts python3 -c 'from pathlib import Path; import ltp_syncs; ltp_syncs.mixed_pairs(Path("docs"))'
python3 scripts/test_compare_ltp.py
```

The base and qual directories contain c-c.csv, ltp.csv and rust-c.csv.
The check directory reuses the same binaries to produce a second
ltp.csv. The confirm directories add c-c.csv and rust-c.csv.
The recorded run reused the baseline Rust hosts in updated builds. The commands rebuild them for convenience.
The paired driver checks both Rust executables for byte equality and
requires changed native modules when the corresponding custody or
BPNode sources change. Use the [component and integration steps](wsl-ltp-admission.md#reproduce)
with this checkout and lab directory. Add
`coverage-bpnode-bpnode_{app,task,notif}-testrunner` and
`coverage-bplib_stor-testrunner` to the component targets. Use the
BPNode filter `coverage-bpnode-bpnode_(cla_in|maint|app|task|notif)`
and the BPLib filter `bplib_qm_wakeup|^coverage-bplib_(ct|stor)`. Run tests separately from the timings.
