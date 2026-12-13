# Four-source lunar load test

## Dedicated destinations for LUN1 through LUN4

Ten native C BPNode/cFS processes run four surface nodes, the orbiter, the Earth ground station, and four Mission Operations Centers. The ground station has six simultaneous duplex TCPCLv4 contacts: two inbound paths and four outbound paths. It routes by the BPv7 destination EID.

| Lunar source | Source EID | Path to Earth | Mission destination | Receiver output in the run directory |
| --- | --- | --- | --- | --- |
| LUN1 | `ipn:10.1` | Orbiter → ground | MOC1, `ipn:50.1` | `node7/output/` |
| LUN2 | `ipn:11.1` | Orbiter → ground | MOC2, `ipn:51.1` | `node8/output/` |
| LUN3 | `ipn:12.1` | Orbiter → ground | MOC3, `ipn:52.1` | `node9/output/` |
| LUN4 | `ipn:13.1` | Direct to ground | MOC4, `ipn:53.1` | `node10/output/` |

Each pair receives its own session, BIB key and BCB key. Each MOC verifies its configured source and destination and writes its own receipts and reconstructed files. Both relays forward without payload keys. Each LUN sends one completion record after its own data arrives.

From the Linux integration checkout, use the [native build prerequisites](five-node-video-test.md) and a separate build directory.

```sh
export MOC_BUILD="$HOME/bpsec-four-moc-build"
export MOC_RUN="$(mktemp -d "$HOME/bpsec-four-moc-XXXXXX")"
python3 demo/five_node.py build --four-mocs --build-dir "$MOC_BUILD"
python3 demo/test_lunar_four.py --build-dir "$MOC_BUILD" --run-dir "$MOC_RUN/baseline" --counts 2 3 4 5
python3 demo/test_lunar_four.py --build-dir "$MOC_BUILD" --run-dir "$MOC_RUN/moc2-offline" \
  --counts 4 6 8 10 --withhold moc2 --hold-seconds 4 --timeout 180
```

The runner selects the topology from the build directory. Use `--withhold moc1` through `--withhold moc4` to keep one MOC offline until the minimum hold time elapses and the three online MOCs finish. The test checks that ground still has custody for the offline destination before bringing it up. In this build, `--withhold receiver` selects MOC1. For a ground outage, use `--withhold ground`. Reserve loopback ports from base + 1 through base + 9. Count and pacing arguments are ordered LUN1, LUN2, LUN3, LUN4.

The run manifest maps named LUNs to named MOCs and their output directories. A successful `result.json` records data deliveries per MOC, the source identities observed at each hop (including completion records), outstanding custody before reconnection, and the final custody count at each node. The runner checks every observed primary destination, each receiver's complete file and receipt inventory, and every payload hash.

## Two-minute mixed-size load test

Rebuild the ten-node mission with the current checkout to include its opt-in timing probes.
Run the control and higher offered load sequentially on the same Linux host. Each run uses a
fresh directory and the same four LUN–MOC pairs and custody configuration.

```sh
python3 demo/five_node.py build --four-mocs --build-dir "$MOC_BUILD"
python3 demo/test_lunar_load.py --build-dir "$MOC_BUILD" --run-dir "$MOC_RUN/control" --rate 1
python3 demo/test_lunar_load.py --build-dir "$MOC_BUILD" --run-dir "$MOC_RUN/load" --rate 8
```

`--rate` is data bundles offered per second **per LUN**. Sources release one data record each
on the absolute monotonic schedule for 120 seconds. Native BPNode admission still observes its
custody window. Prepared inputs become visible at their scheduled release, so queued offers
can enter BPLib after the cutoff. Size descends from 4,096 to 1 byte by powers of two and repeats.
These are application payload limits for this lunar scenario. BPv7, BIB, BCB and framing add
bytes on the wire. The two-minute size sequence repeats at the higher rate to keep the
per-size offered counts proportional. Workload generation uses the existing local lab links.

At cutoff the test stops offering data and keeps all nodes running for up to `--drain-seconds`
(default 480). It verifies exact receipt and file inventories, SHA-256 payloads, actual routes
and custody release. A timeout exits nonzero and retains partial results and the node databases.
Each source sends a separate completion record after its MOC has the full data inventory.

| Evidence | Interpretation |
| --- | --- |
| `result.json` | Exact window goodput (unique delivered application bytes), bundle rates, per-MOC results, latency percentiles, backlog and drain time |
| `offers.csv`, `latency.csv` | Per-record monotonic timestamps for release, successful native admission and first successful authenticated MOC persistence |
| `throughput.csv` | Offered, admitted, and delivered bytes and bundles in one-second bins from window start |
| `samples.jsonl` | Approximately one-second samples of per-node custody rows and bytes, SQLite allocation, CPU ticks, resident memory, major faults, Linux I/O counters, TCP queues per link, and guest capacity and pressure |
| `delivery-audit.json` | Missing segment IDs, hash mismatches and unexpected files by MOC, including timeout runs |
| `nodeN.log` | Native data-plane boundaries and received protected bundle lengths; repeated primary identities show repeated BP-level ingress |

CPU percentages use one logical CPU as 100%. Retained custody includes bundles awaiting
downstream acceptance. A socket-queue peak is a sampled count on both ends of a loopback link.
Link-byte counts include protected BP data at every traversed hop and exclude TCPCL/TCP/IP
framing and administrative traffic. The test measures this host and mission configuration.

