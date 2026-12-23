# Event-driven LTP relay throughput and CPU on AlmaLinux

On 2026-12-23, **all 16 LTP/UDP directions passed** under both normal
scheduling and a single-vCPU limit. The [full matrix](#all-85-relay-configurations)
passed 84 of 85 cases. The existing HDTN → Rust TLS handshake failed.
HDTN logged a TLS 1.3 certificate-required alert. Rust required the
client certificate that HDTN did not supply. Authentication stayed enabled.

The [previous investigation](alma-hdtn-ion-ltp.md) identified the 1 ms
sleep after control packets or an empty poll. This change removes that
delay from the C and Rust LTP relay paths. A receiver drains a bounded
number of queued datagrams and then waits for socket readiness or the
earliest deadline. Both libraries retain the previous entry points.
The new paths work with raw LTP and LTP inside EPP. They do not change
sender serialization, one-second C/Rust retransmission timers, admission
rules, encryption or storage. The external implementations use their
existing timers. HDTN → ION again had 49 acknowledgments with zero
backlog drops and checkpoint expirations in both matrices.

## Picking a configuration

* **Start with event** for a general relay. It uses up to 32 datagrams per
  call, two sessions and a 1,000 ms maximum idle wait.
* **Try small** for one serial sender. It uses one datagram per call, one
  session and a 30,000 ms maximum wait. Incoming traffic and pending
  deadlines wake it earlier. A single incomplete transfer can occupy the
  slot. The budget limits work per call. It cannot enforce a CPU share.
  Account for the temporary C allocations at startup. See the
  [limits and API guide](ltp.md#event-driven-ltp-reception).
* **Measure affinity on the actual target.** With the normal four-vCPU
  guest scheduler, HDTN → HDTN reached 497.03 Mbit/s, C → C reached
  445.34 and Rust → Rust reached 365.54. With the entire loopback test on
  one vCPU and the small settings, C and Rust exceeded HDTN and ION
  self-pair throughput. This changes how the communicating tasks share
  a CPU and removes cross-CPU wakeups between them. The results cannot
  predict radio throughput or performance between separate computers.

## Matched comparison

[Raw interleaved controls](alma-ltp-events-controls.jsonl) compare the
previous 1 ms sleep (`old`) with both new configurations. Each row pools
12 measured bursts from four fresh pairs. All 48 cases passed. Relative
to the old peers, default median goodput increased **16.6–20.5 times**.
Combined CPU utilization during delivery rose from roughly 3–4% to
46–49% of one CPU. Combined CPU time per MiB decreased **25–36%**.
This is the trade-off between more immediate work and a much shorter
transfer. The small profile also improved every direction over the old
peers. The ranges overlap between the two new settings.

| Link | Median Mbit/s | Range | Tx CPU % | Rx CPU % | CPU ms/MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| C → C old | 18.56 | 16.19–21.52 | 1.5 | 2.1 | 16.20 |
| C → C event | 363.52 | 265.79–575.24 | 27.0 | 19.6 | 10.44 |
| C → C small | 330.50 | 207.04–534.59 | 26.1 | 18.6 | 13.17 |
| C → Rust old | 17.79 | 16.16–20.47 | 1.5 | 2.7 | 19.17 |
| C → Rust event | 329.09 | 233.28–478.46 | 24.5 | 24.5 | 13.03 |
| C → Rust small | 379.28 | 242.74–521.60 | 24.2 | 24.6 | 11.89 |
| Rust → C old | 17.71 | 15.04–21.28 | 1.5 | 1.9 | 16.28 |
| Rust → C event | 363.69 | 261.24–573.93 | 28.1 | 18.1 | 11.17 |
| Rust → C small | 394.60 | 235.50–474.01 | 28.9 | 18.9 | 10.90 |
| Rust → Rust old | 17.68 | 15.45–18.99 | 1.6 | 2.6 | 20.29 |
| Rust → Rust event | 294.27 | 207.84–465.73 | 24.7 | 22.8 | 15.16 |
| Rust → Rust small | 413.13 | 302.87–483.34 | 28.2 | 24.7 | 11.84 |

## One guest CPU

[All 16 LTP cases](alma-ltp-events-single.jsonl) used the same vCPU for
the feeder, collector and both peers, including all external processes.
Only C and Rust used the small receive settings. No CPU was reserved
and no system-wide scheduler policy changed.

| Link | Median Mbit/s | Range | Tx CPU % | Rx CPU % | CPU ms/MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| ltp C → C | 827.05 | 532.77–926.00 | 40.7 | 18.5 | 5.77 |
| ltp C → Rust | 706.07 | 481.24–746.23 | 35.0 | 30.3 | 7.64 |
| ltp C → HDTN | 517.08 | 461.75–540.07 | 21.8 | 55.0 | 12.29 |
| ltp C → ION | 127.64 | 126.83–135.27 | 9.4 | 81.6 | 58.35 |
| ltp Rust → C | 1125.75 | 586.93–1135.06 | 45.3 | 22.5 | 5.08 |
| ltp Rust → Rust | 805.23 | 759.77–901.67 | 37.3 | 33.3 | 7.26 |
| ltp Rust → HDTN | 513.47 | 460.10–547.16 | 23.1 | 54.3 | 12.39 |
| ltp Rust → ION | 135.32 | 131.64–137.70 | 8.4 | 83.2 | 56.54 |
| ltp HDTN → C | 400.61 | 388.07–446.10 | 66.4 | 12.5 | 15.84 |
| ltp HDTN → Rust | 397.77 | 250.21–436.69 | 61.8 | 16.3 | 20.78 |
| ltp HDTN → HDTN | 355.09 | 339.73–391.72 | 47.3 | 37.8 | 20.71 |
| ltp HDTN → ION | 94.19 | 93.34–115.07 | 17.3 | 73.9 | 74.20 |
| ltp ION → C | 175.45 | 171.90–187.55 | 84.1 | 5.2 | 41.55 |
| ltp ION → Rust | 190.78 | 170.63–194.34 | 82.3 | 8.7 | 42.12 |
| ltp ION → HDTN | 136.71 | 127.81–137.27 | 70.5 | 20.0 | 57.83 |
| ltp ION → ION | 66.03 | 63.62–67.52 | 43.2 | 49.6 | 119.23 |

## Affinity checks

[Repeated self-pairs](alma-ltp-events-affinity.jsonl) vary CPU affinity
and receiver limits separately. Each row combines six measured bursts
across two launches. `free` allows the ordinary guest scheduler and
`single` limits the test to guest CPU 2. HDTN and ION ignore the two
receiver profiles and serve as repeated controls.

CPU placement had the larger and more consistent effect for C and Rust.
The single-CPU medians exceeded HDTN and ION with **either** receiver
profile. With normal scheduling, HDTN led both series. In the last
two launches HDTN initially logged a link-up message for an out-of-bounds
outduct index before the sender became ready. The two failed starts and
both successful fresh-port repeats appear in the data. There are 34
attempts for 32 completed cases. The throughput values use successful
transfers only. The startup failures remain unexplained.

| Link | Median Mbit/s | Range | Tx CPU % | Rx CPU % | CPU ms/MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| C free-default | 389.57 | 246.63–467.14 | 27.5 | 17.6 | 11.04 |
| C free-small | 395.13 | 246.30–449.91 | 26.8 | 19.0 | 11.77 |
| C single-default | 877.07 | 509.35–1213.78 | 43.6 | 21.1 | 6.45 |
| C single-small | 936.23 | 572.46–1235.07 | 39.4 | 20.0 | 6.01 |
| Rust free-default | 377.13 | 329.61–615.13 | 25.6 | 28.0 | 11.43 |
| Rust free-small | 256.42 | 184.92–412.44 | 23.7 | 19.2 | 15.92 |
| Rust single-default | 743.13 | 430.02–881.40 | 37.3 | 32.5 | 8.06 |
| Rust single-small | 754.76 | 619.72–869.15 | 33.8 | 34.5 | 7.24 |
| HDTN free-default | 588.84 | 498.75–621.45 | 94.8 | 74.4 | 26.36 |
| HDTN free-small | 469.94 | 337.31–551.92 | 95.1 | 66.6 | 30.76 |
| HDTN single-default | 320.43 | 306.19–440.71 | 48.0 | 35.1 | 20.56 |
| HDTN single-small | 393.92 | 322.72–413.75 | 48.1 | 36.0 | 19.87 |
| ION free-default | 63.63 | 60.94–71.32 | 62.2 | 83.1 | 194.26 |
| ION free-small | 62.76 | 39.82–66.16 | 60.3 | 78.8 | 190.30 |
| ION single-default | 75.66 | 72.00–82.06 | 40.4 | 52.7 | 104.48 |
| ION single-small | 73.35 | 54.75–79.52 | 41.9 | 51.4 | 103.59 |

## Measurement details

* The VM ran AlmaLinux 10.3 on a shared development host with four
  guest vCPUs, FIPS enabled and SELinux enforcing. The guest account ran
  unconfined. The one-minute guest load at case start ranged from 0.07 to
  0.97 in the full grid. It cannot measure competition from other host
  projects. Each row reports the median and the entire observed range.
* The [existing relay protocol](alma-relays.md) uses one warm-up followed
  by three bursts of 16 × 4,096 payload bytes. Throughput counts each
  payload once, from first UDP feeder send to last UDP collector receive.
  Payloads, endpoints, creation tuples and missing or extra deliveries
  are checked. The grid carries clear BPv7 with payload CRC, no BP custody
  or BPSec, and TLS only for TLS rows. These measurements cover short
  loopback bursts through CLA peers for C and Rust and full native
  forwarders for HDTN and ION. They do not measure sustained file delivery
  or the persistent custody workload.
* `--cpu` enumerates the live processes in each node's private working
  directory after warm-up. It reads Linux process CPU clocks including
  all threads. The feeder and collector are excluded. A clock snapshot
  brackets each of the first two measured bursts. The peers may exit on
  the third, so it counts toward throughput only. Process counts are
  stored in `processes`. The method assumes a stable process set during
  these bursts. Short intervals and sequential reads add sampling noise.
* Each `cpu_ns` triple stores midpoint-to-midpoint elapsed time, sender
  and receiver CPU time in nanoseconds. Each percentage divides summed
  endpoint CPU by summed sampled wall time. 100% means one logical CPU.
  Multithreaded or multiprocess nodes can exceed 100%. CPU ms/MiB divides
  combined CPU milliseconds by sampled application MiB (0.125 per case).
  `samples` stores all three elapsed nanosecond values and input hashes.
  `rx` records budget, session count and wait cap for updated receivers.
  The previous binaries ignore all three controls and have no `rx` entry.

## All 85 relay configurations

[Full data](alma-ltp-events-matrix.jsonl) includes the failed attempt.
The first name sends and the second receives. The range uses Mbit/s.
The complete grid used the default event settings on C/Rust LTP receivers.

| Link | Median Mbit/s | Range | Tx CPU % | Rx CPU % | CPU ms/MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| udp C → C | 1518.43 | 1004.51–2641.14 | 21.7 | 19.4 | 1.84 |
| udp C → Rust | 2099.65 | 1816.24–2380.09 | 16.1 | 20.0 | 1.39 |
| udp C → HDTN | 789.55 | 702.74–949.11 | 10.0 | 87.2 | 9.63 |
| udp C → ION | 111.54 | 107.63–134.79 | 1.9 | 101.8 | 73.16 |
| udp Rust → C | 1669.68 | 1287.28–2133.58 | 19.7 | 18.7 | 2.29 |
| udp Rust → Rust | 2238.87 | 1883.66–2271.11 | 24.6 | 20.3 | 1.91 |
| udp Rust → HDTN | 806.61 | 774.84–820.84 | 14.2 | 108.9 | 13.28 |
| udp Rust → ION | 117.05 | 108.40–135.43 | 1.8 | 105.4 | 80.28 |
| udp HDTN → C | 767.40 | 617.87–985.26 | 121.0 | 11.8 | 13.32 |
| udp HDTN → Rust | 740.95 | 516.80–817.31 | 86.5 | 6.0 | 12.37 |
| udp HDTN → HDTN | 585.60 | 569.53–684.01 | 75.2 | 65.7 | 19.13 |
| udp HDTN → ION | 133.10 | 103.30–148.82 | 24.7 | 87.9 | 67.42 |
| udp ION → C | 165.68 | 157.08–221.96 | 91.7 | 3.1 | 42.09 |
| udp ION → Rust | 197.44 | 173.81–198.22 | 93.5 | 3.5 | 41.29 |
| udp ION → HDTN | 148.09 | 129.79–164.03 | 89.7 | 32.3 | 70.86 |
| udp ION → ION | 93.89 | 93.62–94.48 | 54.4 | 68.1 | 109.54 |
| stcp C → C | 1212.96 | 896.00–1775.31 | 17.0 | 29.1 | 3.29 |
| stcp C → Rust | 1264.22 | 783.05–1794.16 | 34.0 | 37.9 | 5.60 |
| stcp C → HDTN | 719.54 | 618.91–828.07 | 14.4 | 47.4 | 6.82 |
| stcp C → ION | 105.37 | 95.54–122.78 | 2.3 | 102.6 | 88.13 |
| stcp Rust → C | 1296.61 | 1263.14–1344.54 | 21.4 | 18.6 | 2.69 |
| stcp Rust → Rust | 1433.03 | 1383.77–1741.75 | 28.9 | 24.0 | 2.91 |
| stcp Rust → HDTN | 742.68 | 731.44–812.22 | 10.7 | 52.1 | 6.95 |
| stcp Rust → ION | 156.14 | 138.54–163.76 | 1.6 | 99.6 | 57.97 |
| stcp HDTN → C | 745.19 | 12.28–777.12 | 93.9 | 9.8 | 11.56 |
| stcp HDTN → Rust | 855.99 | 12.51–863.67 | 97.1 | 12.8 | 10.85 |
| stcp HDTN → HDTN | 448.18 | 12.70–666.19 | 3.2 | 2.2 | 18.15 |
| stcp HDTN → ION | 11.66 | 11.55–87.43 | 5.8 | 20.9 | 109.00 |
| stcp ION → C | 124.10 | 93.19–167.10 | 103.4 | 6.6 | 77.45 |
| stcp ION → Rust | 122.48 | 122.00–142.14 | 103.4 | 5.2 | 69.64 |
| stcp ION → HDTN | 118.86 | 113.36–170.51 | 99.2 | 34.0 | 80.12 |
| stcp ION → ION | 72.80 | 11.24–73.97 | 21.6 | 22.0 | 187.32 |
| v4 C → C | 93.32 | 87.72–95.64 | 16.5 | 19.4 | 31.98 |
| v4 C → Rust | 90.05 | 84.19–98.20 | 17.1 | 16.2 | 29.79 |
| v4 C → HDTN | 44.64 | 43.61–45.82 | 9.0 | 56.5 | 124.82 |
| v4 Rust → C | 94.98 | 69.87–96.17 | 15.7 | 18.4 | 35.39 |
| v4 Rust → Rust | 88.56 | 71.15–91.72 | 16.4 | 16.3 | 34.36 |
| v4 Rust → HDTN | 44.90 | 43.43–46.96 | 9.1 | 57.2 | 126.04 |
| v4 HDTN → C | 617.16 | 559.61–688.96 | 82.1 | 16.7 | 14.30 |
| v4 HDTN → Rust | 391.71 | 371.48–426.73 | 89.3 | 32.7 | 25.95 |
| v4 HDTN → HDTN | 651.55 | 2.08–655.33 | 0.8 | 0.6 | 28.47 |
| tcp HDTN → HDTN | 12.59 | 12.42–376.74 | 5.3 | 4.5 | 33.93 |
| tcp HDTN → ION | 12.26 | 12.15–12.41 | 3.1 | 16.2 | 133.15 |
| tcp ION → HDTN | 141.40 | 129.95–153.52 | 95.5 | 18.7 | 65.25 |
| tcp ION → ION | 66.60 | 10.42–76.60 | 39.4 | 71.0 | 130.33 |
| ltp C → C | 445.34 | 316.79–606.56 | 24.8 | 17.0 | 8.47 |
| ltp C → Rust | 375.71 | 300.95–466.37 | 26.5 | 25.3 | 11.95 |
| ltp C → HDTN | 205.71 | 195.13–241.78 | 25.5 | 93.9 | 50.40 |
| ltp C → ION | 70.71 | 62.52–70.73 | 8.6 | 109.8 | 150.08 |
| ltp Rust → C | 364.24 | 265.90–384.44 | 27.9 | 20.7 | 13.39 |
| ltp Rust → Rust | 365.54 | 328.11–426.40 | 29.3 | 22.8 | 11.89 |
| ltp Rust → HDTN | 263.09 | 243.05–298.55 | 23.0 | 102.5 | 39.47 |
| ltp Rust → ION | 65.34 | 61.58–68.94 | 7.8 | 108.3 | 154.07 |
| ltp HDTN → C | 439.49 | 426.78–454.63 | 120.8 | 27.0 | 29.04 |
| ltp HDTN → Rust | 470.38 | 374.04–626.24 | 106.5 | 26.5 | 21.26 |
| ltp HDTN → HDTN | 497.03 | 385.55–675.76 | 105.7 | 52.6 | 30.80 |
| ltp HDTN → ION | 93.60 | 85.53–106.24 | 23.9 | 102.1 | 118.76 |
| ltp ION → C | 98.50 | 98.14–123.06 | 116.9 | 5.9 | 105.24 |
| ltp ION → Rust | 79.52 | 75.48–102.72 | 110.6 | 8.6 | 129.72 |
| ltp ION → HDTN | 132.86 | 118.24–162.48 | 100.0 | 30.2 | 74.95 |
| ltp ION → ION | 65.75 | 63.78–73.78 | 58.3 | 77.7 | 167.15 |
| tls Rust → Rust | 84.73 | 79.19–85.64 | 22.3 | 23.5 | 46.78 |
| tls Rust → HDTN | 40.98 | 39.90–41.17 | 13.7 | 59.4 | 151.79 |
| tls HDTN → Rust | Failed | — | — | — | — |
| tls HDTN → HDTN | 598.34 | 572.08–777.97 | 98.1 | 75.5 | 22.36 |
| epp C → C | 727.05 | 468.03–1740.28 | 9.7 | 6.7 | 1.89 |
| epp C → Rust | 551.50 | 545.92–911.08 | 9.2 | 6.7 | 1.99 |
| epp C → ION | 100.69 | 72.41–137.77 | 1.6 | 79.7 | 72.11 |
| epp Rust → C | 821.75 | 805.02–880.97 | 8.1 | 7.7 | 1.64 |
| epp Rust → Rust | 572.19 | 504.03–1224.97 | 4.6 | 4.7 | 1.46 |
| epp Rust → ION | 122.28 | 95.90–122.66 | 1.3 | 92.7 | 64.61 |
| epp ION → C | 108.89 | 95.93–129.50 | 92.9 | 1.4 | 77.74 |
| epp ION → Rust | 110.49 | 107.12–198.74 | 97.4 | 1.8 | 76.64 |
| epp ION → ION | 79.51 | 70.10–79.65 | 69.4 | 70.0 | 157.50 |
| ltpepp C → C | 349.92 | 328.44–484.65 | 29.4 | 17.9 | 11.81 |
| ltpepp C → Rust | 486.17 | 341.80–509.54 | 25.5 | 29.6 | 11.59 |
| ltpepp Rust → C | 245.65 | 236.32–298.77 | 27.1 | 19.0 | 16.13 |
| ltpepp Rust → Rust | 439.62 | 417.40–444.48 | 28.5 | 27.0 | 10.96 |
| ipc HDTN → HDTN | 634.47 | 617.07–671.64 | 66.5 | 52.5 | 16.91 |
| encap HDTN → HDTN | 575.56 | 555.21–809.09 | 85.3 | 37.8 | 15.53 |
| ltpencap HDTN → HDTN | 559.82 | 509.59–587.83 | 105.3 | 73.3 | 26.38 |
| dgr ION → ION | 1.23 | 0.78–1.76 | 2.7 | 4.3 | 615.20 |
| spp ION → ION | 68.33 | 53.63–82.25 | 60.7 | 80.2 | 182.80 |
| file ION → ION | 70.80 | 64.20–75.33 | 61.0 | 70.8 | 152.04 |
| bibe ION → ION | 62.61 | 56.81–63.23 | 78.1 | 70.2 | 209.50 |

## Reproduce

Follow the [original AlmaLinux build instructions](alma-relays.md#reproduce)
with this integration revision and
[Rust 87d58cc](https://github.com/banderson777/bpsec-bplib-rust/commit/87d58cc2cc27ed12efb57e9b894f1202ae6dbe16).
The VM used HDTN f92cec5 and ION bf306f1 with the 16-block delivery
backlog. Use fresh directories and free ports. The build script prepares
the same disposable port and interoperability fixtures as the original
matrix. Use Linux with procfs access to the launched peers. Check that
CPU 2 is allowed before using the example affinity. The command limits
only the benchmark and its descendants.

```bash
common=(--cpu --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H"
        --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer")
small=(--rx-budget 1 --rx-sessions 1 --rx-wait-ms 30000)
ltp=(ltp-{C,Rust,HDTN,ION}-{C,Rust,HDTN,ION})
python3 demo/compare_relays.py "${common[@]}" --port 37700 --out "$T/matrix"
python3 demo/report_relays.py --cpu "$T/matrix/results.jsonl"
python3 demo/report_relays.py --check-hdtn-ion "$T/matrix/results.jsonl"
taskset -pc "$$"
taskset -c 2 python3 demo/compare_relays.py "${common[@]}" "${small[@]}" \
    --port 40200 --out "$T/single" --select "${ltp[@]}"
python3 demo/report_relays.py --single "$T/single/results.jsonl"
python3 demo/report_relays.py --check-hdtn-ion "$T/single/results.jsonl"
python3 demo/report_relays.py --controls docs/alma-ltp-events-controls.jsonl
python3 demo/report_relays.py --affinity docs/alma-ltp-events-affinity.jsonl
python3 demo/test_report_relays.py
```

For the matched series use the current driver throughout. Build the
old peers separately from integration 572955e and Rust db9611e. Point
the two executable paths and library search path at the corresponding
build for each launch. Use `--select ltp-C-C ltp-C-Rust ltp-Rust-C ltp-Rust-Rust`.
Run old, event, small, small, event, old, event, old, small, small,
old, event. Use port 32000 plus 100 per launch starting at zero.
The small settings appear above. Omit them for event and old.

For the affinity series select the four LTP self-pairs. Use port
35500 plus 100 per launch. Run single-small, single-default,
free-default, free-small and then reverse the order. The two HDTN
repeats used ports 41360 and 41470. In both series concatenate each
results file in order, adding one-based `run` and `profile` to each
record and removing `rx` for old peers. Append any affinity retries
with the original run number. The published matrices also store
the live HDTN → ION counter check output under `counters`.

### Regression checks

The standalone C library passed all nine tests in
[the UDP fixtures](../integration/test_ltp.py). The unmodified Rust
source tree used for unit testing passed 69 library tests. Both suites
exercise the one-packet budget, readiness, invalid limits, suspension,
and a timer-driven retry with no new arrivals. Each executable rejected
15 malformed environment settings before readiness. For each of the
three settings these covered empty input, zero, negative one,
the maximum plus one, and a number with a trailing letter.

```bash
cc -std=gnu11 -shared -fPIC -Wall -Wextra -Werror -O2 -DBPNODE_ENABLE_EPP \
    integration/{bplib_ltp_cla,bplib_epp_cla}.c -o "$T/unit-ltp.so"
python3 integration/test_ltp.py "$T/unit-ltp.so"
(cd "$RUST_REPO" && cargo test --release --locked --features ltp,epp --lib)
```
