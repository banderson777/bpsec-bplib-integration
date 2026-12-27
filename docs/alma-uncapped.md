# Uncapped two-node CLA throughput on AlmaLinux

**Several adapters sustained more than 1 Gbit/s of useful payload on
loopback.** This establishes software headroom on this VM. It does not
establish line rate through an Ethernet NIC, a spacecraft radio or a
complete encrypted, durable application.

With 16 KiB payloads the slowest second across each **30-second** run
was **27.92 Gbit/s** for C STCP, **42.03 Gbit/s** for Rust STCP and
**2.93 Gbit/s** for Rust LTP/UDP with four concurrent sessions. At the
same size, serial LTP/UDP averaged 991 Mbit/s in C and 958 Mbit/s in
Rust over five seconds. Increasing the number of concurrent sessions
helped on the uncapped path, even though it hurt signed release time
on the shared orbital path.

![Five-second goodput on uncapped AlmaLinux loopback](alma-uncapped.svg)

The [event-driven rerun](alma-readiness.md) measures the updated Rust receiver and vectored EPP sender.

The [matched diagnostic trials](alma-stream-diagnosis.md) isolate the
effect of idle backoff, EPP sender copies and TCPCLv4 segment size.

## How to read the comparison

These runs used **no configured bandwidth cap, orbital delays or traffic
shaper**. Each C/Rust stream had two logical endpoints in a private
AlmaLinux 10.3 network namespace, connected by the real Linux loopback
stack. The two endpoint threads share a process. The [orbital comparison](alma-session-windows.md)
uses constrained moving links and authenticated durable custody instead.

The tables use decimal Mbit/s. **Goodput** counts application payload
verified at the receiving adapter. Forward IP counts IPv4 bytes sent
toward the receiver, including headers, feedback ACKs in that direction
and retries. Reverse IP counts feedback in the other direction. The
[timing and resource CSV](alma-uncapped-streams.csv) preserves both rates,
CPU, latency, memory and efficiency. The measured forward IP rate is the
closer of the two to link occupancy. On full duplex links the two directions
have separate capacities. Neither rate includes Ethernet framing, interframe
gaps or radio coding. A physical 1 Gbit/s link cannot deliver 1 Gbit/s
of application payload after overhead.

The gigabit criterion requires **every complete one-second receiver bin**
to carry at least 125,000,000 verified payload bytes. It permits subsecond
gaps. Overall averages include draining outstanding work. Bins exclude
the fractional tail. This is a measured interval, not a guarantee for
a long mission. Tests were sequential on a shared four-vCPU system with
variable host load and VM memory. The reported numbers are individual
runs. Avoid interpreting narrow differences as a language ranking.

## Five-second streams with 4 KiB records

Each adapter uses the same pre-encoded workload. The two TCPCLv4 profiles
start with a 512-byte segment MRU. A dash means no session setting applies
or the adapter is unavailable. The C lab adapter has no TCPCLv4 TLS mode.

| Profile | Sessions | C → C | C → Rust | Rust → C | Rust → Rust |
|---|---:|---:|---:|---:|---:|
| BP/UDP | — | 25,357.8 | 25,893.2 | 26,081.3 | 26,200.2 |
| STCP | — | 7,872.7 | 7,758.4 | 9,595.2 | 16,084.7 |
| TCPCLv4 | — | 106.6 | 110.9 | 105.9 | 106.1 |
| TCPCLv4 TLS | — | — | — | — | 93.6 |
| BP/EPP | — | 3,449.5 | 3,275.3 | 3,093.2 | 3,033.4 |
| LTP/UDP | 1 | 250.9 | 249.6 | 243.1 | 250.7 |
| LTP/UDP | 4 | 766.6 | 783.9 | 777.7 | 761.5 |
| LTP/EPP | 1 | 248.1 | 248.3 | 248.5 | 248.4 |
| LTP/EPP | 4 | 774.7 | 781.8 | 741.3 | 782.3 |

### Larger records and longer runs

