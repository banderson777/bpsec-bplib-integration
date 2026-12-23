# C custody drain latency and CPU use on Ubuntu WSL

In 66 paired C-to-C transfers, the final build reduced median combined
endpoint CPU time **6.3%**, from 182.13 to 170.70 ms per file. Sender
utilization fell from 14.00% to 13.42% of one logical CPU and receiver
utilization fell from 10.24% to 9.54%. Median file throughput was
essentially flat at 5.693 Mbit/s versus 5.705.

**The p95 improvement was small and inconsistent.** The final C-to-C
p95 was 4.635 ms against a fresh prior result of 4.768 ms, a 2.8%
reduction. The main 36 pairs improved. The extra 30 pairs worsened.
The maximum rose slightly. The previous session's 8.91 ms p95 is
historical context. All percentage changes use paired runs from this session.

## Final paired results

Arrows show prior and updated builds. The last table separates the
main and extra C-to-C groups so that the sensitivity of p95 to sample
size is visible. All durations in the CPU and percentile tables are
in milliseconds. The earlier build without the reply-loop fix is
[reported separately](ltp-tail-initial/wsl-ltp-tail.md).

| Sender | Receiver | Pairs | CCS to drain ms | Faster drains | Data to drain ms | File Mbit/s | Faster files | Aggregate Mbit/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 66 | 3.04 → 2.90 | 32 | 19.60 → 19.57 | 5.705 → 5.693 | 34 | 5.423 → 5.330 |
| C | Rust CPU | 6 | 2.97 → 2.67 | 4 | 4.76 → 5.48 | 6.948 → 6.724 | 2 | 6.848 → 6.265 |
| C | Rust CPU enlarged reply queue | 6 | 2.78 → 2.72 | 4 | 4.60 → 4.62 | 7.714 → 7.579 | 3 | 6.664 → 6.791 |
| Rust CPU | C | 21 | 3.09 → 3.15 | 11 | 19.98 → 19.71 | 6.354 → 5.114 | 5 | 6.104 → 5.199 |
| Rust CPU | Rust CPU | 6 | 2.86 → 3.46 | 4 | 9.58 → 10.78 | 7.227 → 6.954 | 1 | 6.743 → 6.480 |
| Rust CPU | Rust CPU enlarged reply queue | 6 | 3.46 → 3.17 | 3 | 12.32 → 9.16 | 6.996 → 7.349 | 2 | 6.662 → 6.866 |

| Sender | Receiver | Sender ms | Sender % | Receiver ms | Receiver % | Drain p95 ms | Drain max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 105.56 → 99.24 | 14.00 → 13.42 | 76.64 → 71.80 | 10.24 → 9.54 | 4.77 → 4.64 | 7.47 → 7.83 |
| C | Rust CPU | 131.17 → 132.49 | 22.48 → 18.76 | 71.85 → 75.03 | 13.11 → 10.87 | 3.38 → 3.17 | 3.38 → 3.17 |
| C | Rust CPU enlarged reply queue | 129.61 → 114.40 | 21.87 → 20.25 | 75.54 → 67.39 | 12.35 → 12.62 | 3.49 → 4.83 | 3.49 → 4.83 |
| Rust CPU | C | 77.65 → 76.90 | 11.57 → 9.68 | 76.17 → 73.64 | 11.30 → 9.19 | 4.44 → 6.10 | 4.76 → 6.79 |
| Rust CPU | Rust CPU | 99.32 → 102.18 | 17.17 → 16.61 | 55.06 → 57.56 | 9.33 → 9.38 | 4.10 → 4.39 | 4.10 → 4.39 |
| Rust CPU | Rust CPU enlarged reply queue | 105.22 → 102.41 | 18.55 → 16.46 | 56.34 → 57.82 | 10.02 → 9.05 | 4.44 → 4.21 | 4.44 → 4.21 |

| C to C | Build | Files | Report p95 ms | After report p95 ms | Drain p95 ms | Over 5 ms | CPU ms/file | Sender % | Receiver % |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Main | prior | 36 | 0.185 | 5.978 | 6.103 | 2 | 186.36 | 13.95 | 10.12 |
| Main | updated | 36 | 0.197 | 4.502 | 4.635 | 0 | 179.34 | 13.33 | 9.50 |
| Extra | prior | 30 | 0.146 | 4.664 | 4.768 | 1 | 177.86 | 14.00 | 10.29 |
| Extra | updated | 30 | 0.147 | 5.377 | 5.496 | 2 | 167.64 | 13.62 | 9.65 |
| All | prior | 66 | 0.162 | 4.664 | 4.768 | 3 | 182.13 | 14.00 | 10.24 |
| All | updated | 66 | 0.156 | 4.502 | 4.635 | 2 | 170.70 | 13.42 | 9.54 |

