# LTP over UDP on WSL with socket readiness and CPU measurements

On Ubuntu WSL, **C to C delivered 5.661 Mbit/s** through source
custody drain, up 6.1% from 5.337 in 36 pairs. The median interval
from the final compressed custody signal (CCS) send to observed drain
fell 18.6%, from 3.91 to 3.18 ms. A controlled late reply showed
a larger improvement. The 62 ms observation from the
[previous comparison](wsl-ltp-drain.md) did not recur in either build.
The upper tail in the new C-to-C timing sample got worse.

## Paired results

Each arrow compares the prior build with the update. These are
medians except for counts, aggregate rates, nearest-rank p95 and
maxima. A faster drain ends sooner after the final CCS. A faster file
finishes sooner after release. Aggregate rate counts each file once
and divides by the sum of the measured durations.

| Sender | Receiver | Pairs | CCS to drain ms | Faster drains | Data to drain ms | File Mbit/s | Faster files | Aggregate Mbit/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 36 | 3.91 → 3.18 | 24 | 23.27 → 20.09 | 5.337 → 5.661 | 27 | 4.862 → 5.343 |
| C | Rust CPU | 6 | 3.36 → 3.07 | 5 | 5.25 → 5.15 | 7.151 → 7.043 | 4 | 6.751 → 6.443 |
| C | Rust CPU enlarged reply queue | 6 | 3.16 → 3.25 | 4 | 4.81 → 6.09 | 7.649 → 6.297 | 2 | 6.606 → 5.962 |
| Rust CPU | C | 21 | 4.75 → 3.62 | 15 | 24.15 → 20.92 | 5.029 → 5.628 | 16 | 4.786 → 5.378 |
| Rust CPU | Rust CPU | 6 | 3.55 → 2.95 | 4 | 14.26 → 14.86 | 5.523 → 7.583 | 5 | 4.980 → 7.308 |
| Rust CPU | Rust CPU enlarged reply queue | 6 | 3.77 → 3.31 | 3 | 7.57 → 10.03 | 7.066 → 7.088 | 3 | 6.958 → 6.717 |

| Sender | Receiver | Sender ms | Sender % | Receiver ms | Receiver % | Drain p95 ms | Drain max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 118.37 → 110.65 | 14.87 → 15.24 | 83.25 → 80.14 | 10.85 → 11.22 | 6.42 → 8.91 | 6.76 → 15.12 |
| C | Rust CPU | 129.32 → 141.80 | 21.72 → 22.40 | 76.49 → 88.39 | 11.95 → 12.97 | 4.64 → 3.93 | 4.64 → 3.93 |
| C | Rust CPU enlarged reply queue | 120.29 → 158.20 | 21.80 → 23.07 | 67.17 → 96.51 | 12.14 → 14.19 | 5.21 → 4.67 | 5.21 → 4.67 |
| Rust CPU | C | 76.93 → 77.67 | 8.93 → 10.36 | 83.37 → 79.19 | 9.98 → 10.97 | 7.28 → 4.80 | 7.48 → 5.13 |
| Rust CPU | Rust CPU | 116.28 → 99.68 | 17.34 → 17.35 | 78.96 → 54.75 | 10.58 → 9.86 | 3.91 → 3.35 | 3.91 → 3.35 |
| Rust CPU | Rust CPU enlarged reply queue | 97.85 → 100.61 | 16.82 → 17.17 | 58.16 → 57.22 | 9.85 → 9.96 | 6.36 → 5.24 | 6.36 → 5.24 |

**CPU cost and utilization measure different things.** Linux process
CPU clocks cover all threads of each live endpoint, sampled around
release and the first observed empty source store. Milliseconds are
CPU time per file. Percent is CPU time divided by elapsed time,
relative to one logical CPU. This excludes startup, the driver and
subsequent verification. It includes endpoint metering overhead.
The median combined C-to-C CPU cost per file fell from 199.01 to
190.66 ms. The file also finished sooner, so live utilization rose
0.37 percentage points at each end. Each median is computed separately.

