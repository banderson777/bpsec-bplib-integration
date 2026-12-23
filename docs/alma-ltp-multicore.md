# Multicore scheduling for local LTP relays on AlmaLinux

On 2026-12-23, placing the two synchronous peers on one guest CPU and
the driver on another raised median throughput by **46–111%** across
the four C/Rust directions. Combined CPU time per MiB fell **23–41%**
in matched runs. With two concurrent transfers, one independent pair
per guest core reached **1,413 Mbit/s** combined. The ordinary scheduler
delivered **618 Mbit/s** in the corresponding control.

All 16 LTP/UDP directions passed. The [full matrix](#full-grid) passed
84 of 85 configurations. HDTN → Rust TLS again failed during startup
because the client sent no certificate. HDTN logged a certificate-required
alert and Rust logged that the peer did not return a certificate. No
authentication settings changed. HDTN → ION recorded 49 acknowledgments,
no backlog drops and no checkpoint timer expirations. Its throughput
varied from [93.60 Mbit/s previously](alma-ltp-events.md) to 44.51
in this grid. That pair inherits its usual scheduler in both tests.
The short runs do not establish why its timing changed.

## What explains the single-vCPU result?

A C or Rust relay sends one block and waits for its LTP report before
starting the next. The receiver wakes the sender when it reports the
block. The sender sends a report acknowledgment, then more data. This
puts a succession of short UDP handoffs on the critical path. The
previous [event-driven change](alma-ltp-events.md) removed fixed polling
sleeps. It still left the two blocked peers waking each other.

The placement study held receiver settings fixed except for the small
profile. Each profile includes four directions, four fresh launches per
direction and three bursts per launch. Medians below pool 48 bursts.
The CPU counters cover the first two bursts in each launch.

| Layout | Tx, Rx, driver vCPUs | Median Mbit/s | Migrations | Voluntary switches | Involuntary switches |
| --- | --- | ---: | ---: | ---: | ---: |
| inherit | unrestricted | 356.75 | 6 | 1169 | 1 |
| split | 2, 1, 0 | 355.81 | 0 | 1187 | 0 |
| sibling | 2, 3, 0 | 375.73 | 0 | 1164 | 0 |
| peers | 2, 2, unrestricted | 651.63 | 0 | 836 | 575 |
| paired | 2, 2, 0 | 614.85 | 0 | 846 | 597 |
| one | 2, 2, 2 | 769.89 | 0 | 1231 | 1006 |
| small | 2, 2, 0 | 648.11 | 0 | 845 | 582 |

* The unpinned peers occupied different vCPUs at both boundaries in
  all 32 sampled intervals. Forcing them onto separate cores eliminated
  observed migrations with little change to throughput. Even sibling
  vCPUs were slower than placing the relays on one logical CPU.
* Moving only the receiver from CPU 1 to CPU 2 with sender and driver
  unchanged raised the pooled median from 355.81 to 614.85 Mbit/s.
  Total switches increased. This is consistent with lower handoff costs
  when the waiting peer can run locally. The counters cannot isolate
  virtual interrupts, hardware cache behavior or host scheduling latency.
* Keeping the driver local helped further. It supplies each burst
  and collects 16 UDP outputs. These are real parts of the measured
  loopback path. External links, persistent queues and CPU-intensive
  payload processing have different trade-offs.

## Choosing the placement

Use `--ltp-cpus paired` for one local pair with a separate test driver.
It chooses only permitted CPUs. The default is `inherit`. Explicit
triples permit partitioning independent pairs. No command reserves
a core or changes the host scheduler. A single paired layout applies
only to the four C/Rust combinations on LTP and the same four on
LTP over EPP. The driver leaves HDTN, ION and other CLAs unpinned.
The C and Rust mixed peers also accept `BPLTP_CPU` when used directly.
The placement option changes the Linux relay processes. No changes
were made to cFS task scheduling, sender reliability, protocol timers
or admission policy.

The [resource limit guide](ltp.md#event-driven-ltp-reception) describes
the independent receive limits. The default uses 32 packets per call,
two sessions and a maximum 1,000 ms idle wait. The small profile uses
one packet, one session and 30,000 ms. Readiness and earlier protocol
deadlines still wake the peer. Small is appropriate for a single serial
flow if one in-flight block is sufficient. Limits bound per-call work
and state. They do not cap total CPU consumption.

## Matched placement results

[112 successful launches](alma-ltp-multicore-placements.jsonl). Each
row includes 12 bursts. CPU percentages measure active delivery, so
a faster case can use a higher percentage and spend less CPU time per
MiB. Compare the range as well as the median.

| Link | Median Mbit/s | Range | Tx CPU % | Rx CPU % | CPU ms/MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| C → C inherit | 365.07 | 231.68–514.48 | 27.6 | 17.8 | 11.01 |
| C → C split | 339.28 | 229.94–499.57 | 28.0 | 19.1 | 13.20 |
| C → C sibling | 351.68 | 271.45–519.65 | 27.2 | 17.4 | 11.29 |
| C → C peers | 694.58 | 632.34–909.05 | 39.0 | 19.3 | 6.73 |
| C → C paired | 697.17 | 341.31–920.07 | 41.3 | 16.8 | 8.51 |
| C → C small | 727.86 | 673.92–949.22 | 40.3 | 17.9 | 6.64 |
| C → C one | 738.31 | 533.33–1007.60 | 36.3 | 18.8 | 6.02 |
| C → Rust inherit | 403.95 | 258.86–474.57 | 25.7 | 25.1 | 12.01 |
| C → Rust split | 326.95 | 212.72–446.77 | 24.7 | 25.8 | 14.76 |
| C → Rust sibling | 397.88 | 241.56–476.89 | 23.0 | 25.4 | 11.94 |
| C → Rust peers | 617.26 | 422.95–791.07 | 32.1 | 31.0 | 8.42 |
| C → Rust paired | 591.74 | 441.67–817.35 | 32.9 | 30.9 | 8.44 |
| C → Rust small | 556.64 | 127.97–739.49 | 21.6 | 20.1 | 8.35 |
| C → Rust one | 748.51 | 475.17–869.89 | 32.6 | 35.3 | 7.81 |
| Rust → C inherit | 310.60 | 229.61–477.49 | 26.0 | 18.8 | 12.00 |
| Rust → C split | 399.91 | 277.39–514.95 | 30.3 | 18.1 | 10.51 |
| Rust → C sibling | 385.57 | 275.17–520.10 | 30.1 | 18.6 | 11.38 |
| Rust → C peers | 661.59 | 494.54–970.63 | 41.7 | 17.5 | 7.34 |
| Rust → C paired | 654.12 | 554.94–846.10 | 41.3 | 17.5 | 7.14 |
| Rust → C small | 696.97 | 626.62–905.45 | 43.2 | 17.6 | 6.98 |
| Rust → C one | 890.56 | 443.84–1197.03 | 42.2 | 22.6 | 5.67 |
| Rust → Rust inherit | 340.81 | 220.49–539.39 | 25.7 | 24.5 | 13.44 |
| Rust → Rust split | 351.19 | 244.59–470.05 | 27.2 | 25.9 | 14.18 |
| Rust → Rust sibling | 316.38 | 224.94–451.64 | 24.9 | 25.9 | 14.39 |
| Rust → Rust peers | 575.27 | 485.04–729.17 | 33.9 | 29.7 | 8.74 |
| Rust → Rust paired | 601.72 | 472.99–766.21 | 32.1 | 30.0 | 8.28 |
| Rust → Rust small | 585.10 | 456.88–663.93 | 32.7 | 29.2 | 8.70 |
| Rust → Rust one | 732.47 | 497.93–1017.20 | 35.9 | 34.0 | 7.21 |

## Concurrent C and Rust transfers

[32 synchronized launches](alma-ltp-multicore-concurrent.jsonl) each
ran a C → C pair and a Rust → Rust pair on distinct ports. Each has
its own feeder and collector. A barrier after frame preparation aligns
each measured burst. The rate uses both payloads over the interval
from the earliest first send to the latest final receive. It includes
start skew and does not add separately timed rates. Each layout has
four launches and 12 joint bursts.

| Layout | C sender, receiver, driver | Rust sender, receiver, driver |
| --- | --- | --- |
| free / repeat | inherited | inherited |
| shared | 2, 2, 0 | 2, 2, 1 |
| split | 2, 1, 0 | 0, 3, 2 |
| pairs | 2, 2, 0 | 0, 0, 2 |
| local | 2, 2, 2 | 0, 0, 0 |
| lanes | 2, 2, 3 | 0, 0, 1 |
| spread | 2, 2, 1 | 0, 0, 3 |

| Layout | Median Mbit/s | Range | Four-peer CPU % | CPU ms/MiB |
| --- | ---: | ---: | ---: | ---: |
| free | 595.16 | 459.12–920.72 | 100.0 | 13.43 |
| shared | 662.86 | 425.59–716.32 | 64.2 | 8.08 |
| split | 410.24 | 218.88–725.69 | 45.0 | 12.92 |
| pairs | 589.38 | 218.04–769.62 | 33.6 | 8.01 |
| repeat | 618.34 | 501.52–1033.24 | 97.0 | 12.19 |
| local | 1413.07 | 998.99–1820.43 | 122.9 | 6.79 |
| lanes | 1258.13 | 830.42–1442.03 | 114.5 | 7.81 |
| spread | 1209.72 | 920.52–1575.74 | 112.2 | 7.45 |

The first phase used free, shared, split and pairs. With pairs, each
driver competed with the other transfer's relays. Only nine of its
12 joint bursts overlapped. The elapsed-time calculation includes all
12. The second phase introduced local, lanes and spread with a new
unrestricted control (repeat). All 12 bursts overlapped in each other
layout. For these short transfers the best measured configuration kept
each whole path together and used two independent vCPUs. The four-vCPU
lanes layout also more than doubled the repeat control's throughput.

## Full grid

[All 85 attempts](alma-ltp-multicore-grid.jsonl) used the paired policy
where eligible and default receive limits. The first name sends.
For LTP self-pairs in this grid, C and Rust reached 593.11 and 590.74
Mbit/s versus 496.32 for HDTN and 57.44 for ION. C and Rust run the
repository's CLA peers. HDTN and ION run full native BP forwarders.
This is a comparison of these configurations on one VM.

| Link | Median Mbit/s | Range | Tx CPU % | Rx CPU % | CPU ms/MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| udp C → C | 1216.67 | 1178.56–1560.28 | 16.9 | 11.9 | 1.85 |
| udp C → Rust | 1870.93 | 1461.40–2740.62 | 14.3 | 18.3 | 1.26 |
| udp C → HDTN | 571.51 | 570.13–1130.55 | 4.4 | 78.4 | 12.27 |
| udp C → ION | 170.56 | 143.07–206.89 | 1.7 | 94.0 | 47.63 |
| udp Rust → C | 1633.93 | 1143.17–2449.98 | 14.7 | 18.4 | 1.45 |
| udp Rust → Rust | 1779.52 | 1463.33–2149.27 | 17.0 | 18.6 | 1.57 |
| udp Rust → HDTN | 904.37 | 708.79–967.75 | 5.8 | 81.3 | 9.53 |
| udp Rust → ION | 161.40 | 138.83–162.85 | 1.3 | 104.2 | 59.55 |
| udp HDTN → C | 952.94 | 507.64–1083.66 | 90.2 | 7.4 | 12.48 |
| udp HDTN → Rust | 804.76 | 424.26–811.65 | 84.2 | 9.4 | 9.82 |
| udp HDTN → HDTN | 617.43 | 516.27–661.47 | 61.1 | 66.8 | 18.67 |
| udp HDTN → ION | 168.64 | 154.50–172.99 | 22.1 | 87.2 | 53.84 |
| udp ION → C | 113.30 | 110.82–146.98 | 100.4 | 3.3 | 68.25 |
| udp ION → Rust | 102.41 | 100.65–111.00 | 101.9 | 4.1 | 87.89 |
| udp ION → HDTN | 120.08 | 120.06–146.80 | 100.1 | 42.6 | 90.91 |
| udp ION → ION | 94.41 | 72.25–109.47 | 51.7 | 75.8 | 130.92 |
| stcp C → C | 1394.45 | 748.47–1435.67 | 28.7 | 24.6 | 3.25 |
| stcp C → Rust | 1238.89 | 1127.43–1337.61 | 22.9 | 19.3 | 2.82 |
| stcp C → HDTN | 748.92 | 703.34–787.28 | 14.5 | 56.6 | 8.16 |
| stcp C → ION | 127.98 | 126.59–143.37 | 5.2 | 100.9 | 70.09 |
| stcp Rust → C | 1222.97 | 1087.22–1531.13 | 26.1 | 21.7 | 3.27 |
| stcp Rust → Rust | 1281.49 | 1242.70–1560.10 | 22.7 | 19.9 | 2.90 |
| stcp Rust → HDTN | 922.87 | 775.01–940.66 | 15.3 | 53.6 | 6.96 |
| stcp Rust → ION | 132.39 | 117.02–180.58 | 2.4 | 96.3 | 54.49 |
| stcp HDTN → C | 715.27 | 12.71–736.59 | 3.6 | 0.3 | 13.00 |
| stcp HDTN → Rust | 819.20 | 12.76–839.72 | 3.1 | 0.6 | 12.40 |
| stcp HDTN → HDTN | 12.55 | 12.53–503.96 | 3.0 | 2.5 | 18.89 |
| stcp HDTN → ION | 11.42 | 10.62–58.57 | 6.2 | 28.8 | 153.93 |
| stcp ION → C | 94.43 | 76.93–140.26 | 106.5 | 5.2 | 110.78 |
| stcp ION → Rust | 78.37 | 71.20–102.78 | 106.1 | 5.4 | 111.53 |
| stcp ION → HDTN | 104.84 | 101.60–113.36 | 102.1 | 31.4 | 103.51 |
| stcp ION → ION | 57.32 | 11.37–62.01 | 21.5 | 21.8 | 189.12 |
| v4 C → C | 75.82 | 71.06–86.63 | 18.7 | 19.2 | 40.75 |
| v4 C → Rust | 94.51 | 78.70–95.93 | 18.4 | 16.4 | 30.72 |
| v4 C → HDTN | 41.53 | 38.28–42.91 | 9.0 | 55.6 | 128.69 |
| v4 Rust → C | 68.79 | 32.12–92.90 | 17.5 | 20.7 | 40.70 |
| v4 Rust → Rust | 89.29 | 82.61–90.23 | 17.5 | 18.0 | 33.26 |
| v4 Rust → HDTN | 44.88 | 44.74–45.61 | 9.3 | 57.9 | 125.09 |
| v4 HDTN → C | 752.94 | 735.04–758.39 | 105.3 | 19.9 | 14.34 |
| v4 HDTN → Rust | 356.68 | 320.36–368.59 | 94.9 | 31.2 | 31.20 |
| v4 HDTN → HDTN | 384.21 | 12.25–605.15 | 85.0 | 39.6 | 22.85 |
| tcp HDTN → HDTN | 12.42 | 12.41–12.50 | 3.1 | 2.3 | 36.82 |
| tcp HDTN → ION | 12.19 | 11.96–12.23 | 2.9 | 15.9 | 129.20 |
| tcp ION → HDTN | 98.99 | 93.19–130.90 | 104.8 | 11.6 | 90.35 |
| tcp ION → ION | 60.51 | 56.96–61.83 | 40.2 | 71.0 | 158.02 |
| ltp C → C | 593.11 | 545.87–598.30 | 38.7 | 15.9 | 8.13 |
| ltp C → Rust | 525.92 | 445.08–597.00 | 31.7 | 28.9 | 9.22 |
| ltp C → HDTN | 146.03 | 142.64–152.45 | 22.8 | 91.9 | 65.57 |
| ltp C → ION | 66.51 | 62.12–66.68 | 7.8 | 109.9 | 154.29 |
| ltp Rust → C | 447.72 | 431.01–669.86 | 39.1 | 24.9 | 10.34 |
| ltp Rust → Rust | 590.74 | 486.70–616.73 | 33.6 | 29.4 | 8.84 |
| ltp Rust → HDTN | 244.52 | 234.44–256.47 | 28.2 | 87.9 | 40.97 |
| ltp Rust → ION | 66.68 | 65.35–72.36 | 9.2 | 107.5 | 148.74 |
| ltp HDTN → C | 565.10 | 547.84–622.35 | 106.9 | 21.6 | 18.70 |
| ltp HDTN → Rust | 529.47 | 526.78–563.34 | 126.0 | 29.4 | 24.41 |
| ltp HDTN → HDTN | 496.32 | 447.08–530.58 | 95.3 | 75.3 | 28.50 |
| ltp HDTN → ION | 44.51 | 42.67–48.51 | 27.7 | 101.7 | 251.78 |
| ltp ION → C | 99.29 | 64.05–104.88 | 108.1 | 5.4 | 93.80 |
| ltp ION → Rust | 97.34 | 89.30–122.66 | 108.5 | 7.5 | 90.13 |
| ltp ION → HDTN | 89.47 | 88.69–101.25 | 109.2 | 31.7 | 133.63 |
| ltp ION → ION | 57.44 | 57.24–65.98 | 63.3 | 78.3 | 208.11 |
| tls Rust → Rust | 68.13 | 62.39–80.72 | 24.7 | 24.8 | 63.88 |
| tls Rust → HDTN | 29.76 | 27.23–37.37 | 14.9 | 61.1 | 192.55 |
| tls HDTN → Rust | Failed | — | — | — | — |
| tls HDTN → HDTN | 244.86 | 194.35–354.71 | 70.2 | 47.3 | 39.86 |
| epp C → C | 719.06 | 532.22–781.20 | 9.0 | 8.8 | 2.03 |
| epp C → Rust | 666.30 | 555.36–1155.70 | 9.0 | 6.2 | 1.72 |
| epp C → ION | 99.67 | 86.37–119.79 | 1.4 | 91.8 | 78.19 |
| epp Rust → C | 1011.78 | 625.05–1064.17 | 11.9 | 6.6 | 2.05 |
| epp Rust → Rust | 662.38 | 370.65–974.30 | 10.1 | 7.6 | 1.92 |
| epp Rust → ION | 74.50 | 72.07–105.90 | 1.7 | 96.4 | 94.52 |
| epp ION → C | 115.80 | 104.38–144.80 | 86.0 | 1.9 | 61.03 |
| epp ION → Rust | 118.30 | 107.42–128.47 | 94.8 | 2.8 | 72.99 |
| epp ION → ION | 82.33 | 76.36–83.66 | 67.0 | 71.2 | 145.57 |
| ltpepp C → C | 746.10 | 714.98–813.32 | 39.9 | 18.9 | 6.56 |
| ltpepp C → Rust | 606.21 | 430.78–676.30 | 33.1 | 31.0 | 8.49 |
| ltpepp Rust → C | 723.45 | 695.91–727.17 | 44.0 | 18.1 | 7.40 |
| ltpepp Rust → Rust | 447.25 | 429.73–657.20 | 44.9 | 26.4 | 11.32 |
| ipc HDTN → HDTN | 688.25 | 542.34–712.17 | 99.7 | 63.8 | 23.33 |
| encap HDTN → HDTN | 615.16 | 423.82–708.86 | 100.8 | 49.1 | 25.47 |
| ltpencap HDTN → HDTN | 473.76 | 335.58–568.94 | 102.0 | 79.4 | 39.62 |
| dgr ION → ION | 1.25 | 0.78–1.78 | 1.9 | 2.1 | 348.63 |
| spp ION → ION | 56.07 | 46.30–57.88 | 59.1 | 81.2 | 229.50 |
| file ION → ION | 35.89 | 33.70–38.90 | 57.5 | 76.6 | 324.31 |
| bibe ION → ION | 46.93 | 45.79–52.34 | 77.0 | 79.1 | 268.86 |

## Measurement and limitations

* AlmaLinux 10.3, kernel 6.12.0-264.24.1.el10_3.x86_64, FIPS enabled,
  SELinux enforcing, unconfined guest session. Linux reported vCPUs
  0 and 1 as siblings, and 2 and 3 as siblings. The hypervisor's physical
  placement is unknown. Guest one-minute load at case start ranged from
  0.07 to 0.70 across the grid. It cannot measure host contention from
  other development work. No host affinity, priority or VM settings
  were changed.
* The [original relay methodology](alma-relays.md) uses one warm-up
  and three timed bursts of 16 × 4,096 payload bytes. Reported Mbit/s
  excludes headers and counts each payload once. The driver verifies
  creation tuples, endpoints, contents, missing and duplicate deliveries.
  Clear BPv7 with payload CRC, no BP custody and no BPSec, with TLS only
  in TLS rows. Very short bursts make the results sensitive to jitter.
  These values describe local relay performance, not sustained radio
  throughput or encrypted file transfer.
* [CPU measurement](alma-ltp-events.md#measurement-details) uses Linux
  process CPU clocks for the live node processes, excluding the drivers.
  CPU time covers the first two measured bursts since the peers can
  exit on the third. A percentage of 100 denotes one logical CPU.
  Combined CPU ms/MiB divides summed peer CPU time by the measured
  application MiB. Concurrent CPU percentage uses the same joint
  elapsed span as concurrent throughput, for those first two bursts.
* `plan` lists the requested sender, receiver and driver CPUs. Null
  means inherited. With `--scheduler-stats`, `sched` contains a before
  and after snapshot per sampled burst. Each snapshot stores sender
  and receiver vectors of last CPU, migrations, voluntary and involuntary
  switches from Linux procfs. Subtract the three cumulative counters
  within each burst and sum over both peers. Snapshot reads occur
  outside the timed interval. They can include a final scheduling
  transition. Only the two single-threaded C/Rust LTP peers are sampled.

## Reproduce on AlmaLinux

Use the [original build instructions](alma-relays.md#reproduce) with
this integration revision, [Rust 8d56c3e](https://github.com/banderson777/bpsec-bplib-rust/commit/8d56c3ece2a8b2587e3a355146a5622461257490),
HDTN f92cec5 and ION bf306f1. Set the variables from those instructions
and use a new output directory for every launch. Confirm the allowed CPU
set, sibling topology and available ports. The numeric layouts below
refer specifically to this VM. The processor counter option requires
readable Linux procfs scheduler counters.

```bash
taskset -pc "$$"
lscpu -e=CPU,NODE,SOCKET,CORE,ONLINE
common=(--cpu --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H"
        --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer")
python3 demo/compare_relays.py "${common[@]}" --port 37600 --out "$T/grid" \
    --ltp-cpus paired --scheduler-stats
python3 demo/report_relays.py --cpu "$T/grid/results.jsonl"
python3 demo/report_relays.py --check-hdtn-ion "$T/grid/results.jsonl"

python3 demo/compare_relays.py "${common[@]}" --port 31000 --out "$T/small" \
    --ltp-cpus paired --scheduler-stats --rx-budget 1 --rx-sessions 1 \
    --rx-wait-ms 30000 --select ltp-{C,Rust}-{C,Rust}

python3 demo/compare_relays.py "${common[@]}" --port 34600 --out "$T/local" \
    --ltp-cpus 2,2,2 --concurrent-rust-cpus 0,0,0
python3 demo/report_relays.py --placements docs/alma-ltp-multicore-placements.jsonl
python3 demo/report_relays.py --concurrent docs/alma-ltp-multicore-concurrent.jsonl
python3 demo/test_report_relays.py
```

For the full placement series, repeat the small command with the layout
in each row and drop the three receive overrides for every profile except
small. Use ports starting at 30000 with stride 100. The concurrent
series uses stride 110 starting at 32400 and 34600 in the two phases.
Use the `run` and `profile` columns of the archived JSONL to recover
the exact order. Concatenate the per-launch result rows with these
two fields for the grouped reports. The grid also includes the HDTN
counter check under `counters`. A failed case is recorded even when the
driver completes normally. Check the report and error fields.

The C loopback suite passed nine tests and Rust passed 69 library tests.
Each mixed peer rejected seven malformed or unavailable CPU choices,
including CPU 1 with an inherited mask limited to CPU 0. The C build
for the grid emitted a pedantic diagnostic for the GNU socket argument
conversion. Explicitly marking that extension corrected the warning
before the placement and concurrency trials. No transport logic changed.
The concurrent mode was added after the grid and exercised in both
phases of the two-pair study.
