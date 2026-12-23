# Encrypted LTP over UDP with persistent custody on AlmaLinux

On 23 December 2026 UTC, all 108 scheduled transfers passed on one
AlmaLinux 10.3 guest. The two sizes carried 324,000,000 application
bytes in total. Each size covered all four C and Rust CPU directions
and two receiver controls, with three trials per placement. The
[5 exploratory runs](alma-ltp-secure-pilot.csv) and six short checks
are excluded from those statistics.

## Findings

* At 4 MB on the paired layout, C to Rust delivered 17.24 Mbit/s,
  Rust to C 14.73, C to C 14.08 and Rust to Rust 4.02. The fastest
  standard 4 MB median was 17.62 for C to Rust on split cores.
  Paired placement saved CPU ms/MiB against inherited scheduling in
  all four standard directions at both sizes. Its throughput advantage
  depended on direction. The [clear relay workload](alma-ltp-multicore.md)
  skips this file, protection and durable custody work.
* In the nine standard Rust to Rust trials at each size we counted
  57 checkpoint intervals above 950 ms at 4 MB and 24 at 2 MB.
  Receiver logs recorded the same numbers of would-block events.
  No other group had either symptom. Changing only the Rust receiver's
  custody reply queue from 8 to 256 slots removed both symptoms and all
  extra forward checkpoints in that control. Paired 4 MB goodput rose
  from 4.02 to 14.09 Mbit/s, with combined CPU cost falling from
  204.48 to 164.81 ms/MiB. CPU utilization rose as less time was spent
  waiting. This implicates reply backpressure and one-second retries.
  It does not establish a minimum queue size. The larger buffer costs
  memory and is confined to a separate test binary.
* Two extra checkpoints occurred in the 4 MB C to C group without
  comparable long gaps. All were retained. The shared host can have
  competing workloads. Guest one-minute load immediately before each
  trial ranged from 0.26 to 1.57 at 4 MB and 0.80 to 1.22 at 2 MB.
  This does not measure hypervisor contention. Small differences within
  overlapping ranges need more trials.

## Measurement