### Compare node resources with useful throughput

Run the control and flood commands above in sequence. After both finish, the exporter can also
read the output of a timed-out trial if its result and samples were saved. Runs recorded before
resource sampling was added need to be repeated for this comparison. The exporter uses only
local logs. To build standalone interactive charts and a printable overview on Linux:

```sh
python3 -m venv "$MOC_RUN/chart-env"
"$MOC_RUN/chart-env/bin/pip" install plotly matplotlib
"$MOC_RUN/chart-env/bin/python" demo/lunar_resources.py \
  --control "$MOC_RUN/control" --flood "$MOC_RUN/load" --out "$MOC_RUN/charts"
```

Open `control-nodes.html` or `flood-nodes.html` in a browser. Select a node and zoom the shared
time axis. The dotted line marks the end of the offer window. Each step shows a complete interval
of up to five seconds. The PNG compares all ten nodes during offered load. Use `--csv-only` with
system Python to skip chart dependencies. `node-summary.csv` summarizes the offer window,
`node-series.csv` follows the nodes through drain, `guest-series.csv` follows guest capacity and
pressure at sample resolution, and `guest.json` records the execution environment and load-window
capacity minima. `final-storage.csv` lists post-run logical and allocated file bytes for staged inputs,
outputs, receipts, archived reports, SQLite and node logs. It excludes the installed runtime and
directory metadata. These report files can be shared separately from the run directories and their keys.

| Chart or counter | Boundary and units |
| --- | --- |
| Unique input and useful output | Counts per second. LUN input is native ADU admission. Relay and MOC input is first protected arrival per BP primary identity per contact. LUN and relay output is first arrival at the next hop, so its timestamp includes transit. MOC output is authenticated application persistence. Wire counts during drain can include completion bundles. |
| Repeat ingress and socket queues | Repeat ingress counts later arrivals of an identity on the same link. Queue charts peak-sample the sum across contacts incident to the selected node, both ends and directions. Adjacent nodes share contact measurements. One-second sampling can miss short spikes. |
| CPU and resident memory | CPU is the process tick delta divided by observed elapsed time, with one fully occupied logical CPU at 100%. RSS is the largest observed resident allocation in each interval and includes shared pages. |
| SQLite and custody | SQLite allocation sums filesystem blocks occupied by the database, WAL and shared-memory sidecar. Retained custody sums BPLib's stored bundle byte counts for custodial rows. Allocated pages can persist after release. Receiver output files and logs are outside the SQLite measurement. |
| I/O and guest pressure | Read and write rates are Linux per-process storage-accounting deltas in KiB/s, including logs and output. Page cache, writeback, and journaling affect attribution. Guest PSI measures the fraction of elapsed time at least one task waited for CPU, memory, or I/O. It includes other guest work. Device service time, SQLite lock waits, and physical-link collisions require separate instrumentation. |

The controlled experiment uses ten native C processes and nine local IPv4 loopback contacts on one
Linux host. It shares CPU, page cache and storage across nodes. The topology models lunar routing.
Propagation delay, RF contention and cloud networking require a different test deployment.

#### Before the repair — instrumented control and flood on December 9, 2026

These two sequential WSL2 runs used 120 seconds of offered load and at most 480 additional
seconds of drain. The control delivered all 480 files during offered load and cleared custody
6.8 seconds later. The flood delivered 1,506 of 3,840 files during offered load. By the drain
deadline, MOC1 had 872, MOC2 had 876, MOC3 had 880 and MOC4 had all 960. All 3,588 received
files matched their hashes. Among those delivered, the 95th-percentile offer-to-delivery latency
was 225.86 seconds, compared with 0.875 seconds in the control.

During the flood's offer window the orbiter received 8.62 unique bundles/s and ground saw only
7.31 unique bundles/s from it. Ground forwarded 12.55 unique bundles/s across its four outbound
contacts, used 3.29% of one CPU core and averaged 869 KiB/s of process-attributed writes. Every
node used less than 29 MiB peak sampled RSS. At least 2,448 MiB guest memory and 922 GiB disk
remained available. The orbiter still held 2,880 custody rows at shutdown. Ground saw 2,047
repeat arrivals on the orbital contact and the orbiter logged 94 additional successful starts
on this contact across the complete run. All 252 missing files had arrived at the orbiter and
had no corresponding first arrival at ground. The evidence localizes a forwarding and custody
problem to this contact. Distinguishing contact termination from custody or storage waits needs
timestamped termination reasons, custody-signal processing, and database wait measurements.
Other guest work, including setup of the chart environment, contributes to guest-wide counters.

### Trace the orbital contact and custody

The integration repository pins the BPLib and BPNode revisions that provide the probes.
After cloning or updating the Linux checkout, synchronize the pinned sources and build:

```sh
git submodule update --init --recursive
python3 demo/five_node.py build --four-mocs --orbit-trace --build-dir "$MOC_BUILD"
python3 demo/test_lunar_load.py --build-dir "$MOC_BUILD" --run-dir "$MOC_RUN/original" --orbit-trace --feed-batch 8 --port-base 38620
python3 demo/test_lunar_load.py --build-dir "$MOC_BUILD" --run-dir "$MOC_RUN/paced" --orbit-trace --feed-batch 1 --port-base 38620
python3 demo/orbit_contact_trace.py "$MOC_RUN/original" --port-base 38620 --out "$MOC_RUN/original-evidence"
python3 demo/orbit_contact_trace.py "$MOC_RUN/paced" --port-base 38620 --out "$MOC_RUN/paced-evidence"
```