| Profile | Pair | KiB | Seconds | Goodput | Worst second | Seconds ≥1 Gbit/s | Forward IP | Reverse IP | CPU % | p95 µs |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BP/EPP | C → C | 16 | 5 | 18,084.9 | 15,148.8 | 5 | 18,180.8 | 0.0 | 52.7 | 235 |
| BP/EPP | Rust → Rust | 16 | 5 | 7,930.4 | 7,903.0 | 5 | 7,972.4 | 0.0 | 30.5 | 234 |
| LTP/UDP ×1 | C → C | 16 | 5 | 990.7 | 986.3 | 0 | 1,000.3 | 4.0 | 19.0 | 523 |
| LTP/UDP ×1 | Rust → Rust | 16 | 5 | 958.2 | 910.0 | 0 | 967.5 | 3.9 | 23.0 | 563 |
| LTP/UDP ×4 | C → C | 16 | 5 | 2,860.2 | 2,747.3 | 5 | 2,888.0 | 11.7 | 43.1 | 187 |
| LTP/UDP ×4 | Rust → Rust | 16 | 5 | 2,987.5 | 2,941.3 | 5 | 3,016.5 | 12.2 | 44.4 | 177 |
| LTP/EPP ×1 | C → C | 16 | 5 | 985.2 | 963.9 | 0 | 995.1 | 4.1 | 19.7 | 526 |
| LTP/EPP ×1 | Rust → Rust | 16 | 5 | 985.4 | 981.3 | 0 | 995.3 | 4.1 | 20.8 | 529 |
| LTP/EPP ×4 | C → C | 16 | 5 | 2,738.9 | 2,471.5 | 5 | 2,766.4 | 11.5 | 46.3 | 208 |
| LTP/EPP ×4 | Rust → Rust | 16 | 5 | 2,952.7 | 2,795.5 | 5 | 2,982.4 | 12.4 | 46.2 | 184 |
| STCP | C → C | 16 | 5 | 27,576.1 | 26,867.1 | 5 | 27,850.3 | 99.2 | 159.8 | 25 |
| STCP | Rust → Rust | 16 | 5 | 45,569.5 | 44,100.5 | 5 | 45,878.0 | 74.9 | 155.6 | 30 |
| TCPCLv4 TLS | Rust → Rust | 16 | 5 | 103.4 | 102.1 | 0 | 138.3 | 30.0 | 47.9 | 5,182 |
| BP/UDP | C → C | 16 | 5 | 68,191.1 | 64,780.2 | 5 | 68,536.2 | 0.0 | 162.6 | 10 |
| BP/UDP | Rust → Rust | 16 | 5 | 69,773.0 | 69,281.6 | 5 | 70,126.0 | 0.0 | 163.7 | 10 |
| TCPCLv4 | C → C | 16 | 5 | 117.5 | 116.3 | 0 | 134.5 | 16.6 | 35.6 | 4,533 |
| TCPCLv4 | Rust → Rust | 16 | 5 | 112.6 | 99.2 | 0 | 140.7 | 27.7 | 35.4 | 4,913 |
| LTP/UDP ×4 | Rust → Rust | 16 | 30 | 3,026.1 | 2,932.9 | 30 | 3,055.4 | 12.4 | 44.5 | 175 |
| STCP | C → C | 16 | 30 | 29,106.2 | 27,919.4 | 30 | 29,395.6 | 87.8 | 163.7 | 23 |
| STCP | Rust → Rust | 16 | 30 | 45,535.4 | 42,024.6 | 30 | 45,843.6 | 75.0 | 155.3 | 30 |

### TCPCLv4 segment sensitivity

| Adapter | KiB | 512 bytes | 17,000 bytes | Worst second at 17,000 |
|---|---:|---:|---:|---:|
| C TCPCLv4 | 4 | 106.6 | 933.1 | 890.3 |
| C TCPCLv4 | 16 | 117.5 | 3,683.0 | 3,640.7 |
| Rust TCPCLv4 TLS | 4 | 93.6 | 848.8 | 842.7 |
| Rust TCPCLv4 TLS | 16 | 103.4 | 2,981.3 | 2,968.4 |
| Rust TCPCLv4 | 4 | 106.1 | 956.8 | 861.9 |
| Rust TCPCLv4 | 16 | 112.6 | 3,875.6 | 3,840.9 |

### Native relay bursts

| Profile | Pair | Payload Mbit/s | Measured Mbit/s | Boundary | Useful % | p95 ms |
|---|---|---:|---:|---|---:|---:|
| udp | HDTN | 561.16 | 554.68 | IPv4 | 97.52 | 0.895 |
| udp | ION | 96.05 | 98.45 | IPv4 | 97.47 | 5.358 |
| stcp | HDTN | 583.64 | 673.99 | IPv4 | 96.51 | 41.633 |
| stcp | ION | 84.98 | 91.79 | IPv4 | 95.21 | 6.277 |
| v4 | HDTN | 770.30 | 804.71 | IPv4 | 95.37 | 0.668 |
| tcp | HDTN | 12.42 | 12.84 | IPv4 | 96.98 | 42.397 |
| tcp | ION | 67.23 | 67.17 | IPv4 | 97.15 | 7.720 |
| ltp | HDTN | 542.75 | 524.55 | IPv4 | 94.38 | 1.021 |
| tls | HDTN | 567.53 | 652.56 | IPv4 | 94.51 | 0.987 |
| epp | ION | 80.46 | 80.39 | IPv4 | 97.37 | 6.644 |
| ipc | HDTN | 684.90 | 817.14 | LTP records | 96.24 | 0.698 |
| encap | HDTN | 787.68 | 869.47 | encap frames | 98.08 | 0.633 |
| ltpencap | HDTN | 486.32 | 518.11 | encap frames | 94.73 | 1.036 |
| dgr | ION | 1.40 | 1.04 | IPv4 | 95.18 | 616.353 |
| spp | ION | 104.25 | 109.49 | FIFO | 97.89 | 7.413 |
| file | ION | 79.96 | 80.55 | archive | 97.84 | 6.426 |
| bibe | ION | 63.76 | 65.86 | IPv4 | 95.46 | 8.148 |

