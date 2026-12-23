# C source custody drain over single-hop LTP/UDP

23 December 2026 UTC · [Earlier throughput](wsl-ltp-barriers.md) · [BPLib](https://github.com/banderson777/bplib/commit/18c3a89404cdb0d3392f4ba5598f708fc731b9d2) · [BPNode](https://github.com/banderson777/bp/commit/6c112bb501331ed3174e042efee1a01054d985e9)

**Median C-to-C source drain fell 90.6%, from 40.18 to 3.76 ms.**
The C sender drained sooner in 35 of 36 pairs with the C receiver
and in all 12 pairs with the two Rust receiver configurations.
The receiver still sent its final signed compressed custody signal
(CCS) about 19 ms after the final data send in C-to-C transfers.
The median time from last data to observed source drain fell from
60.30 to 23.37 ms, a reduction of 61.2%.

## Paired results

Each row shows prior and updated medians, except for paired win counts
and aggregate rates. The standard Rust CPU receiver and enlarged queue
control each have six pairs per sender from the two matrices. The C
receiver also has two focused sets of 15 C pairs and one set of 15
Rust pairs. The timing runs comprise 162 verified file transfers.

| Sender | Receiver | Pairs | CCS to drain ms | Faster drains | Data to drain ms | File Mbit/s | Faster files | Aggregate Mbit/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 36 | 40.18 → 3.76 | 35 | 60.30 → 23.37 | 5.011 → 4.925 | 19 | 4.398 → 4.494 |
| C | Rust CPU | 6 | 13.29 → 3.78 | 6 | 14.88 → 6.03 | 5.712 → 5.395 | 3 | 5.676 → 5.442 |
| C | Rust CPU enlarged reply queue | 6 | 15.93 → 4.00 | 6 | 19.77 → 5.65 | 5.356 → 5.693 | 4 | 5.398 → 5.633 |
| Rust CPU | C | 21 | 4.02 → 4.13 | 8 | 23.48 → 23.99 | 4.840 → 5.173 | 13 | 4.620 → 4.561 |
| Rust CPU | Rust CPU | 6 | 3.02 → 2.91 | 3 | 11.17 → 8.38 | 4.807 → 5.317 | 2 | 3.909 → 4.914 |
| Rust CPU | Rust CPU enlarged reply queue | 6 | 3.69 → 3.29 | 5 | 11.63 → 16.49 | 5.419 → 4.997 | 4 | 5.138 → 4.681 |

**CCS to drain** starts at the last reverse checkpoint send and ends
when the source custody store is first observed empty. **Data to
drain** starts at the last forward data send. File throughput counts
the 512 KiB file once from release through observed drain. Aggregate
rate divides all file bits by the sum of measured times. Faster means
a lower latency or higher file rate within the same matched pair.

C-to-C file rates remained variable. The separate median rates fell
1.7%, while aggregate rate increased 2.2% and the median paired
change was +3.5%. The median time to send the last data rose from
0.782 to 0.828 s. The two focused sets showed lower median rates
(−6.6% and −2.5%). The matrices moved −17.6% and +8.3%. These results
demonstrate a shorter drain interval. A consistent improvement in
sustained forwarding rate was not established.

The first focused C-to-C run includes one updated transfer with
62.27 ms source drain, 35.70 ms receiver response and 13 reverse
checkpoints. The prior build's third transfer in that set had 130
data checkpoints. Two prior Rust-to-Rust controls in the repeat
matrix also had 130, each with one long gap and one would-block
event. The other 159 timed transfers had 129. All trials remain
in the tables. Stage tracing was disabled in the timing series so
the cause of the single slower C drain cannot be isolated from it.

## Why the C sender waited

The source had two separate scheduling delays. The native demo wakes
the workers every 25 ms for bulk transfers. Previously an empty LTP
input poll before the first reverse block could end the worker cycle
even while outbound transfers were active. A signed CCS arriving just
after that poll could wait until the next wakeup.

After validation, a positive custody disposition commits
`egress_attempted = 1` in SQLite. This releases ownership and stops
retransmission. Reclaiming the row is separate work. A maintenance
pass that had just run could miss that commit and wait another cycle.
The timing driver still counts **all** rows with `is_custodial = 1`,
including those marked for deletion. It waits for zero and confirms
stable drain and verified delivery. Filtering already released rows
would change the metric. The benchmark query is unchanged.

## Source scheduling changes

* **Check for replies after a successful send.** BPNode records the
  monotonic send completion time for the current LTP contact generation
  at custody retry settings of 1–1,000 ms. Before a receive burst,
  empty input can now yield in 1 ms slices while that send is recent.
  Each invocation has a fixed budget of 25 reply rechecks. Later sends
  cannot refill the budget in that invocation. The ordinary twelve
  rechecks after a received block remain separate. Setting
  `BPNODE_LTP_REPLY_RECHECKS` to zero disables the new waits. There is
  no wait under the transport lock. Pausing clears the hint and an old
  send cannot arm a replacement contact. More polling during active
  transfers may cost CPU. CPU consumption was not measured.
* **Wake maintenance after committed release.** BPLib records whether
  a committed acceptance of a live offer reduced the custody count
  to zero. It checks again at the end of the sequence collection,
  then calls the optional `NotifyDrained` callback outside both custody
  and storage locks. BPNode installs a shared child wakeup before
  workers start in LTP-enabled builds. Other CLAs in the same instance
  may also receive that wakeup. The normal bounded collector rechecks
  the database state. Periodic maintenance remains available for races,
  new arrivals and retries. Full maintenance still uses elapsed time.
* **Rebuild consumers together.** The new callback changes the public
  BPLib custody context layout. Initialize through `BPLib_CT_Init` and
  install any mission callback before starting workers. The default is
  null. LTP reports never authorize custody release. The signature
  checks, transaction boundaries, persistent storage policy, contact
  retry settings and Rust binaries remain unchanged.

## Diagnostic method

The [diagnostic driver](../scripts/ltp_drain.py) uses six additional
C-to-C pairs, alternating order. It checks the reverse packet counts
and matches all 129 received and committed identities by bundle,
stream and sequence. It rejects overlapping batches at the final
signal boundary. The [trace CSV](wsl-ltp-drain-stages.csv) contains
elapsed times and counts only.

Each cell is a median in milliseconds. **To CT** starts at the last
reverse CCS send and ends at the first subsequent live custody match,
including reception, signature verification and dispatch. **Through
commit** ends at the last post-commit trace for the transfer. This
includes custody work and SQLite. **Reclaim and observe** runs from
there to the first observed empty source store, including polling
and query latency. Total is calculated per transfer. **To report**
is a parallel measurement from the reverse send to the source's
LTP report. It overlaps the earlier stages.

| C build | To CT | Through commit | Reclaim and observe | Total | To report |
| --- | ---: | ---: | ---: | ---: | ---: |
| prior | 16.989 | 0.742 | 27.143 | 44.233 | 17.004 |
| updated | 1.112 | 0.839 | 2.256 | 4.064 | 1.116 |

In the twelve diagnostic transfers, time to the first live match
dropped from 16.99 to 1.11 ms. Reclamation and observation fell from
27.14 to 2.26 ms. The median commit interval remained below 1 ms
in both builds. These traces locate the gains on either side of the
transaction. They do not measure time in SQLite alone.

## Test coverage

The Ubuntu WSL run used two nodes, loopback UDP, native C cFS and
Rust CPU-only. Each transfer carried 128 × 4,096 application bytes
plus EOF, with 1,024-byte all-red LTP segments, AES-256-GCM payloads,
signed HMAC-SHA-512 custody signals, persistent SQLite custody and
one-second BP and LTP retransmission timers. The enlarged Rust reply
queue is a separate control. This is a local scheduling measurement
and does not predict performance on a delayed or lossy link.

The [storage regression](../integration/storage_error_regression.c)
injects a rollback in a 101-entry acceptance spanning two batches.
It verifies no notification on failure, one on successful drain,
unlocked custody and storage mutexes, autocommit restored and no
second notification on duplicate or retired offers. The
[contact regression](../integration/ltp_reply_regression.c) checks
retry settings, failed sends, contact isolation, clock rollback,
the expiry boundary, pause, stop and a send completing across a
generation change. The BPNode input tests check idle returns and
bounded yields with a continuously asserted send hint. All 49
integration cases and five component targets passed, covering
the queue, custody, application, CLA input and maintenance.
Offline checks regenerate every table and reject mismatched
identities and inconsistent intervals.

The following sections list **receiver first**. Matrices rotate the
receiver and alternate build order by round. Focused pairs reverse
build order on alternate trials. Sender sync measurements track the
thread sending report ACKs. A dash indicates that the driver could
not split all trials into unique, ordered sessions.

## Full matrix

[Prior CSV](wsl-ltp-drain-prior.csv) · [Updated CSV](wsl-ltp-drain.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.414 | 5.008 | 4.193–5.040 | 0.774 | 0.837 | 4.97 | 0 |
| C | Rust CPU | 4.692 | 4.365 | 3.604–4.857 | 0.939 | 0.961 | 5.41 | 0 |
| Rust CPU | C | 6.029 | 5.527 | 5.517–6.890 | 0.733 | 0.759 | 3.60 | 0 |
| Rust CPU | Rust CPU | 5.579 | 5.145 | 4.468–7.092 | 0.811 | 0.815 | 3.58 | 0 |
| Rust CPU enlarged reply queue | C | 5.852 | 5.365 | 4.455–6.930 | 0.752 | 0.782 | 3.25 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 5.754 | 5.307 | 4.543–5.759 | 0.777 | 0.790 | 3.44 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.466 | 4.129 | 2.973–5.226 | 0.994 | 1.016 | 4.91 | 0 |
| C | Rust CPU | 4.725 | 4.396 | 1.757–4.447 | 0.932 | 0.954 | 4.92 | 0 |
| Rust CPU | C | 5.188 | 4.756 | 4.247–4.767 | 0.875 | 0.882 | 4.49 | 0 |
| Rust CPU | Rust CPU | 4.570 | 4.214 | 3.063–6.707 | 0.989 | 0.995 | 3.76 | 0 |
| Rust CPU enlarged reply queue | C | 6.366 | 5.836 | 5.295–7.019 | 0.713 | 0.719 | 3.31 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 5.777 | 5.328 | 3.610–5.655 | 0.766 | 0.787 | 3.69 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -17.6% | 1/3 | 26.34 → 27.32 | 4.16 → 4.18 | 0.81 → 0.77 | 3.86 → 6.94 | 10.22 → 22.80 |
| C | Rust CPU | +0.7% | 2/3 | 17.25 → 13.44 | 5.02 → 4.74 | 0.15 → 0.10 | 3.15 → 3.08 | 9.07 → 15.15 |
| Rust CPU | C | -13.9% | 0/3 | 28.12 → 9.57 | 2.16 → 3.07 | 0.85 → 1.15 | 6.57 → 14.87 | 18.32 → 42.89 |
| Rust CPU | Rust CPU | -18.1% | 0/3 | 13.95 → 13.81 | 3.20 → 3.35 | 0.13 → 0.12 | 7.61 → 11.91 | 27.56 → 33.71 |
| Rust CPU enlarged reply queue | C | +8.8% | 2/3 | 31.22 → 31.69 | 2.30 → 2.24 | 0.84 → 0.77 | 14.44 → 9.42 | 24.97 → 29.84 |
| Rust CPU enlarged reply queue | Rust CPU | +0.4% | 2/3 | 12.38 → 13.63 | 3.05 → 3.19 | 0.11 → 0.14 | 7.67 → 8.48 | 34.78 → 29.65 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 130 | 74.75 → 80.11 | 1.23 → 3.78 |
| C | Rust CPU | 17 → 17 | 32 → 33 | 38.72 → 42.68 | 4.88 → 7.82 |
| Rust CPU | C | 127 → 128 | 127 → 129 | 95.24 → 117.03 | 1.25 → 2.55 |
| Rust CPU | Rust CPU | 20 → 23 | 21 → 28 | 39.00 → 60.49 | 2.36 → 2.16 |
| Rust CPU enlarged reply queue | C | 127 → 127 | 128 → 128 | 114.45 → 101.40 | 2.82 → 2.35 |
| Rust CPU enlarged reply queue | Rust CPU | 22 → 22 | 26 → 29 | 51.84 → 49.44 | 4.09 → 4.95 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 8.00 | 19.60 → 19.37 | 43.12 → 3.23 | 62.73 → 22.93 | 66.69 → 24.63 |
| C | Rust CPU | 4.00 → 4.00 | 19.38 → 19.28 | 2.61 → 3.46 | 21.89 → 22.58 | 24.72 → 28.29 |
| Rust CPU | C | 129.00 → 129.00 | 1.64 → 2.35 | 11.14 → 4.48 | 12.77 → 7.35 | 27.30 → 9.49 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 7.37 → 4.01 | 2.83 → 2.52 | 10.45 → 6.53 | 11.89 → 17.74 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 2.69 → 1.65 | 14.90 → 4.00 | 17.59 → 5.59 | 29.34 → 5.71 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 15.08 → 18.34 | 3.65 → 3.05 | 17.86 → 21.39 | 36.66 → 28.50 |

## Rust to C

[Prior CSV](wsl-ltp-drain-focus-prior.csv) · [Updated CSV](wsl-ltp-drain-focus.csv)

### Rust to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.527 | 5.142 | 3.788–5.836 | 0.791 | 0.816 | 4.74 | 0 |

### Rust to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.698 | 5.302 | 4.036–5.706 | 0.767 | 0.791 | 4.92 | 0 |

### Rust to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | +3.1% | 8/15 | 14.23 → 10.27 | 4.55 → 4.68 | 0.11 → 0.13 | 2.84 → 2.95 | 5.83 → 6.09 |

### Rust to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 37.44 → 35.36 | 2.57 → 2.61 |

### Rust to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.00 → 3.00 | 19.65 → 19.42 | 4.02 → 4.51 | 23.48 → 24.05 | 27.15 → 31.13 |

## C to C

[Prior CSV](wsl-ltp-drain-cc-prior.csv) · [Updated CSV](wsl-ltp-drain-cc.csv)

### C to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.109 | 4.725 | 1.191–5.359 | 0.833 | 0.888 | 4.94 | 0 |

### C to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.770 | 4.411 | 1.756–5.574 | 0.929 | 0.951 | 5.38 | 0 |

### C to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -6.6% | 7/15 | — | — | — | — | — |

### C to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | — | — | — | — |

### C to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 4.00 | 19.40 → 19.79 | 39.14 → 4.41 | 60.60 → 24.51 | 72.53 → 97.96 |

## Repeat matrix

[Prior CSV](wsl-ltp-drain-check-prior.csv) · [Updated CSV](wsl-ltp-drain-check.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.610 | 5.189 | 4.732–5.511 | 0.750 | 0.808 | 4.62 | 0 |
| C | Rust CPU | 4.257 | 3.961 | 3.353–4.370 | 1.031 | 1.059 | 6.43 | 0 |
| Rust CPU | C | 6.433 | 5.898 | 4.474–6.380 | 0.703 | 0.711 | 3.25 | 0 |
| Rust CPU | Rust CPU | 2.792 | 2.573 | 2.466–5.510 | 1.613 | 1.630 | 3.43 | 1 |
| Rust CPU enlarged reply queue | C | 5.832 | 5.347 | 5.158–5.701 | 0.758 | 0.784 | 3.13 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 5.998 | 5.531 | 4.345–5.724 | 0.751 | 0.758 | 3.47 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.075 | 5.619 | 5.423–6.099 | 0.723 | 0.746 | 4.65 | 0 |
| C | Rust CPU | 4.810 | 4.475 | 4.423–5.173 | 0.913 | 0.937 | 4.83 | 0 |
| Rust CPU | C | 7.427 | 6.809 | 6.022–7.461 | 0.612 | 0.616 | 2.97 | 0 |
| Rust CPU | Rust CPU | 5.821 | 5.368 | 5.265–7.585 | 0.767 | 0.781 | 3.21 | 0 |
| Rust CPU enlarged reply queue | C | 6.053 | 5.549 | 4.724–5.861 | 0.750 | 0.756 | 3.88 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 5.060 | 4.666 | 3.948–5.794 | 0.888 | 0.899 | 4.30 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +8.3% | 2/3 | 26.30 → 26.17 | 3.87 → 3.83 | 0.72 → 0.77 | 2.54 → 3.03 | 9.55 → 12.04 |
| C | Rust CPU | +13.0% | 3/3 | 19.26 → 16.03 | 5.74 → 4.56 | 0.15 → 0.12 | 5.48 → 3.09 | 13.58 → 5.77 |
| Rust CPU | C | +15.5% | 3/3 | 34.58 → 25.86 | 2.15 → 2.05 | 0.83 → 0.81 | 11.50 → 7.01 | 71.44 → 21.47 |
| Rust CPU | Rust CPU | +108.6% | 2/3 | — | — | — | — | — |
| Rust CPU enlarged reply queue | C | +3.8% | 2/3 | 12.38 → 27.85 | 2.05 → 2.76 | 0.81 → 0.91 | 11.77 → 12.04 | 38.14 → 26.07 |
| Rust CPU enlarged reply queue | Rust CPU | -15.6% | 2/3 | 16.06 → 18.54 | 2.97 → 3.57 | 0.10 → 0.15 | 6.79 → 8.78 | 30.35 → 27.75 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 130 | 74.93 → 72.53 | 1.06 → 1.01 |
| C | Rust CPU | 17 → 17 | 33 → 33 | 69.87 → 38.39 | 10.27 → 2.61 |
| Rust CPU | C | 127 → 127 | 128 → 128 | 92.13 → 86.23 | 1.33 → 2.21 |
| Rust CPU | Rust CPU | — | — | — | — |
| Rust CPU enlarged reply queue | C | 127 → 127 | 127 → 127 | 104.97 → 98.09 | 3.43 → 0.62 |
| Rust CPU enlarged reply queue | Rust CPU | 22 → 22 | 25 → 26 | 46.04 → 41.98 | 4.75 → 3.42 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.00 → 3.00 | 19.28 → 18.62 | 39.64 → 3.47 | 58.80 → 23.14 | 60.00 → 23.27 |
| C | Rust CPU | 4.00 → 5.00 | 21.74 → 20.20 | 4.67 → 3.78 | 28.34 → 23.99 | 28.47 → 24.78 |
| Rust CPU | C | 129.00 → 129.00 | 1.63 → 1.66 | 15.44 → 2.64 | 16.98 → 4.30 | 18.25 → 5.41 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 9.34 → 6.08 | 3.80 → 3.71 | 16.54 → 9.79 | 16.70 → 14.80 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 3.07 → 1.80 | 16.96 → 3.99 | 21.94 → 5.71 | 26.25 → 7.18 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 6.31 → 7.66 | 3.73 → 3.52 | 10.32 → 11.27 | 10.34 → 16.74 |

## C to C confirmation

[Prior CSV](wsl-ltp-drain-confirm-prior.csv) · [Updated CSV](wsl-ltp-drain-confirm.csv)

### C to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.761 | 5.329 | 3.688–5.546 | 0.737 | 0.787 | 4.54 | 0 |

### C to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.615 | 5.194 | 4.005–5.974 | 0.783 | 0.808 | 4.60 | 0 |

### C to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -2.5% | 9/15 | 28.05 → 28.32 | 3.81 → 3.82 | 0.71 → 0.76 | 3.11 → 3.58 | 14.45 → 19.08 |

### C to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 130 | 71.10 → 72.91 | 1.19 → 1.17 |

### C to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 4.00 | 19.17 → 19.25 | 42.29 → 3.69 | 61.45 → 22.74 | 71.37 → 25.44 |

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
lab=$(mktemp -d /tmp/ltp-drain.XXXXXXXX)
unset METER_SINK_SYNCS METER_SYNC_TRACE CCS_TRACE BPLIB_ORBIT_PROBE
unshare --user --map-current-user --ipc -- true
for version in base qual; do
    root="$lab/$version-export"
    mkdir "$root" "$lab/$version" "$lab/$version-trace"
    git archive HEAD | tar -xf - -C "$root"
    tar --exclude=.git -cf - cfs-bundle | tar -xf - -C "$root"
    for repo in BSL bpnode bplib; do
        rev=$(git rev-parse "HEAD:$repo")
        case "$version/$repo" in
            base/bpnode) rev=b56883aeea27c75bdfa3a977027f466eeeb30e13 ;;
            base/bplib) rev=4e2e4b6704b43ae2d677e675114971bd20226279 ;;
        esac
        git -C "$repo" archive "$rev" | tar -xf - -C "$root/$repo"
    done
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
python3 scripts/ltp_drain.py "$lab/drain.csv" --previous "$lab/base-trace" --build "$lab/qual-trace"
python3 scripts/ltp_drain.py docs/wsl-ltp-drain-stages.csv
PYTHONPATH=scripts python3 -c 'from pathlib import Path; import ltp_drain; ltp_drain.pooled(Path("docs"))'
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
