# Preventing premature science checkpoint repeats on a shared lunar radio

26 December 2026 UTC · AlmaLinux 10.3 · [Rover matrix](alma-rover-checkpoints.jsonl) · [Unpaced Rust controls](alma-rover-checkpoints-before.jsonl) · [Rate pilots](alma-rover-checkpoints-rates.jsonl)

**At three concurrent sessions, Rust repeated 7, 8 and 7 science
checkpoints before the change and zero in each paced trial.** The
longest observed wait for a science report fell from 4.54 to 3.43 s
under the same 3.60 s checkpoint timer. The tradeoff was 1.3% lower
median science goodput. The same Rust build passed the relay restart
and authentication rejection controls.

The original code, documentation, tests and published measurement files
are available under the [Apache License, Version 2.0](../LICENSE) (SPDX
`Apache-2.0`). See [NOTICE](../NOTICE) and [third-party attribution](../THIRD_PARTY.md).
External implementations and the separately supplied test driver retain
their own terms.

## What triggered the repeats

The [previous experiment](alma-rover-replies.md) eliminated redundant
whole-bundle custody offers. A type-3 end-of-block checkpoint still
repeated inside some sessions. In the unpaced build, several workers
submitted entire protected bundles nearly simultaneously. Each worker
started its report timer when it submitted its checkpoint to UDP.
Those datagrams still had to share the radio with other sessions,
suit traffic, commands and their return traffic.

We correlated socket submissions by engine and session at both ends.
The first report ACK emitted by the data sender bounds how long it
took to receive and process a report. It includes local processing and
is not an exact packet arrival timestamp. With 1,300 ms of return
propagation, a receiver report submitted more than 2,300 ms after
checkpoint submission cannot reach the sender before 3,600 ms. Return
serialization and queuing reduce that budget further.

* The 39 unpaced science sessions had **22 late reports** by that
  conservative test. The same 22 sessions passed 3,600 ms before
  the ACK. First checkpoint repeats clustered at 3,600–3,602 ms.
  No type-1 repair checkpoints appeared. No artificial loss was
  configured. The timing explains the repeats without a lost packet.
* The three paced width-three live trials also completed 39 sessions.
  All reports fit the timer. Each file and EOF went once. Neither
  implementation's checkpoint, report or custody timers changed.
* Scope matters. The counters cover forward sessions per adjacent
  link. Rust still had 4–6 repeats per suit hop in the width-three
  live trials with their shorter timers. The unchanged C sender also
  repeated checkpoints in its pipelined windows. Reverse sessions
  contribute bytes but are outside this forward checkpoint count.

## Source-side fix

