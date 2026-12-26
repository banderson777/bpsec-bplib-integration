# Pipelined science transfers over a shared lunar radio

26 December 2026 UTC · AlmaLinux 10.3 · [30 trials](alma-rover-pipeline.jsonl) · [Two timer controls](alma-rover-pipeline-timer.jsonl)

**Three concurrent sessions more than doubled median science goodput.**
C went from 9.92 to 20.72 kbps and Rust from 9.95 to 21.05 kbps.
The first command arrived in about 1.4 seconds at every width. Every
positive trial finished both commands and their completion record while
science and suit traffic were still active.

For this load, choose three when science delivery time dominates. C
cleared all obligations about as quickly with two slots as with three.
For Rust, keep one when bandwidth or total drain time matters most
until the signed return path is sized for the offered load. Rust at
width three delivered science faster but spent more bytes on retries.
These are short matched runs on a shared host. Small differences between
the two stacks are poor grounds for ranking them.

## What changed

The transmit window controls the number of independent red LTP sessions
whose report waits may overlap. Each has its own UDP socket, session ID,
image and transport state. This is bounded group scheduling. A slow
session can delay the next group. A short tail drains without waiting
for a full window. Neither implementation changes the LTP wire format.

| Parameter | Default | Meaning |
| --- | ---: | --- |
| `BPNODE_LTP_TX_WINDOW` | 1 | C contact limit, 1–8. A suffix such as `_0` overrides it for that contact at start. |
| `RUST_BPNODE_LTP_TX_WINDOW` | 1 | Rust protected source, 1–8. Values above one require automatic worker pacing and a custody retry of at least 1,000 ms. |
| `BPNODE_LTP_MAX_ACTIVE_SESSIONS` or `RUST_BPNODE_LTP_MAX_ACTIVE_SESSIONS` | existing receiver policy | Independent receive capacity. Both science endpoints used 16 in every arm including the baseline. |
| `--radio --tx-window N` | opt in | Select the 12-record science comparison and set the window only at the science source. Omitting the option retains the original six-record radio workload. |