Run both trials sequentially even if the first reaches its drain deadline. Both schedule 960
data files per source over 120 seconds and allow another 480 seconds to drain. The feed batch
controls native admissions per scheduler wakeup independently of the publisher. Only nodes 5
and 6 emit diagnostics. All events use the host's monotonic clock. Use elapsed times when
comparing machines. Node logs record accepted primary identities, contact sequence assignments,
CCS queueing and submission, successful sequence matches, committed storage updates and custody
release. Queueing a CCS and submitting it to the local administrative-record processor are
separate from arrival or acceptance at the upstream peer.

`first-close.csv` covers two seconds on each side of the first orbital close, from both nodes.
The orbital listener port is base + 5. A disconnected peer can have a missing peer port. The
local listener still identifies the ground end. A poll error's detail field holds readiness
flags for a successful poll syscall or the OS error for a failed syscall. `custody-by-id.csv`
joins transitions by BPLib bundle ID with source and creation tuple where available.
`summary.json` separates BPLib storage mutex acquisition wait from elapsed custody SQL updates
(which include statement preparation, execution and commit). Both report microseconds. Raw
`BPTRACE` lines include durations in nanoseconds. The final audit distinguishes an expected
workload timeout from missing trace data; both successful and timed-out trials can be analyzed.

#### Require complete delivery and durable custody drain

Use an instrumented build of the repaired checkout. The audit enables probes on all ten nodes.
The default workload offers 3,840 mixed-size application bundles over 120 seconds and allows
480 more seconds to drain.

```sh
python3 demo/five_node.py build --four-mocs --orbit-trace --build-dir "$MOC_BUILD"
python3 demo/test_lunar_load.py --build-dir "$MOC_BUILD" --run-dir "$MOC_RUN/acceptance" \
  --feed-batch 8 --port-base 38620 --audit-releases
```

The test requires the exact files, receipts, source routes, hashes and completion markers at
all four MOCs, followed by zero custodial rows at every node. After stopping the processes it
reopens each SQLite database read-only. For every matched positive downstream signal, it
checks the committed update for the same bundle ID, custody sequence ID and sequence number.
Every accepted source or relay ID must have a release. MOCs complete delivery locally.
`custody-release-audit.json` records per-node totals and any missing commits or retained IDs.
The native Linux CI job runs this acceptance gate. A timeout or failed audit exits nonzero and
leaves evidence in the run directory. CI saves the three audit and result JSON files.

Two post-repair runs on Ubuntu under WSL2 delivered all 3,840 files with 960 verified payloads
at each MOC. The audited run delivered 1,502 during the 120-second offer window and cleared
custody 292.519 seconds after offers stopped. The post-shutdown audit matched 10,571 positive
custody signals to committed releases, including custody of the four completion records across
their respective hops. All ten databases had zero custodial rows. Both runs had zero additional
orbiter-to-ground contact starts and zero repeat arrivals on that link.