**C-to-C latency varied across pairs.** The updated build had
two drains over 5 ms versus three before, and 32 of 66 individual
pairs drained faster. Live utilization declined in both groups.
The [slowest updated trial](wsl-ltp-tail-last.csv) took 7.830 ms
to drain. Only 0.109 ms preceded its LTP report. In the extra group
the p95 after the report rose from 4.664 to 5.377 ms. Residual
variability extends beyond socket dispatch. Aggregate C-to-C file
throughput fell 1.7% and the median fell 0.2%.

**Rust CPU to C had a throughput regression.** Across the 21 pairs,
the median rate fell from 6.354 to 5.114 Mbit/s (19.5%). Median time
to the last forward checkpoint rose from 0.640 to 0.805 s, while the
median final drain changed by less than 0.1 ms. The median of the
largest per-file gaps from report ACK to next send rose from 5.94 to
7.85 ms. Median reverse checkpoint count rose from three to four.
These observations locate most of the slowdown before the last
checkpoint, but cannot attribute it to one worker. The first comparison
showed a small gain in this direction. The unchanged Rust controls
also varied, and a lower utilization percentage can reflect longer
elapsed time. No Rust changes were made.

## What the earlier p95 measured

The [previous socket-readiness comparison](wsl-ltp-cpu.md) had 36 C-to-C
pairs. Its updated p95 of 8.91 ms was the second-largest drain. The
slowest two drains included different delays. One took 7.08 ms to
respond at LTP and another 8.04 ms to show an empty store. In the
other, the report came within 0.25 ms and the remaining interval was
8.66 ms. This makes both the response path and post-report work relevant.
The old records lack scheduler and commit traces for those transfers,
so no individual stall can be assigned to a specific function.

### Maintenance and CPU costs

