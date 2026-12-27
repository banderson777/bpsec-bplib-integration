# Event-driven Rust packet processing on AlmaLinux

See the [matched C and Rust comparison](alma-matched.md) for the subsequent
C changes, adjustable test durations and three-minute measurements.

**Rust delivered 64.52 Gbit/s of verified BP/EPP payload for 30 seconds**
using 16 KiB records. With four sessions, LTP/UDP delivered 5.48 Gbit/s
and LTP/EPP 5.55 Gbit/s. Every one-second bin in those three runs exceeded
1 Gbit/s. This demonstrates software throughput in a single VM. Physical
link capacity, off-host delay, durable storage and encryption can change
the result substantially.

![Uncapped C and Rust rates for 4 and 16 KiB self-pairs](alma-readiness/alma-uncapped.svg)

In the paired Rust trials the 16 KiB EPP path delivered **8.16×** as
much payload per second as the previous build. Its p95 latency fell
from 234 to 9 µs. The four-session Rust LTP/UDP and LTP/EPP paths
improved by **1.86× and 1.87×**. These gains use the previous Rust build as the baseline. The following five-second observations
compare current C and Rust self-pairs under the same workload.

| Adapter at 16 KiB | C Mbps | Rust Mbps | C / Rust CPU % | C / Rust p95 µs |
|---|---:|---:|---:|---:|
| BP/EPP | 18,159 | 65,008 | 53.9 / 164.2 | 236 / 10 |
| LTP/UDP ×1 | 941 | 2,387 | 25.2 / 53.3 | 570 / 225 |
| LTP/UDP ×4 | 2,828 | 5,322 | 43.1 / 84.0 | 187 / 109 |
| LTP/EPP ×1 | 992 | 2,454 | 19.3 / 53.0 | 523 / 211 |
| LTP/EPP ×4 | 2,791 | 5,619 | 44.3 / 84.1 | 191 / 99 |

## Changes and scope

* Unix Rust direct EPP and LTP/EPP data sends use native `writev` to
  send borrowed slices as a single datagram. The LTP header remains
  separate from the protected payload on initial sends and retries.
  Control packets retain the existing encoder and priority marking.
* Rust now waits for socket readiness when there is no complete packet.
  The benchmark reuses LTP's existing deadline-aware waits. The direct
  EPP receiver can drain up to four packets per timestamp group,
  verifying each in place without allocating another receive vector.
  This changes both the Rust adapter and the fixture. The C receiver
  retains the original 50 µs idle backoff. These results compare the
  tested configurations, not the languages in isolation.
