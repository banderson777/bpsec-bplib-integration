# Single-hop LTP/UDP on AlmaLinux XFS

The updated, opt-in C sink staged both temporary files before issuing
either file sync. In 36 Rust CPU to C pairs, median file goodput rose
**2.8%** (6.770 to 6.962 Mbit/s), and aggregate goodput rose **5.5%**
(6.368 to 6.720 Mbit/s). The worker won 21 pairs. C-to-C improved
3.8% by median and 5.2% in aggregate, winning 27 of 36.

**The shared host limits what we can conclude.** The first 15 Rust-to-C
pairs lost 8.1% in median throughput. The two three-pair matrices moved
−2.7% and +9.2%. The last 15 pairs gained 22.4%. The unchanged Rust
receiver controls also moved. These sessions lack synchronized host load
measurements. Other development work can affect CPU scheduling and
virtual disk service. The spread precludes assigning individual stalls
to another project or claiming a repeatable recovery of the
[historical 19.5% WSL loss](wsl-ltp-mixed.md).

## Paired results

Arrows compare serial receipt and output sync with the updated worker.
File Mbit/s counts the input bytes once from gate release through first
observed empty source custody store. Aggregate divides total file bits
by total elapsed time. CPU milliseconds and percentages measure all
threads of each process during that same window, relative to one
logical processor. Drain p95 uses nearest rank from the last reverse
custody checkpoint to observed drain. See the [measurement details](wsl-ltp-mixed.md#measurement).

| Sender | Receiver | Pairs | CCS to drain ms | Faster drains | Data to drain ms | File Mbit/s | Faster files | Aggregate Mbit/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 36 | 3.38 → 3.69 | 13 | 17.95 → 18.22 | 6.372 → 6.615 | 27 | 6.201 → 6.522 |
| C | Rust CPU | 6 | 2.66 → 2.82 | 3 | 4.61 → 4.44 | 7.897 → 7.812 | 2 | 7.435 → 7.452 |
| C | Rust CPU enlarged reply queue | 6 | 2.42 → 2.61 | 1 | 4.74 → 4.30 | 7.875 → 7.153 | 4 | 7.381 → 6.631 |
| Rust CPU | C | 36 | 4.84 → 4.98 | 16 | 19.30 → 19.24 | 6.770 → 6.962 | 21 | 6.368 → 6.720 |
| Rust CPU | Rust CPU | 6 | 3.32 → 2.79 | 4 | 13.47 → 11.35 | 2.685 → 2.766 | 3 | 2.923 → 2.938 |
| Rust CPU | Rust CPU enlarged reply queue | 6 | 3.08 → 2.99 | 3 | 28.76 → 28.58 | 7.979 → 7.512 | 2 | 7.466 → 7.510 |

| Sender | Receiver | Sender ms | Sender % | Receiver ms | Receiver % | Drain p95 ms | Drain max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 85.95 → 90.03 | 13.23 → 14.06 | 69.78 → 77.78 | 10.81 → 12.36 | 4.46 → 4.47 | 4.50 → 4.63 |
| C | Rust CPU | 105.61 → 107.63 | 19.23 → 19.65 | 65.47 → 69.39 | 12.20 → 12.64 | 3.39 → 3.50 | 3.39 → 3.50 |
| C | Rust CPU enlarged reply queue | 101.35 → 109.13 | 18.86 → 19.20 | 63.41 → 66.50 | 11.91 → 12.54 | 2.90 → 2.79 | 2.90 → 2.79 |
| Rust CPU | C | 70.53 → 70.94 | 11.19 → 11.76 | 69.64 → 74.20 | 11.16 → 12.41 | 6.28 → 7.14 | 7.44 → 7.99 |
| Rust CPU | Rust CPU | 117.24 → 114.43 | 7.74 → 7.58 | 85.97 → 79.00 | 5.52 → 5.33 | 3.59 → 3.36 | 3.59 → 3.36 |
| Rust CPU | Rust CPU enlarged reply queue | 100.33 → 101.37 | 19.07 → 19.21 | 51.80 → 52.69 | 9.97 → 9.88 | 3.85 → 3.68 | 3.85 → 3.68 |

## Storage findings

The Rust sender waits for each LTP report exchange. C completes its
durable admission before responding. In the serial receiver traces,
the median time inside receiver sync calls was 616 ms, against 706 ms
in the 128 checkpoint-to-ACK intervals. This identified a substantial
storage wait. The median time between ACK and next transmission in
the main Rust-to-C runs was below 0.2 ms. In the pooled results the
median time to last forward data fell from 601 to 584 ms. The remaining
data-to-drain interval stayed near 19 ms.

The old opt-in worker could already be in fsync before the receipt
had been opened or written. The new path flushes both stdio buffers
before giving the output descriptor to the worker. It removes stale
temporary names and exclusively creates each temporary file. The
receipt file must sync before its rename. The retained bytes are
checked and the receipt directory synced before publishing the output.
The caller waits for the worker even after an error. Failure to start
a worker uses synchronous I/O. Both directory barriers, replay
validation, multipart processing and EOF handling are preserved.

**Tradeoffs.** Median C receiver CPU rose from 69.64 to 74.20 ms per
Rust file and utilization rose from 11.16% to 12.41%. Rust-to-C drain
p95 rose from 6.28 to 7.14 ms. The worker stays opt-in with
`BPNODE_LTP_OVERLAP_SYNC=ON`. No Rust transport or custody algorithm
changed in these measurements.

## Additional receiver measurements

The [pilot baseline](alma-ltp-mixed-pilot-prior.csv) and
[old worker](alma-ltp-mixed-pilot.csv) produced medians of 7.093 and
7.011 Mbit/s in 15 separate pairs. The old worker won nine pairs.
The [receiver trace](alma-ltp-mixed-sync.csv) then compared serial
(original), old worker (prior) and staged worker (updated) across
all six orderings. Columns before Mbit/s are milliseconds per file.
Sync wall counts each instant once, even when two calls overlap.
These traces used tmpfs for receiver telemetry only. The application
records, SQLite stores and outputs stayed on XFS. Neither worker
consistently wins over the other. The old worker has the lowest
median sync wall in these six rounds. The 36-pair comparison estimates
the combined effect against serial delivery, without isolating a
speedup attributable solely to the change in staging order.

| C build | Files | Directories | Overlap | Sync wall | Checkpoint to ACK | Last data | Response | Mbit/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| original | 405.238 | 158.804 | 0.000 | 616.455 | 706.488 | 811.130 | 14.572 | 5.053 |
| prior | 335.776 | 211.893 | 162.315 | 387.151 | 450.130 | 550.352 | 14.662 | 7.337 |
| updated | 347.071 | 225.656 | 172.296 | 399.779 | 466.384 | 663.133 | 14.815 | 6.301 |

## Direct comparison of the two workers

With the same Rust source, the new worker won six of 15 additional
pairs against the old worker. Its median fell 1.7% (7.665 to 7.533
Mbit/s) and aggregate fell from 7.197 to 7.062 Mbit/s. This is evidence
against treating staging alone as a throughput fix. It does improve the
handling of stale temporary paths and keeps the two writes together.

[Guest resource samples](alma-ltp-mixed-load.csv) cover the direct
comparison from 17:47:25 through 17:48:07 UTC on 23 December 2026.
Sampling /proc/stat and the one-minute load average every two seconds
showed a load of 0.15–0.49 on four vCPUs, zero reported steal ticks
and an increase of 283 I/O wait ticks. Low guest load does not exclude
host contention. Pressure stall files were unavailable. The main trials
had already finished when load sampling began.

The final build passed 49 integration and eight targeted BPNode and
BPLib tests. The delivery regression blocks the receipt staging path
and checks recovery from a stale symlink, failed fsync, failed worker
creation and replay. The GCC build of this isolated test uses PIC to
keep unused cFS task pointers separable from live constants during
section garbage collection. This setting is confined to the test.

## Pilot runs

[Prior CSV](alma-ltp-mixed-pilot-prior.csv) · [Updated CSV](alma-ltp-mixed-pilot.csv)

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 7.623 | 7.093 | 5.932–7.724 | 0.570 | 0.591 | 3.59 | 0 |

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 7.535 | 7.011 | 5.390–8.010 | 0.582 | 0.598 | 3.72 | 0 |

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | -1.2% | 9/15 | 24.65 → 25.28 | 3.27 → 3.24 | 0.15 → 0.14 | 2.92 → 2.98 | 6.21 → 5.27 |

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 38.53 → 35.49 | 3.03 → 2.35 |

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 2.00 → 2.00 | 14.71 → 14.76 | 5.70 → 4.51 | 20.20 → 19.04 | 23.18 → 20.78 |

## Worker runs

[Prior CSV](alma-ltp-mixed-worker-prior.csv) · [Updated CSV](alma-ltp-mixed-worker.csv)

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 8.238 | 7.665 | 5.765–8.122 | 0.530 | 0.547 | 3.22 | 0 |

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 8.096 | 7.533 | 5.424–8.147 | 0.536 | 0.557 | 3.14 | 0 |

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | -1.7% | 6/15 | 25.65 → 22.84 | 2.82 → 2.90 | 0.12 → 0.12 | 2.77 → 2.70 | 6.00 → 5.11 |

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 34.87 → 35.06 | 2.81 → 2.29 |

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 2.00 → 2.00 | 14.66 → 14.48 | 5.10 → 5.20 | 19.47 → 19.33 | 22.83 → 22.66 |

## Full matrix

[Prior CSV](alma-ltp-mixed-prior.csv) · [Updated CSV](alma-ltp-mixed.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 7.023 | 6.496 | 5.845–6.661 | 0.626 | 0.646 | 3.80 | 0 |
| C | Rust CPU | 8.178 | 7.609 | 6.576–7.732 | 0.533 | 0.551 | 3.34 | 0 |
| Rust CPU | C | 7.272 | 6.667 | 6.452–8.037 | 0.621 | 0.629 | 2.79 | 0 |
| Rust CPU | Rust CPU | 2.762 | 2.546 | 1.703–6.009 | 1.628 | 1.647 | 2.75 | 1 |
| Rust CPU enlarged reply queue | C | 8.517 | 7.809 | 5.611–7.952 | 0.532 | 0.537 | 2.77 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 8.225 | 7.586 | 5.753–7.918 | 0.519 | 0.553 | 2.59 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.601 | 6.105 | 5.372–6.812 | 0.670 | 0.687 | 3.72 | 0 |
| C | Rust CPU | 7.958 | 7.405 | 6.322–7.892 | 0.546 | 0.566 | 3.31 | 0 |
| Rust CPU | C | 8.426 | 7.725 | 5.888–7.950 | 0.537 | 0.543 | 2.82 | 0 |
| Rust CPU | Rust CPU | 2.992 | 2.758 | 2.133–7.550 | 1.515 | 1.521 | 3.24 | 1 |
| Rust CPU enlarged reply queue | C | 6.704 | 6.147 | 5.631–8.493 | 0.677 | 0.682 | 3.57 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.756 | 7.152 | 7.098–7.871 | 0.563 | 0.586 | 2.77 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -6.0% | 2/3 | 61.28 → 40.71 | 3.09 → 2.95 | 0.70 → 0.75 | 1.33 → 2.96 | 13.91 → 12.65 |
| C | Rust CPU | -2.7% | 1/3 | 30.33 → 30.73 | 3.13 → 3.05 | 0.12 → 0.12 | 2.73 → 2.87 | 4.93 → 5.19 |
| Rust CPU | C | +15.9% | 1/3 | 43.68 → 45.09 | 1.87 → 1.85 | 0.74 → 0.74 | 4.25 → 5.76 | 34.68 → 35.31 |
| Rust CPU | Rust CPU | +8.3% | 2/3 | — | — | — | — | — |
| Rust CPU enlarged reply queue | C | -21.3% | 2/3 | 61.94 → 37.91 | 1.92 → 2.56 | 0.73 → 0.88 | 7.12 → 7.43 | 12.50 → 34.00 |
| Rust CPU enlarged reply queue | Rust CPU | -5.7% | 1/3 | 38.69 → 28.01 | 2.39 → 2.49 | 0.12 → 0.12 | 6.54 → 5.35 | 9.34 → 10.78 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 69.18 → 77.09 | 1.03 → 1.05 |
| C | Rust CPU | 17 → 17 | 33 → 33 | 34.35 → 36.05 | 2.27 → 2.90 |
| Rust CPU | C | 127 → 126 | 128 → 128 | 82.07 → 77.61 | 0.00 → 1.27 |
| Rust CPU | Rust CPU | — | — | — | — |
| Rust CPU enlarged reply queue | C | 127 → 125 | 127 → 127 | 72.11 → 84.90 | 0.50 → 0.97 |
| Rust CPU enlarged reply queue | Rust CPU | 19 → 17 | 22 → 21 | 27.95 → 23.08 | 2.09 → 1.06 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.00 → 4.00 | 16.03 → 14.49 | 3.71 → 2.99 | 20.13 → 16.84 | 20.15 → 17.57 |
| C | Rust CPU | 2.00 → 2.00 | 14.41 → 14.75 | 3.87 → 6.64 | 18.23 → 20.78 | 18.47 → 22.24 |
| Rust CPU | C | 129.00 → 129.00 | 2.87 → 1.68 | 2.56 → 2.88 | 5.80 → 4.56 | 7.72 → 5.63 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 3.76 → 10.73 | 3.50 → 2.75 | 7.26 → 14.09 | 18.95 → 18.64 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 2.82 → 1.68 | 2.17 → 2.60 | 4.99 → 4.28 | 5.50 → 5.17 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 30.55 → 23.03 | 3.65 → 3.12 | 34.20 → 26.44 | 41.09 → 28.00 |

## Rust to C

[Prior CSV](alma-ltp-mixed-focus-prior.csv) · [Updated CSV](alma-ltp-mixed-focus.csv)

### Rust to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 7.718 | 7.182 | 5.333–7.856 | 0.564 | 0.584 | 3.34 | 0 |

### Rust to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 7.092 | 6.598 | 5.560–8.132 | 0.617 | 0.636 | 3.56 | 0 |

### Rust to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | -8.1% | 5/15 | 28.21 → 25.64 | 3.09 → 3.21 | 0.12 → 0.12 | 2.85 → 2.81 | 5.90 → 6.45 |

### Rust to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 35.48 → 37.95 | 3.08 → 3.32 |

### Rust to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 2.00 → 3.00 | 14.54 → 14.48 | 4.90 → 5.27 | 19.33 → 19.50 | 22.10 → 22.59 |

## C to C

[Prior CSV](alma-ltp-mixed-cc-prior.csv) · [Updated CSV](alma-ltp-mixed-cc.csv)

### C to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.664 | 6.163 | 5.334–6.878 | 0.663 | 0.681 | 3.80 | 0 |

### C to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 7.097 | 6.564 | 5.922–7.132 | 0.621 | 0.639 | 3.49 | 0 |

### C to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +6.5% | 11/15 | 44.91 → 45.82 | 3.06 → 2.75 | 0.71 → 0.71 | 1.49 → 1.79 | 27.53 → 29.23 |

### C to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 69.16 → 69.47 | 1.16 → 1.09 |

### C to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 4.00 | 14.58 → 14.72 | 3.64 → 3.64 | 18.13 → 18.22 | 18.74 → 20.99 |

## Repeat matrix

[Prior CSV](alma-ltp-mixed-check-prior.csv) · [Updated CSV](alma-ltp-mixed-check.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.780 | 6.271 | 4.714–6.526 | 0.651 | 0.669 | 3.87 | 0 |
| C | Rust CPU | 7.729 | 7.192 | 4.832–7.544 | 0.563 | 0.583 | 3.43 | 0 |
| Rust CPU | C | 8.750 | 8.022 | 7.772–8.048 | 0.518 | 0.523 | 2.66 | 0 |
| Rust CPU | Rust CPU | 3.064 | 2.825 | 2.358–7.803 | 1.466 | 1.485 | 2.86 | 1 |
| Rust CPU enlarged reply queue | C | 8.662 | 7.942 | 7.596–8.109 | 0.524 | 0.528 | 2.61 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 8.744 | 8.064 | 8.040–8.106 | 0.490 | 0.520 | 2.64 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 7.480 | 6.919 | 4.926–7.154 | 0.588 | 0.606 | 3.65 | 0 |
| C | Rust CPU | 8.437 | 7.851 | 7.701–8.046 | 0.515 | 0.534 | 3.04 | 0 |
| Rust CPU | C | 8.615 | 7.899 | 7.553–8.256 | 0.527 | 0.531 | 3.00 | 0 |
| Rust CPU | Rust CPU | 3.010 | 2.774 | 2.757–2.814 | 1.502 | 1.512 | 2.73 | 1 |
| Rust CPU enlarged reply queue | C | 8.898 | 8.158 | 4.932–8.233 | 0.510 | 0.514 | 2.52 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 8.697 | 8.020 | 7.004–8.082 | 0.494 | 0.523 | 2.61 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +10.3% | 3/3 | 40.54 → 18.95 | 3.11 → 2.85 | 0.71 → 0.75 | 1.75 → 1.53 | 13.29 → 15.95 |
| C | Rust CPU | +9.2% | 3/3 | 16.46 → 29.71 | 3.18 → 2.74 | 0.14 → 0.13 | 2.84 → 2.69 | 7.60 → 5.02 |
| Rust CPU | C | -1.5% | 1/3 | 62.33 → 39.08 | 1.77 → 1.84 | 0.72 → 0.73 | 3.56 → 4.97 | 20.17 → 20.27 |
| Rust CPU | Rust CPU | -1.8% | 1/3 | — | — | — | — | — |
| Rust CPU enlarged reply queue | C | +2.7% | 2/3 | 44.32 → 45.23 | 1.79 → 1.73 | 0.72 → 0.71 | 2.63 → 6.17 | 29.41 → 25.92 |
| Rust CPU enlarged reply queue | Rust CPU | -0.5% | 1/3 | 28.55 → 27.10 | 2.40 → 2.35 | 0.11 → 0.11 | 5.39 → 5.69 | 8.22 → 7.23 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 71.80 → 69.96 | 1.10 → 1.11 |
| C | Rust CPU | 17 → 17 | 33 → 33 | 38.97 → 33.60 | 6.88 → 2.14 |
| Rust CPU | C | 126 → 127 | 127 → 127 | 73.34 → 74.43 | 0.00 → 0.46 |
| Rust CPU | Rust CPU | — | — | — | — |
| Rust CPU enlarged reply queue | C | 127 → 127 | 128 → 128 | 70.45 → 69.78 | 1.00 → 1.05 |
| Rust CPU enlarged reply queue | Rust CPU | 17 → 17 | 21 → 19 | 22.83 → 20.80 | 0.95 → 1.15 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 3.00 | 15.27 → 14.70 | 3.31 → 3.80 | 18.16 → 18.49 | 18.58 → 18.54 |
| C | Rust CPU | 2.00 → 2.00 | 14.80 → 14.56 | 5.79 → 4.47 | 20.60 → 19.15 | 20.62 → 19.17 |
| Rust CPU | C | 129.00 → 129.00 | 1.52 → 1.67 | 2.76 → 2.76 | 4.28 → 4.32 | 4.94 → 6.63 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 11.05 → 5.78 | 3.13 → 2.83 | 13.59 → 8.61 | 18.86 → 18.73 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.58 → 1.68 | 2.75 → 2.67 | 4.21 → 4.32 | 4.51 → 4.66 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 24.92 → 34.97 | 2.97 → 2.86 | 27.90 → 37.82 | 29.62 → 41.23 |

## C to C confirmation

[Prior CSV](alma-ltp-mixed-confirm-prior.csv) · [Updated CSV](alma-ltp-mixed-confirm.csv)

### C to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 7.026 | 6.499 | 5.506–6.810 | 0.628 | 0.645 | 3.93 | 0 |

### C to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 7.379 | 6.826 | 5.617–7.251 | 0.596 | 0.614 | 3.71 | 0 |

### C to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +5.0% | 11/15 | 38.64 → 38.03 | 3.17 → 2.91 | 0.74 → 0.75 | 1.66 → 1.94 | 11.54 → 8.85 |

### C to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 69.46 → 68.64 | 1.00 → 1.04 |

### C to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.00 → 3.00 | 14.68 → 14.83 | 3.09 → 3.74 | 17.73 → 18.22 | 22.92 → 21.24 |

## Rust to C confirmation

[Prior CSV](alma-ltp-mixed-focus-confirm-prior.csv) · [Updated CSV](alma-ltp-mixed-focus-confirm.csv)

### Rust to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 6.086 | 5.662 | 4.592–7.362 | 0.721 | 0.741 | 3.66 | 0 |

### Rust to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 7.450 | 6.932 | 5.176–8.152 | 0.587 | 0.605 | 3.18 | 0 |

### Rust to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | +22.4% | 12/15 | 19.46 → 19.34 | 3.26 → 2.86 | 0.15 → 0.14 | 2.90 → 2.84 | 12.05 → 7.91 |

### Rust to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 34 | 39.44 → 37.31 | 6.30 → 3.44 |

### Rust to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 4.00 → 3.00 | 14.95 → 14.64 | 4.82 → 4.65 | 19.28 → 19.12 | 22.02 → 21.87 |

## Reproduce on AlmaLinux

The guest used AlmaLinux 10.3 with four vCPUs, XFS on the root logical
volume under /var/tmp, FIPS mode enabled, SELinux enforcing and the
guest account in unconfined_t. This is a performance test outside the
dedicated BPNode domain. It does not certify cryptographic providers.
Each file was 512 KiB, encrypted as 128 records of 4096 bytes plus EOF,
with 1024-byte LTP segment data, signed persistent custody and
one-second retransmission timers. Every transfer checked the bytes
and source drain. There were 192 main transfers, 30 pilot transfers
and 18 diagnostic transfers, followed by 30 direct worker transfers.

Use a clean recursive integration checkout, CMake 3.31.8, Rust 1.100.1,
Python 3.12, C build tools, OpenSSL, SQLite, Jansson, QCBOR and M*LIB.
Provide QCBOR with lib and include under the same prefix (on a lib64
installation use an isolated prefix with lib pointing to lib64).
Set MLIB to the folder containing m-core.h. Provide JANSSON_HEADER
and JANSSON_LIB for a private installation. Use a Rust checkout at
8b588d6315bae7ec7d18e9dfe789cbc6d82d3264 for this comparison. The
benchmark needs loopback ports and unprivileged user and IPC namespaces.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/ltp-xfs.XXXXXXXX)
unset METER_LATE_CCS METER_SINK_SYNCS METER_SYNC_TRACE CCS_TRACE BPLIB_ORBIT_PROBE
for version in base overlap qual; do
    root="$lab/$version-export"
    mkdir "$root" "$lab/$version"
    tar --exclude=.git --exclude=BSL/build --exclude=BSL/testroot -cf - \
        BSL bpnode bplib cfs-bundle cfs-buildconfig demo integration scripts | tar -xf - -C "$root"
    if [[ $version != qual ]]; then
        git -C bpnode archive 5b420a13370e58ddd0a828d554a05a38e448c6bd | tar -xf - -C "$root/bpnode"
    fi
    enable=1
    if [[ $version == base ]]; then enable=0; fi
    OUT="$lab/$version" LTP_DIRECT=1 LTP_OVERLAP_SYNC="$enable" bash "$root/scripts/build_secure.sh"
done
export LD_LIBRARY_PATH="$QCBOR/lib"
python3 scripts/compare_ltp.py --port 21300 --previous "$lab/base" --build "$lab/overlap" --rust-to-c
for series in main check confirm; do
    for v in base qual; do
        mkdir "$lab/$series-$v"
        for f in native src rust rust.commit rust-host rust-wide meter.so; do
            ln -s "$lab/$v/$f" "$lab/$series-$v/$f"
        done
    done
done
for item in 'main 22200 --rust-to-c' 'main 21400' 'main 23000 --c-to-c' \
            'check 26500' 'confirm 27600 --c-to-c' 'confirm 31100 --rust-to-c'; do
    set -- $item
    python3 scripts/compare_ltp.py --previous "$lab/$1-base" --build "$lab/$1-qual" --port "$2" ${3:-}
done
python3 scripts/ltp_syncs.py "$lab/sync.csv" --mixed --two-workers --port 32600 \
    --original "$lab/base" --prior "$lab/overlap" --updated "$lab/qual"
for v in overlap qual; do
    mkdir "$lab/$v-worker"
    for f in native src rust rust.commit rust-host rust-wide meter.so; do
        ln -s "$lab/$v/$f" "$lab/$v-worker/$f"
    done
done
python3 scripts/compare_ltp.py --port 25500 --previous "$lab/overlap-worker" --build "$lab/qual-worker" --rust-to-c
python3 scripts/test_compare_ltp.py
```

The recorded run reused the same Rust host binaries from base.
The commands rebuild them and the paired driver checks equality.
The pilot and main series used separate directories. In the recorded
run the pilot preceded compilation of the staged worker. The settings
check now distinguishes otherwise identical source trees using both
CMakeCache.txt and the actual BPNode compile flags.
