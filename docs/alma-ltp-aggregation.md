# Signed custody aggregation on encrypted LTP links

24 December 2026 UTC · AlmaLinux 10.3 · [Five-node results](alma-ltp-aggregation.csv) · [One-hop control](alma-ltp-aggregation-direct.csv) · [Prior-build controls](alma-ltp-aggregation-control.csv)

**Rust delivered 6.071 Mbit/s end to end and used 0.623 CPU seconds
per useful MiB.** C delivered 5.845 Mbit/s at 0.725 CPU seconds per MiB.
In these three rounds Rust moved 3.9% more application data per second
and used 14.1% less CPU per MiB. Recovery took 3.920 s for Rust and
8.365 s for C. All twelve trials passed byte comparison and custody drain.
The [Rust revision](https://github.com/banderson777/bpsec-bplib-rust/commit/b3a81b2acfaaf76ec0d397c39d9ebf4e3a30b67a)
was tested with a maximum of eight responses per signed bundle and a
25 ms collection window. **Individual responses remain the default.**

## What the throughput numbers measure

| Rust path | Security and persistence | Sample | Mbit/s |
| --- | --- | --- | ---: |
| [Earlier paired relay test](alma-ltp-multicore.md) | Payload CRC, no BPSec or BP custody | 16 × 4 KiB per timed burst, two relays sharing a vCPU | 601.72 |
| New one-hop file control | AES-256-GCM, signed custody and SQLite | 4 MiB, ipn:10 → 50 | 10.884 |
| New five-node file run | Same, three additional custodial relays | 4 MiB, ipn:10 → 20 → 30 → 40 → 50 | 6.071 |

The 601.72 result describes a short loopback relay burst. The earlier
[5.565 Mbit/s](alma-ltp-cost.md) and current 6.071 results both describe
whole-file delivery across four contacts. The file is counted once.
For this release the median completion times were 3.083 s direct and
5.527 s across four contacts. Divide 4,194,304 × 8 by those times and
by one million. Transport capacity, socket bytes and useful application
throughput answer different questions.

Three fresh direct trials used the same Rust executable, 1,024 records
of 4,096 bytes, 1,024-byte maximum LTP segment, file subscriber, timers,
queue and aggregation settings as the five-node series. Only source and
destination ran. They authenticated each other directly. Median direct
first delivery was 47.0 ms, observed custody drain 3.084 s, CPU 27.4%
of one vCPU and 0.208 CPU s/MiB. Aggregate idle and highest sampled peak
PSS were 6.82 and 10.77 MiB. The four-hop run delivered 55.8% of the
direct rate. Hops pipeline, so dividing a one-hop rate by four would
give the wrong result. The direct control changes process count and
routing too. It cannot isolate encryption from synchronization, custody
processing or application overhead.

## Full five-node comparison

| Contact | Build | Mbit/s | Range | First ms | Complete s | Drain s | Drain Mbit/s | Recovery s | CPU % | CPU s/MiB | PSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 5.845 | 5.696–5.879 | 111.4 | 5.741 | 5.793 | 5.792 | — | 50.5 | 0.725 | 104.67 / 119.51 |
| live | Rust | 6.071 | 6.059–6.431 | 63.2 | 5.527 | 5.584 | 6.009 | — | 47.8 | 0.623 | 12.38 / 21.72 |
| gap | C | 1.789 | 1.784–1.844 | 137.9 | 18.761 | 18.813 | 1.784 | 8.365 | 23.9 | 1.121 | 104.68 / 116.04 |
| gap | Rust | 2.387 | 2.359–2.393 | 78.5 | 14.057 | 14.077 | 2.384 | 3.920 | 21.1 | 0.739 | 12.36 / 24.92 |

| Build | Runs | Pre-restore CPU s | Recovery CPU s | Recovery CPU % | Recovery s | Total CPU s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | 3 | 2.064 | 2.421 | 28.9 | 8.365 | 4.485 |
| Rust | 3 | 1.547 | 1.408 | 36.4 | 3.920 | 2.955 |

Results are medians across three alternating rounds for each case,
except the rate range and highest sampled peak memory. Goodput starts
at source release and ends at authenticated EOF plus every file at its
expected length. First measures record zero. Drain extends through empty
custody stores. Six additional seconds of stable drain are verified
outside timing. The controller checks all bytes and rejects duplicates.
Recovery begins when the missing neighbor is relaunched. CPU includes
the five processes and replacement generations through completion,
excluding the controller. 100% is one busy vCPU. PSS is total proportional
resident memory at readiness and peak sampled approximately every 50 ms.
Short spikes and kernel socket buffers need separate headroom.

### How much did collecting replies change?

| Live control | Trials | Mbit/s | CPU s/file | CPU % | Ready / max PSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| C, unchanged | 4 | 5.773 | 2.814 | 49.6 | 104.70 / 119.71 |
| Prior Rust e0bb463 | 4 | 5.915 | 3.192 | 56.2 | 12.35 / 21.24 |
| [Current Rust, one response](alma-ltp-aggregation-single.csv) | 2 | 5.807 | 3.391 | 58.6 | 12.35 / 21.48 |
| [Current Rust, up to eight](alma-ltp-aggregation-group.csv) | 2 | 6.155 | 2.856 | 52.4 | 12.38 / 21.86 |

Two controls per implementation preceded the main series and two
followed it, in C, Rust, Rust, C then Rust, C, C, Rust order. Against
prior Rust the main series used 21.9% less CPU per file at 2.6% higher
goodput. The later same-binary comparison used one, eight, eight, one
in that order, with zero or 25 ms wait respectively. Grouping saved
**15.8% CPU per file and raised goodput 6.0%** in those controls.
The new single-response results were slower than the old controls.
They include moving signing to the reply worker as well as SQL changes.
The isolated query timings below cannot establish a file-level gain
from SQL alone.

The shared development host was active. One-minute guest load ranged
from 0.69 to 1.43 at the start of main trials and 1.72 to 1.90 for
the later same-binary controls. These values miss host contention,
CPU frequency and storage queues. No host CPU reservation or tuning was
applied. Compare the observed ranges and rerun before sizing a mission.

## Response handling and storage

Use the [Rust configuration guide](https://github.com/banderson777/bpsec-bplib-rust/blob/b3a81b2acfaaf76ec0d397c39d9ebf4e3a30b67a/docs/ltp-custody.md)
for deployment. The protected LTP destination and relays queue locally
generated acceptance records only after durable admission. The return
worker signs a single CCS with full BIB scope for compatible entries.
A count of 1 through 32 and a 0 through 100 ms wait bound collection
independently of the 64 waiting slots. The oldest enqueue time sets
the deadline. A wait of zero takes only immediately available records.
A slow reverse contact can add service time beyond that deadline.

For sparse or reordered arrivals, the encoder sorts and deduplicates
sequence numbers, preserves holes, takes the oldest creation time
and checks the exact authority including destination service for a zero
sequence identifier. Incompatible entries take separate signed sessions.
An interrupted worker can lose in-memory replies. Unconfirmed offers
remain pending and retries regenerate responses. The receiver still
checks authentication, identity, scope, lifetime and prior transmission
before a durable release. Raw LTP reports cannot release BP custody.

SQLite previously ordered full frame BLOBs when selecting a peer's
offers. Both first-match and grouped release now select integer row IDs
and fetch bodies as needed in the same statement snapshot. Ordering,
peer filters, ID and digest checks, transaction boundaries and the
WAL/FULL policy are unchanged. No database migration is needed.

### Isolated SQLite reads

[Query control](alma-ltp-aggregation-sql.csv) used the same bundled
SQLite build, 2 KiB pages, a 64-page cache, descending IDs in arrival
order, 4,300-byte frames and one peer. The first-match and 32-result
tests stop early, or exhaust the available rows. The driver verifies
the selected IDs and alternates order over six rounds. Medians below
exclude statement preparation and request cache shrink before execution.
Read calls are Linux process syscr deltas, including the counter probe.
These are logical calls with a warm OS cache.

| Offers | Stop after | Old / new read calls | Old / new µs |
| ---: | ---: | ---: | ---: |
| 8 | 1 | 4 / 4 | 14.4 / 15.4 |
| 8 | 32 | 4 / 4 | 13.4 / 15.8 |
| 128 | 1 | 294 / 15 | 374.4 / 42.6 |
| 128 | 32 | 357 / 81 | 379.6 / 71.6 |
| 1,024 | 1 | 2,283 / 60 | 3,233.6 / 264.3 |
| 1,024 | 32 | 2,349 / 126 | 3,013.5 / 294.2 |

At eight pending offers the new query incurred a small time penalty.
At 1,024 it avoided 97.4% of read calls to find the first match.
A long scan for a late match still requires examining candidate bodies.

## Adjacent-node latency and bandwidth efficiency

[First traces](alma-ltp-aggregation-hops.csv) and
[repeat traces](alma-ltp-aggregation-hops-repeat.csv) are separate
live transfers with the Linux benchmark meter. Each forward latency
starts at the first outgoing LTP data send and ends at the adjacent
node's first report send, matched by engine and session. The stamp is
at syscall entry for successful sends. It includes scheduling,
reassembly and processing before the report. Rust waits for durable
admission. C and Rust can report at different stages. These timings
exclude return flight, subsequent signed custody processing and final
file publication.

| Hop | C p50 / p95 ms | Rust p50 / p95 ms | C useful % | Rust useful % | C / Rust reverse sessions |
| --- | ---: | ---: | ---: | ---: | ---: |
| 10 → 20 | 0.090 / 0.166 | 2.349 / 4.939 | 91.61 | 91.52 | 14 / 138 |
| 20 → 30 | 0.084 / 0.209 | 2.065 / 3.850 | 91.61 | 91.30 | 14 / 181 |
| 30 → 40 | 0.079 / 3.104 | 2.131 / 4.015 | 52.94 | 91.28 | 80 / 180 |
| 40 → 50 | 3.644 / 8.429 | 2.411 / 4.593 | 91.52 | 91.21 | 24 / 195 |

Useful fraction is 4 MiB per hop divided by all socket bytes for both
directions including data, EOF, security, reports, ACKs, repeated
sessions and signed responses. On all four contacts together, divide
four times the file size by all submitted bytes. To budget total network
traffic per delivered file, use the total byte column directly. Socket
counts exclude IP, transport headers below sockets, link framing,
coding and physical retries.

| Trace | Forward sessions | Reverse sessions | Total bytes | Useful byte-hops |
| --- | ---: | ---: | ---: | ---: |
| C | 4,845 | 132 | 21,662,798 | 77.45% |
| C repeat | 4,153 | 88 | 18,562,379 | 90.38% |
| Prior Rust | 4,100 | 4,100 | 19,226,833 | 87.26% |
| Current Rust, individual | 4,100 | 4,100 | 19,226,773 | 87.26% |
| Current Rust, grouped | 4,100 | 694 | 18,369,679 | 91.33% |
| Current Rust, grouped repeat | 4,100 | 705 | 18,372,436 | 91.32% |

Grouping reduced Rust reverse sessions by 83.1% and submitted bytes
by 4.5% relative to individual replies in the first trace. C sent
1,770 forward sessions at ipn:30 → 40 against 1,025 required in the
first trace and 1,065 in the repeat. Both completed and drained. The
meter records no BP payload or identity and cannot determine the reason
for individual repeated sessions. The C bandwidth result is sensitive
to that variation. Neither trace was included in the main timings.

### Storage and scheduling

[First transfer counters](alma-ltp-aggregation-io.csv) and
[repeat counters](alma-ltp-aggregation-io-repeat.csv) are release-to-
completion deltas from procfs. Prior Rust is labeled prev, individual
is single and grouped is Rust.

| First trace | Read / written MiB | Read / write calls | Storage writes MiB | Voluntary / involuntary switches |
| --- | ---: | ---: | ---: | ---: |
| C | 116.37 / 344.03 | 33,921 / 198,536 | 383.51 | 91,790 / 7,517 |
| Prior Rust | 359.48 / 242.38 | 181,051 / 274,874 | 299.12 | 106,222 / 6,427 |
| Rust individual | 376.79 / 244.53 | 189,915 / 276,907 | 302.46 | 109,541 / 6,362 |
| Rust grouped | 318.60 / 208.12 | 160,154 / 227,416 | 260.33 | 85,441 / 4,268 |

Read and written volumes use rchar and wchar, storage writes use
write_bytes and context switches sum live threads. Kernel read_bytes
was zero in these first transfers. The probe adds its own writes.
Rust continued to make many small reads, even with fewer releases.
Grouping reduced accounted storage writes by 13.9% compared with
individual replies. The gap between application volume and storage
traffic makes device write endurance and sync latency important to test.
Procfs cannot measure physical flash wear.

## Per-CLA controls

[All 75 adapter cases](alma-ltp-aggregation-pairs.csv) passed. Each
row is a two-endpoint loopback control using the same CLA for data
and custody. C and Rust identify transport adapters. The two threads
share a process and use independent Rust BP, crypto and SQLite stores.
Each of 16 distinct 4 KiB payloads has its own signed acceptance here.
Only the native LTP file comparison exercises reply aggregation.
TCPCLv4 is v4, direct BP over EPP is epp and LTP over EPP is ltpepp.
Authenticated TLS is supported only by the Rust adapter in this fixture.

| Pair | CLA | Useful % | p50 µs | p95 µs | Mbit/s | CPU % | RSS MiB | HWM MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C → C | udp | 93.69 | 1161.23 | 1890.33 | 5.14 | 22.21 | 6.47 | 11.46 |
| C → C | stcp | 93.52 | 1211.94 | 2142.92 | 5.57 | 22.09 | 6.42 | 11.37 |
| C → C | v4 | 86.24 | 1527.72 | 3673.57 | 5.36 | 24.13 | 6.43 | 11.38 |
| C → C | epp | 93.56 | 1186.70 | 2339.63 | 5.57 | 24.00 | 6.58 | 11.51 |
| C → C | ltp | 90.22 | 1373.36 | 2967.55 | 5.35 | 24.59 | 6.59 | 11.52 |
| C → C | ltpepp | 89.94 | 1252.31 | 1604.86 | 5.65 | 26.43 | 6.79 | 11.66 |
| C → Rust | udp | 93.69 | 1231.10 | 2841.16 | 5.38 | 21.43 | 6.45 | 11.43 |
| C → Rust | stcp | 93.52 | 1172.30 | 2426.40 | 5.88 | 22.75 | 6.47 | 11.45 |
| C → Rust | v4 | 86.24 | 1404.41 | 2098.99 | 5.66 | 24.20 | 6.46 | 11.39 |
| C → Rust | epp | 93.56 | 1177.53 | 2191.13 | 5.66 | 25.66 | 6.46 | 11.42 |
| C → Rust | ltp | 90.22 | 1299.87 | 1527.70 | 5.51 | 25.27 | 6.57 | 11.54 |
| C → Rust | ltpepp | 89.94 | 1241.97 | 1900.47 | 5.02 | 23.84 | 6.57 | 11.54 |
| Rust → C | udp | 93.69 | 1180.54 | 2668.22 | 5.63 | 22.46 | 6.49 | 11.42 |
| Rust → C | stcp | 93.52 | 1148.02 | 2467.57 | 5.65 | 22.47 | 6.47 | 11.41 |
| Rust → C | v4 | 86.24 | 1516.11 | 2560.48 | 4.59 | 21.22 | 6.46 | 11.41 |
| Rust → C | epp | 93.56 | 1245.15 | 2742.50 | 5.47 | 24.45 | 6.50 | 11.50 |
| Rust → C | ltp | 90.23 | 1274.23 | 1948.50 | 5.65 | 26.21 | 6.61 | 11.52 |
| Rust → C | ltpepp | 89.95 | 1230.97 | 1923.82 | 5.80 | 26.59 | 6.56 | 11.50 |
| Rust → Rust | udp | 93.69 | 1130.15 | 3376.23 | 5.46 | 20.91 | 6.46 | 11.47 |
| Rust → Rust | stcp | 93.52 | 1177.34 | 1459.43 | 5.68 | 22.44 | 6.45 | 11.43 |
| Rust → Rust | v4 | 86.24 | 1503.41 | 2082.52 | 5.12 | 23.18 | 6.47 | 11.41 |
| Rust → Rust | epp | 93.56 | 1219.33 | 2489.14 | 5.43 | 25.13 | 6.47 | 11.43 |
| Rust → Rust | ltp | 90.22 | 1324.49 | 2441.48 | 5.17 | 26.63 | 6.53 | 11.58 |
| Rust → Rust | ltpepp | 89.94 | 1293.15 | 2176.35 | 5.46 | 24.13 | 6.47 | 11.48 |
| Rust → Rust | tls | 66.01 | 1572.13 | 2856.09 | 5.99 | 15.87 | 13.33 | 13.75 |

Useful % counts 65,536 application bytes against successful socket
writes both ways including session setup. Short tests charge a large
fraction to TLS handshakes. CPU and goodput exclude setup. Latency
runs from protected send through verified durable acceptance, a different
endpoint from the LTP report probe. Figures are medians of three runs
including per-run p50 and nearest-rank p95 (the maximum of 16). CPU
covers the whole process. RSS at readiness and highest lifetime HWM
across runs include both endpoints. These figures are separate from
five-process PSS.

## Security and restart verification

* Both implementations used fresh endpoint AES-256-GCM keys,
  independent HMAC-SHA-512 BIB keys per adjacent pair, persistent
  custody and one-second custody retry, checkpoint and report timers.
  The gap stopped node 4 after the first record drained. After at
  least four committed IDs at node 3, the controller restarted node 3
  on its stores, verified those IDs through the outage, checked no
  second record arrived early and relaunched node 4 after at least 10 s.
* C retained 21, 11 and 19 IDs and Rust retained 9, 8 and 4.
  Rust logged 97, 96 and 96 refused connections while offline.
  At Rust EOF 72, 64 and 72 outputs remained in the gap runs.
  The clock continued through their completion. No main trial logged
  a database lock or would-block event. All 30 Rust receiver starts
  verified the queue and aggregation settings.
* The separate wrong-neighbor run delivered nine records but retained
  all nine offers at relay 20 across retry. Tests exercised wrong keys,
  wrong peers, sparse ranges, duplicate and maximal sequence numbers,
  different endpoint services, refusals, saturation, elapsed deadlines
  and release order after retiring large frames. The adapter controls
  verified plaintext and metadata, full-scope custody authentication,
  release and durable store contents on reopen.
* AlmaLinux release tests passed 68 library and 26 host cases. The
  supervisor ran the ignored file fixture explicitly. Ubuntu passed 77
  default plus EPP/LTP library, 84 host, 28 host custody, 8 custody and
  12 memory cases. The software host passed LTP alone (19), EPP alone
  (22), both (26) and LTP with handoff batching (19). Clippy passed
  with warnings denied. SQLite 3.54.1 recovered the 3.46.0 fixtures.
  Other ignored scenarios were outside this series.
* Kernel FIPS flag 1 and SELinux Enforcing were verified. The guest
  session ran in unconfined_t. This does not qualify the dedicated
  BPNode domain, cryptographic provider, hostile links or power cuts.
  The relay path assumes a trusted managed link.

## Deployment implications

The C cpu1 install files plus the integration security library occupied
1,589,248 allocated bytes (1,530,471 logical). The Rust lab executable
occupied 4,681,728 allocated bytes (4,680,528 logical), up from 4,632,576
allocated. These are partial artifacts using stat blocks × 512. Size
external libraries, cFS modules, queues, WAL and logs separately.
Rust includes its test harness and bundled SQLite. Both profiles
require their crypto dependencies. See the [platform checklist](alma-ltp-cost.md#deployment-decisions-to-track-for-each-build).

* **Small satellites** can cap both waiting slots and batch count.
  Allow for a group outside the queue, signing memory and 4 KiB of
  aggregation scratch reservation. Verify per-node peak RAM, energy
  per delivered MiB, storage wear and watchdog margin on hardware.
* **Lunar vehicles and Moonbase** need propagation-aware timers.
  Include collection time, both directions of propagation, storage
  and link queues in the retry budget. Test intermittent contacts,
  asymmetric capacity and persistent backlog before reducing reserves.
  One-second timers are specific to this loopback experiment.
* **Ground stations** should compare contact duration and reverse
  channel occupancy with the wait and actual flight link overhead.
  **Cloud** deployments should track CPU throttling, IOPS, sync tail
  latency, contention and egress cost. **Mission Operations Centers**
  should exercise simultaneous transfers, durable failover, priority
  delivery and key rotation. These platform tests, actual energy,
  thermal limits and RF throughput were not measured here.

## Reproduce

Use the [AlmaLinux prerequisites](alma-ltp-mixed.md#reproduce-on-almalinux).
The VM had four vCPUs, inherited placement, XFS under /var/tmp,
AlmaLinux 10.3 and rustc 1.100.1. Integration base 1fd9c7b used BPNode
228c576, BPLib 1dc6597, BSL 6dd7aea and cFS bundle 38dc973. Use the
revision containing this report for the new drivers and Rust b3a81b2
for the updated code. The benchmark reused the same C mission and
rebuilt the Rust host with the changed sources in a disposable export.
C ran in native cFS with LTP sync overlap. Rust ran outside the cFE
Software Bus with the CPU software provider and eight deliveries per wake.

Start at the integration root with QCBOR, MLIB and any required
JANSSON_HEADER and JANSSON_LIB set. Use available loopback ports,
procfs access and private user and IPC namespaces.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/ltpagg.XXXXXXXX)
mkdir "$lab/updated"
OUT="$lab/updated" LTP_FIVE=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$lab/updated/src/BSL/build/default/src:$QCBOR/lib"
python3 scripts/compare_ltp_five.py --build "$lab/updated" --port 26500 --check-peer --replies 8,25
python3 scripts/compare_ltp_five.py --build "$lab/updated" --port 26000 --records 1024 --trials 3 --replies 8,25
python3 scripts/compare_ltp_five.py --build "$lab/updated" --port 29000 --records 1024 --trials 3 --rust-direct --replies 8,25
```

For prior-build controls build Rust e0bb463 separately with the same C
configuration. Follow the order above with the corresponding BSL path.
Use `--index 0` for C and `--index 1` for Rust under the namespace wrapper
below. Omit `--replies` for that earlier build. For the same-binary controls
run the following after the main series and prior controls. Direct trials
followed these controls in this experiment.

```bash
for name in single group; do
    mkdir "$lab/$name"
    for f in native src rust rust.commit rust-host five.enabled; do
        ln -s "$lab/updated/$f" "$lab/$name/$f"
    done
done
port=28400
for spec in single:1,0 group:8,25 group:8,25 single:1,0; do
    unshare --user --map-current-user --ipc -- python3 scripts/compare_ltp_five.py \
        --build "$lab/${spec%:*}" --port "$port" --records 1024 --index 1 --replies "${spec#*:}"
    port=$((port+40))
done
```

The Linux meter intercepts benchmark socket writes in separate runs
only. Use the following for grouped Rust. Repeat with C using `--arm C`
and no reply override, with current Rust using `--replies 1,0` and with
prior Rust using the base directory and no override. Choose separate
labels, ports and output paths. Concatenate the CSVs with a single header
in C, prev, single, Rust order. Repeat C and grouped Rust separately.

```bash
export PYTHONPATH="$PWD/scripts${PYTHONPATH:+:$PYTHONPATH}"
cc -O2 -Wall -Wextra -Werror -shared -fPIC scripts/cla_meter.c -o "$lab/meter.so"
unshare --user --map-current-user --ipc -- python3 demo/profile_cla.py "$lab/Rust.csv" \
    --meter "$lab/meter.so" --build "$lab/updated" --arm Rust --label Rust --port 31120 --replies 8,25
mkdir "$lab/probes"
cp -r scripts demo integration bplib "$lab/probes/"
cp -r "$lab/updated/rust" "$lab/probes/rust"
cp scripts/measure_offer_reads.rs "$lab/probes/rust/examples/"
(cd "$lab/probes/rust" && cargo run --locked --release --no-default-features --features software,ltp --example measure_offer_reads) > "$lab/sql.csv"
bash "$lab/probes/scripts/build_cla_pairs.sh"
python3 demo/profile_cla.py "$lab/pairs.csv" --meter "$lab/meter.so" --binary "$lab/probes/pair-build/cla_pair"
python3 scripts/compare_ltp_five.py --csv docs/alma-ltp-aggregation.csv
python3 scripts/compare_ltp_five.py --rust-direct --csv docs/alma-ltp-aggregation-direct.csv
python3 demo/profile_cla.py docs/alma-ltp-aggregation-pairs.csv
python3 scripts/test_compare_ltp.py
```

Keep keys and stores private. Remove disposable exports after checking results.