[Updated Rust](https://github.com/banderson777/bpsec-bplib-rust/commit/8ba15389e185b4d4ffbbc57f222d1c169673a683)
adds optional launch spacing to a group of protected first offers.
The first job starts immediately. The next waits for the preceding
protected image's bit length divided by the configured rate. Independent
report waits still overlap. A wait is interruptible and runs outside
the database write turn. The source checks the contact, expiry and
stored offer again after waiting. A job that would miss the staged
retry deadline stays pending. A timer expiry during a real missing
report still causes a retry. Only a verified signed custody response
authorizes successful BP custody release.

For this 128 kbps radio, configure the Rust science source with

```bash
export RUST_BPNODE_LTP_TX_WINDOW=3
export RUST_BPNODE_LTP_TX_BPS=64000
```

The setting is opt-in. A positive decimal rate requires a pipelined
protected source with a window of 2–8. Omitting the rate preserves the
old launch pattern. The [configuration guide](https://github.com/banderson777/bpsec-bplib-rust/blob/8ba15389e185b4d4ffbbc57f222d1c169673a683/docs/ltp-custody.md#pace-pipelined-ltp-launches)
describes limits. The radio scheduler still charges actual packet bytes.
Spacing one group does not impose a link-wide cap or change command
scheduling. No additional worker, socket or queue is needed.

One pilot per rate at width three gave the following results. We chose
64 kbps, the highest tested rate with zero repeats and the closest
throughput to baseline. These pilots are separate from the matrix.

| Launch kbps | Science kbps | Longest ACK interval, ms | Repeats |
| ---: | ---: | ---: | ---: |
| 48 | 19.63 | 3,352 | 0 |
| 56 | 20.59 | 3,268 | 0 |
| 64 | 20.89 | 3,375 | 0 |

## Rust before and after at width three

Medians of three live trials per build except for the maximum sampled
PSS and worst checkpoint interval. The control uses [Rust 5310b03](https://github.com/banderson777/bpsec-bplib-rust/commit/5310b03ee9ce7ed76e0748c35c9c184b81c54858).
Both builds had 21 ready threads across the rover and radio.

| Measurement | Unpaced | Paced |
| --- | ---: | ---: |
| Science goodput, kbps | 20.92 | 20.64 |
| Suit goodput, kbps | 45.40 | 45.52 |
| Science hop p50 / p95, ms | 2,387 / 3,034 | 1,902 / 2,058 |
| Worst checkpoint to ACK, ms | 4,543 | 3,431 |
| First command, ms | 1,445 | 1,403 |
| Signed science reply sessions | 6 | 7 |
| Science UDP bytes, both directions | 57,484 | 55,267 |
| Science UDP useful fraction | 85.51% | 88.94% |
| Whole-radio IPv4 useful fraction | 80.37% | 80.65% |
| Rover CPU, one core | 2.68% | 2.57% |
| Rover CPU time, seconds | 0.931 | 0.890 |
| Ready / peak rover PSS, MiB | 6.79 / 12.26 | 5.61 / 10.62 |
| Rover writes, MiB | 3.24 | 3.27 |
| Time to empty stores, seconds | 34.70 | 34.62 |

## Full comparison and measurement definitions

The [rover scenario](alma-rover-pipeline.md) has seven BP workers and
one simulated half-duplex radio. Rover 20 sources twelve 4 KiB science
files to MOC 50, relays 48 encrypted 4 KiB files from suit 10 to
orbiter 40 without a payload key and receives two 256-byte commands
from the MOC. Each flow adds one EOF record. Radio weights are 1/1/4
with a 25% command reservation and 128 slots per class. The radio
charges 128,000 IPv4 bits/s across all traffic and both directions.
Only Rust science at widths two and three uses launch pacing. C is
the unchanged [8ec0858 control](https://github.com/banderson777/bp/commit/8ec08580af3cc0726d7bb7c6bce01c167f6979f0).

| Link | One way | LTP checkpoint and report | BP custody retry |
| --- | ---: | ---: | ---: |
| Earth links | 1,300 ms | 3,600 ms | 8,000 ms |
| Suit to rover | 1 ms | 1,000 ms | 1,000 ms |
| Rover to orbiter | 8 ms | 1,000 ms | 1,000 ms |

Live rows show medians of three trials. Restart rows are single runs.
First and burst measure command release through first record and
complete publication including EOF. Rates credit each useful byte
once per flow through publication. Recovery runs from orbiter relaunch
until the suit stream finishes. Drain includes all obligations from
bulk release to the first empty observation, followed by a separate
3.6 s stability check.

CPU uses 100% per logical CPU. Rover includes three workers and the
radio. All adds the four other workers. CPU and Linux write_bytes
exclude restart startup before readiness. Writes include storage,
application and instrumentation. PSS shows median ready and maximum
observed peak, sampled approximately every 25 ms with restart gaps.

LTP over UDP was the only rover CLA. IPv4 efficiency counts payload
per traversal over the entire radio, including 28 bytes of headers per
datagram. Per-link efficiency includes UDP payload bytes both ways.
Hop p50 and p95 run from first segment submission to first report
submission. They include outbound queuing and propagation and exclude
the return trip. The last table pools live and restart science sessions
for each configuration and measures checkpoint submission to first ACK
submission. Neither timing measures signed custody acceptance.

| Mode | Stack | Window | First ms | Burst s | Cmd queue p95 ms | Science kbps | Suit kbps | Command kbps | Recovery s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 1 | 1416 | 6.901 | 57.9 | 9.90 | 46.11 | 0.593 | — |
| live | C | 2 | 1414 | 6.882 | 66.3 | 16.16 | 45.38 | 0.595 | — |
| live | C | 3 | 1430 | 6.919 | 63.3 | 20.80 | 45.08 | 0.592 | — |
| live | Rust | 1 | 1422 | 6.873 | 75.3 | 9.99 | 46.58 | 0.596 | — |
| live | Rust | 2 | 1380 | 6.852 | 140.5 | 16.31 | 45.74 | 0.598 | — |
| live | Rust | 3 | 1403 | 6.774 | 58.5 | 20.64 | 45.52 | 0.605 | — |
| restart | C | 1 | 1452 | 6.872 | 64.8 | 9.90 | 44.82 | 0.596 | 24.32 |
| restart | C | 2 | 1395 | 6.739 | 66.8 | 16.31 | 44.09 | 0.608 | 25.00 |
| restart | C | 3 | 1421 | 6.791 | 61.9 | 20.91 | 43.84 | 0.603 | 25.17 |
| restart | Rust | 1 | 1426 | 6.939 | 76.5 | 10.00 | 45.49 | 0.590 | 23.75 |
| restart | Rust | 2 | 1375 | 6.791 | 72.2 | 16.32 | 45.02 | 0.603 | 24.25 |
| restart | Rust | 3 | 1406 | 6.779 | 55.0 | 20.73 | 44.43 | 0.604 | 24.73 |

| Mode | Stack | Window | CPU % rover / radio / all | PSS MiB ready / peak | Writes MiB | IPv4 useful % | Drain s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| live | C | 1 | 5.54 / 0.20 / 12.06 | 61.49 / 66.76 | 3.14 | 81.26 | 42.08 |
| live | C | 2 | 5.82 / 0.26 / 12.78 | 61.49 / 66.30 | 2.98 | 80.66 | 34.70 |
| live | C | 3 | 5.87 / 0.26 / 12.88 | 61.50 / 66.38 | 2.97 | 80.19 | 34.93 |
| live | Rust | 1 | 2.42 / 0.22 / 5.54 | 5.57 / 11.59 | 3.39 | 81.59 | 40.70 |
| live | Rust | 2 | 2.55 / 0.27 / 5.70 | 5.63 / 10.57 | 3.30 | 81.26 | 34.45 |
| live | Rust | 3 | 2.57 / 0.26 / 5.73 | 5.61 / 10.62 | 3.27 | 80.65 | 34.62 |
| restart | C | 1 | 4.81 / 0.15 / 10.57 | 61.51 / 66.74 | 3.31 | 78.22 | 42.05 |
| restart | C | 2 | 4.75 / 0.17 / 10.50 | 61.56 / 66.24 | 3.10 | 77.81 | 36.05 |
| restart | C | 3 | 4.85 / 0.18 / 10.61 | 61.46 / 66.30 | 3.09 | 77.68 | 35.91 |
| restart | Rust | 1 | 1.89 / 0.17 / 4.35 | 5.58 / 10.83 | 3.39 | 79.58 | 40.65 |
| restart | Rust | 2 | 1.94 / 0.19 / 4.33 | 5.86 / 10.75 | 3.34 | 79.66 | 34.99 |
| restart | Rust | 3 | 1.94 / 0.18 / 4.36 | 5.59 / 10.81 | 3.34 | 78.55 | 35.46 |

| Stack | Window | IPN link | p50 ms | p95 ms | UDP useful % |
| --- | --- | --- | ---: | ---: | ---: |
| C | 1 | 20→50 | 1870.8 | 1923.5 | 86.16 |
| C | 1 | 10→20 | 590.1 | 870.7 | 86.67 |
| C | 1 | 20→40 | 344.3 | 887.4 | 86.34 |
| C | 1 | 50→20 | 1380.2 | 1414.6 | 24.14 |
| C | 2 | 20→50 | 2225.6 | 2519.1 | 85.99 |
| C | 2 | 10→20 | 596.3 | 921.2 | 85.99 |
| C | 2 | 20→40 | 342.4 | 665.8 | 85.86 |
| C | 2 | 50→20 | 1378.0 | 1429.4 | 24.15 |
| C | 3 | 20→50 | 2441.0 | 3070.1 | 83.73 |
| C | 3 | 10→20 | 598.3 | 1030.2 | 85.72 |
| C | 3 | 20→40 | 341.6 | 708.4 | 85.82 |
| C | 3 | 50→20 | 1397.5 | 1423.4 | 24.14 |
| Rust | 1 | 20→50 | 1858.9 | 1898.9 | 86.59 |
| Rust | 1 | 10→20 | 342.0 | 630.9 | 87.18 |
| Rust | 1 | 20→40 | 375.4 | 825.8 | 86.66 |
| Rust | 1 | 50→20 | 1391.1 | 1401.8 | 24.98 |
| Rust | 2 | 20→50 | 1878.8 | 1968.5 | 88.14 |
| Rust | 2 | 10→20 | 343.0 | 644.2 | 86.43 |
| Rust | 2 | 20→40 | 573.2 | 940.4 | 86.36 |
| Rust | 2 | 50→20 | 1378.6 | 1392.1 | 24.98 |
| Rust | 3 | 20→50 | 1901.5 | 2058.0 | 88.94 |
| Rust | 3 | 10→20 | 415.8 | 659.2 | 86.46 |
| Rust | 3 | 20→40 | 366.3 | 1106.5 | 84.62 |
| Rust | 3 | 50→20 | 1356.0 | 1381.8 | 24.98 |

| Stack | Window | Launch bps | Runs | Science sessions | Repeats | ACKs after 3.6 s | Max ACK ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | 1 | off | 4 | 52 | 0 | 0 | 3279.0 |
| C | 2 | off | 4 | 52 | 25 | 25 | 3901.7 |
| C | 3 | off | 4 | 56 | 33 | 33 | 4411.4 |
| Rust | 1 | off | 4 | 52 | 0 | 0 | 3275.0 |
| Rust | 2 | 64000 | 4 | 52 | 0 | 0 | 3338.4 |
| Rust | 3 | 64000 | 4 | 52 | 0 | 0 | 3431.5 |

## Security, recovery and deployment limits

All 18 live runs, six restart runs and six wrong-key controls passed.
The six additional controls comprised three previous-build runs and
the three rate pilots. The driver verified byte-for-byte delivery,
command completion during both bulk flows, observed session overlap,
shared-radio serialization and byte accounting. Each positive trial
included at least 18 command-class transmissions contending with bulk
traffic. The aggregate queue peaked at 30 packets. Width two had a
higher Rust command queue p95 than width three. No command missed the
overlap check.

The rover relay forwards the suit data without its payload key.
All restart trials took the orbiter down for at least two seconds,
killed and restarted the transit worker and retained four committed
custody IDs across restart. Every store subsequently cleared. The
negative controls observed both failed command authentication and failed
science custody verification, with no unauthorized delivery or release.
The restart target was the transit worker. Source crash during pacing
was outside this test.

The two- and three-session C controls repeated checkpoints, and the
three-session C source also opened one extra science session in one
live trial and three extra during restart. Rust kept 13 forward science
sessions across every positive main trial. The logs contained no
database-locked, would-block or connection-refused messages. The
bottleneck here was contention before transmission, with about 169 ms
of checkpoint margin left in the slowest paced science session.

On a small vehicle, provision a launch rate from the service available
to the source after competing flows and overhead. Budget memory for
private images, sockets, stacks and receiver state before increasing
the window. This pacing policy does not adapt to changing link rates.
On shared ground or cloud systems track return latency, storage
synchronization and CPU contention alongside link rates. The four-vCPU
guest used XFS, Rust 1.100.1 and kernel 6.12.0-264.25.1.el10_3.x86_64.
Parallel radio runs, compilation and other lab work overlapped. Guest
one-minute load ranged from 0.81 to 5.66. Small changes in CPU, memory
or goodput should not be extrapolated to dedicated flight hardware.
These results do not measure power or flash endurance.

FIPS mode was enabled and SELinux enforcing. The development harness
ran in the guest user's unconfined domain. This is not a confined-domain
qualification or a cryptographic module certification.

## Regression evidence

The [subsequent HDTN client identity fix](alma-hdtn-mtls.md) resolves the TLS failure reported here. The original measurements below remain unchanged.

The native suites passed 143 Rust tests and 27 C tests. The Rust
example's ignored mixed-file fixture ran via the rover driver. The
standalone EPP and LTP feature builds passed and the C and Rust radio
policies emitted identical 4,097-line decision transcripts. Additional
tests cover rate parsing and rounding, shutdown interruption, signed
acceptances for an unsent staged tail and a deliberately withheld LTP
report. That last test requires a real retry of the original checkpoint
without a second dispatch callback.

The supplied `run_alma.py` requires 85 successful relay cases, a
successful pair-driver exit and 48 mixed deliveries. Its tests exercise
separate CLA peers. They do not run the native science launch pacer.
We built the [relay peers](alma-relays.md#reproduce) separately from
the [mixed 20-node peers](mixed20.md) and the
[custody pair driver](alma-cla-pairs.md). The relay build script now
places its lab-only send adapter after selecting a new or reusable
socket. Previously it inserted the closure inside the new-socket branch,
leaving it out of scope for the send calls. The production socket path
is unchanged.

The initial run exposed a missing shared QCBOR path for ION's BSL.
Use the directory containing `libqcbor.so.1` alongside the ION BSL
directory in `--ion-libs`. The corrected run on the original ports
delivered all 48 mixed bundles and completed the custody trials.
STCP ION → HDTN and TCPCLv4 Rust → HDTN logged address-in-use
failures. The original relay base 42000 is inside this VM's ephemeral
range 32768–60999. For the final full rerun, a private copy of the
driver changed only the relay base to 20500. Both bind failures cleared.
All pass criteria remained intact.

**Overall driver status — failed.** The final run passed 84 of 85
relay cases. All LTP combinations passed. HDTN → Rust TCPCLv4 with
TLS failed as in the [previous interoperability results](alma-relays.md).
The Rust listener recorded that the client did not return a certificate.
The HDTN sender's server verification does not establish the client's
identity. Rust correctly required mutual TLS. No certificate, name or
authentication check was disabled. Interoperability on this route
requires a client capable of supplying an appropriate certificate.

The 20-node, 19-link regression delivered 48 of 48 bundles with C
and Rust origins under the BCB and BIB profiles. The pair comparison
covered 182 combinations over three rounds, for 546 checked transfers
(471 with custody, 75 without). These are separate from the rover
trials and are not included in the throughput tables.

To repeat with a prepared guest and your local copy of the test
driver, follow the component build links above. Set `I`, `IS` and
`ION_BSL` to the ION installation, source root and BSL library
directory. Set `ION_QCBOR` to the shared QCBOR library directory,
`H` to the built HDTN source root, `MIXED_C` and `MIXED_RUST` to
the unmodified peers, `PAIR_DRIVER` to the custody executable, and
`RUN_ALMA` to the supplied local file. Use the lab environment's
HDTN dependencies on the dynamic library search path. Run as an
ordinary user from the integration root after the rover build below.
Keep relay and mixed libraries separate. The peers' build paths
resolve their own libraries.

```bash
export IS RUST_REPO T
ln -s "$T/mission" "$T/base"
bash scripts/build_relay_pairs.sh
python3 - "$RUN_ALMA" "$T/run_alma_ports.py" <<'PY'
from pathlib import Path
import sys
source = Path(sys.argv[1]).read_bytes()
assert source.count(b"'42000'") == 1
with Path(sys.argv[2]).open("xb") as out:
    out.write(source.replace(b"'42000'", b"'20500'"))
PY
python3 -u "$T/run_alma_ports.py" \
    --ion-root "$I" --ion-libs "$ION_BSL:$ION_QCBOR" --hdtn-root "$H" \
    --relay-dir "$T/peers" --mixed-c "$MIXED_C" --mixed-rust "$MIXED_RUST" \
    --pair-driver "$PAIR_DRIVER" --output-parent "$HOME"
```

The driver creates a private directory with the case matrix, output
logs, custody CSV and summary. Inspect `summary.json` even when all
subprocesses return zero. A single failed relay cell fails the driver.

## Reproduce the rover tests

Follow the [AlmaLinux prerequisites](alma-rover.md#reproduce). Start
at this integration revision with recursive submodules and the Rust
checkout below. The build uses a temporary lab and keeps the source
checkouts intact. Use the previous Rust revision for the unpaced
controls. The rate sweep and the matched runs use the updated host.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = 8ba15389e185b4d4ffbbc57f222d1c169673a683
test "$(git -C bpnode rev-parse HEAD)" = 8ec08580af3cc0726d7bb7c6bce01c167f6979f0
export T=$(mktemp -d /var/tmp/ack.XXXXXXXX)
git clone --local --no-checkout "$RUST_REPO" "$T/old"
git -C "$T/old" checkout --detach 5310b03ee9ce7ed76e0748c35c9c184b81c54858
build_rover_profile() (
    export OUT="$1" RUST_REPO="$2"
    mkdir "$OUT"
    LTP_FIVE=1 LTP_DIRECT=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
    bash scripts/build_rover_radio.sh
)
build_rover_profile "$T/original" "$T/old"
build_rover_profile "$T/mission" "$RUST_REPO"
cc -O2 -Wall -Wextra -Werror -shared -fPIC scripts/cla_meter.c -o "$T/hops.so"
export LD_LIBRARY_PATH="$T/mission/src/BSL/build/default/src:$QCBOR/lib:${LD_LIBRARY_PATH:-/usr/lib64}"
rover_trial() {
    local build=$1 arm=$2 width=$3 port=$4 rounds=$5 name=$6
    shift 6
    python3 -u scripts/rover.py "$T/$build" "$T/hops.so" "$T/$name.jsonl" \
        --radio --rounds "$rounds" --arms "$arm" --port "$port" --tx-window "$width" "$@"
}
rover_trial original Rust 3 34400 3 baseline --modes live
for rate in 48000 56000 64000; do
    rover_trial mission Rust 3 34600 1 "pilot$rate" --modes live --rust-science-bps "$rate"
done
pids=()
for arm in C Rust; do
    for width in 1 2 3; do
        (
            base=31000
            args=()
            if [[ $arm == Rust ]]; then
                base=32000
                if [[ $width != 1 ]]; then args=(--rust-science-bps 64000); fi
            fi
            port=$((base+200*width))
            rover_trial mission "$arm" "$width" "$port" 3 "$arm-$width-live" --modes live "${args[@]}"
            rover_trial mission "$arm" "$width" "$port" 1 "$arm-$width-restart" --modes restart negative "${args[@]}"
        ) &
        pids+=("$!")
    done
done
for pid in "${pids[@]}"; do wait "$pid"; done
cat "$T"/{C,Rust}-*-*.jsonl >"$T/matrix.jsonl"
python3 scripts/report_rover_radio.py --pipeline "$T/matrix.jsonl"
RADIO_DIR="$T/mission" python3 scripts/test_rover_radio.py
ROVER_BSL="$T/mission/native/integration/libbplib_bsl_security.so" python3 scripts/test_rover.py
```

The original campaign reused the unchanged C binaries between Rust
builds, staggered the main groups and ran pilots on independent ports.
These instructions rebuild cleanly and run the pilots sequentially.
Published rows add the SPDX license identifier. Private regression
logs, temporary credentials and the supplied driver are excluded.