## Why the rates differ

* **BP/UDP** uses one connected socket datagram per frame. It has no
  connection handshake or transport acknowledgment. Both stacks exceeded
  25 Gbit/s at 4 KiB in same-language tests. This is a highly local memory
  and socket workload. UDP delivery here was byte-checked. There is no loss
  recovery or independent congestion controller in this control.
* **STCP** adds a four-byte length prefix over an established TCP stream.
  TCP handles retransmission and flow control. The sender does not wait for
  a per-segment BP acknowledgment. Larger records amortize framing, system
  calls, synchronization and validation. This lab uses TCP_NODELAY.
* **BP/EPP** adds a packet service header over a UDP simulator. The receiver
  polls and backs off for 50 µs on an empty read, unlike blocking raw UDP.
  That changes wakeup costs. These figures do not include a physical
  space-data-link implementation.
* **LTP/UDP and LTP/EPP** perform a reliable all-red exchange per block.
  A single sender waits for a matching report and sends its ACK before
  moving on. Four sessions share one socket, spreading the socket and
  report-wait costs across four blocks. At 4 KiB they still fell short
  of 1 Gbit/s. At 16 KiB both C and Rust exceeded it in every measured
  second with four sessions. The EPP path adds encapsulation and protocol
  validation. A 16 KiB UDP datagram fits loopback. On a smaller path MTU
  it can fragment or fail, and segmented LTP needs separate measurement.
* **TCPCLv4 and TCPCLv4 TLS** use segment framing and cumulative ACKs.
  A 4 KiB payload plus BP headers spans at least nine 512-byte segments,
  and a 16 KiB payload at least 33. Both fit a single 17,000-byte segment.
  At 16 KiB the larger MRU raised C from 117.5 to 3,683 Mbit/s,
  Rust from 112.6 to 3,876 Mbit/s and Rust TLS from 103.4 to 2,981
  Mbit/s. This isolates segment and ACK handling as a major cost.
  Only the test binaries used the higher setting. The TLS stream uses mutually authenticated certificates.
  Handshake time was excluded. TLS record processing remains in the timed
  path. No BPSec or persistent custody was added to these adapter tests.
* **Native router comparisons** are shorter and include UDP injection,
  two running relay processes or process groups and UDP collection. Their
  driver sends one warm-up then three 16-record bursts of 4 KiB. Payload
  rates are medians of the three bursts. The measured boundary rate uses
  combined forward and reverse bytes from the first two intervals divided
  by their combined delivery times. It can differ appreciably from the
  median when one burst stalls. These results cannot establish continuous
  throughput. The [native CSV](alma-uncapped-relays.csv) includes first
  delivery, p50/p95, min/max burst rates, CPU, memory and security.
* **TCPCLv3** here is available through HDTN and ION. HDTN's 42 ms p95
  and high useful fraction point to waits in this sample. **DGR** reached
  only 1.40 Mbit/s despite 95% useful bytes. Its 616 ms p95 shows that
  protocol delay and processing deserve investigation before optimizing
  header size. A burst test alone cannot isolate the timer or thread
  responsible. **BIBE** encapsulates a BP bundle inside another transfer,
  adding processing and bytes relative to ordinary ION UDP.
* **IPC, local encapsulation, LTP over local encapsulation, SPP and file**
  measure shared-memory records, local stream frames, FIFO or archive
  traffic. Their simulator and storage costs differ. None of those rates
  is Ethernet throughput. HDTN's TLS self-pair checks the server identity
  and TLS 1.3, distinct from the Rust mutual TLS test.

The external burst checks overlapped part of the orbital sweep. The
sustained trials ran one pair at a time after it. The HDTN rate setting was zero to disable pacing. ION static IPN plans
used no scheduled contacts, so the BP throttle and UDP link service had
no assigned rate. ION LTP was excluded from this sweep because its clock
stops transmission without a positive contact rate. LTP/UDP was measured
using C, Rust and HDTN. The 17 native self-pairs and 33 small-record
stream configurations together cover all 15 lab profiles. These are
separate experiments with different boundaries.

## Workload, counters and reproduction

