# Initial maintenance and CPU changes

This is the intermediate run for the [C custody tail investigation](../wsl-ltp-tail.md).
It compares the original build with BPNode [e773ef0](https://github.com/banderson777/bp/commit/e773ef08af6f8bbc89fccaeb2dc548174c2b49a5),
BPLib [1dc6597](https://github.com/banderson777/bplib/commit/1dc659787f2b4eb36c824e43d3bf370df3cc26dc)
and the updated integration adapter. This build includes the directed
maintenance wake, notification, compaction, prepared statement and
reassembly changes. It still ends the receive cycle after a burst even
when the reply budget has time left.

The initial 36 C-to-C pairs cut median combined endpoint CPU time
from 204.65 to 188.10 ms per file. Two slow drains increased p95
from 5.930 to 14.721 ms. In [focused file 4](wsl-ltp-tail-cc.csv)
and [confirmation file 1](wsl-ltp-tail-confirm.csv), the LTP reports
came 5.466 and 6.295 ms after the final CCS. Total drain took 15.182
and 14.721 ms. The delays extend past the transport response in both
cases. Those two runs account for the high p95 despite fewer drains
over 5 ms. Their CPU profiles differ. Sender utilization reached
22.74% in the first and only 12.10% in the second.

In the additional 30 pairs p95 fell to 5.889 ms from 6.957 ms.
Across all 66 pairs p95 fell 9.7% and the maximum rose from 10.08
to 15.18 ms. This sensitivity to a small number of observations
motivated keeping each cohort visible. The second comparison on
the main page tests the receive-loop change against a fresh baseline.
The two comparisons are never pooled.

The [main report](../wsl-ltp-tail.md) defines the measurements, timing
order and verification checks. Follow its reproduction instructions in
a separate lab directory with the updated BPNode revision overridden
to the intermediate commit above.

## Paired results

| Sender | Receiver | Pairs | CCS to drain ms | Faster drains | Data to drain ms | File Mbit/s | Faster files | Aggregate Mbit/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 66 | 3.11 → 2.79 | 32 | 20.31 → 19.69 | 5.087 → 5.187 | 39 | 5.062 → 5.125 |
| C | Rust CPU | 6 | 3.26 → 3.08 | 3 | 5.18 → 4.91 | 6.789 → 6.883 | 2 | 6.724 → 6.598 |
| C | Rust CPU enlarged reply queue | 6 | 2.78 → 2.62 | 3 | 4.43 → 4.78 | 6.844 → 5.674 | 2 | 6.730 → 5.760 |
| Rust CPU | C | 21 | 3.69 → 3.16 | 11 | 20.63 → 19.72 | 5.960 → 6.039 | 9 | 5.789 → 5.897 |
| Rust CPU | Rust CPU | 6 | 3.09 → 2.60 | 4 | 10.92 → 9.19 | 6.513 → 6.650 | 4 | 5.859 → 5.927 |
| Rust CPU | Rust CPU enlarged reply queue | 6 | 3.40 → 2.83 | 4 | 11.88 → 8.94 | 5.417 → 5.812 | 5 | 4.623 → 5.840 |

| Sender | Receiver | Sender ms | Sender % | Receiver ms | Receiver % | Drain p95 ms | Drain max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 112.00 → 107.30 | 14.02 → 13.35 | 83.44 → 77.90 | 10.31 → 9.65 | 6.52 → 5.89 | 10.08 → 15.18 |
| C | Rust CPU | 127.68 → 119.03 | 21.37 → 19.59 | 75.35 → 74.54 | 12.18 → 11.62 | 3.62 → 4.46 | 3.62 → 4.46 |
| C | Rust CPU enlarged reply queue | 127.61 → 118.42 | 21.69 → 16.95 | 78.72 → 71.95 | 13.19 → 10.54 | 3.44 → 3.71 | 3.44 → 3.71 |
| Rust CPU | C | 77.76 → 82.01 | 12.04 → 12.02 | 77.56 → 77.99 | 11.62 → 11.06 | 6.14 → 4.79 | 7.47 → 6.07 |
| Rust CPU | Rust CPU | 109.21 → 106.66 | 16.47 → 16.69 | 64.33 → 63.10 | 9.90 → 9.74 | 4.01 → 3.39 | 4.01 → 3.39 |
| Rust CPU | Rust CPU enlarged reply queue | 110.12 → 107.79 | 14.19 → 15.98 | 68.77 → 68.80 | 8.61 → 10.15 | 5.48 → 3.69 | 5.48 → 3.69 |

| C to C | Build | Files | Report p95 ms | After report p95 ms | Drain p95 ms | Over 5 ms | CPU ms/file | Sender % | Receiver % |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Main | prior | 36 | 0.204 | 5.795 | 5.930 | 5 | 204.65 | 14.51 | 10.77 |
| Main | updated | 36 | 5.466 | 8.426 | 14.721 | 2 | 188.10 | 13.76 | 9.78 |
| Extra | prior | 30 | 0.167 | 6.505 | 6.957 | 3 | 191.35 | 13.55 | 9.94 |
| Extra | updated | 30 | 0.177 | 5.748 | 5.889 | 2 | 179.68 | 13.28 | 9.41 |
| All | prior | 66 | 0.200 | 6.395 | 6.525 | 8 | 195.92 | 14.02 | 10.31 |
| All | updated | 66 | 0.209 | 5.748 | 5.889 | 4 | 186.62 | 13.35 | 9.65 |

## Ordinary custody traces

[Raw samples](wsl-ltp-tail-stages.csv)

| C build | To CT | Through commit | Reclaim and observe | Total | To report |
| --- | ---: | ---: | ---: | ---: | ---: |
| prior | 0.122 | 0.771 | 2.735 | 3.630 | 0.128 |
| updated | 0.124 | 0.960 | 1.896 | 3.193 | 0.136 |

## Delayed reply traces

[Raw samples](wsl-ltp-tail-late.csv)

| C build | To CT | Through commit | Reclaim and observe | Total | To report |
| --- | ---: | ---: | ---: | ---: | ---: |
| prior | 0.184 | 0.958 | 2.884 | 3.994 | 0.200 |
| updated | 0.163 | 1.115 | 2.956 | 4.693 | 0.172 |

## Receive worker scheduling

[Raw samples](wsl-ltp-tail-workers.csv)

| C build | Source RX ms | Source slices | Sink RX ms | Sink slices |
| --- | ---: | ---: | ---: | ---: |
| prior | 2.056 | 75.500 | 46.789 | 978.000 |
| updated | 2.072 | 75.000 | 49.526 | 980.500 |

## Full matrix

[Prior CSV](wsl-ltp-tail-prior.csv) · [Updated CSV](wsl-ltp-tail.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.024 | 5.573 | 5.530–5.863 | 0.731 | 0.753 | 4.80 | 0 |
| C | Rust CPU | 5.345 | 4.973 | 4.294–6.176 | 0.823 | 0.843 | 3.99 | 0 |
| Rust CPU | C | 7.493 | 6.870 | 5.499–7.723 | 0.605 | 0.611 | 2.96 | 0 |
| Rust CPU | Rust CPU | 7.188 | 6.629 | 4.347–7.287 | 0.618 | 0.633 | 3.58 | 0 |
| Rust CPU enlarged reply queue | C | 7.961 | 7.299 | 6.389–8.281 | 0.570 | 0.575 | 2.89 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 4.709 | 4.342 | 2.664–6.044 | 0.956 | 0.966 | 3.94 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.638 | 5.215 | 4.779–5.279 | 0.782 | 0.804 | 4.58 | 0 |
| C | Rust CPU | 5.256 | 4.890 | 3.857–5.393 | 0.838 | 0.858 | 4.66 | 0 |
| Rust CPU | C | 7.742 | 7.099 | 4.922–7.558 | 0.582 | 0.591 | 3.01 | 0 |
| Rust CPU | Rust CPU | 5.363 | 4.946 | 4.432–6.567 | 0.839 | 0.848 | 3.68 | 0 |
| Rust CPU enlarged reply queue | C | 5.363 | 4.917 | 4.604–5.793 | 0.849 | 0.853 | 3.33 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 6.135 | 5.658 | 4.846–7.288 | 0.734 | 0.741 | 3.99 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -6.4% | 0/3 | 5.11 → 26.74 | 3.82 → 3.73 | 0.87 → 0.79 | 3.39 → 3.23 | 7.96 → 12.81 |
| C | Rust CPU | -1.7% | 0/3 | 9.54 → 12.25 | 3.70 → 4.18 | 0.15 → 0.23 | 3.03 → 3.62 | 9.24 → 12.40 |
| Rust CPU | C | +3.3% | 1/3 | 25.57 → 11.80 | 2.03 → 2.13 | 0.80 → 0.79 | 7.12 → 7.31 | 29.90 → 32.42 |
| Rust CPU | Rust CPU | -25.4% | 1/3 | 11.39 → 12.22 | 3.17 → 3.13 | 0.11 → 0.13 | 7.32 → 7.90 | 11.15 → 33.84 |
| Rust CPU enlarged reply queue | C | -32.6% | 0/3 | 27.09 → 29.90 | 2.02 → 2.20 | 0.76 → 0.85 | 6.46 → 7.95 | 23.10 → 186.21 |
| Rust CPU enlarged reply queue | Rust CPU | +30.3% | 3/3 | 13.57 → 16.66 | 3.44 → 3.46 | 0.19 → 0.18 | 8.98 → 7.29 | 33.46 → 10.31 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 80.41 → 84.96 | 1.32 → 1.15 |
| C | Rust CPU | 17 → 17 | 33 → 33 | 36.90 → 41.07 | 6.06 → 5.83 |
| Rust CPU | C | 127 → 125 | 128 → 126 | 85.72 → 83.26 | 0.00 → 0.00 |
| Rust CPU | Rust CPU | 21 → 22 | 28 → 25 | 33.03 → 39.46 | 4.12 → 6.89 |
| Rust CPU enlarged reply queue | C | 126 → 127 | 127 → 128 | 81.51 → 120.60 | 0.45 → 2.05 |
| Rust CPU enlarged reply queue | Rust CPU | 23 → 24 | 29 → 28 | 43.18 → 42.50 | 1.98 → 2.50 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.00 → 4.00 | 17.23 → 17.24 | 4.36 → 2.87 | 21.68 → 20.60 | 21.78 → 22.17 |
| C | Rust CPU | 4.00 → 4.00 | 17.07 → 16.48 | 3.88 → 3.55 | 20.95 → 19.89 | 29.58 → 23.60 |
| Rust CPU | C | 129.00 → 129.00 | 2.38 → 2.39 | 3.57 → 2.36 | 5.72 → 4.75 | 6.55 → 8.90 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 6.44 → 2.45 | 3.86 → 2.71 | 10.30 → 5.16 | 14.79 → 9.37 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.57 → 3.20 | 2.88 → 3.23 | 4.59 → 6.91 | 5.01 → 7.70 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 15.46 → 6.34 | 3.70 → 3.07 | 18.45 → 9.41 | 74.02 → 14.82 |

## Rust to C

[Prior CSV](wsl-ltp-tail-focus-prior.csv) · [Updated CSV](wsl-ltp-tail-focus.csv)

### Rust to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 6.645 | 6.183 | 4.896–6.947 | 0.658 | 0.678 | 4.02 | 0 |

### Rust to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 6.571 | 6.114 | 5.388–6.846 | 0.659 | 0.686 | 4.04 | 0 |

### Rust to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | -1.1% | 6/15 | 6.43 → 6.79 | 3.70 → 3.70 | 0.14 → 0.14 | 3.16 → 3.22 | 6.29 → 6.25 |

### Rust to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 36.73 → 37.09 | 2.89 → 2.76 |

### Rust to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.00 → 3.00 | 16.86 → 16.76 | 2.86 → 3.00 | 20.49 → 19.72 | 25.67 → 26.52 |

## C to C

[Prior CSV](wsl-ltp-tail-cc-prior.csv) · [Updated CSV](wsl-ltp-tail-cc.csv)

### C to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.696 | 5.268 | 3.764–6.132 | 0.774 | 0.796 | 4.53 | 0 |

### C to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.344 | 4.943 | 3.974–6.260 | 0.829 | 0.849 | 4.42 | 0 |

### C to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -6.2% | 9/15 | 27.61 → 14.01 | 3.76 → 3.59 | 0.78 → 0.79 | 3.11 → 3.42 | 14.64 → 19.66 |

### C to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 130 → 129 | 79.41 → 77.90 | 1.39 → 1.16 |

### C to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 5.00 | 16.90 → 16.92 | 2.93 → 2.87 | 20.58 → 19.91 | 28.22 → 35.26 |

## Repeat matrix

[Prior CSV](wsl-ltp-tail-check-prior.csv) · [Updated CSV](wsl-ltp-tail-check.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.667 | 6.166 | 5.591–6.253 | 0.670 | 0.680 | 4.28 | 0 |
| C | Rust CPU | 5.981 | 5.564 | 5.076–6.683 | 0.733 | 0.754 | 3.81 | 0 |
| Rust CPU | C | 7.316 | 6.708 | 6.277–7.870 | 0.620 | 0.625 | 2.63 | 0 |
| Rust CPU | Rust CPU | 6.937 | 6.397 | 4.967–6.740 | 0.648 | 0.656 | 3.39 | 0 |
| Rust CPU enlarged reply queue | C | 6.759 | 6.197 | 5.387–7.681 | 0.673 | 0.677 | 3.04 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 6.129 | 5.653 | 5.182–6.371 | 0.732 | 0.742 | 3.39 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.423 | 5.941 | 5.564–6.329 | 0.687 | 0.706 | 4.12 | 0 |
| C | Rust CPU | 6.383 | 5.939 | 5.803–6.764 | 0.684 | 0.706 | 3.53 | 0 |
| Rust CPU | C | 7.272 | 6.667 | 6.437–7.835 | 0.624 | 0.629 | 2.71 | 0 |
| Rust CPU | Rust CPU | 7.467 | 6.886 | 6.733–7.216 | 0.592 | 0.609 | 3.48 | 0 |
| Rust CPU enlarged reply queue | C | 7.446 | 6.826 | 5.555–8.198 | 0.609 | 0.614 | 2.74 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 6.470 | 5.967 | 5.406–6.471 | 0.686 | 0.703 | 3.47 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -3.7% | 1/3 | 30.28 → 28.17 | 3.51 → 3.40 | 0.72 → 0.69 | 3.52 → 3.75 | 9.48 → 17.65 |
| C | Rust CPU | +6.7% | 3/3 | 14.36 → 12.88 | 3.52 → 3.31 | 0.12 → 0.11 | 2.89 → 2.74 | 11.78 → 6.85 |
| Rust CPU | C | -0.6% | 1/3 | 31.73 → 29.08 | 1.86 → 1.87 | 0.72 → 0.75 | 6.10 → 8.38 | 75.96 → 51.33 |
| Rust CPU | Rust CPU | +7.7% | 3/3 | 13.11 → 6.97 | 2.95 → 3.05 | 0.12 → 0.11 | 7.87 → 6.00 | 34.31 → 12.83 |
| Rust CPU enlarged reply queue | C | +10.2% | 2/3 | 29.94 → 29.89 | 2.14 → 1.96 | 0.77 → 0.71 | 8.29 → 8.79 | 34.87 → 52.49 |
| Rust CPU enlarged reply queue | Rust CPU | +5.6% | 2/3 | 11.94 → 14.28 | 3.09 → 3.13 | 0.10 → 0.11 | 6.94 → 7.77 | 28.67 → 33.93 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 130 | 66.73 → 66.76 | 1.10 → 1.27 |
| C | Rust CPU | 17 → 17 | 33 → 34 | 38.04 → 32.30 | 4.75 → 2.91 |
| Rust CPU | C | 127 → 127 | 128 → 128 | 77.75 → 81.47 | 1.29 → 1.51 |
| Rust CPU | Rust CPU | 22 → 21 | 25 → 28 | 37.68 → 34.59 | 2.40 → 3.46 |
| Rust CPU enlarged reply queue | C | 127 → 127 | 128 → 127 | 94.47 → 90.87 | 2.00 → 1.11 |
| Rust CPU enlarged reply queue | Rust CPU | 21 → 21 | 24 → 24 | 42.84 → 41.72 | 2.66 → 3.77 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.00 → 4.00 | 16.35 → 16.65 | 4.27 → 2.34 | 18.44 → 18.99 | 21.55 → 21.84 |
| C | Rust CPU | 4.00 → 3.00 | 16.61 → 16.55 | 3.85 → 2.73 | 20.63 → 19.27 | 20.69 → 22.41 |
| Rust CPU | C | 129.00 → 129.00 | 1.69 → 1.79 | 2.96 → 3.22 | 4.65 → 5.01 | 5.63 → 5.18 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 8.68 → 13.35 | 2.85 → 2.49 | 11.53 → 16.74 | 12.26 → 20.98 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.65 → 2.22 | 2.62 → 2.21 | 4.28 → 4.43 | 4.77 → 5.09 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 6.67 → 5.97 | 3.26 → 2.50 | 10.21 → 8.46 | 13.55 → 17.16 |

## C to C confirmation

[Prior CSV](wsl-ltp-tail-confirm-prior.csv) · [Updated CSV](wsl-ltp-tail-confirm.csv)

### C to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.167 | 4.778 | 3.993–6.182 | 0.858 | 0.878 | 4.27 | 0 |

### C to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.003 | 5.552 | 4.210–6.301 | 0.735 | 0.755 | 4.25 | 0 |

### C to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +16.2% | 11/15 | 31.10 → 29.60 | 3.51 → 3.53 | 0.72 → 0.72 | 4.77 → 2.67 | 19.22 → 12.95 |

### C to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 130 | 77.20 → 72.70 | 2.53 → 1.11 |

### C to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.00 → 4.00 | 16.97 → 16.45 | 2.93 → 2.68 | 20.28 → 19.85 | 24.47 → 31.66 |

## C to C repeat

[Prior CSV](wsl-ltp-tail-repeat-prior.csv) · [Updated CSV](wsl-ltp-tail-repeat.csv)

### C to C repeat, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.516 | 5.102 | 4.543–6.330 | 0.803 | 0.822 | 4.19 | 0 |

### C to C repeat, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.523 | 5.108 | 3.883–6.157 | 0.802 | 0.821 | 4.18 | 0 |

### C to C repeat, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +0.1% | 8/15 | 29.80 → 29.30 | 3.46 → 3.47 | 0.70 → 0.70 | 3.96 → 3.36 | 20.06 → 20.40 |

### C to C repeat, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 74.36 → 72.40 | 1.29 → 1.41 |

### C to C repeat, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.00 → 5.00 | 16.60 → 16.57 | 3.04 → 2.64 | 19.67 → 19.24 | 23.32 → 25.50 |

## C to C final

[Prior CSV](wsl-ltp-tail-last-prior.csv) · [Updated CSV](wsl-ltp-tail-last.csv)

### C to C final, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.225 | 4.832 | 4.089–5.861 | 0.850 | 0.868 | 4.21 | 0 |

### C to C final, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.579 | 5.160 | 4.095–6.115 | 0.795 | 0.813 | 4.34 | 0 |

### C to C final, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +6.8% | 10/15 | 26.15 → 28.45 | 3.45 → 3.64 | 0.70 → 0.74 | 3.70 → 3.83 | 31.90 → 23.71 |

### C to C final, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 130 → 129 | 78.51 → 75.94 | 2.55 → 1.29 |

### C to C final, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 7.00 → 5.00 | 16.69 → 16.78 | 3.21 → 2.53 | 20.00 → 19.63 | 26.38 → 23.07 |