* A single source drain used to broadcast to every child. During early
  task profiling, even unrelated contact workers were scheduled more
  than 150 times per file. These counts include regular ticks and
  preemption. [BPNode e773ef0](https://github.com/banderson777/bp/commit/e773ef08af6f8bbc89fccaeb2dc548174c2b49a5)
  gives maintenance its own notification in LTP-enabled builds.
  Committed drains wake maintenance alone. A regular tick or a submitted
  custody job still reaches all workers. If the extra OSAL condition
  variable is unavailable, startup retains the shared notification.
  The worker now takes the counter snapshot while holding the wait lock,
  saving a second lock acquisition per successful wait.
* [BPLib 1dc6597](https://github.com/banderson777/bplib/commit/1dc659787f2b4eb36c824e43d3bf370df3cc26dc)
  prepares just the SQL operations a custody batch uses. An invalid
  operation or failed preparation still aborts the batch. The short
  collection still commits deletion and updates accounting. Automatic
  SQLite compaction moves to a full pass that observes an empty store
  under its lock. New arrivals postpone compaction. An explicit
  successful cleanup clears the request. The flag is volatile, so a
  restart can leave free pages for reuse until a later drain or cleanup.
  A failed automatic attempt reports the error and clears that request.
  VACUUM can occur after the measured window. The live CPU comparison
  does not measure the full lifetime cost of deferred work.
* The Linux LTP receiver copies nonoverlapping ranges at or above the
  previous high-water mark in bulk. Overlapping ranges still undergo
  conflict checks before any write. Distinct byte coverage equal to
  the bounded block size permits a single complete report claim.
  Partial reports retain the byte-map scan. Admission, signature and
  retransmission checks are unchanged.

### A second scheduling gap

The [initial comparison and all 258 records](ltp-tail-initial/wsl-ltp-tail.md)
include the preceding changes. In the main 36 C-to-C pairs the two
slowest updated drains reached 15.182 and 14.721 ms. The first 5.466
and 6.295 ms elapsed before the LTP report. Adding 30 pairs reduced
the pooled p95 to 5.889 ms without removing either outlier.

An incoming CCS also starts a receive burst. On expiry of the burst
wait, the old code attempted the idle custody flush and exited, even
when a local send remained eligible for replies. Another reply could
sit queued until the next scheduler wake. In the new deterministic
test the old loop consumed 13 simulated one-millisecond waits and
discarded the remaining 24 ms of the reply budget.

[BPNode 460407a](https://github.com/banderson777/bp/commit/460407a5d2e7d890f5e53dc43df9b1e90e7ffee5)
finishes the burst, tries one flush, then uses only the remaining reply
budget while an eligible send is recent. The test now consumes 37
units in total, one before the block, 12 for the burst and 24 after.
It submits one wake for the flush. This fixes a reproducible gap.
Neither test establishes how often it caused the observed outliers.

Rebuild BPNode and BPLib consumers together because the application
and storage structures changed. No database migration is needed.

## How to read the measurements

Each comparison uses a fresh prior run of integration 1165d43 with
BPNode 97f36c5 and BPLib 18c3a89. The same Rust CPU executables and
meter are used within each pair. One 512 KiB file travels between
two local processes on Ubuntu WSL over loopback LTP/UDP. The workload
uses 128 encrypted 4096-byte records plus EOF, 1024-byte maximum
segment data, signed persistent custody and one-second retransmission
timers. Each transfer checks delivery, source release and stability.

* File throughput counts the file bits once from release to the first
  observed empty custody store. Aggregate rate divides total file bits
  by total elapsed time. A paired win means a shorter duration in that
  pair. Neither rate represents the physical link capacity.
* Drain starts at the last reverse CCS checkpoint send. Report time
  ends at the last corresponding source LTP report. After-report time
  runs to observed drain and can include SQLite work, scheduling and
  the driver's one-millisecond polling. A transport report cannot
  authorize BP release. The data-to-drain metric also includes the
  interval from the last forward checkpoint to the final CCS.
* CPU clocks include all threads of each endpoint from gate release
  to observed source drain. Percentages are relative to one logical
  processor. CPU ms/file in the cohort table is the median of the
  per-file sum across both processes. The driver, startup and subsequent
  verification are excluded. The meter runs inside the endpoint.
* Values are medians except for counts, maxima, aggregate rates and
  nearest-rank p95. Each statistic is calculated separately. Adding
  percentiles or medians need not recover the total. The p95 is the
  second-largest of 36 and the fourth-largest of 66. With six pairs
  it equals the maximum. A 5 ms threshold is a descriptive count.
* The main set has two six-combination matrices with three pairs per
  combination, two focused sets of 15 C-to-C pairs, and 15 Rust-to-C
  pairs. The extra set adds two more groups of 15 C-to-C pairs.
  The enlarged Rust receiver queue is a sensitivity check. The
  time-varying load of WSL and the small Rust receiver samples limit
  the precision of comparisons. The experiments do not isolate the
  contribution of each change.

## Separate diagnostics

The following samples are 36 more transfers outside the throughput
tables. Each probe uses six alternating C-to-C pairs. In the
[ordinary traces](wsl-ltp-tail-stages.csv), the driver matches all
129 live custody identities to committed releases using bundle,
stream and sequence. It rejects ambiguous final batches. Durations
are in milliseconds. To CT includes reception and verification to
the first live match for the final batch. Through commit runs from
that match to the last committed release. Reclaim and observe runs
from commit to observed drain. To report overlaps these stages.

| C build | To CT | Through commit | Reclaim and observe | Total | To report |
| --- | ---: | ---: | ---: | ---: | ---: |
| prior | 0.109 | 0.650 | 1.730 | 2.458 | 0.119 |
| updated | 0.102 | 0.805 | 2.354 | 3.562 | 0.110 |

The [delayed traces](wsl-ltp-tail-late.csv) hold back the first
reverse checkpoint following file completion by 40 ms in the test
meter. The following intervals begin at actual send, excluding the
deliberate hold.

| C build | To CT | Through commit | Reclaim and observe | Total | To report |
| --- | ---: | ---: | ---: | ---: | ---: |
| prior | 0.135 | 0.815 | 1.559 | 2.546 | 0.148 |
| updated | 0.186 | 0.935 | 1.575 | 2.835 | 0.184 |

The [receive worker probes](wsl-ltp-tail-workers.csv) use Linux
task schedstat snapshots around the transfer for BPNODE.CLA_RX_0.
CPU time is in milliseconds. Scheduling slices include preemptions
and do not count only application wakeups.

| C build | Source RX ms | Source slices | Sink RX ms | Sink slices |
| --- | ---: | ---: | ---: | ---: |
| prior | 2.059 | 62.500 | 47.730 | 989.000 |
| updated | 1.953 | 56.500 | 45.867 | 976.500 |

The diagnostic medians moved in the opposite direction from the
main C-to-C timing set. With tracing, ordinary drain increased from
2.458 to 3.562 ms, mainly around commit and cleanup. With delayed
replies it rose from 2.546 to 2.835 ms. These six-pair samples show
that faster drain is not uniform. Reclaim and observe includes the
measurement delay. Deferred compaction follows the deletion commit,
so the trace cannot establish that it caused a change in observed p95.

## Verification

All 49 integration targets and eight component targets passed. Coverage
included real SQLite rollback and retry, a statement authorizer test
for requested and unused operations, traced compaction with intervening
arrivals and explicit cleanup, overlapping UDP ranges, partial and
repaired report claims, task wake routing, timeouts and the burst
regression. The offline checks regenerate both sets of timing and CPU
tables and verify the cohort split and percentile ranks.

The first and final comparisons each used 222 timed transfers and 36
diagnostic transfers. All 444 timed files recorded 129 forward checkpoints with no gaps
above 950 ms or receiver would-block events. Follow the
steps below for the final build. For the intermediate build, use a
fresh lab directory and add
`qual/bpnode) rev=e773ef08af6f8bbc89fccaeb2dc548174c2b49a5 ;;`
inside the shell case statement before `esac`.

## Full matrix

[Prior CSV](wsl-ltp-tail-prior.csv) · [Updated CSV](wsl-ltp-tail.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.345 | 5.869 | 5.292–6.260 | 0.692 | 0.715 | 4.40 | 0 |
| C | Rust CPU | 6.927 | 6.445 | 6.404–6.546 | 0.632 | 0.651 | 3.86 | 0 |
| Rust CPU | C | 7.819 | 7.169 | 6.727–8.377 | 0.580 | 0.585 | 3.23 | 0 |
| Rust CPU | Rust CPU | 8.287 | 7.643 | 6.811–7.775 | 0.545 | 0.549 | 3.22 | 0 |
| Rust CPU enlarged reply queue | C | 8.334 | 7.642 | 5.035–7.786 | 0.544 | 0.549 | 2.87 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 8.014 | 7.390 | 5.026–7.744 | 0.552 | 0.568 | 3.27 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.835 | 5.397 | 4.822–6.038 | 0.755 | 0.777 | 4.13 | 0 |
| C | Rust CPU | 6.935 | 6.452 | 4.458–6.618 | 0.630 | 0.650 | 3.86 | 0 |
| Rust CPU | C | 7.643 | 7.008 | 5.182–7.753 | 0.594 | 0.599 | 2.74 | 0 |
| Rust CPU | Rust CPU | 8.358 | 7.708 | 7.323–7.876 | 0.537 | 0.544 | 3.35 | 0 |
| Rust CPU enlarged reply queue | C | 8.413 | 7.714 | 4.164–8.428 | 0.539 | 0.544 | 2.80 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.991 | 7.369 | 5.615–7.543 | 0.556 | 0.569 | 3.50 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -8.0% | 1/3 | 29.78 → 26.49 | 3.62 → 3.40 | 0.76 → 0.68 | 3.74 → 2.94 | 7.49 → 16.35 |
| C | Rust CPU | +0.1% | 2/3 | 6.30 → 6.93 | 3.58 → 3.57 | 0.15 → 0.14 | 2.98 → 3.04 | 8.05 → 5.31 |
| Rust CPU | C | -2.2% | 0/3 | 26.00 → 28.44 | 2.22 → 1.86 | 0.82 → 0.81 | 6.45 → 6.25 | 33.89 → 39.30 |
| Rust CPU | Rust CPU | +0.8% | 1/3 | 12.04 → 6.46 | 2.80 → 3.05 | 0.11 → 0.11 | 6.63 → 6.58 | 10.85 → 10.07 |
| Rust CPU enlarged reply queue | C | +0.9% | 1/3 | 28.73 → 27.91 | 1.94 → 1.83 | 0.76 → 0.76 | 6.20 → 6.84 | 27.21 → 22.68 |
| Rust CPU enlarged reply queue | Rust CPU | -0.3% | 1/3 | 14.37 → 5.74 | 2.95 → 3.02 | 0.11 → 0.11 | 7.00 → 6.68 | 9.06 → 10.01 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 128 | 73.18 → 79.80 | 1.30 → 1.60 |
| C | Rust CPU | 17 → 17 | 33 → 33 | 34.97 → 34.76 | 2.63 → 2.59 |
| Rust CPU | C | 127 → 127 | 129 → 128 | 83.96 → 88.44 | 0.00 → 1.04 |
| Rust CPU | Rust CPU | 23 → 21 | 27 → 29 | 33.57 → 30.86 | 1.75 → 2.09 |
| Rust CPU enlarged reply queue | C | 127 → 127 | 128 → 127 | 77.01 → 79.13 | 1.01 → 0.43 |
| Rust CPU enlarged reply queue | Rust CPU | 21 → 22 | 28 → 28 | 31.64 → 33.61 | 1.58 → 2.15 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.00 → 5.00 | 16.68 → 16.48 | 4.21 → 3.57 | 22.16 → 19.43 | 22.78 → 22.22 |
| C | Rust CPU | 3.00 → 3.00 | 16.77 → 16.69 | 2.38 → 3.15 | 19.02 → 19.71 | 20.09 → 19.84 |
| Rust CPU | C | 129.00 → 129.00 | 1.74 → 1.77 | 3.07 → 2.22 | 4.86 → 4.39 | 7.23 → 6.63 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 6.95 → 5.32 | 2.97 → 3.58 | 10.69 → 8.04 | 15.10 → 15.40 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 2.17 → 1.74 | 2.86 → 2.78 | 4.89 → 4.45 | 6.21 → 7.04 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 11.61 → 6.69 | 3.54 → 3.66 | 15.47 → 9.79 | 16.20 → 13.02 |

## Rust to C

[Prior CSV](wsl-ltp-tail-focus-prior.csv) · [Updated CSV](wsl-ltp-tail-focus.csv)

### Rust to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 6.640 | 6.178 | 4.432–6.896 | 0.659 | 0.679 | 3.94 | 0 |

### Rust to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 5.507 | 5.124 | 4.053–6.850 | 0.798 | 0.819 | 4.06 | 0 |

### Rust to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | -17.1% | 3/15 | 14.48 → 13.48 | 3.60 → 3.66 | 0.14 → 0.14 | 3.02 → 3.24 | 5.43 → 8.79 |

### Rust to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 35.69 → 39.11 | 2.45 → 3.52 |

### Rust to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.00 → 4.00 | 16.99 → 16.63 | 3.09 → 3.16 | 19.98 → 19.79 | 23.13 → 22.66 |

## C to C

[Prior CSV](wsl-ltp-tail-cc-prior.csv) · [Updated CSV](wsl-ltp-tail-cc.csv)

### C to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.084 | 5.628 | 4.152–6.384 | 0.724 | 0.745 | 4.09 | 0 |

### C to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.519 | 5.103 | 4.485–6.472 | 0.801 | 0.822 | 4.07 | 0 |

### C to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -9.3% | 8/15 | 14.25 → 15.95 | 3.36 → 3.36 | 0.69 → 0.69 | 3.08 → 3.33 | 19.42 → 29.89 |

### C to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 71.13 → 72.59 | 1.09 → 1.12 |

### C to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 6.00 | 16.44 → 16.43 | 3.70 → 2.86 | 20.10 → 19.19 | 23.55 → 21.07 |

## Repeat matrix

[Prior CSV](wsl-ltp-tail-check-prior.csv) · [Updated CSV](wsl-ltp-tail-check.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.192 | 4.801 | 4.470–5.041 | 0.854 | 0.874 | 4.20 | 0 |
| C | Rust CPU | 6.840 | 6.364 | 5.877–6.753 | 0.638 | 0.659 | 3.68 | 0 |
| Rust CPU | C | 7.332 | 6.722 | 5.084–8.117 | 0.620 | 0.624 | 2.58 | 0 |
| Rust CPU | Rust CPU | 7.160 | 6.602 | 4.875–7.874 | 0.628 | 0.635 | 3.43 | 0 |
| Rust CPU enlarged reply queue | C | 8.574 | 7.862 | 5.190–8.159 | 0.529 | 0.534 | 2.91 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.158 | 6.601 | 6.288–7.894 | 0.621 | 0.635 | 3.51 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.100 | 4.716 | 4.496–5.571 | 0.871 | 0.889 | 4.06 | 0 |
| C | Rust CPU | 4.968 | 4.622 | 4.611–5.035 | 0.888 | 0.907 | 3.60 | 0 |
| Rust CPU | C | 7.262 | 6.658 | 5.114–6.790 | 0.623 | 0.630 | 2.76 | 0 |
| Rust CPU | Rust CPU | 6.447 | 5.946 | 4.702–6.585 | 0.692 | 0.705 | 3.38 | 0 |
| Rust CPU enlarged reply queue | C | 8.119 | 7.444 | 7.119–8.316 | 0.559 | 0.563 | 3.27 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 7.948 | 7.329 | 6.189–7.722 | 0.560 | 0.572 | 3.36 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -1.8% | 2/3 | 32.49 → 12.02 | 3.43 → 3.35 | 0.69 → 0.68 | 1.28 → 1.51 | 126.64 → 109.45 |
| C | Rust CPU | -27.4% | 0/3 | 13.33 → 13.15 | 3.42 → 3.37 | 0.11 → 0.12 | 2.71 → 2.76 | 6.79 → 7.90 |
| Rust CPU | C | -1.0% | 2/3 | 29.00 → 15.05 | 1.82 → 1.95 | 0.72 → 0.74 | 5.69 → 7.96 | 35.23 → 37.44 |
| Rust CPU | Rust CPU | -9.9% | 0/3 | 8.07 → 13.19 | 3.08 → 2.93 | 0.10 → 0.11 | 6.34 → 7.35 | 13.07 → 24.51 |
| Rust CPU enlarged reply queue | C | -5.3% | 2/3 | 28.45 → 13.37 | 2.09 → 2.10 | 0.75 → 0.76 | 5.62 → 7.02 | 26.02 → 21.50 |
| Rust CPU enlarged reply queue | Rust CPU | +11.0% | 1/3 | 17.95 → 13.82 | 3.04 → 2.93 | 0.10 → 0.10 | 6.52 → 7.11 | 10.05 → 10.32 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 70.67 → 72.21 | 1.41 → 1.17 |
| C | Rust CPU | 17 → 17 | 35 → 32 | 34.58 → 36.07 | 3.95 → 2.57 |
| Rust CPU | C | 127 → 127 | 128 → 129 | 73.64 → 85.23 | 0.00 → 0.00 |
| Rust CPU | Rust CPU | 21 → 23 | 25 → 29 | 33.72 → 44.03 | 4.02 → 2.26 |
| Rust CPU enlarged reply queue | C | 126 → 127 | 127 → 128 | 78.63 → 82.05 | 0.00 → 0.40 |
| Rust CPU enlarged reply queue | Rust CPU | 22 → 20 | 27 → 24 | 32.05 → 26.07 | 3.15 → 2.07 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 5.00 → 5.00 | 16.40 → 16.40 | 2.81 → 3.53 | 19.20 → 19.93 | 19.74 → 20.90 |
| C | Rust CPU | 3.00 → 4.00 | 17.10 → 16.43 | 3.11 → 3.06 | 20.73 → 19.28 | 21.02 → 20.04 |
| Rust CPU | C | 129.00 → 129.00 | 1.66 → 2.66 | 2.78 → 2.99 | 4.44 → 5.65 | 5.14 → 7.07 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 6.04 → 9.39 | 2.75 → 3.34 | 8.48 → 13.53 | 10.99 → 14.46 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.61 → 2.07 | 2.70 → 2.59 | 4.31 → 4.78 | 6.12 → 9.13 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 6.46 → 5.37 | 3.37 → 3.17 | 9.83 → 8.53 | 14.82 → 12.06 |

## C to C confirmation

[Prior CSV](wsl-ltp-tail-confirm-prior.csv) · [Updated CSV](wsl-ltp-tail-confirm.csv)

### C to C confirmation, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.282 | 5.811 | 3.856–6.257 | 0.701 | 0.722 | 4.13 | 0 |

### C to C confirmation, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.411 | 5.930 | 3.645–6.615 | 0.685 | 0.707 | 4.20 | 0 |

### C to C confirmation, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +2.0% | 9/15 | 30.17 → 29.19 | 3.42 → 3.47 | 0.68 → 0.70 | 3.31 → 3.48 | 14.58 → 16.48 |

### C to C confirmation, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 67.77 → 69.94 | 1.04 → 1.39 |

### C to C confirmation, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 4.00 | 16.63 → 16.71 | 2.79 → 2.84 | 19.21 → 19.61 | 20.90 → 22.00 |

## C to C repeat

[Prior CSV](wsl-ltp-tail-repeat-prior.csv) · [Updated CSV](wsl-ltp-tail-repeat.csv)

### C to C repeat, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.172 | 5.709 | 4.460–6.427 | 0.710 | 0.735 | 4.12 | 0 |

### C to C repeat, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.122 | 5.662 | 3.927–6.393 | 0.721 | 0.741 | 4.10 | 0 |

### C to C repeat, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -0.8% | 6/15 | 31.80 → 28.33 | 3.40 → 3.36 | 0.69 → 0.69 | 3.15 → 3.39 | 20.41 → 18.20 |

### C to C repeat, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 130 → 129 | 68.14 → 71.59 | 1.15 → 1.44 |

### C to C repeat, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 4.00 | 16.67 → 16.40 | 2.87 → 2.91 | 19.43 → 20.31 | 24.70 → 21.73 |

## C to C final

[Prior CSV](wsl-ltp-tail-last-prior.csv) · [Updated CSV](wsl-ltp-tail-last.csv)

### C to C final, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.088 | 5.631 | 3.917–6.428 | 0.725 | 0.745 | 4.06 | 0 |

### C to C final, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 6.695 | 6.193 | 3.970–6.626 | 0.658 | 0.677 | 4.03 | 0 |

### C to C final, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +10.0% | 8/15 | 31.43 → 18.84 | 3.34 → 3.32 | 0.68 → 0.68 | 3.20 → 3.14 | 19.27 → 25.41 |

### C to C final, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 68.98 → 67.74 | 1.11 → 1.07 |

### C to C final, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 5.00 | 16.54 → 16.56 | 3.09 → 2.70 | 19.64 → 19.39 | 25.41 → 24.39 |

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
lab=$(mktemp -d /tmp/ltp-tail.XXXXXXXX)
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
            base/bpnode) rev=97f36c5f0aecf1b081f3f1c6ce929a6ab0ac7384 ;;
            base/bplib) rev=18c3a89404cdb0d3392f4ba5598f708fc731b9d2 ;;
        esac
        git -C "$repo" archive "$rev" | tar -xf - -C "$root/$repo"
    done
    if [[ $version == base ]]; then
        prior=1165d4379e3e5fdee37fbc4e3c5c52c965843ede
        for file in bplib_ltp_cla.c bplib_ltp_cla.h storage_error_regression.c test_ltp.py; do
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
for series in check confirm repeat last; do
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
python3 scripts/ltp_drain.py "$lab/late.csv" --late --port 29400 --previous "$lab/base-trace" --build "$lab/qual-trace"
python3 scripts/ltp_drain.py "$lab/workers.csv" --workers --port 30500 "${pair[@]}"
python3 scripts/compare_ltp.py --port 31100 --c-to-c --previous "$lab/base-repeat" --build "$lab/qual-repeat"
python3 scripts/compare_ltp.py --port 31900 --c-to-c --previous "$lab/base-last" --build "$lab/qual-last"
python3 scripts/ltp_drain.py docs/wsl-ltp-tail-stages.csv
python3 scripts/ltp_drain.py docs/wsl-ltp-tail-late.csv
python3 scripts/ltp_drain.py docs/wsl-ltp-tail-workers.csv --workers
PYTHONPATH=scripts python3 -c 'from pathlib import Path; import ltp_drain; ltp_drain.pooled(Path("docs"), "tail")'
python3 scripts/test_compare_ltp.py
```

The base and qual directories contain c-c.csv, ltp.csv and rust-c.csv.
The check directory reuses the same binaries to produce a second
ltp.csv. The confirm, repeat and last directories each add a c-c.csv.
The recorded run reused the baseline Rust hosts in updated builds. The commands rebuild them for convenience.
The paired driver checks both Rust executables for byte equality and
requires changed native modules when the corresponding custody or
BPNode sources change. Use the [component and integration steps](wsl-ltp-admission.md#reproduce)
with this checkout and lab directory. Add
`coverage-bpnode-bpnode_{app,task,notif}-testrunner` and
`coverage-bplib_stor-testrunner` to the component targets. Use the
BPNode filter `coverage-bpnode-bpnode_(cla_in|maint|app|task|notif)`
and the BPLib filter `bplib_qm_wakeup|^coverage-bplib_(ct|stor)`. Run tests separately from the timings.
