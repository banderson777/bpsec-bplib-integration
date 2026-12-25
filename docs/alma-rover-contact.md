# A shared radio for concurrent lunar rover services

25 December 2026 UTC · AlmaLinux 10.3 · [Raw matrix](alma-rover-contact.jsonl) · [Rust FIFO restart repeats](alma-rover-contact-repeat.jsonl)

**Command priority reduced the median time to the first command by
449 ms in C and 142 ms in Rust.** The full command burst finished
2.008 s and 2.083 s sooner respectively. Suit throughput stayed
within 1% of the FIFO controls. All 16 positive matrix runs, both
negative controls and two additional restart runs passed on the
final driver. The feature is opt-in.

## How the contact works

The [rover mission](alma-rover.md) still runs science, transit and
delivery workers under IPN node 20. Each trial now has one shared
half-duplex channel. It charges every LTP data segment, custody
response, repair, report and acknowledgment in both directions.
There is one serialization clock for all four links. A packet occupies
the channel for at least its IPv4 length × 8 / rate. After serialization,
per-link delay queues hold the packet until its arrival time. A long
Earth propagation delay leaves the transmitter free for another packet.

The [C scheduler](../integration/rover_contact.c) and
[Rust scheduler](https://github.com/banderson777/bpsec-bplib-rust/blob/a9ea3887ae47230e6101d0393109c1e5fe95e14c/src/contact.rs)
both choose the eligible class with the least weighted service debt,
breaking ties by larger weight then class order. They charge each
packet including 28 bytes of IPv4 and UDP headers. An inactive class
cannot accumulate credit. A busy class can borrow unused capacity.
Every packet already transmitting finishes before a new one can start.

Both native implementations use the [same Linux UDP gateway](../integration/rover_radio.c)
to isolate scheduling from socket and timer differences. Rust supplies
the decision function through a C ABI. The gateway has a fixed local
port and engine map for this rover and sees no payload or BIB keys.
It assigns service by provisioned path, including the return direction.
Do not expose its loopback interfaces as an authenticated radio service.

| Option | Tested | Effect |
| --- | --- | --- |
| `--radio` | enabled | Redirect a rover trial through the shared contact |
| `--bps` | 128000 | Aggregate modeled IPv4 bits/s, 8000–1000000000 |
| `--weights` | 1 1 4 | Science, suit, command weights, each 1–100 |
| `--reserve` | 25 | Command floor, 0–95 percent |
| `--slots` | 128 | Slots per class and per propagation queue, 8–4096 |
| `--fifo` | control | Serve oldest eligible arrival, reserve zero |

The scheduler reserves 25% for commands and splits the remaining
75% by weight. With all queues backlogged, command traffic therefore
receives 25% + 75% × 4/6 = **75%**, and each other class gets 12.5%.
These are long-run byte shares. A short command burst gets only the
bytes it needs. Queue space is partitioned even for FIFO. The policy
comparison changes both the weights and the reservation together.
An independent saturation test used 1/2/1 and 20% reserved with
1,052-, 532- and 96-byte packets. Both implementations served
1,957,772 / 3,914,988 / 3,914,880 bytes over 50,000 decisions,
matching 20/40/40%. Another 4,096 decisions with changing priorities,
idle classes and unequal heads matched byte for byte.

## Delay, workload and evidence

The simulated MOC links have a **1,300 ms one-way delay**, consistent
with the [NASA lunar latency estimate](https://science.nasa.gov/wp-content/uploads/2023/05/188_fed0ad8278e728107533d509b24dc68b_SmithsimmonsDrew.pdf#page=2).
The suit uplink uses 1 ms, including local handling, and the orbital
hop 8 ms each way. These are fixed scenario settings. The 128 kbps
budget represents a constrained shared resource, without Doppler,
link coding, dynamic contact geometry, background loss or radio framing.

| Link | One way | LTP checkpoint / report | Custody retry |
| --- | ---: | ---: | ---: |
| Rover ↔ MOC | 1,300 ms | 3,600 / 3,600 ms | 8,000 ms |
| Suit → rover | 1 ms | 1,000 / 1,000 ms | 1,000 ms |
| Rover → orbiter | 8 ms | 1,000 / 1,000 ms | 1,000 ms |

The Earth round trip alone is 2.6 seconds. The LTP timers add one
second to that round trip and the custody timer allows time for
the separate signed return session. The existing unscheduled profile
keeps its timers. Radio mode uses six 4 KiB science records, 48
4 KiB suit records and two 256-byte command records, plus per-flow
EOF and application headers. The earlier 4 MiB loopback transfers
would take at least 44 minutes each on the serial Earth path from
propagation alone. These shorter trials deliberately use real time.
Do not compare their rates directly to the earlier bulk benchmark.

Commands enter after the first publication on each bulk path. Every
positive trial requires new data sessions on all four links during
the burst and complete command delivery before either bulk file
finishes. Commands end at the file callback. The driver verifies
application bytes, drained stores, matched radio and socket byte
counts, and the serialization interval for **every** packet. A queue
drop fails the positive trial. First command runs from command input
release to visibility of its first complete record. Burst includes
the second record and EOF. Command queue p95 includes transport and
custody packets in the command class. Throughput counts each useful
file once through publication, including the interruption in restart
runs. Recovery runs from orbiter relaunch to the last suit publication.

## Results

Three live trials per stack and policy are summarized by medians.
Restart rows are single trials per configuration. CPU uses 100% per
logical CPU. The rover total includes all three local workers and the
radio. All CPU adds the four remote workers. Measurements cover first
bulk release through observed clearance, excluding restarted processes'
startup before readiness. PSS is the median ready sum and highest
sampled peak, nominally every 25 ms with gaps around restarts. Writes
include the radio trace, file application and database charges from
Linux write_bytes. IPv4 useful percentage credits the suit payload once
per hop over all modeled IPv4 bytes. UDP useful percentage on each
link excludes the IP and UDP headers. Only the LTP over UDP CLA was
tested. Hop times measure first segment submission through first report
submission for sessions with a report. These include scheduling and
outbound propagation. They end before the report travels back and
cannot establish BP custody acceptance.

| Mode | Stack | Queue | First ms | Burst s | Cmd queue p95 ms | Science kbps | Suit kbps | Command kbps | Recovery s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | FIFO | 1882 | 8.905 | 575.3 | 8.39 | 48.43 | 0.460 | — |
| live | C | Priority | 1433 | 6.897 | 61.3 | 9.47 | 48.17 | 0.594 | — |
| live | Rust | FIFO | 1546 | 8.833 | 837.5 | 8.73 | 48.77 | 0.464 | — |
| live | Rust | Priority | 1404 | 6.750 | 53.0 | 9.50 | 48.84 | 0.607 | — |
| restart | C | FIFO | 1874 | 9.191 | 601.8 | 8.67 | 47.12 | 0.446 | 20.26 |
| restart | C | Priority | 1455 | 6.845 | 63.8 | 9.51 | 46.82 | 0.598 | 22.85 |
| restart | Rust | FIFO | 1531 | 8.875 | 850.1 | 8.68 | 47.61 | 0.462 | 20.54 |
| restart | Rust | Priority | 1426 | 6.877 | 77.3 | 9.58 | 47.64 | 0.596 | 22.25 |

| Mode | Stack | Queue | CPU % rover / radio / all | PSS MiB ready / peak | Writes MiB | IPv4 useful % | Drain s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| live | C | FIFO | 4.34 / 0.16 / 9.56 | 61.68 / 66.30 | 2.81 | 81.05 | 32.53 |
| live | C | Priority | 4.20 / 0.17 / 9.46 | 61.66 / 66.48 | 2.86 | 81.12 | 32.69 |
| live | Rust | FIFO | 1.67 / 0.17 / 3.78 | 5.57 / 10.96 | 3.12 | 81.40 | 32.31 |
| live | Rust | Priority | 1.64 / 0.17 / 3.71 | 5.57 / 11.60 | 3.14 | 81.69 | 32.26 |
| restart | C | FIFO | 4.50 / 0.17 / 9.92 | 61.48 / 65.79 | 2.92 | 79.17 | 33.42 |
| restart | C | Priority | 4.42 / 0.17 / 9.76 | 61.48 / 65.75 | 2.92 | 78.58 | 33.63 |
| restart | Rust | FIFO | 1.74 / 0.17 / 3.95 | 5.55 / 10.59 | 3.17 | 79.64 | 33.09 |
| restart | Rust | Priority | 1.73 / 0.17 / 3.93 | 5.55 / 10.57 | 3.17 | 79.67 | 33.07 |

| Stack | Queue | IPN link | p50 ms | p95 ms | UDP useful % |
| --- | --- | --- | ---: | ---: | ---: |
| C | FIFO | 20→50 | 1882.2 | 2198.1 | 82.35 |
| C | FIFO | 10→20 | 596.7 | 623.1 | 86.67 |
| C | FIFO | 20→40 | 342.7 | 635.5 | 86.71 |
| C | FIFO | 50→20 | 1611.9 | 1848.7 | 19.09 |
| C | Priority | 20→50 | 1877.5 | 1907.8 | 85.36 |
| C | Priority | 10→20 | 594.5 | 864.9 | 86.48 |
| C | Priority | 20→40 | 340.6 | 657.0 | 86.43 |
| C | Priority | 50→20 | 1389.2 | 1394.3 | 24.15 |
| Rust | FIFO | 20→50 | 1898.4 | 2162.8 | 82.89 |
| Rust | FIFO | 10→20 | 322.2 | 602.4 | 87.18 |
| Rust | FIFO | 20→40 | 348.8 | 619.2 | 87.06 |
| Rust | FIFO | 50→20 | 1659.5 | 1865.8 | 17.96 |
| Rust | Priority | 20→50 | 1861.0 | 1893.1 | 85.81 |
| Rust | Priority | 10→20 | 312.1 | 685.6 | 87.18 |
| Rust | Priority | 20→40 | 515.9 | 741.3 | 86.94 |
| Rust | Priority | 50→20 | 1356.4 | 1378.5 | 25.00 |

## Tradeoffs, security and deployment

* **Scheduling and link cost.** Command-class queue p95 fell by 89%
  in C and 94% in Rust. First-command observations ranged from
  1.879–1.884 s FIFO and 1.394–1.448 s priority in C. Rust ranged
  from 1.525–1.861 s and 1.397–1.420 s. Propagation accounts for
  most remaining first-command latency. A 1,500-byte IPv4 datagram
  takes 93.75 ms at 128 kbps and cannot be preempted. Serial LTP
  session handshakes limit science goodput on the Earth path.
  Short commands spend much of their bandwidth on security and
  control traffic. The live command-class p95 uses few packets and
  includes the signed return traffic.
* **Bulk tradeoff.** Priority improved science goodput by 12.9% C and
  8.8% Rust. The suit-to-rover p95 rose from 623 to 865 ms in C and
  602 to 686 ms in Rust. The priority profile buys command response
  time at the cost of less predictable transit latency. C and Rust
  each had at least 18 contended command-class dispatches per live run.
  The result compares FIFO to the combined policy. It cannot separate
  the contribution of the reservation from the higher command weight.
* **Restart.** The orbital receiver stopped immediately after command
  completion. The relay was killed with committed outbound custody,
  restarted and checked before restoring the orbital path. Four
  identifiers survived in each matrix run. The simulated outage was
  2.001–2.003 seconds. Recovery measured from restoration was longer
  with priority. Because commands finished earlier, the interruption
  also occurred earlier in the suit file. Total drain changed by
  +0.21 s C and −0.02 s Rust. This is one interrupted observation per
  profile, with different remaining work. There was no second command
  injection during the interruption.
* **Validation fixes.** The first gateway omitted type-1 LTP repair
  checkpoints. The byte audit detected the drops. Repairs now require
  a matching established session and sender socket. A later Rust FIFO
  pilot failed the held-ID check. That test could not distinguish loss
  from a valid signed acceptance still crossing the return path.
  The final driver waits for both reverse socket traces to reconcile
  with radio dispatches, allows serialization, propagation and settling,
  then snapshots committed identifiers at the crash. Every ID must
  remain after reopen while the orbiter is offline. Two additional
  Rust FIFO repeats each retained five offers and recovered in 20.84
  and 20.40 seconds. The failed pilots are excluded. The evidence
  does not establish which event retired the original pilot ID.
* **Security.** AES-256-GCM still runs only at the appropriate endpoints.
  The transit worker has no suit payload key. BIB-protected custody
  responses remain independent of LTP acknowledgments. Wrong command
  keys prevented delivery and wrong science response keys prevented
  custody release in both stacks. Committed stores drained after
  positive transfers and remained clear through 3.6 s of repeat checks.
  The gateway checks loopback source, provisioned engine, direction
  and session routing. Those checks do not authenticate a local client.
  The VM had FIPS enabled and SELinux enforcing under unconfined_t.
  This is not a confined-domain, cryptographic certification, command
  authorization or physical power-loss test.
* **Resource limits.** The rover and radio had 77 C threads or 18 Rust
  threads at readiness. Median live priority CPU consumption was 1.374 s
  C and 0.528 s Rust. No worker logged a busy database or would-block
  event. Additional stripped radio executables occupied 20,480 bytes
  C and 315,392 bytes Rust on this filesystem. The scheduler uses
  seven bounded packet rings, three waiting queues and four propagation
  queues, plus 128 recent session routes per directed port. At 128
  slots budget about 1.3 MiB for packet arrays independently of resident
  PSS. The maximum aggregate waiting depth observed live was 23.
  Size for simultaneous arrivals and packets in flight. The test
  gateway records dispatch metadata to disk. Budget that I/O separately.
* **Platform applicability.** These are loopback trials on a shared
  four-vCPU XFS VM. Up to four independent simulated radios ran
  concurrently in the matrix, with other validation work also on the
  host. Guest one-minute load was 0.99–2.35. For small satellites and
  lunar vehicles verify power, thermal and flash budgets, modem
  buffering and worst-case command deadlines. For surface bases and
  ground stations test multiple contacts against the actual antenna
  and link framing. For cloud and MOC deployments measure tenant
  contention, admission control and per-rover isolation. The fixed
  eight-port loopback adapter is a qualification tool. A deployed
  modem needs the scheduler at its actual shared transmit queue.

The guest passed 27 selected C regressions and 137 Rust tests.
The normally ignored Rust file fixture was launched by the supervisor.
The gateway regression checks that a new or unrelated sender cannot
create or take over a repair mapping. Offline tests reject altered
policies, missing controls or incomplete evidence.

## Reproduce

Use a clean recursive integration checkout at this report, including
[BPNode 46b1a39](https://github.com/banderson777/bp/commit/46b1a39fd55573a2384db7744572ee03904da7c7)
and sibling Rust revision a9ea388. Follow the
[AlmaLinux prerequisites](alma-rover.md#reproduce), including QCBOR,
MLIB, Jansson, Rust 1.100.1 and unprivileged user and IPC namespaces.
Reserve loopback ports 35000–35755, 36000–36155 and 37000–37155.
The matrix runs four independent simulated radios concurrently.
Use a fresh, private XFS directory. The build script takes a Rust
checkout containing the tested committed revision.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = a9ea3887ae47230e6101d0393109c1e5fe95e14c
export T=$(mktemp -d /var/tmp/contact.XXXXXXXX)
export OUT="$T/mission"
mkdir "$OUT"
LTP_FIVE=1 LTP_DIRECT=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/native/integration:$OUT/src/BSL/build/default/src:$QCBOR/lib:${LD_LIBRARY_PATH:-/usr/lib64}"
cc -O2 -Wall -Wextra -Werror -shared -fPIC scripts/cla_meter.c -o "$T/hops.so"
bash scripts/build_rover_radio.sh
bash scripts/run_rover_radio.sh
cat "$T"/checked/*.jsonl >"$T/matrix.jsonl"
python3 scripts/report_rover_radio.py "$T/matrix.jsonl"
python3 scripts/rover.py "$OUT" "$T/hops.so" "$T/repeat.jsonl" \
    --radio --port 37000 --rounds 2 --arms Rust --modes restart --fifo
RADIO_DIR="$OUT" python3 scripts/test_rover_radio.py
cc -Wall -Wextra -Werror -O2 -Iintegration integration/rover_contact_test.c \
    integration/rover_contact.c -o "$OUT/policy-c"
cc -Wall -Wextra -Werror -O2 -Iintegration integration/rover_contact_test.c \
    "$OUT/libpolicy.a" -lpthread -ldl -lm -o "$OUT/policy-rust"
"$OUT/policy-c" > "$T/c.out"
"$OUT/policy-rust" > "$T/r.out"
cmp "$T/c.out" "$T/r.out"
```

For an alternate priority profile, run a new output path with
`--radio --weights 2 1 3 --reserve 30 --slots 64` on the rover driver.
The report validator deliberately accepts only the published matrix.
Run `python3 scripts/report_rover_radio.py` to regenerate the tables
offline. The [regression commands](alma-rover.md#reproduce) apply
with OUT set to the mission directory.