**Compare like receivers.** With a C sink, the updated C and Rust CPU
senders were close at 5.661 and 5.628 Mbit/s. With the standard Rust
sink, the medians were 7.043 and 7.583 Mbit/s. C-to-Rust rates fell
in both queue configurations. The unchanged standard Rust-to-Rust
control varied by 37% between builds. Its slower set included one
[would-block trial](wsl-ltp-cpu-prior.csv) with 130 checkpoints and
one gap above 950 ms. All other timed transfers had 129 forward
checkpoints and zero such gaps. Retain that trial in the results.
Six pairs per Rust receiver configuration provide limited evidence
for a throughput ranking. The enlarged queue is a receiver control.

## Investigating the 62 ms observation

In [the seventh prior C-to-C file](wsl-ltp-drain-cc.csv), the final
CCS followed the last forward data send by 35.699 ms. Drain followed
the CCS by 62.265 ms. All 129 forward checkpoints were acknowledged
and there was no extra checkpoint. The file also had a 181.008 ms
gap between a report ACK and the next send. Measured syncs on that
thread accounted for 24.550 ms of the gap. The old trial lacked
per-stage timestamps. Its data send preceded actual LTP completion,
which starts the reply window. These records cannot prove a missed
window or attribute the entire delay to storage or scheduling.

The prior input loop woke every millisecond while expecting input.
A reply arriving after its 25 ms eligibility period could wait for
another scheduled receive cycle. Across 36 new C-to-C pairs, the
median interval from the last reverse checkpoint to the source LTP
report fell from 0.853 to 0.140 ms. This measures the response path
when counts match. A transport report alone never releases custody.

Two observations drive the updated p95 and maximum. In
[repeat matrix row 16](wsl-ltp-cpu-check.csv), the report came
7.079 ms into a 15.119 ms drain. In [focused row 7](wsl-ltp-cpu-cc.csv)
it came 0.252 ms into an 8.913 ms drain. Both include time after the
transport responded. Only diagnostic runs separate commit from cleanup.
The updated p95 of 8.91 ms is the second largest of 36 observations.
The new wait removes a source of delay without guaranteeing a deadline.

## What changed

