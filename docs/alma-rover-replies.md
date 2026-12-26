# Signed custody responses on a pipelined lunar link

26 December 2026 UTC · AlmaLinux 10.3 · [Trial matrix](alma-rover-replies.jsonl) · [Previous Rust build](alma-rover-replies-before.jsonl) · [Packet comparison](alma-rover-replies-packets.jsonl)

**Rust sent each science record once in every positive trial.** With
three sessions, the previous build used 20–21 forward sessions for
13 records. The updated build used 13 and reduced median time to clear
all three flows by 17.5%. Science delivery stayed near 21 kbps. The
benefit came from freeing the shared radio sooner and sending fewer
duplicate bundles. No timer, queue limit, command weight or key policy
changed.

The project code, tests, documentation and accompanying measurement
files are available under the [Apache License, Version 2.0](../LICENSE)
(SPDX `Apache-2.0`). See [NOTICE](../NOTICE) and [third-party
attribution](../THIRD_PARTY.md) for components with their own terms.

## Why the queue fell behind

The receiver generates a custody response after durable admission. A
single return worker collects compatible positive dispositions, signs
the envelope with the upstream key and runs a reliable reverse LTP
session. On the Earth link, even an unloaded report round trip takes
at least 2.6 seconds. The next queued response can therefore be much
older than its 25 ms collection deadline when the worker returns.