* [C BPNode](https://github.com/banderson777/bp/commit/8ec08580af3cc0726d7bb7c6bce01c167f6979f0)
  checks policy on the cFS task, copies each final image and starts a
  transport thread for each occupied slot above width one. The contact
  generation gate remains active. The owner joins every worker, then
  completes that worker's storage ticket with its actual outcome, including
  failures. A full window or the end of an egress cycle drains remaining work.
* [Rust BPNode](https://github.com/banderson777/bpsec-bplib-rust/commit/2360f6ab40c716946711b0be1352d88751c0ff95)
  stages eligible first offers and protected images durably before handing
  them to a fixed pool over zero-capacity channels. Each outduct records
  dispatch only after its first successful send. Even a partial submission
  failure waits for outstanding results before final publication. Retries,
  isolated records, relays and custody responses keep their existing paths.
* A report finishes transport. Only an authenticated, matching BP custody
  acceptance authorizes successful custody release. The keyless rover
  relay forwards the suit payload without decrypting it. The command
  worker has its own keys and serial sessions. The [shared radio](alma-rover-contact.md)
  retains weights 1/1/4 for science, suit and command, a 25% command
  reservation and 128 slots per class. No data worker bypasses it.

## Measurement

Each trial runs seven native BP workers and a half-duplex LTP over UDP
gateway. IPN 20 sources 12 × 4 KiB to 50, relays 48 × 4 KiB from 10
to 40 and receives two 256-byte commands from 50 under load. Each flow
adds one EOF record. The shared ceiling is 128,000 IPv4 bits/s. The
simulated Earth links use 1,300 ms one way, 3,600 ms LTP checkpoint
and report timeouts, and 8,000 ms BP custody retry. Suit and orbital
links use 1 and 8 ms one way with one-second timers. These fixed delays
omit changing geometry, RF framing, coding and random loss.

Each positive run required byte equality, concurrent traffic on each
link during commands, stable custody clearance for 3.6 s after drain,
non-overlapping radio serialization and byte reconciliation. We counted
overlapping science sessions from first segment submission through the
first report ACK at the sender, grouped by engine and session. All
science sessions had ACKs and each run reached its configured width.
At least 17 command-class transmissions per positive trial faced
queued bulk traffic. The class includes reports and signed responses.
Peak aggregate queue occupancy reached 31 packets.

* Rates count useful application bytes once per flow from release
  through publication of every file and EOF. First means visibility of
  command record zero. Burst includes EOF. Recovery measures orbiter
  relaunch to final suit publication. Three live trials supply each
  median. Each restart row represents one separate trial.
* CPU percentages use 100% per logical CPU. Rover includes its three
  workers and the radio. All adds the four remote workers. Drain spans
  bulk release through observed clearance. CPU and writes omit restarted
  workers' startup before readiness. Rover PSS shows median ready and
  highest sampled peak, nominally every 25 ms with restart gaps. Writes
  include application, storage and instrumentation bytes charged by Linux.
* The IPv4 ratio credits suit bytes on both traversals and divides by
  all modeled bytes including 28 bytes per datagram. Per-link UDP
  efficiency includes both directions, excluding IP and UDP headers.
  Hop p50 and p95 are medians of live trial quantiles from first
  segment submission to first report submission. They include outbound
  queuing and propagation and end before return travel. They do not
  measure BP custody acceptance. Only LTP over UDP was exercised.

## Results

| Mode | Stack | Window | First ms | Burst s | Cmd queue p95 ms | Science kbps | Suit kbps | Command kbps | Recovery s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 1 | 1383 | 6.797 | 62.4 | 9.92 | 45.92 | 0.603 | — |
| live | C | 2 | 1398 | 6.855 | 64.0 | 16.23 | 45.42 | 0.597 | — |
| live | C | 3 | 1418 | 6.799 | 59.9 | 20.72 | 45.19 | 0.602 | — |
| live | Rust | 1 | 1413 | 6.865 | 76.7 | 9.95 | 46.37 | 0.597 | — |
| live | Rust | 2 | 1381 | 6.782 | 68.6 | 16.33 | 43.94 | 0.604 | — |
| live | Rust | 3 | 1402 | 6.754 | 63.2 | 21.05 | 42.90 | 0.606 | — |
| restart | C | 1 | 1376 | 6.844 | 64.9 | 9.87 | 44.60 | 0.599 | 24.52 |
| restart | C | 2 | 1440 | 6.902 | 59.6 | 16.21 | 43.53 | 0.593 | 25.33 |
| restart | C | 3 | 1420 | 6.914 | 66.5 | 20.64 | 43.76 | 0.592 | 25.12 |
| restart | Rust | 1 | 1425 | 6.789 | 63.2 | 10.02 | 45.24 | 0.603 | 24.08 |
| restart | Rust | 2 | 1429 | 6.852 | 80.0 | 16.44 | 42.81 | 0.598 | 25.49 |
| restart | Rust | 3 | 1367 | 6.746 | 78.5 | 21.22 | 41.86 | 0.607 | 26.45 |

| Mode | Stack | Window | CPU % rover / radio / all | PSS MiB ready / peak | Writes MiB | IPv4 useful % | Drain s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| live | C | 1 | 4.76 / 0.16 / 10.42 | 61.58 / 66.75 | 3.11 | 81.06 | 42.01 |
| live | C | 2 | 4.67 / 0.21 / 10.45 | 61.51 / 66.33 | 2.95 | 80.57 | 34.67 |
| live | C | 3 | 4.74 / 0.23 / 10.47 | 61.62 / 66.44 | 2.97 | 80.37 | 34.84 |
| live | Rust | 1 | 1.86 / 0.17 / 4.19 | 5.83 / 11.06 | 3.38 | 81.55 | 40.86 |
| live | Rust | 2 | 1.97 / 0.19 / 4.49 | 5.58 / 11.00 | 3.36 | 77.18 | 42.05 |
| live | Rust | 3 | 1.87 / 0.18 / 4.19 | 5.89 / 11.08 | 3.39 | 75.93 | 41.90 |
| restart | C | 1 | 5.60 / 0.22 / 12.26 | 61.49 / 66.44 | 3.22 | 78.26 | 42.21 |
| restart | C | 2 | 5.75 / 0.27 / 12.74 | 61.50 / 66.79 | 3.08 | 76.98 | 36.51 |
| restart | C | 3 | 4.92 / 0.19 / 10.71 | 61.50 / 66.42 | 3.12 | 77.21 | 36.32 |
| restart | Rust | 1 | 2.32 / 0.21 / 5.20 | 5.56 / 10.92 | 3.39 | 79.21 | 40.57 |
| restart | Rust | 2 | 2.93 / 0.28 / 6.56 | 6.73 / 11.45 | 3.40 | 76.51 | 40.69 |
| restart | Rust | 3 | 2.37 / 0.23 / 5.33 | 5.59 / 10.95 | 3.39 | 73.40 | 43.12 |

| Stack | Window | IPN link | p50 ms | p95 ms | UDP useful % |
| --- | --- | --- | ---: | ---: | ---: |
| C | 1 | 20→50 | 1874.0 | 1913.8 | 86.16 |
| C | 1 | 10→20 | 590.1 | 879.5 | 86.47 |
| C | 1 | 20→40 | 348.4 | 763.9 | 86.31 |
| C | 1 | 50→20 | 1377.0 | 1402.7 | 24.15 |
| C | 2 | 20→50 | 2281.9 | 2497.5 | 85.59 |
| C | 2 | 10→20 | 602.0 | 1055.4 | 85.79 |
| C | 2 | 20→40 | 341.6 | 666.6 | 85.98 |
| C | 2 | 50→20 | 1372.3 | 1421.1 | 24.15 |
| C | 3 | 20→50 | 2448.1 | 3080.5 | 84.11 |
| C | 3 | 10→20 | 598.2 | 1107.5 | 85.90 |
| C | 3 | 20→40 | 342.9 | 685.0 | 85.75 |
| C | 3 | 50→20 | 1375.9 | 1413.5 | 24.13 |
| Rust | 1 | 20→50 | 1852.2 | 1912.6 | 86.59 |
| Rust | 1 | 10→20 | 332.6 | 761.4 | 87.18 |
| Rust | 1 | 20→40 | 584.5 | 879.2 | 86.60 |
| Rust | 1 | 50→20 | 1376.2 | 1399.6 | 25.00 |
| Rust | 2 | 20→50 | 1889.1 | 2492.1 | 63.42 |
| Rust | 2 | 10→20 | 412.9 | 645.7 | 86.34 |
| Rust | 2 | 20→40 | 375.6 | 1056.3 | 86.09 |
| Rust | 2 | 50→20 | 1351.8 | 1392.6 | 24.98 |
| Rust | 3 | 20→50 | 1880.4 | 3013.7 | 56.92 |
| Rust | 3 | 10→20 | 419.7 | 886.7 | 86.44 |
| Rust | 3 | 20→40 | 456.0 | 904.4 | 84.55 |
| Rust | 3 | 50→20 | 1362.9 | 1385.6 | 24.98 |

## Bottlenecks and deployment

At one session, the sender waits through a 2.6 s Earth round trip on
every record. Overlap hides much of that time while concentrating
packets at the radio. Science p95 rose to about three seconds at width
three. Suit throughput fell 1.6% in C and 7.5% in Rust. A larger
window cannot increase the shared physical rate.

C used 13 forward science sessions at every live width and 13, 7
and 8 reverse sessions respectively. Rust used 13, 18 and 20 forward
sessions and 13, 14 and 14 reverse sessions. The receiver still sends
signed responses serially. New forward session IDs above 13 indicate
repeat offers, distinct from segment repairs within a session. Rust's
science UDP efficiency fell from 86.59% to 56.92%. Median Rust drain
grew from 40.86 to 41.90 s despite faster science publication.

In a separate **one-run diagnostic per stack**, increasing only the
science BP retry to 40 seconds removed all seven extra Rust sessions.
Rust reached 20.94 kbps, 82.65% science UDP efficiency, 44.71 kbps
suit goodput and 39.60 s drain. C remained at 13 sessions, 20.72 kbps,
84.14%, 45.33 kbps and 34.75 s. This implicates the eight-second
custody deadline under reverse traffic. It does not identify how much
delay comes from local batching versus radio scheduling. A longer
deadline also postpones real loss recovery. The default is unchanged.

For small flight computers, budget a private image, socket, stack and
transport state per active send plus receiver slots for sessions
awaiting ACKs. Size for maximum bundle length and stack reservation,
not just these 4 KiB observations. C had 77 ready threads across the
rover and gateway before temporary workers. Rust had 18 with one slot
and 21 with three. On ground or cloud hosts, monitor aggregate queue
occupancy, signed response delay, disk sync time and processor contention
before increasing concurrency across many contacts. These measurements
do not establish energy use, flash endurance or flight readiness.

The guest had four vCPUs, XFS and kernel 6.12.0-264.25.1.el10_3.x86_64.
Up to six independent radios ran concurrently, with some build and test
activity. One-minute guest load readings ranged from 0.64 to 3.01.
There was one would-block log entry in the second Rust width-two live
trial, no database-locked messages and no connection refusals.
Widths two and three were started in separate groups. Treat timing
differences of a few percent as descriptive.

## Security and recovery

All six restart trials stopped the orbiter, drained in-flight replies,
killed the rover transit worker, and verified that four or five committed
offer IDs remained present after relaunch while the orbiter was still
offline. The outage lasted at least two seconds. All flows then drained.
The crash target was the relay. A source power cut during an active
pipeline was outside this matrix.

All six negative controls observed authentication failures with the
wrong command payload key and wrong science CCS verification key.
No unauthorized command or receipt appeared, both sources retained
custody, and valid science and suit traffic progressed. FIPS mode was
enabled and SELinux enforcing. The development harness ran in the
guest user's unconfined domain. This exercise provides neither a
confined-domain qualification nor module certification.

AlmaLinux also passed 27 C regressions and 139 Rust tests across
library, native example and custody suites. The ignored Rust
`mixed_file_node` fixture ran through the rover driver. Separate EPP
and LTP feature checks passed. Both scheduler backends emitted the
same 4,097-line policy transcript. Rust tests cover invalid limits
and an interrupted group where a valid signed response for an unsent
tail cannot release it.

## Reproduce

Use this integration revision with recursive submodules and the linked
Rust revision. Follow the [AlmaLinux build prerequisites](alma-rover.md#reproduce)
for QCBOR, MLIB, Jansson and user and IPC namespaces. This run used
Rust 1.100.1. Reserve the loopback ranges starting at the indicated
ports through base + 155. The original four jobs started first and the
width-two pair joined later. To reduce contention, run the groups
separately and preserve that distinction in comparisons.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = 2360f6ab40c716946711b0be1352d88751c0ff95
test "$(git -C bpnode rev-parse HEAD)" = 8ec08580af3cc0726d7bb7c6bce01c167f6979f0
export T=$(mktemp -d /var/tmp/pipe.XXXXXXXX)
export OUT="$T/mission"
mkdir "$OUT"
LTP_FIVE=1 LTP_DIRECT=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/native/integration:$OUT/src/BSL/build/default/src:$QCBOR/lib:${LD_LIBRARY_PATH:-/usr/lib64}"
cc -O2 -Wall -Wextra -Werror -shared -fPIC scripts/cla_meter.c -o "$T/hops.so"
bash scripts/build_rover_radio.sh
pids=()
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
cat "$T"/{C,Rust}-*-*.jsonl > "$T/matrix.jsonl"
python3 scripts/report_rover_radio.py --pipeline "$T/matrix.jsonl"
RADIO_DIR="$OUT" python3 scripts/test_rover_radio.py
```

Run the timer diagnostic separately. This wrapper overrides one
scenario setting in the driver process for the two control runs.

```bash
python3 -u - "$T/mission" "$T/hops.so" "$T/timer.jsonl" --radio --rounds 1 --arms C Rust --modes live --port 34200 --tx-window 3 <<'PY'
import sys
sys.path.insert(0,"scripts")
import rover, rover_radio
base = rover_radio.profile
def longer(args):
    config = base(args)
    config["timers"]["science"][1] = 40000
    return config
rover_radio.profile = longer
rover.main()
PY
```
