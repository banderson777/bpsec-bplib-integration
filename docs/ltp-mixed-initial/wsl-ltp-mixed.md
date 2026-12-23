# Rust-to-C experiment with one thread per record

This [BPNode prototype](https://github.com/banderson777/bp/commit/fe0a5f2ebb0293dbeff788cc6ae1a93183d567ad)
used a duplicate output descriptor and created and joined a thread on
each new single-part LTP delivery. Across 36 Rust-to-C pairs, median
throughput fell **12.1%**. Receiver CPU rose from 69.86 to 89.52 ms
per file. The slowest updated file took 4.46 s to drain. All samples
are included. C-to-C median throughput rose only 0.7% while receiver
CPU also increased. This approach was superseded.

The extra traces show substantial overlap in both runs. Directory sync
time also increased. The apparent improvement in these short trace runs
did not carry over to the uninstrumented receiver timings. This is why
we measured the reusable worker independently against the same baseline.

See [the final comparison](../wsl-ltp-mixed.md) for methods, field
definitions and reproduction steps. To replay this experiment, replace
the qual BPNode revision with fe0a5f2ebb0293dbeff788cc6ae1a93183d567ad
and use integration/ from bee7438 for qual as well. Set overlap=0 for
all three builds since the prototype predates the switch. Use a fresh lab
directory. Run the CSV checks from this integration checkout.

As in the final report, the paired receiver table gives medians of
within-round differences. Sync shorter counts rounds with lower receiver
sync wall time. The profile columns before Mbit/s are milliseconds.

## Paired results

| Sender | Receiver | Pairs | CCS to drain ms | Faster drains | Data to drain ms | File Mbit/s | Faster files | Aggregate Mbit/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 36 | 3.10 → 3.29 | 14 | 19.29 → 19.79 | 5.601 → 5.638 | 23 | 5.437 → 5.491 |
| C | Rust CPU | 6 | 2.86 → 3.09 | 3 | 4.87 → 4.86 | 5.967 → 6.829 | 4 | 6.012 → 6.767 |
| C | Rust CPU enlarged reply queue | 6 | 2.88 → 2.30 | 5 | 4.93 → 4.51 | 6.264 → 6.263 | 4 | 6.529 → 6.286 |
| Rust CPU | C | 36 | 3.32 → 3.49 | 17 | 20.22 → 20.30 | 5.804 → 5.102 | 11 | 5.162 → 3.832 |
| Rust CPU | Rust CPU | 6 | 3.32 → 2.85 | 5 | 9.07 → 6.90 | 5.575 → 5.884 | 4 | 4.913 → 6.180 |
| Rust CPU | Rust CPU enlarged reply queue | 6 | 2.96 → 3.24 | 2 | 14.16 → 12.31 | 6.555 → 5.944 | 3 | 6.534 → 6.371 |

| Sender | Receiver | Sender ms | Sender % | Receiver ms | Receiver % | Drain p95 ms | Drain max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 102.06 → 101.01 | 13.90 → 14.18 | 71.85 → 80.18 | 9.56 → 11.11 | 4.86 → 5.18 | 5.30 → 5.41 |
| C | Rust CPU | 117.29 → 116.65 | 16.40 → 19.51 | 74.81 → 72.72 | 10.69 → 11.60 | 3.60 → 3.35 | 3.60 → 3.35 |
| C | Rust CPU enlarged reply queue | 117.18 → 125.93 | 17.53 → 17.81 | 75.47 → 76.84 | 11.43 → 11.09 | 3.34 → 3.24 | 3.34 → 3.24 |
| Rust CPU | C | 72.63 → 80.11 | 10.42 → 10.17 | 69.86 → 89.52 | 10.00 → 11.17 | 6.45 → 8.75 | 6.76 → 8.79 |
| Rust CPU | Rust CPU | 94.86 → 93.87 | 12.56 → 13.14 | 59.71 → 60.08 | 7.82 → 8.58 | 3.82 → 3.52 | 3.82 → 3.52 |
| Rust CPU | Rust CPU enlarged reply queue | 99.90 → 94.42 | 16.24 → 13.40 | 61.26 → 60.77 | 9.76 → 8.48 | 3.69 → 3.56 | 3.69 → 3.56 |

## Paired receiver traces

| Change | Pairs | Sync wall Δ ms | Other time to last data Δ ms | Last data Δ ms | Sync shorter | Faster files | Paired rate change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| original → prior | 12 | -110.39 | -2.93 | -111.17 | 9 | 8 | +14.7% |
| prior → updated | 12 | -59.23 | +7.81 | -50.54 | 9 | 9 | +7.4% |

## Receiver profile A

[Trace totals](wsl-ltp-mixed-sync-a.csv)

| C build | Files | Directories | Overlap | Sync wall | Checkpoint to ACK | Last data | Response | Mbit/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| original | 396.689 | 185.365 | 0.000 | 587.269 | 648.630 | 745.117 | 17.026 | 5.466 |
| prior | 414.281 | 185.886 | 0.000 | 633.615 | 697.599 | 797.079 | 16.465 | 5.133 |
| updated | 384.746 | 373.905 | 189.806 | 568.869 | 643.411 | 746.539 | 16.983 | 5.478 |

## Receiver profile B

[Trace totals](wsl-ltp-mixed-sync-b.csv)

| C build | Files | Directories | Overlap | Sync wall | Checkpoint to ACK | Last data | Response | Mbit/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| original | 607.120 | 190.025 | 0.000 | 804.854 | 873.769 | 969.110 | 17.273 | 4.240 |
| prior | 384.481 | 184.983 | 0.000 | 588.427 | 665.506 | 770.429 | 16.533 | 5.325 |
| updated | 368.162 | 350.973 | 182.333 | 536.802 | 601.868 | 692.522 | 16.643 | 5.866 |

## Full matrix

[Prior CSV](wsl-ltp-mixed-prior.csv) · [Updated CSV](wsl-ltp-mixed.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.259 | 4.863 | 4.649–5.623 | 0.844 | 0.862 | 4.27 | 0 |
| C | Rust CPU | 6.486 | 6.035 | 4.628–6.527 | 0.675 | 0.695 | 3.62 | 0 |
| Rust CPU | C | 6.177 | 5.663 | 5.070–5.821 | 0.735 | 0.741 | 2.65 | 0 |
| Rust CPU | Rust CPU | 5.989 | 5.523 | 5.471–5.626 | 0.752 | 0.759 | 3.51 | 0 |
| Rust CPU enlarged reply queue | C | 6.418 | 5.885 | 5.785–7.258 | 0.708 | 0.713 | 2.94 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.792 | 7.186 | 6.997–7.689 | 0.572 | 0.584 | 3.41 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.106 | 5.647 | 4.933–6.139 | 0.719 | 0.743 | 4.17 | 0 |
| C | Rust CPU | 5.276 | 4.908 | 4.134–4.943 | 0.835 | 0.855 | 4.24 | 0 |
| Rust CPU | C | 8.520 | 7.812 | 5.848–8.156 | 0.532 | 0.537 | 2.68 | 0 |
| Rust CPU | Rust CPU | 5.917 | 5.456 | 5.394–5.751 | 0.761 | 0.769 | 3.45 | 0 |
| Rust CPU enlarged reply queue | C | 7.753 | 7.108 | 6.108–7.309 | 0.585 | 0.590 | 3.08 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 6.508 | 6.002 | 5.710–7.561 | 0.689 | 0.699 | 3.42 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +16.1% | 3/3 | 38.85 → 28.26 | 3.49 → 3.42 | 0.71 → 0.70 | 2.42 → 2.23 | 64.88 → 29.92 |
| C | Rust CPU | -18.7% | 1/3 | 22.02 → 13.31 | 3.36 → 3.66 | 0.11 → 0.11 | 2.89 → 3.18 | 8.46 → 13.43 |
| Rust CPU | C | +37.9% | 3/3 | 29.54 → 30.40 | 1.88 → 1.86 | 0.72 → 0.75 | 9.97 → 8.07 | 126.49 → 21.48 |
| Rust CPU | Rust CPU | -1.2% | 1/3 | 14.93 → 13.15 | 3.09 → 2.87 | 0.10 → 0.10 | 7.13 → 7.11 | 35.31 → 34.86 |
| Rust CPU enlarged reply queue | C | +20.8% | 3/3 | 25.74 → 25.50 | 2.05 → 1.98 | 0.76 → 0.80 | 10.42 → 7.04 | 61.94 → 32.07 |
| Rust CPU enlarged reply queue | Rust CPU | -16.5% | 1/3 | 6.14 → 11.93 | 3.10 → 3.10 | 0.11 → 0.10 | 6.65 → 6.21 | 11.33 → 28.98 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 130 → 129 | 76.10 → 70.17 | 1.53 → 1.42 |
| C | Rust CPU | 18 → 18 | 34 → 33 | 34.37 → 39.09 | 2.10 → 7.58 |
| Rust CPU | C | 127 → 126 | 128 → 127 | 112.14 → 81.07 | 1.12 → 1.10 |
| Rust CPU | Rust CPU | 23 → 24 | 27 → 30 | 50.83 → 41.71 | 9.33 → 3.74 |
| Rust CPU enlarged reply queue | C | 127 → 127 | 128 → 129 | 86.30 → 86.55 | 1.03 → 0.00 |
| Rust CPU enlarged reply queue | Rust CPU | 20 → 22 | 21 → 25 | 25.28 → 39.78 | 1.93 → 6.14 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 7.00 → 5.00 | 16.44 → 16.88 | 2.41 → 3.20 | 19.52 → 19.38 | 20.38 → 24.13 |
| C | Rust CPU | 3.00 → 4.00 | 16.91 → 16.52 | 2.80 → 2.80 | 19.71 → 19.31 | 21.51 → 19.77 |
| Rust CPU | C | 129.00 → 129.00 | 1.83 → 1.74 | 2.93 → 3.07 | 4.98 → 4.91 | 5.31 → 5.19 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 5.20 → 3.77 | 3.39 → 2.72 | 8.59 → 6.83 | 14.37 → 7.28 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.63 → 2.57 | 2.68 → 2.20 | 4.92 → 4.77 | 4.94 → 4.89 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 10.79 → 6.80 | 2.76 → 3.23 | 13.96 → 10.04 | 26.29 → 15.91 |

## Rust to C

[Prior CSV](wsl-ltp-mixed-focus-prior.csv) · [Updated CSV](wsl-ltp-mixed-focus.csv)

### Rust to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 6.366 | 5.924 | 5.310–6.787 | 0.690 | 0.708 | 3.75 | 0 |

### Rust to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 6.022 | 5.603 | 4.613–6.760 | 0.727 | 0.749 | 3.93 | 0 |

### Rust to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | -5.4% | 4/15 | 12.95 → 14.12 | 3.45 → 3.49 | 0.11 → 0.11 | 2.92 → 2.91 | 5.70 → 7.64 |

### Rust to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 37.10 → 36.98 | 2.48 → 4.18 |

### Rust to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.00 → 3.00 | 16.38 → 16.23 | 3.22 → 3.28 | 20.20 → 19.83 | 21.83 → 22.89 |

## C to C

[Prior CSV](wsl-ltp-mixed-cc-prior.csv) · [Updated CSV](wsl-ltp-mixed-cc.csv)

### C to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.726 | 5.296 | 4.380–6.452 | 0.773 | 0.792 | 4.13 | 0 |

### C to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.344 | 5.868 | 4.383–6.578 | 0.695 | 0.715 | 3.97 | 0 |

### C to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +10.8% | 10/15 | 29.87 → 29.09 | 3.40 → 3.26 | 0.68 → 0.69 | 3.34 → 3.31 | 20.96 → 20.38 |

### C to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 73.14 → 70.21 | 1.21 → 1.14 |

### C to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.00 → 4.00 | 16.46 → 16.50 | 3.18 → 3.31 | 19.36 → 20.06 | 21.09 → 23.61 |

## Repeat matrix

[Prior CSV](wsl-ltp-mixed-check-prior.csv) · [Updated CSV](wsl-ltp-mixed-check.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.427 | 5.944 | 5.232–6.086 | 0.688 | 0.706 | 4.09 | 0 |
| C | Rust CPU | 5.602 | 5.212 | 4.733–6.989 | 0.785 | 0.805 | 3.48 | 0 |
| Rust CPU | C | 6.787 | 6.223 | 6.114–7.811 | 0.670 | 0.674 | 2.66 | 0 |
| Rust CPU | Rust CPU | 6.424 | 5.924 | 2.643–7.543 | 0.697 | 0.708 | 3.54 | 0 |
| Rust CPU enlarged reply queue | C | 6.844 | 6.275 | 6.253–8.393 | 0.663 | 0.668 | 2.57 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 6.486 | 5.981 | 5.702–6.113 | 0.693 | 0.701 | 3.20 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.678 | 6.177 | 4.755–6.428 | 0.660 | 0.679 | 3.90 | 0 |
| C | Rust CPU | 5.663 | 5.268 | 4.980–5.418 | 0.777 | 0.796 | 3.93 | 0 |
| Rust CPU | C | 6.784 | 6.219 | 5.888–7.438 | 0.670 | 0.674 | 2.72 | 0 |
| Rust CPU | Rust CPU | 8.183 | 7.546 | 6.018–7.719 | 0.541 | 0.556 | 3.38 | 0 |
| Rust CPU enlarged reply queue | C | 6.795 | 6.230 | 5.156–6.296 | 0.669 | 0.673 | 2.61 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 6.383 | 5.886 | 5.723–8.117 | 0.696 | 0.713 | 3.08 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +3.9% | 2/3 | 37.47 → 29.66 | 3.40 → 3.17 | 0.66 → 0.68 | 2.76 → 1.85 | 20.66 → 12.80 |
| C | Rust CPU | +1.1% | 2/3 | 11.94 → 14.61 | 3.25 → 3.30 | 0.10 → 0.11 | 2.62 → 3.41 | 11.76 → 16.19 |
| Rust CPU | C | -0.1% | 1/3 | 33.57 → 30.17 | 1.85 → 1.89 | 0.71 → 0.71 | 9.94 → 5.82 | 48.37 → 36.61 |
| Rust CPU | Rust CPU | +27.4% | 3/3 | — | — | — | — | — |
| Rust CPU enlarged reply queue | C | -0.7% | 1/3 | 13.46 → 35.25 | 1.83 → 1.84 | 0.69 → 0.69 | 6.98 → 9.68 | 34.66 → 96.67 |
| Rust CPU enlarged reply queue | Rust CPU | -1.6% | 2/3 | 14.47 → 8.87 | 2.82 → 2.84 | 0.10 → 0.09 | 7.69 → 6.24 | 32.02 → 37.14 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 130 → 129 | 68.96 → 67.14 | 1.26 → 1.06 |
| C | Rust CPU | 17 → 18 | 35 → 34 | 39.03 → 46.27 | 6.19 → 8.62 |
| Rust CPU | C | 127 → 127 | 128 → 127 | 92.63 → 88.66 | 3.01 → 1.38 |
| Rust CPU | Rust CPU | — | — | — | — |
| Rust CPU enlarged reply queue | C | 127 → 127 | 128 → 127 | 70.98 → 86.10 | 1.54 → 1.52 |
| Rust CPU enlarged reply queue | Rust CPU | 22 → 20 | 25 → 24 | 46.94 → 37.41 | 3.30 → 3.95 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 4.00 | 16.33 → 16.16 | 2.76 → 4.67 | 19.03 → 18.78 | 19.11 → 21.57 |
| C | Rust CPU | 3.00 → 4.00 | 16.09 → 16.41 | 3.82 → 2.99 | 19.74 → 19.03 | 20.12 → 22.67 |
| Rust CPU | C | 129.00 → 129.00 | 1.70 → 1.96 | 2.62 → 3.12 | 4.32 → 4.74 | 5.11 → 5.93 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 6.30 → 3.44 | 3.24 → 2.99 | 9.55 → 6.97 | 10.76 → 14.44 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 2.12 → 2.14 | 3.07 → 2.30 | 5.19 → 4.49 | 5.92 → 4.52 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 10.91 → 11.02 | 3.46 → 3.51 | 14.36 → 14.58 | 21.94 → 16.88 |

## C to C confirmation

[Prior CSV](wsl-ltp-mixed-confirm-prior.csv) · [Updated CSV](wsl-ltp-mixed-confirm.csv)

### C to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.148 | 5.686 | 4.101–6.569 | 0.720 | 0.738 | 4.14 | 0 |

### C to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.074 | 5.618 | 3.443–6.673 | 0.727 | 0.747 | 4.15 | 0 |

### C to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -1.2% | 8/15 | 28.64 → 30.05 | 3.39 → 3.42 | 0.70 → 0.73 | 3.37 → 3.38 | 24.06 → 15.92 |

### C to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 67.88 → 72.09 | 1.16 → 1.57 |

### C to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 5.00 | 16.38 → 16.49 | 3.13 → 3.28 | 19.43 → 19.64 | 22.35 → 22.90 |

## Rust to C confirmation

[Prior CSV](wsl-ltp-mixed-focus-confirm-prior.csv) · [Updated CSV](wsl-ltp-mixed-focus-confirm.csv)

### Rust to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.607 | 5.217 | 2.707–6.644 | 0.779 | 0.804 | 5.51 | 0 |

### Rust to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.927 | 3.653 | 0.940–6.670 | 1.124 | 1.148 | 6.14 | 0 |

### Rust to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | -30.0% | 4/15 | 12.92 → 14.77 | 5.06 → 5.71 | 0.21 → 0.25 | 4.17 → 5.63 | 10.15 → 13.34 |

### Rust to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 49.13 → 63.34 | 7.05 → 5.90 |

### Rust to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 4.00 → 5.00 | 18.42 → 19.01 | 3.43 → 3.67 | 22.39 → 22.73 | 32.15 → 71.90 |