[Previous Rust](https://github.com/banderson777/bpsec-bplib-rust/commit/2360f6ab40c716946711b0be1352d88751c0ff95)
checked that deadline before looking for a second queued entry. An
overdue response went out alone, blocking the next collection for
another round trip. The backlog could keep valid signed responses
from reaching the source before its eight-second custody deadline.

[Updated Rust](https://github.com/banderson777/bpsec-bplib-rust/commit/5310b03ee9ce7ed76e0748c35c9c184b81c54858)
takes immediately available entries up to the configured group cap.
Only an empty queue invokes the remaining wait budget measured from
the first enqueue. An overdue entry never starts another wait. This
keeps the worker bounded and preserves the single-entry default. No
parallel signer, extra queue, or additional key authority is required.

The [Rust configuration guide](https://github.com/banderson777/bpsec-bplib-rust/blob/5310b03ee9ce7ed76e0748c35c9c184b81c54858/docs/ltp-custody.md#aggregate-committed-custody-responses)
describes the settings. Science and suit receivers used a 64-slot
queue, `RUST_BPNODE_LTP_REPLY_BATCH=8` and
`RUST_BPNODE_LTP_REPLY_WAIT_MS=25`. Commands used individual replies.

## Same-host Rust comparison

Three live trials per build at width three. Values are medians except
for the maximum sampled peak PSS and the range of session counts.

| Measurement | Previous Rust | Updated Rust |
| --- | ---: | ---: |
| Forward science sessions | 20–21 | 13 |
| Signed reverse sessions | 14 | 6 |
| Science UDP bytes, both directions | 90,760 | 57,488 |
| Science UDP useful fraction | 54.16% | 85.50% |
| Whole-radio IPv4 useful fraction | 75.51% | 80.39% |
| Science goodput, kbps | 21.00 | 20.97 |
| Suit goodput, kbps | 43.43 | 45.47 |
| First command, ms | 1,401 | 1,404 |
| Science hop p50 / p95, ms | 1,884 / 3,005 | 2,409 / 3,023 |
| Rover CPU, one core | 1.61% | 1.62% |
| Rover CPU time, seconds | 0.675 | 0.560 |
| Ready / peak rover PSS, MiB | 6.58 / 11.69 | 5.56 / 10.61 |
| Writes, MiB | 3.39 | 3.28 |
| Time to stable clearance, seconds¹ | 42.00 | 34.65 |

¹ The clock stops at the first empty observation. A separate 3.6 s
stability check must also pass. The old hop distribution includes
additional sessions, so the 525 ms increase in median science hop time
is not a comparison of identical packets. The p95 moved by 18 ms.

**Transport repeats remain.** An additional pair of three-session runs
counted type-3 end-of-block checkpoints after the first within each
forward engine/session pair. Both builds repeated seven science
checkpoints and sent zero type-1 repair checkpoints. The old build
started 21 science sessions, the update 13. At the science hop p95,
about three seconds have already passed when the receiver submits
its report. The 1.3 s return propagation alone can carry that report
past the 3.6 s checkpoint deadline. Batching signed BP responses
cannot prevent those separate LTP deadlines. Only the additional
pair includes these counters.

## Full rover matrix

The [pipelined rover workload](alma-rover-pipeline.md) has seven BP
workers and one 128 kbps half-duplex radio per trial. IPN 20 sends
12 × 4 KiB science files to 50, forwards 48 × 4 KiB from 10 to 40
and receives two 256-byte commands from 50. Each flow includes an EOF
record. Only the science transmitter changes window size. Both science
endpoints permit 16 active sessions. Weights are 1/1/4, with 25% command
reservation and 128 slots per class. Every positive trial included at
least 18 command transmissions contending with bulk traffic. Both
commands and their EOF finished during both bulk transfers.

| Link | One way | Checkpoint and report | BP retry |
| --- | ---: | ---: | ---: |
| Rover ↔ MOC | 1,300 ms | 3,600 ms | 8,000 ms |
| Suit → rover | 1 ms | 1,000 ms | 1,000 ms |
| Rover → orbiter | 8 ms | 1,000 ms | 1,000 ms |

Live rows summarize three trials. Restarts are one trial each. First
and burst measure command release to record zero and to all records
including EOF. Goodput counts each useful byte once through publication.
Recovery measures orbiter relaunch through final suit publication.

CPU uses 100% per logical CPU. Rover includes the radio and three
co-located BP workers. All adds four remote workers. CPU and Linux
write_bytes charges run from bulk release to observed clearance,
excluding startup before restart readiness. Writes include the
application, storage and instrumentation. PSS is median ready and
maximum observed peak, sampled about every 25 ms with gaps at restart.

LTP over UDP was the only CLA. IPv4 efficiency credits each useful byte
per hop and includes 28 bytes per datagram. Link efficiency includes
both directions at UDP payload level. Hop latency runs from first
segment submission to first report submission, including outbound
queuing and propagation. It excludes the trip back and the independent
signed custody exchange. The hop table gives medians of live-run
quantiles and efficiency.

| Mode | Stack | Window | First ms | Burst s | Cmd queue p95 ms | Science kbps | Suit kbps | Command kbps | Recovery s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 1 | 1378 | 6.797 | 60.3 | 9.93 | 46.24 | 0.603 | — |
| live | C | 2 | 1406 | 6.790 | 63.2 | 16.25 | 45.57 | 0.603 | — |
| live | C | 3 | 1415 | 6.765 | 64.6 | 20.82 | 44.45 | 0.605 | — |
| live | Rust | 1 | 1417 | 6.872 | 70.7 | 9.99 | 46.56 | 0.596 | — |
| live | Rust | 2 | 1382 | 6.758 | 64.5 | 16.36 | 45.70 | 0.606 | — |
| live | Rust | 3 | 1404 | 6.830 | 65.9 | 20.97 | 45.47 | 0.600 | — |
| restart | C | 1 | 1441 | 6.893 | 66.6 | 9.86 | 44.55 | 0.594 | 24.50 |
| restart | C | 2 | 1432 | 6.939 | 65.0 | 16.20 | 44.25 | 0.590 | 24.68 |
| restart | C | 3 | 1414 | 6.759 | 66.9 | 20.88 | 43.48 | 0.606 | 25.50 |
| restart | Rust | 1 | 1426 | 6.876 | 76.1 | 10.02 | 45.31 | 0.596 | 23.95 |
| restart | Rust | 2 | 1380 | 6.712 | 46.3 | 16.43 | 44.58 | 0.610 | 24.66 |
| restart | Rust | 3 | 1371 | 6.777 | 72.9 | 20.93 | 44.31 | 0.604 | 24.26 |

| Mode | Stack | Window | CPU % rover / radio / all | PSS MiB ready / peak | Writes MiB | IPv4 useful % | Drain s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| live | C | 1 | 4.31 / 0.13 / 9.44 | 61.52 / 66.42 | 3.13 | 81.00 | 41.96 |
| live | C | 2 | 4.32 / 0.17 / 9.61 | 61.53 / 66.15 | 2.94 | 80.57 | 34.55 |
| live | C | 3 | 4.25 / 0.17 / 9.42 | 61.48 / 66.32 | 3.01 | 78.78 | 35.42 |
| live | Rust | 1 | 1.58 / 0.14 / 3.65 | 5.53 / 11.33 | 3.38 | 81.54 | 40.71 |
| live | Rust | 2 | 1.62 / 0.17 / 3.70 | 5.55 / 10.58 | 3.29 | 80.80 | 34.47 |
| live | Rust | 3 | 1.62 / 0.16 / 3.69 | 5.56 / 10.61 | 3.28 | 80.39 | 34.65 |
| restart | C | 1 | 4.29 / 0.15 / 9.40 | 61.55 / 66.83 | 3.24 | 78.01 | 42.25 |
| restart | C | 2 | 4.21 / 0.18 / 9.09 | 61.51 / 66.15 | 3.07 | 77.87 | 35.93 |
| restart | C | 3 | 4.27 / 0.19 / 9.21 | 61.51 / 66.30 | 3.12 | 76.45 | 36.55 |
| restart | Rust | 1 | 1.53 / 0.15 / 3.47 | 5.39 / 10.89 | 3.41 | 79.74 | 40.58 |
| restart | Rust | 2 | 1.93 / 0.20 / 4.27 | 5.44 / 10.58 | 3.34 | 79.00 | 35.34 |
| restart | Rust | 3 | 1.93 / 0.19 / 4.33 | 5.42 / 10.61 | 3.32 | 78.44 | 35.56 |

| Stack | Window | IPN link | p50 ms | p95 ms | UDP useful % |
| --- | --- | --- | ---: | ---: | ---: |
| C | 1 | 20→50 | 1871.5 | 1910.8 | 86.16 |
| C | 1 | 10→20 | 592.4 | 873.1 | 86.39 |
| C | 1 | 20→40 | 352.6 | 655.6 | 86.26 |
| C | 1 | 50→20 | 1361.6 | 1398.9 | 24.15 |
| C | 2 | 20→50 | 1982.1 | 2504.0 | 85.99 |
| C | 2 | 10→20 | 611.6 | 1001.9 | 85.97 |
| C | 2 | 20→40 | 341.0 | 639.8 | 85.74 |
| C | 2 | 50→20 | 1368.5 | 1392.0 | 24.15 |
| C | 3 | 20→50 | 2423.5 | 3049.3 | 71.63 |
| C | 3 | 10→20 | 605.1 | 1151.9 | 85.79 |
| C | 3 | 20→40 | 349.7 | 650.2 | 85.73 |
| C | 3 | 50→20 | 1370.3 | 1388.5 | 24.13 |
| Rust | 1 | 20→50 | 1830.5 | 1884.8 | 86.59 |
| Rust | 1 | 10→20 | 356.1 | 779.9 | 87.18 |
| Rust | 1 | 20→40 | 401.8 | 641.8 | 86.55 |
| Rust | 1 | 50→20 | 1380.4 | 1401.6 | 24.98 |
| Rust | 2 | 20→50 | 2261.7 | 2477.1 | 84.38 |
| Rust | 2 | 10→20 | 344.9 | 637.3 | 86.43 |
| Rust | 2 | 20→40 | 531.9 | 896.0 | 86.27 |
| Rust | 2 | 50→20 | 1360.8 | 1364.1 | 24.98 |
| Rust | 3 | 20→50 | 2409.0 | 3022.8 | 85.50 |
| Rust | 3 | 10→20 | 317.9 | 645.1 | 86.62 |
| Rust | 3 | 20→40 | 397.9 | 893.4 | 84.77 |
| Rust | 3 | 50→20 | 1380.1 | 1388.6 | 24.98 |

## Security, recovery and deployment

* **Durability and security.** All 24 positive matrix trials required
  byte equality, stable drain and command overlap. Each two-second
  orbiter outage included a hard restart of the transit worker and
  verification of four committed custody IDs across restart. This
  exercises relay recovery. The science source stayed up. The relay
  had no payload key. The six negative controls rejected the wrong
  command encryption key and the wrong science custody verifier,
  delivered no unauthorized command or receipt and retained both
  offers while valid flows progressed.
* **Aggregation boundary.** Only locally generated compatible
  acceptances share a signed response. The encoder preserves gaps,
  deduplicates IDs and retains the oldest creation time. Incompatible
  authorities fall back to independent signed envelopes. LTP reports
  cannot release BP custody. A full queue still returns backpressure.
  No database-locked, would-block or connection-refused messages
  appeared in the positive matrix runs.
* **Platform sizing.** The radio queue peaked at 31 packets. A small
  rover can cap the waiting queue and group independently and budget
  memory for the group held during transmission. Width three retains
  the science-rate advantage on this link. For ground and cloud
  deployments, monitor signed response backlog, per-contact thread
  count, storage writes and transport repeats before raising concurrency.
  No energy, flash-wear or flight-hardware measurements were made.
* **Comparison limits.** The unchanged [C build](https://github.com/banderson777/bp/commit/8ec08580af3cc0726d7bb7c6bce01c167f6979f0)
  opened 15–17 science sessions at width three in live trials and 16
  during restart. The prior campaign saw 13 in the live C trials. This
  run does not establish a C code regression. Concurrent simulated
  radios, builds and other projects can contend for resources. Guest
  one-minute load readings ranged from 1.17 to 2.27 across the matrix.
  The packet comparison was separate from the three-run medians.
* **Environment.** AlmaLinux 10.3, four vCPUs, kernel
  6.12.0-264.25.1.el10_3.x86_64, XFS and Rust 1.100.1. The guest
  reported FIPS enabled and SELinux enforcing. The development
  harness ran in the guest user's unconfined domain. This run does
  not certify a module or qualify the confined SELinux deployment.

AlmaLinux passed 140 Rust tests and 27 C regressions. The Rust example's
ignored mixed file fixture ran via the rover driver. Separate EPP and
LTP feature builds passed. Both scheduler implementations produced identical
4,097-line test transcripts. A delayed-report regression exercises an
overdue queue, duplicate sequence numbers, an unacknowledged gap and
a capped tail. The mixed-authority case verifies separate envelopes.

## Reproduce

Use the [previous build prerequisites](alma-rover.md#reproduce) with
the integration checkout at this report and the linked Rust revision.
Keep previous and updated output directories separate. The original
campaign reused the unchanged C binaries and rebuilt the Rust host
with the same release options. A clean rebuild of both profiles is
shown below. Reserve the indicated loopback bases through base + 155.
The baseline command runs three previous-build controls. Each current stack and window uses its own process and ports.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = 5310b03ee9ce7ed76e0748c35c9c184b81c54858
test "$(git -C bpnode rev-parse HEAD)" = 8ec08580af3cc0726d7bb7c6bce01c167f6979f0
export T=$(mktemp -d /var/tmp/reply.XXXXXXXX)
git clone --local --no-checkout "$RUST_REPO" "$T/old"
git -C "$T/old" checkout --detach 2360f6ab40c716946711b0be1352d88751c0ff95
build_rover_profile() (
    export OUT="$1" RUST_REPO="$2"
    mkdir "$OUT"
    LTP_FIVE=1 LTP_DIRECT=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
    bash scripts/build_rover_radio.sh
)
build_rover_profile "$T/original" "$T/old"
build_rover_profile "$T/mission" "$RUST_REPO"
cc -O2 -Wall -Wextra -Werror -shared -fPIC scripts/cla_meter.c -o "$T/hops.so"
export LD_LIBRARY_PATH="$T/mission/native/integration:$T/mission/src/BSL/build/default/src:$QCBOR/lib:${LD_LIBRARY_PATH:-/usr/lib64}"
python3 -u scripts/rover.py "$T/original" "$T/hops.so" "$T/baseline.jsonl" --radio --rounds 3 --arms Rust --modes live --port 34400 --tx-window 3 >"$T/baseline.log" 2>&1 &
pids=($!)
for spec in C:1:33000 Rust:1:33200 C:3:33400 Rust:3:33600 C:2:33800 Rust:2:34000; do
    IFS=: read -r arm width port <<<"$spec"
    (
        for mode in live restart; do
            rounds=3
            modes=(live)
            if [[ $mode == restart ]]; then
                rounds=1
                modes=(restart negative)
            fi
            name="$T/$arm-$width-$mode"
            python3 -u scripts/rover.py "$T/mission" "$T/hops.so" "$name.jsonl" \
                --radio --rounds "$rounds" --arms "$arm" --modes "${modes[@]}" \
                --port "$port" --tx-window "$width" >"$name.log" 2>&1 || {
                tail -18 "$name.log"
                exit 1
            }
        done
    ) &
    pids+=("$!")
done
rc=0
for pid in "${pids[@]}"; do wait "$pid" || rc=1; done
test "$rc" = 0
cat "$T"/{C,Rust}-*-*.jsonl >"$T/matrix.jsonl"
python3 scripts/report_rover_radio.py --pipeline "$T/matrix.jsonl"
python3 -u scripts/rover.py "$T/original" "$T/hops.so" "$T/previous.jsonl" --radio --rounds 1 --arms Rust --modes live --port 34600 --tx-window 3 >"$T/previous.log" 2>&1 &
pid=$!
python3 -u scripts/rover.py "$T/mission" "$T/hops.so" "$T/updated.jsonl" --radio --rounds 1 --arms Rust --modes live --port 34800 --tx-window 3 >"$T/updated.log" 2>&1
wait "$pid"
RADIO_DIR="$T/mission" python3 scripts/test_rover_radio.py
ROVER_BSL="$T/mission/native/integration/libbplib_bsl_security.so" python3 scripts/test_rover.py
```

The published JSON Lines files add the SPDX license identifier to
each row. The packet file also identifies the previous and updated
runs. The driver now records checkpoint counters on every run.