* [Rust host workers](https://github.com/banderson777/bpsec-bplib-rust/blob/f2caf80f21a6404eb19619ca21af8f3c9b97ebd3/docs/epp.md#event-driven-packet-reception)
  accept `RUST_BPNODE_RX_BUDGET=1..32` datagrams per turn. Defaults
  are four for ordinary direct EPP and 32 for LTP. A completed LTP
  admission ends the turn. Explicit pacing and protected direct EPP
  keep a one-packet EPP limit. Protected workers service returns first.
  Automatic Unix waits revisit shutdown and contact state within a
  10 ms wait cap and respect earlier LTP deadlines. No polling spin,
  new worker or unbounded queue was added. The throughput tests use
  the adapter fixture, outside the cFS executive.

## Seven measurements

1. **CPU.** In the 30-second tests the combined sender and receiver
   consumed 163.78% of one vCPU for BP/EPP, 83.40% for LTP/UDP and
   84.41% for LTP/EPP. A busy link can consume more CPU per second
   even while reducing CPU per delivered record. The matched table
   reports both. No isolated idle-CPU measurement was made.
2. **Adjacent latency.** Time starts at submission of each four-record
   group and ends when each received frame matches its reference.
   This includes queueing. Rust p95 over 30 seconds was 10 µs for EPP
   and 102 µs for both four-session LTP transports.
3. **Bandwidth efficiency.** At 16 KiB the corresponding useful
   fractions were 99.47%, 98.64% and 98.59%. Stream rates count only
   application bits through final drain. The fraction divides payload
   by forward plus reverse loopback IP traffic including control and
   ACKs. Offload affects IP counters. See [all streams](alma-readiness/alma-uncapped-streams.csv)
   and [additional long runs](alma-readiness/extended.csv).
4. **Memory.** Ready RSS and high water cover the entire pair, including
   prebuilt frames. The three 30-second packet runs peaked at 8,544,
   8,668 and 8,660 KiB respectively. The [relay CSV](alma-readiness/alma-uncapped-relays.csv)
   reports separate TX and RX resource measurements including PSS.
5. **Bottlenecks.** Receiver scheduling matters in both directions.
   With 4 KiB BP/EPP, C → Rust reached 11.57 Gbit/s while Rust → C
   reached 2.46. A faster sender cannot remove the C receiver's idle
   sleeps. For Rust TCPCLv4 at 16 KiB, the 17,000-byte segment profile
   reached 3.78 Gbit/s by reducing framing and ACK work. The standard
   segment size remains 512. Some mixed trials varied substantially
   within five seconds. C → Rust STCP ranged from 1.45 to 6.71 Gbit/s.
   Shared-host load can affect timings. The records do not establish
   a cause for every short-lived slowdown.
6. **Security.** Streams replay 256 prebuilt CRC32C BPv7 frames and
   compare ordered bytes. Only TLS rows exercise transport authentication.
   [Separate authenticated trials](alma-readiness/protected.csv) use
   AES-256-GCM, fresh lab keys, sink checks and reopened stores. Custody
   requires durable acceptance, a full-scope HMAC-SHA-512 signed signal
   and exact offer release. Both C and Rust CLAs use the same Rust BP
   and storage harness in these trials. One-second LTP timers and source
   custody deadlines were retained. There was no intentional link loss
   in the throughput runs.
7. **Deployment.** Each complete one-second bin counts toward the gigabit
   floor at 125,000,000 useful bytes. This permits shorter gaps. The
   30-second BP/EPP rate requires substantial host CPU and a bearer
   supporting the record size. On small platforms start with one packet
   per turn and measure contact capacity, loss and storage costs before
   increasing the budget. For ground deployments repeat on separate
   hosts with the intended NIC, MTU and RTT. The relay results include
   thread counts, open descriptors, write bytes and load. CPU clocks
   and cache sharing differ across platforms.

## Matched Rust builds

Three rounds alternated build order across shuffled pairs. Each cell
uses the median of three two-second trials. CPU and p95 columns show
previous → current. Changes include readiness, native vectored sends and
bounded direct receive processing together. See the [paired observations](alma-readiness/paired.csv)
and the earlier [controlled diagnosis](alma-stream-diagnosis.md).

| Rust → Rust | KiB | Sessions | Previous Mbps | Current Mbps | Gain | CPU % | CPU µs/record | p95 µs | Peak KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BP/EPP | 4 | — | 2,916.1 | 24,617.3 | 8.44× | 33.1 → 148.0 | 3.66 → 1.99 | 138 → 7 | 5,436 → 5,360 |
| BP/EPP | 16 | — | 7,935.9 | 64,748.5 | 8.16× | 31.1 → 165.0 | 5.14 → 3.34 | 234 → 9 | 8,544 → 8,536 |
| LTP/UDP | 16 | 1 | 991.8 | 2,456.7 | 2.48× | 19.7 → 52.8 | 26.05 → 28.19 | 522 → 211 | 8,708 → 8,668 |
| LTP/UDP | 16 | 4 | 3,023.3 | 5,624.1 | 1.86× | 44.9 → 83.9 | 19.55 → 19.55 | 177 → 100 | 8,616 → 8,700 |
| LTP/EPP | 16 | 4 | 2,967.1 | 5,546.6 | 1.87× | 46.6 → 83.8 | 20.59 → 19.80 | 182 → 101 | 8,712 → 8,640 |

### Additional 30-second Rust runs at 16 KiB

| Adapter | Sessions | Mbps | Slowest second | Seconds ≥1 Gbit/s | CPU % | p95 µs | Useful % | Ready / peak KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| LTP/EPP | 4 | 5,551.7 | 4,854.5 | 30 | 84.4 | 102 | 98.59 | 8,548 / 8,660 |
| BP/EPP | — | 64,519.6 | 61,415.9 | 30 | 163.8 | 10 | 99.47 | 8,472 / 8,544 |

## Stream rates at 4 KiB in Mbit/s

| Profile | Sessions | C → C | C → Rust | Rust → C | Rust → Rust |
|---|---:|---:|---:|---:|---:|
| BP/UDP | — | 25,993.6 | 25,705.3 | 25,914.6 | 25,632.3 |
| STCP | — | 7,813.0 | 3,837.5 | 9,635.6 | 16,780.3 |
| TCPCLv4 | — | 98.7 | 75.4 | 100.7 | 107.0 |
| TCPCLv4 TLS | — | — | — | — | 92.0 |
| BP/EPP | — | 3,048.6 | 11,569.9 | 2,462.8 | 24,248.3 |
| LTP/UDP | 1 | 250.3 | 635.0 | 245.7 | 640.6 |
| LTP/UDP | 4 | 714.2 | 1,508.2 | 781.8 | 1,511.2 |
| LTP/EPP | 1 | 250.7 | 555.1 | 240.5 | 627.0 |
| LTP/EPP | 4 | 774.8 | 1,524.3 | 508.3 | 1,393.6 |

### Larger records and longer runs

| Profile | Pair | KiB | Seconds | Goodput | Worst second | Seconds ≥1 Gbit/s | Forward IP | Reverse IP | CPU % | p95 µs |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BP/EPP | C → C | 16 | 5 | 18,159.5 | 13,750.5 | 5 | 18,255.8 | 0.0 | 53.9 | 236 |
| BP/EPP | Rust → Rust | 16 | 5 | 65,008.1 | 62,503.4 | 5 | 65,352.9 | 0.0 | 164.2 | 10 |
| LTP/UDP ×1 | C → C | 16 | 5 | 940.9 | 907.8 | 0 | 950.1 | 3.8 | 25.2 | 570 |
| LTP/UDP ×1 | Rust → Rust | 16 | 5 | 2,387.3 | 2,288.4 | 5 | 2,410.4 | 9.8 | 53.3 | 225 |
| LTP/UDP ×4 | C → C | 16 | 5 | 2,827.9 | 2,730.5 | 5 | 2,855.3 | 11.6 | 43.0 | 187 |
| LTP/UDP ×4 | Rust → Rust | 16 | 5 | 5,322.4 | 4,697.0 | 5 | 5,374.0 | 21.8 | 84.0 | 109 |
| LTP/EPP ×1 | C → C | 16 | 5 | 991.5 | 986.7 | 0 | 1,001.5 | 4.2 | 19.3 | 523 |
| LTP/EPP ×1 | Rust → Rust | 16 | 5 | 2,454.1 | 2,406.7 | 5 | 2,478.7 | 10.3 | 53.0 | 211 |
| LTP/EPP ×4 | C → C | 16 | 5 | 2,791.4 | 2,745.8 | 5 | 2,819.5 | 11.8 | 44.3 | 191 |
| LTP/EPP ×4 | Rust → Rust | 16 | 5 | 5,619.4 | 5,477.1 | 5 | 5,675.9 | 23.7 | 84.1 | 99 |
| STCP | C → C | 16 | 5 | 28,140.7 | 27,712.6 | 5 | 28,420.5 | 95.4 | 160.5 | 24 |
| STCP | Rust → Rust | 16 | 5 | 45,189.6 | 42,958.3 | 5 | 45,495.5 | 74.4 | 154.9 | 30 |
| TCPCLv4 TLS | Rust → Rust | 16 | 5 | 74.8 | 50.9 | 0 | 100.1 | 21.7 | 50.9 | 10,413 |
| BP/UDP | C → C | 16 | 5 | 68,067.6 | 65,533.8 | 5 | 68,412.0 | 0.0 | 162.9 | 10 |
| BP/UDP | Rust → Rust | 16 | 5 | 69,723.3 | 69,391.4 | 5 | 70,076.1 | 0.0 | 164.1 | 10 |
| TCPCLv4 | C → C | 16 | 5 | 114.9 | 108.7 | 0 | 131.6 | 16.2 | 35.6 | 4,751 |
| TCPCLv4 | Rust → Rust | 16 | 5 | 117.1 | 114.0 | 0 | 146.3 | 28.8 | 35.0 | 4,605 |
| LTP/UDP ×4 | Rust → Rust | 16 | 30 | 5,480.5 | 4,874.2 | 30 | 5,533.7 | 22.4 | 83.4 | 102 |
| STCP | C → C | 16 | 30 | 27,221.3 | 24,138.1 | 30 | 27,491.9 | 94.8 | 159.7 | 27 |
| STCP | Rust → Rust | 16 | 30 | 44,401.7 | 39,767.2 | 30 | 44,702.3 | 73.5 | 154.2 | 30 |

### TCPCLv4 segment sensitivity

| Adapter | KiB | 512 bytes | 17,000 bytes | Worst second at 17,000 |
|---|---:|---:|---:|---:|
| C TCPCLv4 | 4 | 98.7 | 934.3 | 930.7 |
| C TCPCLv4 | 16 | 114.9 | 3,621.0 | 3,579.1 |
| Rust TCPCLv4 TLS | 4 | 92.0 | 833.3 | 824.8 |
| Rust TCPCLv4 TLS | 16 | 74.8 | 2,911.8 | 2,850.6 |
| Rust TCPCLv4 | 4 | 107.0 | 966.3 | 959.8 |
| Rust TCPCLv4 | 16 | 117.1 | 3,781.6 | 3,737.4 |

### Native relay bursts

| Profile | Pair | Payload Mbit/s | Measured Mbit/s | Boundary | Useful % | p95 ms |
|---|---|---:|---:|---|---:|---:|
| udp | HDTN | 509.91 | 511.53 | IPv4 | 97.52 | 0.992 |
| udp | ION | 92.04 | 89.23 | IPv4 | 97.47 | 5.586 |
| stcp | HDTN | 453.55 | 548.10 | IPv4 | 96.43 | 1.010 |
| stcp | ION | 76.85 | 80.94 | IPv4 | 95.64 | 7.041 |
| v4 | HDTN | 528.17 | 492.38 | IPv4 | 95.80 | 1.162 |
| tcp | HDTN | 11.93 | 23.48 | IPv4 | 96.09 | 44.010 |
| tcp | ION | 71.88 | 73.31 | IPv4 | 97.22 | 7.409 |
| ltp | HDTN | 496.41 | 533.20 | IPv4 | 94.38 | 1.074 |
| tls | HDTN | 552.71 | 560.11 | IPv4 | 94.51 | 0.961 |
| epp | ION | 79.75 | 79.13 | IPv4 | 97.38 | 6.624 |
| ipc | HDTN | 636.44 | 663.56 | LTP records | 96.24 | 0.759 |
| encap | HDTN | 520.98 | 519.87 | encap frames | 98.08 | 0.954 |
| ltpencap | HDTN | 507.45 | 509.65 | encap frames | 94.73 | 0.977 |
| dgr | ION | 1.53 | 1.12 | IPv4 | 95.18 | 581.537 |
| spp | ION | 90.25 | 93.06 | FIFO | 97.89 | 5.906 |
| file | ION | 76.16 | 74.51 | archive | 97.84 | 7.284 |
| bibe | ION | 54.51 | 63.05 | IPv4 | 95.46 | 9.624 |

### Authenticated transfer checks

| Custody | Distinct paths | Trials | Median of path medians, Mbps |
|---|---:|---:|---:|
| Off | 25 | 75 | 18.146 |
| On | 157 | 471 | 6.090 |

## Interpretation and checks

In the 16 KiB paired trials Rust BP/EPP used 35% less CPU per record,
while aggregate CPU rose from 31% to 165% of one core. The one-session
LTP/UDP case used 8% more CPU per record. Four sessions left LTP/UDP
cost per record essentially unchanged. Prefer the four-session setting
for these uncapped LTP links if sufficient memory and peer capacity
are available. The [constrained orbital route](alma-priority.md) has
different bottlenecks. Faster adapter rates do not bypass durable commits.

The 50 original streams, six segment-size checks, five long runs and
30 paired trials used isolated loopback and ran sequentially. There was
no bandwidth cap. Short trials are individual observations unless
explicitly paired. The [relay comparison](alma-readiness/alma-uncapped-relays.csv)
covers 17 native HDTN and ION self-pairs. Each result is a median burst
rate through two routers with UDP injection and collection. IP counters
or local transport meters cover the first two measured bursts. Different
measurement intervals explain why a measured byte rate may fall below
the payload median. See [relay boundaries and exclusions](alma-uncapped.md#why-the-rates-differ).
ION LTP requires a positive scheduled rate in this build and cannot join
the uncapped sweep. The relay and stream numbers measure different paths.

The initial external lab setup lacked three ION provider libraries,
BIBE support and HDTN local byte instrumentation. Seven cases failed
delivery or accounting. We rebuilt the lab with these dependencies and
repeated all 17 cases successfully. Only that complete rerun is tabulated.
A brief split-port test build overlapped the external relay sweep. Other
shared development work can affect all timings.

All 182 authenticated configurations passed three times, covering 8,736
payloads including 7,536 with verified custody. The [full path matrix](alma-readiness/protected.csv)
is separate from the sustained rates. See [authenticated workload](alma-cla-pairs.md#workload-and-validation).
The AlmaLinux Rust library passed 95 tests. The host application passed
89 with three driver-only tests ignored. The split-port retry, ordinary
session windows and cancellation checks passed on the guest. Ubuntu
release tests passed 309 including the host example with five driver-only
tests ignored. Minimal library and individual EPP and LTP feature builds
also passed.

## How to reproduce

The VM ran AlmaLinux 10.3 x86-64, kernel 6.12.0-264.25.1.el10_3,
with four shared vCPUs, XFS and Rust 1.100.1. All measurements used
local transports inside one VM. FIPS mode was enabled and SELinux was
enforcing. The lab shell ran under `unconfined_t`. This run does not
qualify a confined mission domain or certify a cryptographic module.

Use this integration revision with its pinned bplib and
[Rust f2caf80](https://github.com/banderson777/bpsec-bplib-rust/commit/f2caf80f21a6404eb19619ca21af8f3c9b97ebd3).
The control binaries use [integration 9cae187](https://github.com/banderson777/bpsec-bplib-integration/commit/9cae18797b835729a83d135bcdd06bcb6f301800)
and [Rust ee7238e](https://github.com/banderson777/bpsec-bplib-rust/commit/ee7238eadd63f3aa08bfc022eff11ea9dc53b293).
Both builds use the stock CLA adapters for the streams.
The last Rust source update after the stream build added only a
test for a repeated encapsulated checkpoint.

Use the [build prerequisites](alma-cla-pairs.md#reproduction) with
Python, nftables, iproute, OpenSSL, cbor2 and private user, network,
IPC and mount namespaces. Start with a fresh private XFS directory
`T`, absolute integration path `C` and Rust path `RUST_REPO`. For native
relay bursts follow [the resource lab setup](alma-cla-resources.md#reproduction)
using HDTN 5fce01b7 and ION 235b8020, including the local byte meters,
ION CLA providers and BIBE. Use the lab-only split-port patch in
`scripts/build_relay_pairs.sh` for ION interoperability. It keeps data
and retries on the data port when the sender listens for reports on
a separate port. To test, include `--split-port` with the
[window regression](alma-session-windows.md#reproduction-and-scope).

```bash
set -euo pipefail
umask 077
cd "$C"
export T C RUST_REPO
export O="$T/measurements"
mkdir "$O"
for profile in previous ready; do
    dir="$T/$profile"
    mkdir -p "$dir/rust"
    integ=HEAD
    rust=HEAD
    if [[ "$profile" == previous ]]; then integ=9cae187; rust=ee7238ea; fi
    git archive "$integ" scripts integration | tar xf - -C "$dir"
    git -C bplib archive --prefix=bplib/ "$(git rev-parse "$integ:bplib")" | tar xf - -C "$dir"
    git -C "$RUST_REPO" archive "$rust" | tar xf - -C "$dir/rust"
    bash "$dir/scripts/build_cla_pairs.sh"
done
export BIN="$T/ready/pair-build/cla_pair"
isolated=(unshare --user --map-root-user --fork)
stream=("${isolated[@]}" python3 demo/stream_cla.py "$BIN")
"${stream[@]}" "$O/alma-uncapped-streams.jsonl"
"${stream[@]}" "$O/alma-uncapped-long.jsonl" --seconds 30 --select \
    C-C-stcp-1-16384 Rust-Rust-stcp-1-16384 Rust-Rust-ltp-4-16384
"${stream[@]}" "$O/alma-uncapped-wide.jsonl" --wide --select \
    C-C-v4-1-4096 C-C-v4-1-16384 Rust-Rust-v4-1-4096 Rust-Rust-v4-1-16384 \
    Rust-Rust-tls-1-4096 Rust-Rust-tls-1-16384
"${stream[@]}" "$O/extended.jsonl" --seconds 30 --select \
    Rust-Rust-epp-1-16384 Rust-Rust-ltpepp-4-16384
python3 demo/compare_relays.py --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
    --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer" \
    --port 20500 --out "$T/relays" --resources --uncapped --select \
    udp-HDTN-HDTN stcp-HDTN-HDTN tcp-HDTN-HDTN v4-HDTN-HDTN ltp-HDTN-HDTN \
    tls-HDTN-HDTN ipc-HDTN-HDTN encap-HDTN-HDTN ltpencap-HDTN-HDTN \
    udp-ION-ION stcp-ION-ION tcp-ION-ION epp-ION-ION spp-ION-ION file-ION-ION \
    dgr-ION-ION bibe-ION-ION
cp "$T/relays/results.jsonl" "$O/alma-uncapped-relays.jsonl"
"${isolated[@]}" python3 demo/compare_readiness.py \
    "$T/previous/pair-build/cla_pair" "$BIN" "$O/paired.jsonl"
"${isolated[@]}" --net bash -ec 'ip link set lo up; python3 demo/compare_cla.py "$O/protected.csv" --binary "$BIN"'
python3 demo/report_readiness.py "$O"
```

For offline replay use `python3 demo/report_readiness.py docs/alma-readiness`,
`python3 demo/test_readiness.py`, `python3 demo/test_stream_cla.py` and
`python3 demo/test_compare_cla.py`. The [evidence directory](alma-readiness)
contains raw observations, generated CSVs and the chart. No test keys,
payloads, stores or private paths are required.

New code, results and documentation are available under Apache-2.0.
Third-party components retain their own licenses.
