# C receiver latency with one-second LTP custody

23 December 2026 UTC · [Earlier Rust scheduling study](wsl-ltp-gaps.md) · [C change](https://github.com/banderson777/bplib/commit/5148962ecf0d5fd914b217f69a28154078b4c1ba) · [AlmaLinux adapter comparison](alma-cla-pairs.md)

**The C receiver was holding a partial compressed custody signal (CCS)
after the sender had finished.** Across 15 additional Rust-to-C pairs,
the median time from the last data send to the last outbound CCS
fell from 229.67 to 114.47 ms. After that response, the Rust sender
took a median 3.08 ms to reach observed custody drain. File goodput
improved in 14 of 15 pairs.

| Sender → receiver | Pairs | Prior file Mbit/s | Updated file Mbit/s | Change | Faster pairs | Worst post-data wait, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rust CPU → C | 15 | 3.557 | 4.013 | +12.8% | 14 | 331.12 → 129.81 |
| C → C | 15 | 3.608 | 4.143 | +14.8% | 8 | 371.95 → 175.12 |

**C-to-C throughput was variable.** The median post-data wait fell only
from 163.52 to 156.16 ms in that series. The shorter three-pair matrix
had a 2.6% C-to-C goodput decline. Its long tail also shrank. The
difference of median file rates does not describe a typical paired
speedup. In particular, the two endpoints can hit different phases of
the cFS wake cycle. With stock Rust receiving in the three-pair matrix,
updated C sent 8.301 Mbit/s and unchanged Rust CPU sent 7.679 Mbit/s.
C receivers remain slower than Rust receivers here.

## Mechanism and scope

* BPLib compresses contiguous accepted sequence numbers into ranges.
  A long range can stay below the encoded-size threshold. The demo's
  collection timer is 1,000 ms, capped at one quarter of the 1,000 ms
  retry interval. A partial collection could wait up to that 250 ms
  budget and a subsequent maintenance pass, even when the link went
  quiet. The old check also skipped collections started at monotonic
  zero and used a strict greater-than comparison.
* The receiver records the latest successful addition under the custody
  lock. For LTP contacts with a nonzero retry interval up to 1,000 ms,
  the first maintenance check after 25 ms of inactivity may submit
  the collection. During continuous arrivals the original absolute
  limit still applies. Both limits include equality. The idle rule is
  disabled for longer delays and other CLA types. A clock rollback
  makes a populated collection due. An invalid current time defers it.
* The size and range limits, durable commit before acceptance, queued
  signal retry, signing, peer verification and release checks remain.
  No retry interval was shortened. Rebuild all native consumers because
  the in-memory open collection gained a timestamp. The wire and
  database formats are unchanged.
* The idle threshold starts at the **collection update**. Packet
  admission, storage, worker wakes, CCS generation and forwarding also
  consume time. The 25 ms setting does not bound end-to-end latency.
  The remaining roughly 115–121 ms to transmit a response has not been
  apportioned across those stages. An idle flush can increase reverse
  traffic on bursty contacts. Both focused series retained a median of
  four reverse checkpoints with each build.

## Measurements and test controls

The Ubuntu WSL loopback [driver](../scripts/compare_ltp.py) transfers
128 × 4,096 application bytes plus EOF with AES-256-GCM data, signed
HMAC-SHA-512 custody responses, SQLite persistence, 1,024-byte LTP
segments, CPU-only Rust and one-second retransmission timers. The C
mission runs native cFS and Rust uses the host BPNode workers. Both
builds used byte-identical Rust host executables including the enlarged
reply queue control. The direct route pins data from IPN 10 to 50
and the reverse signal from 50 to 10. The driver alternates the first
build by round and by focused pair. The matrix contains three trials
of each sender/receiver pairing per build, followed by 15 additional
pairs for each sender to C. All 96 timed transfers in this series
passed content and stable custody-drain checks with 129 data
checkpoints per transfer.

File goodput counts 524,288 bytes once from feed release through
observed sender custody drain. UDP rates count successful outbound
datagram payloads at the source, including control traffic. See the
[metric definitions](wsl-ltp.md#reading-the-rates). The sender sync
columns count completed sync calls on the send thread within intervals
from report ACK to the next data send.

For the reverse measurement the same monotonic send shim runs at
the receiver. It records the last successful type 3 send to the
dedicated CCS port before observed drain. Forward data checkpoints
and reverse type 8 reports are distinct from this signal. Subtract
timestamps **within each trial** before taking medians. The first
interval includes forward transit and receiver work. The second
includes return transit, verification, release and controller polling.
Components summarized independently need not sum to the median total.
The trace contains timing, lengths, segment types and ports only.

An earlier [source-only meter run](ltp-ccs-initial/) also completed
96 transfers. In its focused samples Rust-to-C goodput rose 5.5%
and C-to-C rose 10.8%. The corresponding median post-data waits
fell from 226 to 124 ms and 240 to 161 ms. Those runs lack receiver
timestamps and are kept separate. Two incomplete C-to-C attempts
during fixture work were excluded. The second logged repeated
outbound CCS rejection after the ordinary integration build restored
the five-node security mapping in a benchmark tree. The first did
not retain enough diagnostics to prove its cause. Restoring the
direct-route fixture and rebuilding its library resolved the rejection.
Paired C runs now check both fixture sources and library freshness.
Use separate trees for ordinary integration tests and timing builds.

## Full matrix

[Prior CSV](wsl-ltp-ccs-prior.csv) · [Updated CSV](wsl-ltp-ccs.csv)

### Prior C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.717 | 4.364 | 3.323–4.366 | 0.804 | 0.961 | 5.52 | 0 |
| C | Rust CPU | 3.818 | 3.552 | 3.501–4.482 | 0.859 | 1.181 | 5.60 | 0 |
| Rust CPU | C | 8.985 | 8.238 | 6.369–8.324 | 0.489 | 0.509 | 3.36 | 0 |
| Rust CPU | Rust CPU | 8.059 | 7.432 | 7.268–7.664 | 0.549 | 0.564 | 3.32 | 0 |
| Rust CPU enlarged reply queue | C | 8.619 | 7.902 | 7.893–7.928 | 0.515 | 0.531 | 3.17 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 8.494 | 7.833 | 7.770–7.834 | 0.526 | 0.535 | 3.18 | 0 |

### Updated C build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.596 | 4.251 | 4.056–4.268 | 0.838 | 0.987 | 5.71 | 0 |
| C | Rust CPU | 4.341 | 4.039 | 3.796–4.428 | 0.908 | 1.038 | 5.93 | 0 |
| Rust CPU | C | 9.053 | 8.301 | 7.204–8.710 | 0.500 | 0.505 | 3.17 | 0 |
| Rust CPU | Rust CPU | 8.326 | 7.679 | 7.292–7.923 | 0.538 | 0.546 | 3.38 | 0 |
| Rust CPU enlarged reply queue | C | 8.277 | 7.589 | 7.571–7.900 | 0.534 | 0.553 | 3.47 | 0 |
| Rust CPU enlarged reply queue | Rust CPU | 8.671 | 7.997 | 7.620–8.265 | 0.515 | 0.525 | 3.18 | 0 |

### Paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | -2.6% | 1/3 | 26.91 → 26.67 | 4.74 → 4.92 | 0.75 → 0.80 | 2.38 → 2.41 | 6.48 → 3.70 |
| C | Rust CPU | +13.7% | 2/3 | 6.31 → 6.31 | 5.42 → 5.67 | 0.13 → 0.13 | 2.76 → 2.95 | 5.57 → 5.55 |
| Rust CPU | C | +0.8% | 2/3 | 25.65 → 26.50 | 2.11 → 2.04 | 0.77 → 0.80 | 3.22 → 2.99 | 6.69 → 6.81 |
| Rust CPU | Rust CPU | +3.3% | 2/3 | 7.58 → 5.61 | 2.98 → 2.92 | 0.11 → 0.10 | 6.63 → 6.14 | 10.31 → 9.52 |
| Rust CPU enlarged reply queue | C | -4.0% | 0/3 | 27.93 → 25.79 | 2.03 → 2.29 | 0.80 → 0.75 | 3.65 → 3.58 | 6.92 → 6.68 |
| Rust CPU enlarged reply queue | Rust CPU | +2.1% | 2/3 | 6.38 → 6.04 | 2.88 → 2.89 | 0.10 → 0.10 | 5.01 → 6.23 | 11.35 → 8.04 |

### Sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 128 | 70.11 → 71.17 | 1.02 → 1.18 |
| C | Rust CPU | 17 → 17 | 33 → 32 | 32.44 → 35.54 | 2.32 → 2.62 |
| Rust CPU | C | 128 → 128 | 129 → 129 | 83.87 → 85.52 | 1.05 → 1.03 |
| Rust CPU | Rust CPU | 21 → 23 | 22 → 26 | 27.46 → 28.67 | 2.54 → 1.85 |
| Rust CPU enlarged reply queue | C | 128 → 128 | 128 → 129 | 84.03 → 84.52 | 0.99 → 1.21 |
| Rust CPU enlarged reply queue | Rust CPU | 20 → 21 | 23 → 25 | 23.41 → 27.85 | 1.64 → 1.12 |

### Reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.00 → 4.00 | 112.26 → 120.05 | 46.53 → 28.08 | 158.22 → 153.01 | 379.35 → 162.13 |
| C | Rust CPU | 4.00 → 4.00 | 318.56 → 115.67 | 3.71 → 3.73 | 322.28 → 118.13 | 330.17 → 130.00 |
| Rust CPU | C | 129.00 → 129.00 | 1.51 → 1.86 | 18.91 → 8.82 | 20.38 → 10.36 | 23.39 → 24.71 |
| Rust CPU | Rust CPU | 129.00 → 129.00 | 12.65 → 4.12 | 3.21 → 3.67 | 15.86 → 7.78 | 17.49 → 8.83 |
| Rust CPU enlarged reply queue | C | 129.00 → 129.00 | 1.60 → 1.63 | 13.84 → 17.48 | 15.44 → 19.04 | 17.86 → 22.05 |
| Rust CPU enlarged reply queue | Rust CPU | 129.00 → 129.00 | 6.28 → 5.91 | 3.33 → 3.35 | 8.95 → 9.26 | 14.80 → 17.51 |

## Rust to C

[Prior CSV](wsl-ltp-ccs-focus-prior.csv) · [Updated CSV](wsl-ltp-ccs-focus.csv)

### Rust to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 3.824 | 3.557 | 3.418–4.332 | 0.899 | 1.179 | 6.02 | 0 |

### Rust to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 4.313 | 4.013 | 3.583–4.409 | 0.922 | 1.045 | 6.05 | 0 |

### Rust to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | +12.8% | 14/15 | 6.91 → 6.94 | 5.65 → 5.66 | 0.13 → 0.12 | 2.95 → 2.96 | 5.78 → 7.50 |

### Rust to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | Rust CPU | 17 → 17 | 33 → 33 | 36.32 → 37.00 | 2.84 → 3.21 |

### Rust to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Rust CPU | 4.00 → 4.00 | 229.67 → 114.47 | 3.87 → 3.08 | 233.47 → 120.31 | 331.12 → 129.81 |

## C to C

[Prior CSV](wsl-ltp-ccs-cc-prior.csv) · [Updated CSV](wsl-ltp-ccs-cc.csv)

### C to C, prior c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 3.901 | 3.608 | 3.256–4.486 | 0.879 | 1.162 | 5.55 | 0 |

### C to C, updated c build

| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | Checkpoint gap ms | Extra checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.480 | 4.143 | 3.195–4.357 | 0.857 | 1.012 | 5.81 | 0 |

### C to C, paired timing

| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | ACK to next data ms | ACK to next p95 ms | ACK to next max ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | +14.8% | 8/15 | 26.63 → 27.53 | 4.82 → 4.92 | 0.74 → 0.76 | 2.41 → 2.41 | 6.41 → 6.55 |

### C to C, sender sync timing

| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |
| --- | --- | ---: | ---: | ---: | ---: |
| C | C | 128 → 128 | 129 → 129 | 75.62 → 78.60 | 1.10 → 1.24 |

### C to C, reverse custody timing

| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | Data to drain ms | Max data to drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | C | 4.00 → 4.00 | 126.77 → 120.79 | 34.75 → 32.81 | 163.52 → 156.16 | 371.95 → 175.12 |

## Reproduction on Ubuntu WSL

Use the [Linux prerequisites](wsl-ltp.md#reproduce-on-ubuntu-wsl)
and this integration checkout with recursively initialized submodules. Set
absolute QCBOR and MLIB paths, Rust 1.96.0, an adjacent Rust checkout
at [8b588d6](https://github.com/banderson777/bpsec-bplib-rust/commit/8b588d6315bae7ec7d18e9dfe789cbc6d82d3264)
and free loopback ports. Use two private exports to avoid changing
submodule pins or editing the working checkout. BPLib needs both
commits locally. BPNode stays at 97ab0982.

```bash
set -euo pipefail
umask 077
export RUSTUP_TOOLCHAIN=1.96.0
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = 8b588d6315bae7ec7d18e9dfe789cbc6d82d3264
lab=$(mktemp -d /tmp/ltp-ccs.XXXXXXXX)
unshare --user --map-current-user --ipc -- true
for version in base qual; do
    root="$lab/$version-export"
    mkdir "$root" "$lab/$version"
    git archive HEAD | tar -xf - -C "$root"
    tar --exclude=.git -cf - cfs-bundle | tar -xf - -C "$root"
    for repo in BSL bpnode bplib; do
        rev=$(git rev-parse "HEAD:$repo")
        if [[ $repo = bplib && $version = base ]]; then
            rev=35eb816c909ba365d3fbf464db992e94c90e3bac
        fi
        git -C "$repo" archive "$rev" | tar -xf - -C "$root/$repo"
    done
    OUT="$lab/$version" LTP_DIRECT=1 bash "$root/scripts/build_secure.sh"
done
export LD_LIBRARY_PATH="$QCBOR/lib"
pair=(--previous "$lab/base" --build "$lab/qual")
python3 scripts/compare_ltp.py "${pair[@]}"
python3 scripts/compare_ltp.py "${pair[@]}" --rust-to-c --port 22200
python3 scripts/compare_ltp.py "${pair[@]}" --c-to-c --port 23000
python3 scripts/test_compare_ltp.py
```

Each build receives ltp.csv, rust-c.csv and c-c.csv. For offline
regeneration use `--previous PRIOR.csv --csv UPDATED.csv` with the same
direction option. The offline tests compare the tables with the CSVs
and reject missing trials, invalid reverse timing and bad counters.

The [component test procedure](review-2026-12-14.md) passed
`coverage-bplib_ct-testrunner` including contact selection with
1 s LTP, 5 s LTP and 1 s TCP settings. All 40 integration tests
passed with the ordinary route and client fixtures. The storage error
CCS range case covers 24 vs 25 ms inactivity, continuous activity at
the absolute limit, disabled idle timing, zero start, clock rollback,
invalid time and empty collections. The direct-route export initially
lacked the client test and used a different peer map, so use the
[ordinary integration build](build-and-test.md) for that suite.