Use integration revision `de4a238` for the historical build commands
below. The newer [diagnostic fixture](alma-stream-diagnosis.md#evidence-and-reproduction)
selects segment size at runtime instead of patching source.

The stream driver cycles through 256 distinct BPv7 frames with CRC32C
prepared before timing. Each arrival must match the next expected frame
byte for byte. It deliberately omits application I/O, bundle generation,
duplicate suppression, database commits and custody to measure the
adapters. A bounded side channel passes group timestamps, never frame
contents. Each group contains four records. The receiver can be handling
one while another is pending. A producer waiting to enqueue the next group
can add up to four further tail records. There is no time-based pacing.
Latency is measured from group submission through receive verification.
The histogram uses microseconds and a 100,001 µs overflow bin. CPU sums the
two endpoint threads as percent of one core. Ready RSS and process high
water include the shared frame corpus. Linux nftables output counters
are sampled after session setup and before close. Offload and coalescing
can affect loopback IP accounting. The ordinary LTP timer is one second.
Four-session trials count checkpoint repeats. The serial API lacks that
counter. A blank cell means unavailable.

Raw observations cover [five-second streams](alma-uncapped-streams.jsonl),
[30-second trials](alma-uncapped-long.jsonl), [large segments](alma-uncapped-wide.jsonl)
and [native relay bursts](alma-uncapped-relays.jsonl). To replay offline,
run `python3 demo/report_stream_cla.py docs` and
`python3 demo/test_stream_cla.py`. Use the [same revisions and guest
setup](alma-session-windows.md#reproduction-and-scope), including the
port-bound mixed peers for native relay tests. For the isolated stream
fixture, use original unpatched CLA sources. The paths below refer to
fresh disposable exports on XFS. No host traffic-control or firewall
changes are needed.

```bash
set -euo pipefail
umask 077
cd "$C"
mkdir "$T/measurements"
out="$T/measurements"
for profile in line wide; do
    dir="$T/$profile"
    mkdir -p "$dir/scripts" "$dir/rust"
    ln -s "$C"/{integration,bplib} "$dir/"
    cp scripts/{build_cla_pairs.sh,cla_pair.c,cla_pair.rs} "$dir/scripts/"
    git -C "$RUST_REPO" archive HEAD | tar -xf - -C "$dir/rust"
    if [[ "$profile" == wide ]]; then
        sed -i 's/id, 512, BP_LTP_MAX/id, 17000, BP_LTP_MAX/' "$dir/scripts/cla_pair.c"
        sed -i 's/segment_mru: 512/segment_mru: 17000/;s/send_bundle(s, p, i, 512, wire)/send_bundle(s, p, i, 17000, wire)/' "$dir/scripts/cla_pair.rs"
    fi
    bash "$dir/scripts/build_cla_pairs.sh"
done
stream=(unshare --user --map-root-user --fork python3 demo/stream_cla.py)
"${stream[@]}" "$T/line/pair-build/cla_pair" "$out/alma-uncapped-streams.jsonl"
"${stream[@]}" "$T/line/pair-build/cla_pair" "$out/alma-uncapped-long.jsonl" --seconds 30 \
    --select C-C-stcp-1-16384 Rust-Rust-stcp-1-16384 Rust-Rust-ltp-4-16384
"${stream[@]}" "$T/wide/pair-build/cla_pair" "$out/alma-uncapped-wide.jsonl" \
    --select C-C-v4-1-4096 C-C-v4-1-16384 Rust-Rust-v4-1-4096 Rust-Rust-v4-1-16384 Rust-Rust-tls-1-4096 Rust-Rust-tls-1-16384
python3 demo/compare_relays.py --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
    --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer" \
    --port 20500 --out "$T/uncap" --resources --uncapped --select \
    udp-HDTN-HDTN stcp-HDTN-HDTN tcp-HDTN-HDTN v4-HDTN-HDTN ltp-HDTN-HDTN tls-HDTN-HDTN ipc-HDTN-HDTN encap-HDTN-HDTN ltpencap-HDTN-HDTN \
    udp-ION-ION stcp-ION-ION tcp-ION-ION epp-ION-ION spp-ION-ION file-ION-ION dgr-ION-ION bibe-ION-ION
cp "$T/uncap/results.jsonl" "$out/alma-uncapped-relays.jsonl"
python3 demo/report_stream_cla.py "$out"
```

To verify an actual gigabit deployment, run across separate machines with
the target interface, path MTU and RTT. Measure NIC octets, loss, retries,
CPU, disk and minimum interval throughput with realistic encryption and
custody. The [authenticated two-node study](alma-cla-pairs.md) measures
a different, storage-intensive workload.

New code and measurements are available under Apache-2.0. Dependencies
and third-party implementations retain their licenses.