* BPNode [97f36c5](https://github.com/banderson777/bp/commit/97f36c5f0aecf1b081f3f1c6ce929a6ab0ac7384)
  waits for LTP input outside the contact lock. Successful sends with
  custody retransmission configured for 1–1000 ms qualify for 75 ms
  by default. Each invocation can spend up to 25 ms on reply waits.
  New sends cannot refill that budget. After receiving a block the
  default burst wait is 12 ms. An early wake costs at least one unit.
  TCPCL retains its previous scheduling.
* Rebuild BPNode and the Linux adapter together. `BP_LtpWatch` returns
  a duplicate of a level-triggered epoll descriptor. Closing the
  induct can release the UDP port while a worker waits. The worker
  checks generation and pause state on return. Pending report or
  expiry deadlines shorten the wait. Allocation failure retains the
  one-millisecond fallback. Wire handling, durable transactions,
  signed acceptance, retry timers and Rust executables are unchanged.
* Regression coverage includes bounded wakeups, fallback, clock and
  generation changes, pending admission, report deadlines, descriptor
  closure and immediate port reuse. All 49 integration targets and
  five BPNode and BPLib component targets passed.

## Separate diagnostic pairs

Each probe ran six C-to-C pairs in alternating order. These 36 extra
transfers are excluded from throughput results. The [input worker
probe](wsl-ltp-cpu-workers.csv) reads Linux task `schedstat` at
release and drain for `BPNODE.CLA_RX_0`. Slices count scheduling
intervals, including preemption. They are a proxy for wakeups.

| C build | Source RX ms | Source slices | Sink RX ms | Sink slices |
| --- | ---: | ---: | ---: | ---: |
| prior | 8.126 | 712.000 | 53.855 | 943.500 |
| updated | 2.408 | 81.500 | 67.213 | 998.500 |

The source worker used 70.4% less CPU time and 88.6% fewer slices.
The sink worker used more slices and its median CPU time rose 24.8%.
It handles the full data stream. In these six pairs its CPU cost
rose three times and fell three times. The separate whole-process
measurement above covers all 36 timed pairs.

The [ordinary traces](wsl-ltp-cpu-stages.csv) match all 129 custody
identities across receipt and committed release. Durations are in ms.
To CT includes reception, validation and delivery to the first live
custody match after the final CCS. Through commit ends at the last
commit. Reclaim and observe includes cleanup and driver polling.
Total starts at the final reverse send. To report overlaps these stages.

| C build | To CT | Through commit | Reclaim and observe | Total | To report |
| --- | ---: | ---: | ---: | ---: | ---: |
| prior | 0.849 | 1.044 | 2.873 | 4.486 | 0.859 |
| updated | 0.122 | 0.895 | 3.377 | 4.847 | 0.131 |

The ordinary traces show faster reception. Cleanup and observation
varied enough to offset the gain in this small subset. The
[delayed traces](wsl-ltp-cpu-late.csv) use a lab-only meter to hold
the first reverse checkpoint after file completion for 40 ms.
The clock below starts at actual send, excluding the injected hold.

| C build | To CT | Through commit | Reclaim and observe | Total | To report |
| --- | ---: | ---: | ---: | ---: | ---: |
| prior | 10.349 | 1.817 | 3.125 | 15.418 | 10.356 |
| updated | 0.181 | 0.864 | 2.300 | 3.564 | 0.189 |

For the delayed replies, median drain fell from 15.418 to 3.564 ms.
The worst observed drain fell from 32.952 to 4.752 ms. The experiment
shows that the original wait strategy was sensitive to late replies.
It tests a plausible mechanism for the historical delay without
reproducing that specific event.

## Timing protocol

The single-hop loopback test uses a fresh encrypted 512 KiB file,
128 records of 4096 bytes plus EOF, 1024-byte LTP segments, signed
persistent custody and one-second retry timers. Rates count file
bits from the release gate through observed source custody drain.
Data to drain starts at the last forward checkpoint. The receiver
and custody checks must also pass. The two full matrices provide
six pairs per combination. Two additional C-to-C sets and one Rust
CPU to C set add 15 pairs each, for 162 verified timed transfers.
Each linked CSV retains trial order, send counts and CPU samples.

## Full matrix

[Prior CSV](wsl-ltp-cpu-prior.csv) · [Updated CSV](wsl-ltp-cpu.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.212 | 5.746 | 3.452–5.870 | 0.707 | 0.730 | 4.63 | 0 |
| C | Rust CPU | 4.557 | 4.240 | 3.634–4.586 | 0.966 | 0.989 | 5.24 | 0 |
| Rust CPU | C | 7.737 | 7.094 | 5.165–7.901 | 0.586 | 0.591 | 3.21 | 0 |
| Rust CPU | Rust CPU | 5.329 | 4.914 | 2.769–7.816 | 0.836 | 0.854 | 3.35 | 0 |
| Rust CPU enlarged reply queue | C | 8.408 | 7.709 | 7.602–7.827 | 0.539 | 0.544 | 3.12 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.512 | 6.927 | 5.872–8.096 | 0.598 | 0.605 | 3.40 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.646 | 6.147 | 5.823–6.149 | 0.663 | 0.682 | 4.06 | 0 |
| C | Rust CPU | 5.097 | 4.742 | 4.060–5.997 | 0.863 | 0.884 | 5.18 | 0 |
| Rust CPU | C | 6.478 | 5.939 | 4.730–7.718 | 0.701 | 0.706 | 3.47 | 0 |
| Rust CPU | Rust CPU | 8.283 | 7.639 | 7.440–7.686 | 0.536 | 0.549 | 3.31 | 0 |
| Rust CPU enlarged reply queue | C | 8.296 | 7.607 | 5.297–7.793 | 0.545 | 0.551 | 3.06 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.834 | 7.225 | 4.878–8.016 | 0.568 | 0.581 | 3.33 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +7.0% | 3/3 | 26.22 → 26.83 | 3.85 → 3.35 | 0.71 → 0.71 | 2.70 → 3.08 | 10.71 → 17.87 |
| C | Rust CPU | +11.9% | 2/3 | 8.44 → 9.07 | 4.92 → 4.23 | 0.18 → 0.12 | 3.48 → 4.33 | 12.54 → 13.14 |
| Rust CPU | C | -16.3% | 2/3 | 28.27 → 27.77 | 2.17 → 2.48 | 0.74 → 0.87 | 5.70 → 7.12 | 30.94 → 31.80 |
| Rust CPU | Rust CPU | +55.4% | 2/3 | — | — | — | — | — |
| Rust CPU enlarged reply queue | C | -1.3% | 1/3 | 27.90 → 27.84 | 2.05 → 2.09 | 0.74 → 0.79 | 5.81 → 5.18 | 22.87 → 18.17 |
| Rust CPU enlarged reply queue | Rust CPU | +4.3% | 2/3 | 6.24 → 7.15 | 3.00 → 3.05 | 0.10 → 0.11 | 5.98 → 6.34 | 10.37 → 9.43 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 131 → 130 | 70.79 → 70.81 | 1.12 → 1.09 |
| C | Rust CPU | 17 → 17 | 33 → 33 | 42.43 → 54.13 | 4.63 → 9.85 |
| Rust CPU | C | 127 → 127 | 129 → 129 | 85.01 → 99.38 | 0.00 → 0.41 |
| Rust CPU | Rust CPU | — | — | — | — |
| Rust CPU enlarged reply queue | C | 127 → 127 | 128 → 127 | 78.87 → 85.06 | 0.00 → 0.58 |
| Rust CPU enlarged reply queue | Rust CPU | 20 → 21 | 23 → 24 | 23.26 → 27.84 | 1.55 → 1.78 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.00 → 4.00 | 18.89 → 16.97 | 3.51 → 2.71 | 22.65 → 19.27 | 23.68 → 20.67 |
| C | Rust CPU | 5.00 → 4.00 | 19.47 → 18.51 | 3.38 → 3.84 | 22.91 → 22.35 | 22.99 → 22.59 |
| Rust CPU | C | 129.00 → 129.00 | 1.75 → 1.90 | 3.35 → 3.03 | 5.12 → 5.09 | 5.37 → 5.39 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 8.59 → 12.49 | 3.67 → 2.80 | 12.50 → 15.60 | 17.46 → 19.22 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.54 → 2.81 | 2.87 → 3.15 | 4.58 → 6.02 | 5.11 → 6.17 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 3.11 → 8.75 | 4.08 → 3.38 | 7.41 → 12.13 | 7.73 → 15.65 |

## Rust to C

[Prior CSV](wsl-ltp-cpu-focus-prior.csv) · [Updated CSV](wsl-ltp-cpu-focus.csv)

### Rust to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.415 | 5.038 | 4.006–5.400 | 0.808 | 0.833 | 5.02 | 0 |

### Rust to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 6.067 | 5.645 | 4.716–6.240 | 0.722 | 0.743 | 4.21 | 0 |

### Rust to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | +12.0% | 13/15 | 15.86 → 15.59 | 4.67 → 3.72 | 0.11 → 0.13 | 3.21 → 3.18 | 8.49 → 8.08 |

### Rust to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 39.40 → 39.45 | 3.43 → 3.63 |

### Rust to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.00 → 3.00 | 19.60 → 16.82 | 4.87 → 3.36 | 24.25 → 20.64 | 27.15 → 22.75 |

## C to C

[Prior CSV](wsl-ltp-cpu-cc-prior.csv) · [Updated CSV](wsl-ltp-cpu-cc.csv)

### C to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.115 | 5.656 | 3.467–6.052 | 0.719 | 0.742 | 4.75 | 0 |

### C to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.516 | 6.027 | 3.757–6.420 | 0.676 | 0.696 | 4.34 | 0 |

### C to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +6.6% | 10/15 | 26.92 → 24.84 | 3.93 → 3.57 | 0.76 → 0.75 | 3.52 → 3.45 | 10.31 → 13.89 |

### C to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 130 → 130 | 71.77 → 71.87 | 1.17 → 1.06 |

### C to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.00 → 4.00 | 18.90 → 16.86 | 4.01 → 3.21 | 23.13 → 20.20 | 31.51 → 27.72 |

## Repeat matrix

[Prior CSV](wsl-ltp-cpu-check-prior.csv) · [Updated CSV](wsl-ltp-cpu-check.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.236 | 4.843 | 4.519–5.401 | 0.843 | 0.866 | 4.64 | 0 |
| C | Rust CPU | 5.589 | 5.201 | 4.659–5.270 | 0.781 | 0.807 | 4.96 | 0 |
| Rust CPU | C | 7.862 | 7.208 | 6.482–7.432 | 0.575 | 0.582 | 2.85 | 0 |
| Rust CPU | Rust CPU | 6.439 | 5.939 | 5.108–6.753 | 0.701 | 0.706 | 3.87 | 0 |
| Rust CPU enlarged reply queue | C | 5.820 | 5.336 | 4.954–7.696 | 0.776 | 0.786 | 3.24 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.812 | 7.205 | 6.738–7.305 | 0.577 | 0.582 | 3.47 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.995 | 5.545 | 5.483–5.575 | 0.733 | 0.756 | 4.38 | 0 |
| C | Rust CPU | 5.470 | 5.089 | 4.254–6.012 | 0.802 | 0.824 | 4.70 | 0 |
| Rust CPU | C | 7.818 | 7.168 | 6.917–7.261 | 0.580 | 0.585 | 3.10 | 0 |
| Rust CPU | Rust CPU | 8.163 | 7.527 | 6.096–7.770 | 0.536 | 0.557 | 3.27 | 0 |
| Rust CPU enlarged reply queue | C | 5.682 | 5.209 | 4.371–7.298 | 0.799 | 0.805 | 5.11 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.536 | 6.950 | 6.820–7.434 | 0.590 | 0.604 | 3.51 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +14.5% | 3/3 | 33.28 → 51.20 | 3.91 → 3.59 | 0.73 → 0.73 | 3.67 → 3.49 | 12.97 → 13.26 |
| C | Rust CPU | -2.1% | 1/3 | 23.25 → 14.81 | 4.69 → 4.27 | 0.11 → 0.13 | 3.24 → 4.21 | 5.93 → 8.78 |
| Rust CPU | C | -0.6% | 2/3 | 28.57 → 51.29 | 1.99 → 2.08 | 0.79 → 0.81 | 6.93 → 5.35 | 31.77 → 20.70 |
| Rust CPU | Rust CPU | +26.8% | 3/3 | 15.70 → 8.76 | 3.35 → 2.95 | 0.13 → 0.11 | 7.47 → 6.74 | 18.60 → 12.88 |
| Rust CPU enlarged reply queue | C | -2.4% | 1/3 | 29.09 → 30.51 | 2.14 → 3.30 | 0.73 → 1.25 | 7.33 → 9.61 | 41.03 → 19.85 |
| Rust CPU enlarged reply queue | Rust CPU | -3.5% | 1/3 | 26.47 → 17.18 | 3.06 → 3.00 | 0.10 → 0.10 | 6.71 → 6.90 | 13.81 → 9.72 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 132 → 130 | 79.89 → 74.47 | 3.12 → 1.21 |
| C | Rust CPU | 17 → 17 | 34 → 33 | 39.17 → 48.64 | 3.75 → 4.37 |
| Rust CPU | C | 128 → 127 | 128 → 127 | 87.74 → 86.11 | 0.54 → 1.12 |
| Rust CPU | Rust CPU | 22 → 21 | 26 → 25 | 44.39 → 34.53 | 1.73 → 3.77 |
| Rust CPU enlarged reply queue | C | 126 → 127 | 127 → 129 | 96.79 → 115.21 | 1.43 → 2.06 |
| Rust CPU enlarged reply queue | Rust CPU | 22 → 20 | 28 → 24 | 34.86 → 33.77 | 0.97 → 3.79 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 4.00 | 19.23 → 16.86 | 3.12 → 2.23 | 22.84 → 19.07 | 24.10 → 32.08 |
| C | Rust CPU | 3.00 → 3.00 | 19.64 → 17.55 | 5.23 → 3.88 | 24.53 → 21.59 | 25.10 → 22.29 |
| Rust CPU | C | 129.00 → 129.00 | 2.18 → 2.06 | 3.69 → 3.10 | 5.88 → 5.21 | 6.48 → 5.58 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 13.29 → 10.77 | 2.98 → 3.09 | 16.03 → 14.12 | 20.21 → 20.92 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.82 → 1.81 | 3.32 → 4.05 | 4.81 → 6.48 | 10.35 → 7.68 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 6.58 → 4.33 | 3.46 → 3.23 | 10.04 → 7.93 | 15.11 → 13.14 |

## C to C confirmation

[Prior CSV](wsl-ltp-cpu-confirm-prior.csv) · [Updated CSV](wsl-ltp-cpu-confirm.csv)

### C to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.567 | 5.149 | 3.276–5.639 | 0.792 | 0.815 | 4.80 | 0 |

### C to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.996 | 5.546 | 3.858–6.076 | 0.737 | 0.756 | 4.55 | 0 |

### C to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +7.7% | 11/15 | 27.88 → 28.13 | 3.98 → 3.71 | 0.79 → 0.82 | 3.02 → 3.20 | 18.46 → 14.11 |

### C to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 130 → 130 | 79.75 → 75.37 | 1.55 → 1.28 |

### C to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 4.00 | 19.43 → 17.15 | 4.28 → 3.24 | 23.72 → 20.19 | 26.45 → 26.74 |

## Reproduce

Use this integration revision and recursive submodules in a clean WSL
checkout. Follow the [WSL prerequisites](wsl-ltp.md#reproduce-on-ubuntu-wsl).
Use Python 3.10+, absolute paths for QCBOR and MLIB, the Jansson
overrides if needed and free loopback ports. Fetch both versions of
BPLib and BPNode before exporting the builds. Keep the trial series
sequential and the temporary trees private on the Linux filesystem.

```bash
set -euo pipefail
umask 077
export RUSTUP_TOOLCHAIN=1.96.0 RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = 8b588d6315bae7ec7d18e9dfe789cbc6d82d3264
lab=$(mktemp -d /tmp/ltp-cpu.XXXXXXXX)
unset METER_LATE_CCS METER_SINK_SYNCS METER_SYNC_TRACE CCS_TRACE BPLIB_ORBIT_PROBE
unshare --user --map-current-user --ipc -- true
for version in base qual; do
    root="$lab/$version-export"
    mkdir "$root" "$lab/$version" "$lab/$version-trace"
    git archive HEAD | tar -xf - -C "$root"
    tar --exclude=.git -cf - cfs-bundle | tar -xf - -C "$root"
    for repo in BSL bpnode bplib; do
        rev=$(git rev-parse "HEAD:$repo")
        case "$version/$repo" in
            base/bpnode) rev=6c112bb501331ed3174e042efee1a01054d985e9 ;;
            base/bplib) rev=18c3a89404cdb0d3392f4ba5598f708fc731b9d2 ;;
        esac
        git -C "$repo" archive "$rev" | tar -xf - -C "$root/$repo"
    done
    if [[ $version == base ]]; then
        prior=4a87ba6c99eec8c0028586ac7c700571001e005b
        for file in bplib_ltp_cla.c bplib_ltp_cla.h ltp_reply_regression.c test_ltp.py; do
            git show "$prior:integration/$file" > "$root/integration/$file"
        done
    fi
    OUT="$lab/$version" LTP_DIRECT=1 bash "$root/scripts/build_secure.sh"
    OUT="$lab/$version-trace" LTP_DIRECT=1 CCS_TRACE=1 bash "$root/scripts/build_secure.sh"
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
python3 scripts/ltp_drain.py "$lab/late.csv" --late --port 29400 --previous "$lab/base-trace" --build "$lab/qual-trace"
python3 scripts/ltp_drain.py "$lab/drain.csv" --previous "$lab/base-trace" --build "$lab/qual-trace"
python3 scripts/ltp_drain.py "$lab/workers.csv" --workers --port 30500 "${pair[@]}"
python3 scripts/ltp_drain.py docs/wsl-ltp-cpu-stages.csv
python3 scripts/ltp_drain.py docs/wsl-ltp-cpu-late.csv
python3 scripts/ltp_drain.py docs/wsl-ltp-cpu-workers.csv --workers
PYTHONPATH=scripts python3 -c 'from pathlib import Path; import ltp_drain; ltp_drain.pooled(Path("docs"), "cpu")'
python3 scripts/test_compare_ltp.py
```

The base and qual directories contain c-c.csv, ltp.csv and rust-c.csv.
The check and confirm directories reuse the binaries and produce a
second ltp.csv and c-c.csv. The recorded run reused the baseline Rust
hosts in updated builds. The commands rebuild them for convenience.
The paired driver checks both Rust executables for byte equality and
requires changed native modules when the corresponding custody or
BPNode sources change. Use the [component and integration steps](wsl-ltp-admission.md#reproduce)
with this checkout and lab directory. Add
`coverage-bpnode-bpnode_app-testrunner` to the component targets
and use `coverage-bpnode-bpnode_(cla_in|maint|app)` for the BPNode
CTest filter. Run tests separately from the timings.
