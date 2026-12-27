# Resources and performance across 85 DTN relay pairs

See the [seven-implementation extension](alma-expanded.md) for the
new TCPCL and MTCP comparisons and separate routes through ION.

26 December 2026 UTC · AlmaLinux 10.3 · [All 85 rows as CSV](alma-cla-resources.csv) · [Measurements as JSON Lines](alma-cla-resources.jsonl) · [Patched HDTN fork](https://github.com/banderson777/HDTN/tree/8656d924f853ebf1f2ff4c9c393f7953e8767ddf)

**All 85 supported directions passed in one sweep** across C, Rust,
HDTN and ION. The driver verified 4,165 deliveries including 85 warm-ups
and independently checked all 4,080 timed payload CRCs. The 15 profiles
cover every ordered pair supported by this lab, including same-stack
links. A missing combination means this fixture has no adapter for it.

The [protected follow-up](alma-secure-relays.md) lists all 240 candidate directions,
measures encrypted delivery, persistence and recovery, and compares Rust TCPCL
segment sizes and LTP socket reuse.

## Findings for deployment

* **LTP/UDP.** Across 16 directions, median application goodput was
  215.22 Mbit/s. HDTN to HDTN reached 490.87 Mbit/s, C to C 366.90,
  Rust to Rust 288.76 and ION to ION 59.75. All four converted
  94–96% of measured IPv4 bytes to useful data. The HDTN sender used
  88.8% of a CPU compared with 32.1% for C and 32.5% for Rust in
  those self-pairs. Consider CPU budget alongside peak throughput.
* **Receiver load.** When C, Rust or HDTN sent LTP to ION, the ION
  receiver used 101–109% of one CPU. Goodput was 59.88–87.15 Mbit/s
  with roughly 95% useful bytes. Receiver processing deserves profiling
  before changing frame size. Conversely, ION DGR delivered 1.26 Mbit/s
  with p95 latency of 663 ms and less than 2% CPU on each side.
  Inspect protocol waits and pacing there.
* **TLS.** HDTN to Rust negotiated TLS 1.3 with mutual authentication,
  delivered 238.49 Mbit/s with 2.06 ms p95 latency and used 72.58% of
  IPv4 bytes for application data. Rust to Rust delivered 61.16 Mbit/s
  at 58.88% efficiency. The test peers use small TCPCL segments. Measure
  record and acknowledgment overhead before extrapolating to large files.
  These numbers include IP and TCP overhead. The [previous TLS socket
  counters](alma-hdtn-mtls.md) excluded those headers.
* **Small spacecraft and rovers.** The single-threaded C and Rust peers
  each peaked below 4 MiB sampled PSS per role. HDTN reached 24.53 MiB
  and 22 threads. ION used up to 13 processes per node. Budget separate
  space for flight applications and persistent custody stores. For
  interrupted lunar links use the [constrained radio results](alma-hdtn-mtls.md#concurrent-rover-control).
* **Gateways, cloud and mission operations.** Size parallel connections
  against descriptors, CPU, memory and storage writes in the CSV.
  On the shared host, guest load samples ranged from 0.08 to 1.38.
  Nine cases had a fastest burst at least twice the slowest.
  One short loopback run per direction cannot establish sustained
  capacity, flight readiness or a general implementation ranking.

HDTN passed 28 native interoperability cases with 9,468 assertions
and three outduct configuration cases with 27 assertions. An independent
run on the combined build without the lab counters passed three fresh
mutual TLS sessions and [nine specific rejection tests](../demo/test_hdtn_mtls.py).
This separate test used its own network namespace and overlapped
the latter part of the sweep. The eight [resource report tests](../demo/test_relay_metrics.py),
11 existing relay tests and three pair-report tests also passed.

## What each measurement covers

A UDP driver sends through two adjacent BPv7 relays, node 16 then
node 17, and collects their output. Every direction uses one 4 KiB
warm-up followed by three bursts of sixteen independently generated
4 KiB bundles. Each measurement is from one run of that cell. All
85 cases used the same burst policy. The matrix does not exercise
multi-hop custody, file encryption or contact outages. The C and
Rust processes are compiled relay peers, HDTN is the single-process
router and ION uses multiple processes per node.

1. **CPU** sums Linux process clocks across each relay's private
   working directory, including worker threads. The denominator is
   the sum of the corresponding delivery intervals. One logical CPU
   is 100%. The CSV also reports microseconds per delivered bundle.
2. **Latency and throughput** use a monotonic clock. First delivery
   covers the single warm-up after readiness. Each timed bundle is
   matched by its BP creation tuple, from UDP submission to collection.
   The table shows median and nearest-rank p95 over 48 bundles.
   This includes both lab adapters, queuing and relay work. It cannot
   resolve propagation alone. Goodput is the median of three
   524,288-bit bursts divided individually by delivery time. Minima
   and maxima are in the CSV. Setup and offline verification are
   outside the interval.
3. **Bandwidth efficiency** divides 131,072 useful bytes by measured
   adjacent bytes over the first two bursts. For IPv4, private
   nftables output counters match the data destination and return
   source at base+34 and LTP replies to base+33. Each match returns
   from the counting chain. The measurement includes IP, TCP or UDP,
   CLA framing, TLS records and return traffic. It excludes driver
   ingress, collector egress, link-layer headers and initial handshakes.
   Loopback segmentation and coalescing can differ from a physical
   network. The IPC denominator counts committed LTP record bytes.
   The two local encapsulation profiles count received headers and
   payloads in both directions. SPP counts reported packet sizes plus
   the four-byte FIFO prefix. File counts archive growth. These five
   local ratios exclude shared-memory allocation and filesystem metadata.
4. **Memory** includes ready RSS and proportional set size (PSS) before
   the warm-up. Loaded snapshots follow warm-up and the first two
   bursts. The largest sampled PSS can miss short peaks. The CSV also
   reports the largest observed sum of per-process RSS high-water marks,
   which can include shared pages and noncoincident peaks.
5. **Bottleneck signals** flag either endpoint averaging at least
   80% of a core, both below 25% (low CPU), efficiency below 85%
   (overhead), or a fastest burst at least twice the slowest (spread).
   These are investigation thresholds. None proves saturation, packet
   loss or a specific blocking operation.
6. **Security** checks exact bytes, source, destination and unique
   creation tuples with no extra delivery. The driver independently
   recalculates the BP payload CRC on all 48 timed deliveries per case.
   CRC detects corruption and provides no provenance or confidentiality.
   Rust listeners require mutual TLS with certificate-to-node binding.
   HDTN listeners use server authentication. The remaining cells
   exercise delivery without a cryptographic peer-authentication claim.
7. **Deployment resources** include process, thread and file descriptor
   counts, kernel write bytes and one-minute guest load. Writes are
   process-group deltas after warm-up through the second burst, including
   log and storage activity. These are neither flash wear estimates nor
   power measurements. Driver and observer processes are excluded.

The first two bursts supply live CPU, byte and resource comparisons
because a relay may exit on the final delivery. The observer allows
100 ms after warm-up and each nonterminal burst for deferred replies.
These waits and counter collection are outside timed goodput. Later
replies may fall outside the window. The counting chains accumulate in the private
namespace in test order, so later profiles may incur extra packet
processing. The driver does not change
transport retransmission timers. The original uninstrumented,
back-to-back runs use different pacing.

Profile names follow the [relay driver](../demo/compare_relays.py).
`tcp` and `v4` denote TCPCLv3 and clear TCPCLv4. `tls` denotes
TCPCLv4 over TLS. `ltp` is LTP/UDP. `epp` and `ltpepp` use the
CCSDS packet adapters carried on loopback UDP. `ipc`, `encap` and
`ltpencap` measure HDTN local LTP IPC, BP encapsulation and LTP
encapsulation respectively. The ION SPP and file tests use lab
providers. `bibe` measures BP encapsulation over UDP.

The CLA summary gives the median of each direction's value, weighting
each supported direction equally. The deployment table gives medians
for CPU and ready PSS and maxima for the remaining resource columns.
TX and RX mean node 16 and node 17 respectively.

## Comparison by CLA

| CLA | Pairs | Mbit/s | p95 ms | Useful % | CPU % TX / RX | Peak PSS MiB TX / RX |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| udp | 16 | 551.14 | 0.929 | 97.71 | 21.9 / 27.4 | 5.21 / 5.21 |
| stcp | 16 | 581.16 | 4.415 | 96.27 | 22.6 / 23.5 | 5.48 / 4.43 |
| v4 | 9 | 76.87 | 6.467 | 75.48 | 22.1 / 25.7 | 1.29 / 1.30 |
| tcp | 4 | 40.19 | 25.093 | 96.98 | 26.8 / 14.9 | 12.93 / 11.26 |
| ltp | 16 | 215.22 | 3.002 | 94.73 | 35.0 / 29.8 | 6.55 / 6.58 |
| tls | 4 | 149.83 | 5.123 | 65.73 | 58.5 / 53.2 | 10.31 / 8.20 |
| epp | 9 | 147.12 | 4.003 | 97.80 | 14.7 / 11.7 | 1.25 / 1.26 |
| ltpepp | 4 | 258.25 | 1.864 | 94.55 | 30.7 / 24.0 | 1.18 / 1.22 |
| ipc | 1 | 538.24 | 0.953 | 96.24 | 91.0 / 65.2 | 15.43 / 7.65 |
| encap | 1 | 598.44 | 0.651 | 98.08 | 89.3 / 46.7 | 15.26 / 7.03 |
| ltpencap | 1 | 542.22 | 0.902 | 94.73 | 105.3 / 87.2 | 15.28 / 7.19 |
| dgr | 1 | 1.26 | 663.252 | 95.18 | 1.6 / 1.6 | 9.66 / 9.49 |
| spp | 1 | 74.23 | 7.131 | 97.89 | 47.4 / 75.7 | 9.23 / 9.22 |
| file | 1 | 62.56 | 8.147 | 97.84 | 71.4 / 73.9 | 10.19 / 10.15 |
| bibe | 1 | 54.31 | 10.633 | 95.46 | 69.4 / 77.4 | 10.44 / 9.14 |

## Deployment resources by role

| Implementation | Role | Pairs | Median CPU % | Ready PSS MiB | Peak PSS MiB | Max processes | Max threads | Max FDs | Max writes KiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | TX | 20 | 19.0 | 1.26 | 1.31 | 1 | 1 | 5 | 0.0 |
| C | RX | 20 | 17.6 | 1.27 | 1.38 | 1 | 1 | 6 | 0.0 |
| Rust | TX | 22 | 19.6 | 1.19 | 3.62 | 1 | 1 | 5 | 0.0 |
| Rust | RX | 22 | 21.0 | 1.23 | 3.62 | 1 | 1 | 5 | 0.0 |
| HDTN | TX | 22 | 86.1 | 16.83 | 24.53 | 1 | 22 | 88 | 0.0 |
| HDTN | RX | 22 | 57.2 | 12.77 | 18.22 | 1 | 22 | 88 | 4.0 |
| ION | TX | 21 | 94.6 | 10.11 | 12.69 | 13 | 16 | 55 | 384.0 |
| ION | RX | 21 | 78.4 | 10.25 | 12.69 | 13 | 16 | 55 | 256.0 |

## Direction details

CPU and maximum sampled PSS give sender first and receiver second. Every row includes content and routing checks. See the CSV for complete counters.

### udp (IPv4)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| C → C | 1395.79 | 0.253 / 0.298 | 97.90 | 18.8 / 15.6 | 1.04 / 1.03 | delivery | low CPU |
| C → Rust | 1532.14 | 0.231 / 0.285 | 97.90 | 21.5 / 19.1 | 1.29 / 1.25 | delivery | low CPU |
| C → HDTN | 729.23 | 0.512 / 0.654 | 97.90 | 8.6 / 90.6 | 1.27 / 18.21 | delivery | RX CPU |
| C → ION | 144.21 | 2.974 / 3.443 | 97.90 | 2.0 / 89.6 | 1.21 / 9.85 | delivery | RX CPU |
| Rust → C | 1442.81 | 0.254 / 0.335 | 97.90 | 17.6 / 15.1 | 1.19 / 1.29 | delivery | low CPU |
| Rust → Rust | 1567.64 | 0.221 / 0.302 | 97.90 | 22.2 / 19.6 | 0.97 / 1.04 | delivery | low CPU |
| Rust → HDTN | 612.87 | 0.625 / 0.832 | 97.90 | 11.4 / 86.3 | 1.25 / 18.21 | delivery | RX CPU |
| Rust → ION | 126.40 | 3.397 / 4.570 | 97.90 | 1.8 / 97.1 | 1.25 / 9.86 | delivery | RX CPU |
| HDTN → C | 763.05 | 0.562 / 0.629 | 97.52 | 99.1 / 8.7 | 18.22 / 1.29 | delivery | TX CPU |
| HDTN → Rust | 776.09 | 0.552 / 0.823 | 97.52 | 71.6 / 18.6 | 18.22 / 1.25 | delivery | none |
| HDTN → HDTN | 489.42 | 0.797 / 1.027 | 97.52 | 78.8 / 57.3 | 15.70 / 15.71 | delivery | none |
| HDTN → ION | 106.43 | 3.525 / 4.742 | 97.52 | 15.2 / 103.3 | 18.21 / 9.85 | delivery | RX CPU |
| ION → C | 129.19 | 3.455 / 5.091 | 97.47 | 104.5 / 4.3 | 9.87 / 1.25 | delivery | TX CPU |
| ION → Rust | 123.10 | 3.508 / 4.298 | 97.47 | 102.4 / 3.8 | 9.87 / 1.25 | delivery | TX CPU |
| ION → HDTN | 115.72 | 3.585 / 4.409 | 97.47 | 100.5 / 35.1 | 9.89 / 18.22 | delivery | TX CPU |
| ION → ION | 78.86 | 5.184 / 6.585 | 97.47 | 57.6 / 74.4 | 9.14 / 9.13 | delivery | none |

### stcp (IPv4)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| C → C | 1193.33 | 0.326 / 0.397 | 95.95 | 24.7 / 21.2 | 1.03 / 1.04 | delivery | low CPU |
| C → Rust | 1299.09 | 0.257 / 0.335 | 95.33 | 31.5 / 23.4 | 1.29 / 1.30 | delivery | none |
| C → HDTN | 835.42 | 0.516 / 0.718 | 95.69 | 15.9 / 68.2 | 1.30 / 10.11 | delivery | none |
| C → ION | 104.46 | 3.734 / 5.649 | 95.95 | 2.4 / 104.1 | 1.25 / 10.32 | delivery | RX CPU |
| Rust → C | 1296.07 | 0.320 / 0.440 | 96.87 | 19.9 / 28.9 | 1.19 / 1.29 | delivery | none |
| Rust → Rust | 1222.24 | 0.309 / 0.356 | 96.80 | 20.4 / 23.5 | 1.01 / 1.05 | delivery | low CPU |
| Rust → HDTN | 715.87 | 0.611 / 0.755 | 96.83 | 13.1 / 57.0 | 1.25 / 10.10 | delivery | none |
| Rust → ION | 92.89 | 4.546 / 5.773 | 96.54 | 2.2 / 105.8 | 1.19 / 10.33 | delivery | RX CPU |
| HDTN → C | 820.32 | 0.473 / 0.694 | 97.21 | 107.8 / 15.2 | 18.23 / 1.29 | delivery | TX CPU |
| HDTN → Rust | 679.01 | 0.642 / 41.515 | 96.58 | 88.4 / 13.1 | 18.23 / 1.23 | delivery | TX CPU, spread |
| HDTN → HDTN | 483.30 | 0.819 / 41.435 | 97.25 | 2.8 / 2.0 | 15.69 / 7.56 | delivery | spread, low CPU |
| HDTN → ION | 102.41 | 4.144 / 44.374 | 97.25 | 2.7 / 19.2 | 18.22 / 10.35 | delivery | spread, low CPU |
| ION → C | 105.71 | 3.870 / 4.826 | 93.38 | 106.5 / 8.7 | 10.37 / 1.25 | delivery | TX CPU |
| ION → Rust | 143.48 | 3.087 / 4.448 | 93.45 | 101.0 / 6.1 | 10.36 / 1.23 | delivery | TX CPU |
| ION → HDTN | 119.76 | 2.752 / 4.382 | 93.52 | 95.0 / 38.6 | 10.37 / 10.00 | delivery | TX CPU |
| ION → ION | 78.61 | 4.682 / 7.527 | 96.01 | 58.8 / 77.7 | 9.65 / 9.59 | delivery | none |

### v4 (IPv4)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| C → C | 75.68 | 4.148 / 6.761 | 75.48 | 19.2 / 21.7 | 1.04 / 1.04 | delivery | overhead, low CPU |
| C → Rust | 90.18 | 2.935 / 5.359 | 75.48 | 20.1 / 20.2 | 1.30 / 1.33 | delivery | overhead, low CPU |
| C → HDTN | 40.05 | 7.439 / 12.563 | 75.48 | 10.9 / 57.2 | 1.29 / 15.19 | delivery | overhead |
| Rust → C | 76.49 | 4.260 / 8.532 | 64.38 | 22.1 / 25.7 | 1.28 / 1.25 | delivery | overhead |
| Rust → Rust | 76.87 | 3.923 / 6.467 | 64.38 | 23.4 / 23.2 | 1.03 / 1.02 | delivery | overhead, low CPU |
| Rust → HDTN | 43.12 | 6.678 / 12.023 | 64.38 | 12.9 / 59.1 | 1.29 / 15.18 | delivery | overhead |
| HDTN → C | 592.02 | 0.709 / 0.893 | 95.41 | 79.8 / 20.3 | 19.44 / 1.30 | delivery | none |
| HDTN → Rust | 292.25 | 1.054 / 1.646 | 79.18 | 86.1 / 44.1 | 19.62 / 1.26 | delivery | TX CPU, overhead |
| HDTN → HDTN | 659.91 | 0.639 / 0.978 | 96.24 | 86.0 / 48.2 | 16.63 / 12.33 | delivery | TX CPU |

### tcp (IPv4)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| HDTN → HDTN | 12.25 | 0.822 / 42.520 | 97.06 | 2.9 / 2.4 | 15.75 / 11.36 | delivery | low CPU |
| HDTN → ION | 12.06 | 3.865 / 43.105 | 96.91 | 3.4 / 15.2 | 18.20 / 11.15 | delivery | low CPU |
| ION → HDTN | 137.87 | 3.663 / 3.944 | 97.22 | 94.6 / 14.6 | 10.11 / 13.82 | delivery | TX CPU |
| ION → ION | 68.13 | 5.553 / 7.667 | 96.89 | 50.2 / 66.2 | 9.30 / 10.42 | delivery | none |

### ltp (IPv4)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| C → C | 366.90 | 0.836 / 1.260 | 94.73 | 32.1 / 22.1 | 1.04 / 1.13 | delivery | none |
| C → Rust | 368.47 | 0.905 / 2.344 | 94.73 | 34.1 / 25.3 | 1.30 / 1.33 | delivery | spread |
| C → HDTN | 239.40 | 1.307 / 2.426 | 94.73 | 25.0 / 94.1 | 1.30 / 16.39 | delivery | RX CPU |
| C → ION | 59.88 | 4.879 / 8.513 | 95.49 | 9.1 / 108.5 | 1.26 / 12.56 | delivery | RX CPU |
| Rust → C | 309.77 | 0.976 / 1.639 | 94.73 | 35.9 / 19.7 | 1.25 / 1.38 | delivery | none |
| Rust → Rust | 288.76 | 1.177 / 1.588 | 94.73 | 32.5 / 21.8 | 1.05 / 1.07 | delivery | none |
| Rust → HDTN | 191.03 | 1.841 / 3.579 | 94.73 | 27.3 / 93.1 | 1.31 / 16.38 | delivery | RX CPU |
| Rust → ION | 61.52 | 4.762 / 8.284 | 95.50 | 9.3 / 106.4 | 1.32 / 12.59 | delivery | RX CPU |
| HDTN → C | 575.82 | 0.623 / 0.781 | 94.38 | 112.0 / 24.6 | 24.46 / 1.38 | delivery | TX CPU |
| HDTN → Rust | 569.71 | 0.669 / 0.815 | 94.38 | 134.3 / 25.1 | 24.44 / 1.27 | delivery | TX CPU |
| HDTN → HDTN | 490.87 | 0.908 / 1.106 | 94.38 | 88.8 / 72.5 | 22.02 / 13.95 | delivery | TX CPU |
| HDTN → ION | 87.15 | 5.252 / 5.986 | 95.13 | 26.6 / 101.5 | 24.53 / 12.69 | delivery | RX CPU |
| ION → C | 103.53 | 4.697 / 5.801 | 96.07 | 111.8 / 7.0 | 12.67 / 1.34 | delivery | TX CPU |
| ION → Rust | 105.59 | 4.591 / 7.775 | 96.07 | 111.6 / 8.5 | 12.69 / 1.26 | delivery | TX CPU |
| ION → HDTN | 113.22 | 3.827 / 5.094 | 96.07 | 109.9 / 34.4 | 12.69 / 16.42 | delivery | TX CPU |
| ION → ION | 59.75 | 7.293 / 9.156 | 95.47 | 67.7 / 78.4 | 11.79 / 11.77 | delivery | none |

### tls (IPv4)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| Rust → Rust | 61.16 | 4.687 / 8.190 | 58.88 | 31.1 / 30.4 | 3.31 / 3.26 | mutual TLS | overhead |
| Rust → HDTN | 27.25 | 10.299 / 18.199 | 58.88 | 19.3 / 63.4 | 3.62 / 15.10 | server TLS | overhead |
| HDTN → Rust | 238.49 | 1.275 / 2.056 | 72.58 | 86.9 / 51.1 | 19.51 / 3.62 | mutual TLS | TX CPU, overhead |
| HDTN → HDTN | 568.65 | 0.697 / 1.701 | 94.83 | 85.9 / 55.3 | 16.99 / 12.79 | server TLS | TX CPU, spread |

### epp (IPv4)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| C → C | 507.78 | 0.884 / 0.967 | 97.80 | 15.6 / 11.7 | 1.05 / 1.05 | delivery | spread, low CPU |
| C → Rust | 508.41 | 0.866 / 1.017 | 97.80 | 14.7 / 10.0 | 1.31 / 1.24 | delivery | low CPU |
| C → ION | 128.84 | 3.340 / 5.276 | 97.80 | 2.2 / 94.9 | 1.25 / 10.97 | delivery | RX CPU |
| Rust → C | 1094.58 | 0.345 / 1.474 | 97.80 | 11.2 / 9.8 | 1.25 / 1.31 | delivery | spread, low CPU |
| Rust → Rust | 1023.95 | 0.370 / 1.140 | 97.80 | 12.1 / 12.6 | 0.92 / 0.92 | delivery | spread, low CPU |
| Rust → ION | 102.59 | 3.222 / 4.977 | 97.80 | 2.7 / 98.0 | 1.21 / 10.96 | delivery | RX CPU |
| ION → C | 147.12 | 3.245 / 4.003 | 97.38 | 90.5 / 3.1 | 11.00 / 1.26 | delivery | TX CPU |
| ION → Rust | 112.54 | 4.142 / 4.989 | 97.37 | 94.6 / 3.2 | 10.98 / 1.19 | delivery | TX CPU |
| ION → ION | 83.01 | 5.032 / 6.154 | 97.38 | 65.4 / 68.5 | 10.20 / 10.16 | delivery | none |

### ltpepp (IPv4)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| C → C | 253.81 | 1.019 / 1.912 | 94.55 | 30.0 / 24.5 | 1.04 / 1.12 | delivery | none |
| C → Rust | 262.69 | 1.168 / 1.786 | 94.55 | 25.6 / 23.5 | 1.30 / 1.32 | delivery | none |
| Rust → C | 238.95 | 1.143 / 2.030 | 94.55 | 31.5 / 20.3 | 1.28 / 1.38 | delivery | none |
| Rust → Rust | 323.21 | 0.965 / 1.815 | 94.55 | 32.2 / 24.6 | 1.07 / 1.10 | delivery | none |

### ipc (LTP records)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| HDTN → HDTN | 538.24 | 0.828 / 0.953 | 96.24 | 91.0 / 65.2 | 15.43 / 7.65 | delivery | TX CPU |

### encap (encap frames)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| HDTN → HDTN | 598.44 | 0.582 / 0.651 | 98.08 | 89.3 / 46.7 | 15.26 / 7.03 | delivery | TX CPU |

### ltpencap (encap frames)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| HDTN → HDTN | 542.22 | 0.742 / 0.902 | 94.73 | 105.3 / 87.2 | 15.28 / 7.19 | delivery | TX CPU, RX CPU |

### dgr (IPv4)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| ION → ION | 1.26 | 243.501 / 663.252 | 95.18 | 1.6 / 1.6 | 9.66 / 9.49 | delivery | spread, low CPU |

### spp (FIFO)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| ION → ION | 74.23 | 5.682 / 7.131 | 97.89 | 47.4 / 75.7 | 9.23 / 9.22 | delivery | none |

### file (archive)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| ION → ION | 62.56 | 6.143 / 8.147 | 97.84 | 71.4 / 73.9 | 10.19 / 10.15 | delivery | none |

### bibe (IPv4)

| Direction | Mbit/s | p50 / p95 ms | Useful % | CPU % | PSS MiB | Checks | Signals |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| ION → ION | 54.31 | 7.741 / 10.633 | 95.46 | 69.4 / 77.4 | 10.44 / 9.14 | delivery | none |

## Reproduction

The guest was AlmaLinux 10.3 on four vCPUs, XFS, kernel
`6.12.0-264.25.1.el10_3.x86_64`, nftables 1.1.5, FIPS enabled and SELinux
enforcing. The guest user ran in `unconfined_t`. This run qualifies
the application exchange under those conditions. It does not establish
SELinux domain confinement or cryptographic module certification.

Use the [relay build instructions](alma-relays.md#reproduce) and the
[combined dependencies and mission build](alma-hdtn-mtls.md#reproduction).
This run used integration baseline `e75b833` plus this instrumentation,
BPNode `8ec0858`, Rust `8ba1538`, ION `bf306f1` and NASA HDTN
`f92cec5` with the two project patches. The [published fork](https://github.com/banderson777/HDTN/tree/8656d924f853ebf1f2ff4c9c393f7953e8767ddf)
adds the fork introduction and modification notices to the same
patched sources. Use the fork directly. Do not apply the patches twice.

Use a disposable clone at `H`, a private workspace at `T`, and the
separate test peers built by `scripts/build_relay_pairs.sh`. Set
`I` to the ION installation, `ION_BSL` to the ION BSL and QCBOR
library directories separated by a colon, and `PREFIX` to the HDTN
dependency prefix. Start at the integration root with OpenSSL, Python
CBOR support, iproute2, nftables and unprivileged user, network, IPC and
mount namespaces. The driver creates a fresh network with only loopback
and installs counting rules there. No host firewall changes are needed.

```bash
set -euo pipefail
umask 077
export HDTN_SOURCE_ROOT="$H"
export LD_LIBRARY_PATH="$PREFIX/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
git -C "$H" checkout --detach 8656d924f853ebf1f2ff4c9c393f7953e8767ddf
cmake -S "$H" -B "$H/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG -g0" -DCMAKE_PREFIX_PATH="$PREFIX" \
  -Dlibzmq_INCLUDE="$PREFIX/include" -Dlibzmq_LIB="$PREFIX/lib64/libzmq.so" \
  -DENABLE_OPENSSL_SUPPORT=ON -DENABLE_BPSEC=ON -DUSE_WEB_INTERFACE=OFF \
  -DLOG_TO_ERROR_FILE=OFF -DLOG_TO_PROCESS_FILE=OFF \
  -DLOG_TO_SUBPROCESS_FILES=OFF -DDO_STATS_LOGGING=OFF -DHDTN_ENABLE_CCSDS_CUSTODY=ON
cmake --build "$H/build" --target hdtn-one-process hdtn-interop-tests -j2
work=$(mktemp -d)
(cd "$work" && "$H/build/tests/unit_tests/hdtn-interop-tests" --report_level=short)
python3 demo/test_hdtn_mtls.py --hdtn-root "$H" --rust-peer "$T/peers/rpeer"
python3 scripts/meter_hdtn_local.py "$H"
cmake --build "$H/build" --target hdtn-one-process -j2
python3 -u demo/compare_relays.py --resources --port 20500 --out "$T/matrix" \
  --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
  --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer"
python3 demo/report_relay_metrics.py "$T/matrix/results.jsonl" "$T/new.csv"
python3 demo/test_relay_metrics.py
python3 demo/test_report_relays.py
```

The lab-only helper changes two local transport files to count lengths
in node-private mappings. Use that build only with `--resources`.
The fork itself contains neither the probes nor generated credentials.
Keep the lab directory private. The published observations include
only counters, random-input digests, trial parameters and an Apache
license identifier. The report refuses missing, duplicate, failed or
out-of-order cases and incomplete measurements.

Original instrumentation, tests, documentation and published
measurements are available under the [Apache License, Version 2.0](../LICENSE)
(SPDX `Apache-2.0`). Retain [NOTICE](../NOTICE) and
[third-party attribution](../THIRD_PARTY.md).