One source released prepared records to one sink over IPv4 loopback.
There was no deliberate loss or interruption. The [direct fixture](../scripts/build_ltp_direct.sh)
uses pinned reciprocal endpoints 10 and 50. C runs the native cFS
mission with LTP sync overlap enabled. Rust runs the release software
workers through the mixed file example without the cFE software bus
or a GPU. Only disposable copies get the route and file fixture edits.
All Rust senders use the normal queue build. The runtime revisions
were integration f30d320 with BPNode 228c576, BPLib 1dc6597 and BSL
6dd7aea, plus [Rust 8d56c3e](https://github.com/banderson777/bpsec-bplib-rust/commit/8d56c3ece2a8b2587e3a355146a5622461257490).

Each 8,000-byte data record has a 40-byte application header. A separate
EOF record closes the file. Content uses seed 3245. Each run uses fresh
keys for AES-256-GCM payload protection and HMAC-SHA-512 custody
authentication, fresh persistent SQLite state on XFS and a private IPC
namespace. The LTP segment data cap is 1,024 bytes. Checkpoint, report
and custody retransmission timers are each 1,000 ms. The FIPS kernel
flag was 1 and SELinux was enforcing. The guest account ran in
`unconfined_t`. This test makes no provider certification or dedicated
domain claim.

The interval starts at release and ends at the first observation of
empty source custody after all records including EOF were queued.
Startup, the final sink check and shutdown are excluded. Every row
requires reverse custody traffic, a stable drain after 100 ms, a
complete verified C output or byte equality of every Rust ADU including
EOF, and no delivery error. The C path checks the signed or verified
CCS log as appropriate. The Rust path checks the expected record count
and drained database. See the [driver](../scripts/compare_ltp.py).

Median Mbit/s and range use original file bytes once, times eight,
divided by elapsed seconds and one million. Drain s is the median full
interval. CSV UDP payload rates separately count metered source sends
including headers, controls and repeats. They exclude the reverse
path and link overhead. CPU percentages use process CPU time across
all threads divided by wall time, summed over each cell before division.
100% is one vCPU. The controller is excluded. CPU ms/MiB combines
both endpoints per 1,048,576 delivered bytes. Extra CP counts forward
checkpoints beyond one per record including EOF. Blocked counts receiver
log occurrences of `operation would block`. Both are totals.

CPU columns give sender, receiver and controller. Inherit allows all
four vCPUs. Paired 2,2,0 keeps both endpoints on vCPU 2 and monitoring on
0. Split 2,1,0 uses separate guest cores for the endpoints. The guest
reports sibling pairs 0/1 and 2/3. This does not establish host CPU
placement. The driver checks endpoint masks at readiness. No global
scheduling settings changed.

## 4 MB per transfer

[54 trials in launch order](alma-ltp-secure-main.csv). Endpoint order
varied while each direction repeated its own layout order. After
collection the original reporter rejected sync counts above its old
128-record bound. The corrected reporter checked all saved rows against
500 data records. The preliminary Rust sink existence check still
used record 128 here. Database drain and all 501 byte comparisons
including EOF were already required.

| Sender | Receiver | CPUs | Median Mbit/s | Range | Drain s | Tx CPU % | Rx CPU % | CPU ms/MiB | Extra CP | Blocked |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| c | C | inherit | 14.64 | 13.98–15.50 | 2.186 | 14.6 | 12.0 | 152.31 | 1 | 0 |
| c | C | 2,2,0 | 14.08 | 12.85–14.36 | 2.273 | 13.1 | 9.7 | 139.70 | 1 | 0 |
| c | C | 2,1,0 | 14.86 | 14.12–15.55 | 2.154 | 13.9 | 9.9 | 134.66 | 0 | 0 |
| rust | C | inherit | 15.39 | 15.08–15.76 | 2.079 | 11.3 | 11.9 | 126.59 | 0 | 0 |
| rust | C | 2,2,0 | 14.73 | 14.45–15.50 | 2.173 | 10.3 | 9.4 | 111.12 | 0 | 0 |
| rust | C | 2,1,0 | 14.76 | 14.69–14.90 | 2.168 | 10.8 | 9.8 | 116.72 | 0 | 0 |
| c | Rust CPU | inherit | 16.47 | 16.21–17.05 | 1.943 | 20.6 | 14.2 | 175.92 | 0 | 0 |
| c | Rust CPU | 2,2,0 | 17.24 | 16.98–17.92 | 1.856 | 18.8 | 12.8 | 152.69 | 0 | 0 |
| c | Rust CPU | 2,1,0 | 17.62 | 16.58–18.45 | 1.816 | 19.8 | 13.9 | 161.54 | 0 | 0 |
| rust | Rust CPU | inherit | 4.10 | 3.64–4.96 | 7.796 | 5.8 | 4.9 | 214.74 | 17 | 17 |
| rust | Rust CPU | 2,2,0 | 4.02 | 3.14–4.06 | 7.966 | 4.8 | 4.1 | 204.48 | 19 | 19 |
| rust | Rust CPU | 2,1,0 | 3.51 | 3.04–4.03 | 9.111 | 5.0 | 4.3 | 223.00 | 21 | 21 |
| c | Rust CPU enlarged reply queue | inherit | 17.00 | 16.97–17.18 | 1.883 | 20.7 | 13.9 | 170.27 | 0 | 0 |
| c | Rust CPU enlarged reply queue | 2,2,0 | 17.01 | 15.98–17.81 | 1.882 | 18.4 | 12.6 | 154.00 | 0 | 0 |
| c | Rust CPU enlarged reply queue | 2,1,0 | 17.23 | 17.13–17.57 | 1.857 | 19.5 | 13.5 | 160.14 | 0 | 0 |
| rust | Rust CPU enlarged reply queue | inherit | 15.11 | 14.47–15.57 | 2.118 | 19.4 | 10.0 | 164.43 | 0 | 0 |
| rust | Rust CPU enlarged reply queue | 2,2,0 | 14.09 | 14.01–14.77 | 2.271 | 18.7 | 9.4 | 164.81 | 0 | 0 |
| rust | Rust CPU enlarged reply queue | 2,1,0 | 14.66 | 13.79–15.15 | 2.182 | 18.8 | 9.6 | 164.08 | 0 | 0 |

## 2 MB per transfer

[54 trials in launch order](alma-ltp-secure-balanced.csv). The final
driver rotates the three layouts within every direction and checks
the actual EOF index. This series ran after the 4 MB series, so size
and run time are not independently randomized.

| Sender | Receiver | CPUs | Median Mbit/s | Range | Drain s | Tx CPU % | Rx CPU % | CPU ms/MiB | Extra CP | Blocked |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| c | C | inherit | 15.04 | 14.80–15.49 | 1.064 | 15.6 | 12.7 | 157.40 | 0 | 0 |
| c | C | 2,2,0 | 13.80 | 12.24–13.86 | 1.160 | 13.4 | 9.8 | 146.39 | 0 | 0 |
| c | C | 2,1,0 | 14.52 | 12.39–14.81 | 1.102 | 13.1 | 9.5 | 137.21 | 0 | 0 |
| rust | C | inherit | 14.80 | 14.07–15.75 | 1.081 | 12.3 | 12.4 | 139.79 | 0 | 0 |
| rust | C | 2,2,0 | 14.52 | 13.64–15.20 | 1.102 | 11.1 | 9.9 | 121.94 | 0 | 0 |
| rust | C | 2,1,0 | 15.08 | 12.28–15.81 | 1.061 | 11.3 | 9.9 | 125.00 | 0 | 0 |
| c | Rust CPU | inherit | 16.35 | 14.50–16.70 | 0.979 | 19.9 | 13.5 | 177.40 | 0 | 0 |
| c | Rust CPU | 2,2,0 | 16.99 | 16.96–17.17 | 0.942 | 19.0 | 13.2 | 158.55 | 0 | 0 |
| c | Rust CPU | 2,1,0 | 16.84 | 13.26–17.05 | 0.950 | 18.4 | 13.0 | 169.71 | 0 | 0 |
| rust | Rust CPU | inherit | 5.40 | 4.04–5.44 | 2.963 | 6.8 | 5.3 | 208.12 | 7 | 7 |
| rust | Rust CPU | 2,2,0 | 4.02 | 3.67–5.38 | 3.978 | 5.5 | 4.4 | 196.92 | 8 | 8 |
| rust | Rust CPU | 2,1,0 | 3.89 | 3.22–5.35 | 4.116 | 5.9 | 4.9 | 227.06 | 9 | 9 |
| c | Rust CPU enlarged reply queue | inherit | 16.92 | 14.12–17.21 | 0.946 | 20.8 | 14.2 | 183.67 | 0 | 0 |
| c | Rust CPU enlarged reply queue | 2,2,0 | 16.74 | 16.19–17.31 | 0.956 | 18.9 | 13.3 | 161.07 | 0 | 0 |
| c | Rust CPU enlarged reply queue | 2,1,0 | 17.89 | 17.06–19.10 | 0.894 | 21.0 | 13.9 | 162.51 | 0 | 0 |
| rust | Rust CPU enlarged reply queue | inherit | 15.13 | 13.42–15.59 | 1.058 | 19.7 | 10.6 | 173.10 | 0 | 0 |
| rust | Rust CPU enlarged reply queue | 2,2,0 | 14.51 | 13.34–14.68 | 1.102 | 17.4 | 9.3 | 158.01 | 0 | 0 |
| rust | Rust CPU enlarged reply queue | 2,1,0 | 14.15 | 13.20–15.29 | 1.131 | 18.9 | 10.2 | 172.50 | 0 | 0 |

## Short regression check

[Six 512,000-byte transfers](alma-ltp-secure-short.csv) used 64 data
records to exercise EOF below index 128. Single observations only.

| Sender | Receiver | CPUs | Median Mbit/s | Range | Drain s | Tx CPU % | Rx CPU % | CPU ms/MiB | Extra CP | Blocked |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| c | C | 2,2,0 | 5.93 | 5.93–5.93 | 0.691 | 8.7 | 5.5 | 200.88 | 0 | 0 |
| rust | C | 2,2,0 | 13.35 | 13.35–13.35 | 0.307 | 14.3 | 10.5 | 155.67 | 0 | 0 |
| c | Rust CPU | 2,2,0 | 13.12 | 13.12–13.12 | 0.312 | 18.5 | 12.3 | 196.62 | 0 | 0 |
| rust | Rust CPU | 2,2,0 | 3.22 | 3.22–3.22 | 1.273 | 4.8 | 3.7 | 221.48 | 1 | 1 |
| c | Rust CPU enlarged reply queue | 2,2,0 | 14.04 | 14.04–14.04 | 0.292 | 19.0 | 12.8 | 189.94 | 0 | 0 |
| rust | Rust CPU enlarged reply queue | 2,2,0 | 13.51 | 13.51–13.51 | 0.303 | 18.3 | 10.9 | 181.20 | 0 | 0 |

## Reproduce

Use the [AlmaLinux prerequisites](alma-ltp-mixed.md#reproduce-on-almalinux)
with this integration checkout, the Rust revision above, QCBOR and MLIB
exported, and optional JANSSON_HEADER and JANSSON_LIB as documented.
Check the available CPU indices and loopback ports first. The driver
accepts 1 to 4,095 data records, 1 to 8,152 data bytes per record,
1 to 30 trials and up to eight distinct layouts. Use a fresh directory
per series. New runs use the rotated order at both sizes.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/ltp-sec.XXXXXXXX)
mkdir "$lab/base"
unset METER_LATE_CCS METER_SINK_SYNCS METER_SYNC_TRACE CCS_TRACE BPLIB_ORBIT_PROBE
OUT="$lab/base" LTP_DIRECT=1 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$QCBOR/lib"
for s in balanced short; do
    mkdir "$lab/$s"
    for f in native src rust rust.commit rust-host rust-wide meter.so; do
        ln -s "$lab/base/$f" "$lab/$s/$f"
    done
done
python3 scripts/compare_ltp.py --build "$lab/base" --large --port 23300
python3 scripts/compare_ltp.py --build "$lab/short" --large --port 28500 \
    --trials 1 --records 64 --layouts 2,2,0
python3 scripts/compare_ltp.py --build "$lab/balanced" --large --port 29100 --records 250
python3 scripts/compare_ltp.py --large --csv docs/alma-ltp-secure-main.csv
python3 scripts/compare_ltp.py --large --records 250 --csv docs/alma-ltp-secure-balanced.csv
python3 scripts/test_compare_ltp.py
```