GitHub-hosted Ubuntu 24.04 independently delivered 960 verified payloads to each MOC.
Of 3,840 offers, 1,668 reached their destinations during the two-minute window. Custody
drained 254.142 seconds after offers stopped. All ten databases ended with zero outstanding
custody, and all 10,571 matched positive signals had committed releases. These are results
from one run on shared runner hardware. The first attempt stopped in five-node startup
when node 2 reported 11 of 12 child tasks. The second passed the baseline and both lunar
audits, then exposed a separate link failure in the standalone delivery sanitizer test.
The [child startup regression](build-and-test.md#native-child-task-startup-regression)
reproduces the missing CLA output worker and exercises the corrected OSAL startup path.
The pinned BPNode keeps its worker lookup local to startup so this test can link independently.
[Hosted validation for the original integration commit](https://github.com/banderson777/bpsec-bplib-integration/actions/runs/48366150221/attempts/2)

#### Where the two-minute workload waits

The Ubuntu 24.04 startup-validation run offered 960 files from each LUN. The table uses
the same 120-second window for every node. CPU is process CPU time as a percentage of one
logical core. Custody values are sampled durable SQLite rows. Peak includes drain.

| Node | Admitted by cutoff | Data ingress at node by cutoff | CPU (% of one core) | Custody near cutoff | Peak custody |
| --- | ---: | ---: | ---: | ---: | ---: |
| LUN1 | 718 | — | 0.84 | 32 | 64 |
| LUN2 | 718 | — | 0.86 | 32 | 46 |
| LUN3 | 719 | — | 0.85 | 43 | 48 |
| LUN4 (direct) | 708 | — | 0.83 | 45 | 46 |
| Orbiter | — | 2,077 | 0.99 | 64 | 213 |
| Ground | — | 2,716 | 1.14 | 66 | 164 |
| MOC1 | — | 676 | 0.82 | 0 | 0 |
| MOC2 | — | 678 | 0.84 | 0 | 0 |
| MOC3 | — | 679 | 0.85 | 0 | 0 |
| MOC4 | — | 681 | 0.84 | 0 | 0 |

By cutoff, 977 of 3,840 offers were waiting for admission and 149 admitted files had yet
to reach their MOCs. Across eventual deliveries, median offer-to-admission time was
21.06 s (p95 39.59 s), versus 4.68 s (p95 9.68 s) from admission to delivery. The orbiter
had the largest retained queue and p95 time from orbital ingress to ground ingress was
8.49 s. Ground-to-MOC p95 was 0.195–0.203 s. The direct path also saw a source backlog.
These timings point first to the source custody window and the rate at which downstream
custody is released, then to orbital forwarding. They provide no evidence of CPU saturation.
All 3,840 files arrived, with zero custody outstanding after 53.512 s of drain.
[Original hosted measurements](https://github.com/banderson777/bpsec-bplib-integration/actions/runs/48375643873)

In that historical run, the source slowed admission at 32 outstanding in-memory custody entries. Work already queued
for processing can push sampled durable rows above 32. In the control, the demo woke workers about every
200 ms. BPNode used ten notifications as its one-second maintenance clock, so checks for
due compressed custody signals and storage cleanup could run about two seconds apart or
longer when a worker was delayed. BPNode now measures a second using the same platform
monotonic clock as the custody timers. A late wake services the deadline once. Egress
continues on every wake, with the source window, integrity checks, storage durability and
contact timers held fixed.

The four-MOC demo now schedules work at a nominal 10 Hz, the frequency assumed by
the mission profile. The contact-zero task issues a work wake halfway between its
200 ms contact checks. It can admit the next batch and service pending inbound data
and acknowledgments without waiting for the next contact poll. Secondary contacts
continue checking every 200 ms. This change is confined to the native four-MOC harness.
The five-node baseline and seven-node profile keep their original cadence.
A virtual-clock regression checks wake times, retry spacing and the single scheduler
owner without setting wall-clock performance thresholds in CI.

In three sequential WSL2 workload runs, all four MOCs verified 960 files apiece and
all ten nodes ended with zero custody. The elapsed-time correction alone had little effect
on throughput. The additional work wake made the larger difference on this host.

| WSL2 run (120 s, 8 offers/s/source) | Admitted by cutoff | Delivered by cutoff | Median offer-to-admission | Custody drain after cutoff |
| --- | ---: | ---: | ---: | ---: |
| Original, 200 ms work | 1,660 | 1,487 | 77.23 s | 297.857 s |
| Elapsed-time maintenance, 200 ms work | 1,672 | 1,494 | 77.15 s | 309.979 s |
| Elapsed-time maintenance, 100 ms work | 2,774 | 2,623 | 19.16 s | 98.328 s |

These are individual WSL trials. Local builds and unit tests shared the host for parts
of the first two runs. Use a same-runner control for a hosted comparison.

#### Same-runner Ubuntu comparison

One standard GitHub-hosted Ubuntu 24.04 job ran the original BPNode (`8bd7f47`) and
the corrected BPNode (`0a9f889`) sequentially on the same VM. Each trial used a fresh
runtime, the same OSAL revision, eight mixed-size offers per second from each LUN,
a two-minute offer window and the full post-shutdown audit. The counts below are within
that window. The CPU column is mean process usage in percent of one core. Peak custody
includes drain. Each arrow runs from original to corrected.

| Node | Count measured | Bundles | CPU (%) | Peak durable custody |
| --- | --- | ---: | ---: | ---: |
| LUN1 | Admitted | 736 → 960 | 1.48 → 1.97 | 32 → 21 |
| LUN2 | Admitted | 739 → 960 | 1.50 → 2.10 | 40 → 19 |
| LUN3 | Admitted | 735 → 960 | 1.46 → 2.11 | 45 → 21 |
| LUN4 (direct) | Admitted | 687 → 960 | 1.40 → 2.09 | 44 → 22 |
| Orbiter | Data ingress | 2,134 → 2,877 | 1.75 → 2.37 | 106 → 52 |
| Ground | Data ingress | 2,790 → 3,833 | 2.11 → 2.92 | 119 → 67 |
| MOC1 | Delivered | 708 → 958 | 1.48 → 1.96 | 0 → 0 |
| MOC2 | Delivered | 711 → 958 | 1.55 → 1.84 | 0 → 0 |
| MOC3 | Delivered | 707 → 958 | 1.39 → 1.88 | 0 → 0 |
| MOC4 | Delivered | 662 → 958 | 1.38 → 1.80 | 0 → 0 |

Delivery during the window rose from 2,788 to 3,832 files (23.23 to 31.93 files/s,
a 37.4% increase). Source admission rose from 2,897 to all 3,840. Median wait before
admission fell from 18.659 s to 0.050 s, and end-to-end p95 fell from 43.220 s to
0.651 s. The final eight files were in flight at cutoff. Custody drained in 3.706 s
after cutoff, compared with 56.998 s. Both runs verified all 960 payloads per MOC,
matched 10,571 positive signals to committed releases and finished with zero custody
at every node. [Paired Ubuntu workflow and downloadable audits](https://github.com/banderson777/bpsec-bplib-integration/actions/runs/48382498497)

At 32 offered files/s the corrected scheduler kept up with admission. The
shared orbiter-to-ground path took 477 ms at p95 from ingress to next ingress,
compared with 95–99 ms on the four ground-to-MOC hops. The shared link had no
repeat arrivals or additional contact starts. Ground used the most CPU (2.92%
of one core). These measurements motivated the higher-load trace below, which
separates orbital queue wait from the time the ground station takes to read
and acknowledge a transfer.

#### High-load orbital egress trace

The optional `high_load_orbital_trace` input to the Ubuntu workflow offers 16 mixed-size
files/s from each of four sources for 120 seconds (7,680 offers). To reproduce on Linux,
use a fresh run directory and the `--four-mocs --orbit-trace` mission build described above:

```sh
python3 demo/test_lunar_load.py --build-dir "$LUNAR_BUILD" --run-dir "$LUNAR_RUN/orbital-high" \
  --rate 16 --seconds 120 --feed-batch 8 --drain-seconds 1200 --audit-releases --trace-egress
```

`orbital-egress.csv` records monotonic nanoseconds per attempt. Eligibility starts when
the producer calls the orbital ground-contact queue after routing and storage decisions.
Enqueue and dequeue are stamped under its mutex. The sender thread and transfer ID link
the dequeue to the start of the TCPCLv4 send and its validated final cumulative ACK.
The ground-side first segment-header read is on the same host clock. A read from the
duplex send dispatcher is distinguished from a read by the ingress worker. The local
storage ID and full primary identity distinguish requeues and storage-ID collisions.

`orbital-egress.json` reports nearest-rank percentiles in microseconds and sums of
bundle times in nanoseconds. Queue residence is split into worker inactivity, service
of earlier TCPCL transfers and other active work. A sum counts concurrent waits once per
bundle. It cannot be interpreted as elapsed wall time. The audit checks 5,763 distinct
orbital primary identities (three sources with 1,920 data records and one completion
each) against ground ingress. LUN4 joins the network at ground and bypasses this link.
The payload and durable custody audits run separately.

#### Why the receiving worker changed

TCPCLv4 egress on this contact waits for the final ACK before starting the next
bundle. The receiving worker could ACK one bundle, find the socket empty and
return to its 10 Hz scheduler just before the sender issued the next transfer.
The original BPNode change gave an active TCPCLv4 burst one additional receive
opportunity. After a successful nonempty ingress and an empty poll, that build
yielded for 1 ms outside the session lock and rechecked once. A successful next
bundle can earn another recheck within the configured ingress bit budget.
An initially idle contact, a second empty poll, a failed yield, a transport
error or budget exhaustion ends the cycle. A delayed peer can still wait for
the next periodic wake.

Current builds use [bounded active rechecks](custody-send-timing.md) so
a peer can record its transport ACK before sending the next transfer.
The measurements below describe the earlier one-recheck configuration.

In a controlled 30-second WSL2 comparison, only the ground station BPNode
module changed. Both runs used the same ten-node mission and 16 files/s/source.
Deliveries during the window rose from 704 to 1,411. Median orbital queue
residence fell from 5,033 ms to 2.53 ms, median send-to-ACK from 100.17 ms to
1.32 ms, and median ground-worker inactivity before header read from 99.85 ms
to zero. In the original run, 99.8% of cumulative orbital queue residence
overlapped service of earlier transfers. The orbital sender was inactive for less than
0.01% of queue residence. The single recheck improved typical service but
the corrected p95 send-to-ACK was still 98.22 ms. Both runs verified all
1,920 files and 5,291 committed custody releases, with zero outstanding on
all ten nodes.

The paired GitHub-hosted Ubuntu 24.04 run offered 64 files/s for 120 seconds on
the same runner, first with the instrumented control and then with the receive
fix deployed to every node. All ten nodes shared one host and used TCP loopback.
The timings include instrumentation overhead and exclude lunar propagation delay.

| Measurement | Original | Bounded receive recheck |
| --- | ---: | ---: |
| Files delivered within 120 s | 2,881 | 7,667 |
| Files/s within 120 s | 24.01 | 63.89 |
| Queue eligibility to enqueue, median / p95 (ms) | 99.66 / 99.90 | 0.00 / 0.00 |
| Queue residence, median / p95 (ms) | 5,305.91 / 5,907.54 | 76.87 / 82.67 |
| Dequeue to send, median / p95 (ms) | 0.04 / 0.06 | 0.01 / 0.04 |
| Ground ingress worker inactive before header read, median / p95 (ms) | 99.92 / 100.09 | 0.00 / 78.64 |
| Ground header read to final ACK, median / p95 (ms) | 0.06 / 0.14 | 0.03 / 0.09 |
| Orbital send to final ACK, median / p95 (ms) | 100.01 / 100.20 | 1.08 / 78.77 |
| Offer to destination delivery, p95 (s) | 325.45 | 0.63 |
| Custody drain after cutoff (s) | 353.70 | 4.45 |

Both runs matched all 5,763 orbital data and completion identities against
ground ingress, recovered all 1,920 payloads per MOC byte-for-byte, matched
21,131 committed custody releases, and reported zero retained custody at
each of the ten nodes. Download the `complete-source-and-validation` artifact
for the per-attempt CSVs and per-node audits in `lunar-control` and
`lunar-acceptance`. [Paired Ubuntu run](https://github.com/banderson777/bpsec-bplib-integration/actions/runs/48393848794)

#### Before the repair — orbital disconnect on December 9, 2026

All three trials offered 3,840 data bundles. WSL2 with eight admissions per wakeup delivered
3,716 by deadline, WSL2 with one delivered 3,689, and GitHub-hosted Ubuntu 24.04 with eight
delivered 3,767. The first orbital close occurred 10.622, 10.613, and 10.645 seconds after the
first scheduled offer respectively. All three traces record the orbiter's pending receive queue
at its four-transfer limit while sending, followed by a ground socket poll error within 0.18 ms.
All three direct-path destinations received 960 files and all received file hashes verified.
These are single observations on shared WSL2 hardware and a separate cloud VM.

Ground queued positive custody signals for orbital bundles. The orbiter recorded zero matched
release IDs in each eight-admission trial and 14 distinct releases in the paced trial. The paced
releases occurred around 574.6 seconds and all 14 bundle IDs remained in rows marked custodial
after shutdown at the drain deadline. Trace signal delivery and post-release database cleanup
independently when checking a repair. The native Ubuntu job and its bounded trace exports are in
the [public GitHub Actions run](https://github.com/banderson777/bpsec-bplib-integration/actions/runs/48356011982).

### Before the repair — native Linux measurement on December 9, 2026

In the 8 bundles/s per LUN trial, all four publishers kept their 120-second schedule.
BPNode admitted 1,846 of 3,840 offers during that window and the MOCs durably delivered
1,578. Window goodput was 13.15 data bundles/s (8.76 KiB/s of application payload). The
lower-rate trial offered 4 bundles/s across the network and delivered all 480 by cutoff.

After the additional 480-second drain, MOC1 had 812 files, MOC2 had 807, MOC3 had 818,
and MOC4 had all 960. Every received file matched its source hash. The first three sources
had 443 missing deliveries in total. All 2,880 of their data bundles had reached the orbiter.
Ground observed only 2,437 distinct primaries from these sources. Each appeared at its
correct MOC. The orbiter retained 2,880 custody records, including previously forwarded
bundles, and ground retained 65 at the final sample. The test exited nonzero.

The orbital outbound contact logged 110 additional starts and ground observed 2,708 repeated
protected ingresses on that link. First arrival at the orbiter to first arrival at ground
took 22.9 seconds at p95 for matched bundles. Offer-to-MOC p95 was 199 seconds for delivered
bundles, including time waiting at the source. Missing deliveries are excluded from latency
percentiles. These observations localize the stall to the shared orbital path. The specific
transport or custody event responsible for the repeated contact starts needs a separate trace.

## Shared-receiver comparison scenario

Seven native C BPNode/cFS processes exchange BPv7 bundles over six duplex TCPCLv4 loopback connections. The surface nodes have independent input queues, custody databases, and source EIDs. Three send through the orbiter. The fourth joins the network at the Earth ground station. Every data bundle is addressed to the mission receiver at `ipn:50.1`.

| Source or relay | Node EID | Forwards data to |
| --- | --- | --- |
| Surface 1, 2, 3 | `ipn:10.0`, `ipn:11.0`, `ipn:12.0` | Orbiter `ipn:30.0` |
| Surface 4 | `ipn:13.0` | Earth ground station `ipn:40.0` directly |
| Orbiter | `ipn:30.0` | Earth ground station `ipn:40.0` |
| Earth ground station | `ipn:40.0` | Mission receiver `ipn:50.0` |

Each source uses service 1 and the run's test-group BIB and BCB keys. The receiver checks that the security source matches the primary source. Both relays forward without payload keys. The shared keys model one trusted test group. Rotation, source-specific credentials, propagation delay, and orbital mechanics are outside this scenario.

## Build and run

From the Linux integration checkout, use the [five-node prerequisites and Python environment](five-node-video-test.md). Choose a separate build directory. The orbiter needs four simultaneous contacts. The ordinary five-node mission uses three contact slots.

```sh
export LUNAR_BUILD="$HOME/bpsec-lunar-four-build"
export LUNAR_RUN="$(mktemp -d "$HOME/bpsec-lunar-four-XXXXXX")"
python3 demo/five_node.py build --lunar-four --build-dir "$LUNAR_BUILD"

python3 demo/test_lunar_four.py --build-dir "$LUNAR_BUILD" \
  --run-dir "$LUNAR_RUN/baseline" --counts 2 3 4 5
```

To build a backlog at the **orbiter**, increase the three orbital source counts and initially keep the ground station offline. The direct source waits for its first contact during the outage.

```sh
python3 demo/test_lunar_four.py --build-dir "$LUNAR_BUILD" \
  --run-dir "$LUNAR_RUN/orbit" --port-base 38210 --counts 24 24 24 4 \
  --batch 8 --payload-bytes 1024 --withhold ground --hold-seconds 6 --timeout 240
```

To build a backlog at the **ground station**, increase the direct source count and initially keep the mission receiver offline.

```sh
python3 demo/test_lunar_four.py --build-dir "$LUNAR_BUILD" \
  --run-dir "$LUNAR_RUN/ground" --port-base 38220 --counts 8 8 8 48 \
  --interval-ms 200 200 200 0 --batch 8 --payload-bytes 1024 \
  --withhold receiver --hold-seconds 6 --timeout 240
```

Each invocation needs a new run directory. Source arguments are ordered surface 1, 2, 3, then direct. `--counts` accepts 1–4096 data bundles per source, `--payload-bytes` accepts 1–4096 bytes, and `--batch` accepts 1 through the native `UINT_MAX` ADUs per source tick. Four `--interval-ms` values set the minimum spacing between each source's batches. Zero uses the native feed tick. The outage timer starts when the upstream relay first holds custody. Increase `--timeout` for larger or slower workloads. Tests run until verification succeeds or the transfer timeout expires and retain the node logs and databases.

## Read the results

`manifest.json` lists the workload and expected SHA-256 for every segment. `result.json` appears after the receiver verifies every file and receipt, all seven custody databases drain, and the observed bundle identities match on both paths. Keys 5, 6, and 7 in `unique_ingress_by_source` identify the orbiter, ground station, and mission receiver respectively. Source 13 sends one additional completion bundle after all data arrive. A retransmission of the same bundle counts once in this field.

`sampled_peak_custody` is the largest durable custody row count seen in periodic samples at each node. `custody_before_restoring_contact` records the upstream count just before the withheld process starts. These measurements show where stored bundles accumulate. Elapsed time includes the configured outage and custody drain. Each run directory contains private, disposable endpoint keys.

### Configuring the source custody window

The native file feeder reads `BPNODE_DEMO_SOURCE_CUSTODY_WINDOW` once at
startup. Each lunar source and the orbiter default to 1,024 bundles. The Earth
station and all MOCs default to `ULONG_MAX`. For the classic five-node lab,
nodes 1–2 default to 1,024 and nodes 3–5 (ground, cloud, MOC) to `ULONG_MAX`.
The startup log prints the effective value on every node. Only the originating
file feeder uses the window. Transit forwarding, custody release timers, pool
capacity and storage quotas have their own controls.

Use an unsigned decimal count or the literal `max` for the largest native
unsigned long (18,446,744,073,709,551,615 on 64-bit Ubuntu). Zero holds new
file admission, including completion records. At each tick the feeder admits
the smaller of its batch limit and the remaining in-memory custody slots.
Previously queued work can still enter durable storage. A large window does
not preallocate that number of slots.

For an individual process set the environment variable before starting its
node. For the seven- and ten-node Python runners use `--source-custody-window`
to configure the four lunar sources together. The load runner verifies all
ten effective settings in the startup logs and records them in `window.json`.
For example:

```sh
python3 demo/test_lunar_load.py --build-dir "$LUNAR_BUILD" --run-dir "$LUNAR_RUN/window64" \
  --source-custody-window 64 --rate 20 --seconds 120 --feed-batch 8 \
  --drain-seconds 1200 --audit-releases --trace-egress
python3 demo/saturation_probe.py "$LUNAR_RUN/window64"
```

The manual GitHub Actions workflow **Compare native source custody windows**
uses one Ubuntu 24.04 runner and one build. It compares windows 32 and 64 at
20 files/s/source, then raises the window-64 offer rate in steps. It flags a
sustained backlog when each of the last two 40-second intervals adds more than
one second of offered work and at least five seconds of work remain at cutoff.
At the first flagged higher rate it runs a `max` control to distinguish source
gating from downstream congestion. The artifact contains per-node effective
settings, source gate decisions summarized against published inputs, route
counts, TCPCL ACK timing, file inventories and custody audits.

#### Hosted custody-window comparison

Four sources offered the same mixed-size sequence for 120 seconds per trial on one
Ubuntu 24.04 runner. The final column starts at the end of the offer window.

| Source window | Offered files/s, all sources | Files offered | Delivered in window | Still awaiting admission at cutoff | Custody drain (s) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 32 | 80 | 9,600 | 7,682 | 1,918 | 33.68 |
| 64 | 80 | 9,600 | 9,591 | 4 | 3.63 |
| 64 | 96 | 11,520 | 11,484 | 1 | 4.78 |
| 64 | 112 | 13,440 | 13,411 | 0 | 4.32 |
| 64 | 128 | 15,360 | 15,321 | 21 | 4.67 |
| 64 | 160 | 19,200 | 15,377 | 3,823 | 34.72 |
| max | 160 | 19,200 | 19,172 | 4 | 4.71 |

Window 64 kept up through 128 offered files/s on this host. At 160 files/s,
all 3,823 files outstanding at cutoff were at the sources. The window blocked
58.8% of feed ticks with a published input. At the same rate with the maximum
window, none of those ticks was blocked and only 28 files were still in flight
or waiting for admission at cutoff. Each trial recovered every file at its
assigned MOC, reconciled positive custody signals with committed releases, and
ended with zero retained custody on every node. These measurements use native
processes communicating over loopback. [Hosted trials and downloadable evidence](https://github.com/banderson777/bpsec-bplib-integration/actions/runs/48404298133)

A separate [downstream saturation run](https://github.com/banderson777/bpsec-bplib-integration/actions/runs/48408729478)
starts with a 64-slot control at 160 offered files/s, then tests the maximum
window at the same and higher rates on a fresh runner. Its archive uses the
same five route boundaries: source admission, first-hop ingress, orbital
egress to ground, ground forwarding to a MOC, and local delivery. LUN4 bypasses
the orbital hop. Compare outstanding work at the same boundary and time across
profiles. A TCPCL ACK confirms transport receipt; the independent custody
audit checks committed releases and reopens each stopped node's database.

With the source window set to `max`, all four sources together kept up through
320 offered files/s under the sustained-backlog criterion. At 384 files/s,
the 10 Hz source feeder and its eight-file batch limit set a nominal ceiling
of 320 admissions/s. It admitted 38,273 of 46,080 files during the 120-second
window (318.94/s). Of the 7,851 outstanding at cutoff, 7,807 were awaiting
source admission and 44 were already in the network. No ready-input tick was
blocked by the custody window. All 46,080 files arrived and all ten nodes
reported zero retained custody 29.53 s after cutoff. The audit reconciled
126,731 committed custody releases. This is a lab file-feeder limit. The run
does not establish the maximum throughput of an orbital or ground link.

To reproduce the last two loads, run the preceding example in fresh directories
with `--source-custody-window max` and `--rate 80` or `--rate 96`. The rate
argument is per source. [Download the per-trial delivery, custody, and timing evidence](https://github.com/banderson777/bpsec-bplib-integration/actions/runs/48408729478/artifacts/16338143015).

### Increasing the source feeder batch

For a single native source, set `BPNODE_DEMO_FEED_BATCH` before launching
BPNode. The default is eight. The range is 1 through the platform's `UINT_MAX`
(4,294,967,295 on the tested Ubuntu build). The load runner's `--feed-batch`
sets that budget at all four sources and checks their startup logs. A tick
can finish early if the next file has yet to arrive, the custody allowance
runs out, or the local ingress queue cannot accept the next file.

To run a 120-second, 384-files/s trial with a 64-file batch, use a fresh
directory and rebuild the instrumented mission with the updated BPNode:

```sh
GIT_DIR=/dev/null python3 demo/five_node.py build --four-mocs --orbit-trace --build-dir "$LUNAR_BUILD"
python3 demo/test_lunar_load.py --build-dir "$LUNAR_BUILD" --run-dir "$LUNAR_RUN/b64-r96" \
  --feed-batch 64 --source-custody-window max --rate 96 --seconds 120 \
  --drain-seconds 900 --audit-releases --trace-egress
python3 demo/saturation_probe.py "$LUNAR_RUN/b64-r96"
```

In the **Compare native source custody windows** workflow, select
`feeder_ladder` to increase the per-source offer rate from 96 to as high as
512 files/s. At 40, 80 and 120 seconds the probe counts distinct data bundles
seen on the sending side of each forwarding stage but still missing at the
next node's ingress. It combines the three orbital source streams on their
shared link and tracks the direct lunar source separately. A stage qualifies
when its queue grows by more than one second of its measured input in each
of the last two intervals and holds at least five seconds of input at cutoff.
The workflow repeats the first qualifying rate and archives both trials.
Per-stage times include storage, scheduling and transport. Terminal file
hashes and durable custody releases are audited independently after drain.

### Measured throughput with a 64-file feeder batch

Four sources offered mixed-size files for 120 seconds per trial on one
GitHub-hosted Ubuntu 24.04 runner. Every source reported a custody window of
18,446,744,073,709,551,615. The third column counts files delivered before
the sources stopped offering new files. Drain time includes delivery of the
remaining files and release of durable custody on all ten nodes.

| Offered files/s (total) | Files offered | Delivered by 120 s | Delivered after drain | Drain after cutoff | Outstanding custody |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 384 | 46,080 | 46,001 | 46,080 | 4.43 s | 0 |
| 512 | 61,440 | 61,333 | 61,440 | 5.50 s | 0 |
| 640 | 76,800 | 66,271 | 76,800 | 29.50 s | 0 |
| 768 | 92,160 | 65,870 | 92,160 | 59.66 s | 0 |
| 768 (repeat) | 92,160 | 65,164 | 92,160 | 61.93 s | 0 |

The first persistent backlog was on the three lunar paths into the orbiter
at 640 offered files/s. Each had 1,060–1,085 admitted files still awaiting
orbital ingress at cutoff. The direct LUN4 path had 43. The shared
orbiter-to-ground stage had 85 pending and passed about 395 files/s over
the offer window. This localizes the accumulating work to the paths before
orbital ingress. The probes measure the combined effects of sender storage,
scheduling, TCPCL and receiver processing on a single host.

At 768 offered files/s the direct LUN4-to-ground backlog also grew, reaching
0, 456 and 1,071 at the three checkpoints. This triggered the workflow's
growth criterion. On the repeat it already held 1,083 files at the first
checkpoint and still held 1,050 at cutoff. The repeat reproduced a large
backlog and a delivery plateau (543–549 files/s across the two trials),
although it did not reproduce the same growth curve. Neither trial recorded
a custody-window block or a contact restart. Orbiter-to-ground send-to-ACK
p95 was 1.62 and 1.69 ms. Each trial delivered 23,040 byte-verified files to
each MOC and reconciled 253,451 committed custody releases. The ten reopened
node databases were empty of outstanding custody in both trials.
[Hosted run and timing, delivery and custody evidence](https://github.com/banderson777/bpsec-bplib-integration/actions/runs/48435090639).

The local WSL2 run had a lower operating limit. At 160 total files/s, the
ground-to-MOC4 backlog grew from 330 to 447 to 575. All 19,200 files arrived
and all ten nodes cleared custody after 547.13 seconds of drain. At 384
files/s under WSL2, only 38,323 of 46,080 files arrived by the 900-second
drain deadline and 11,518 custody rows remained across the ten nodes. The
orbital contact restarted 201 times. This profile failed the acceptance
test. The hosted run at the same offered rate cleared custody in 4.43 seconds.
[Download the local WSL2 delivery and custody audits](validation-lunar-feeder-2026-12-09/local-feeder-custody-audits.zip).
