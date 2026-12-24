# What limits single-hop LTP throughput on AlmaLinux?

24 December 2026 UTC · [Component trials](alma-ltp-isolation.csv) · [Native file completion](alma-ltp-isolation-published.csv) · [Native source drain](alma-ltp-isolation-native.csv)

**Persistent storage dominated this workload.** For 4 MiB in 1,024 small
bundles, moving encrypted custody from in-memory SQLite to XFS added
about 4.7 seconds in both paths. With XFS and custody already enabled,
turning on endpoint encryption added about 0.11 seconds for C and 0.06
seconds for Rust. All 72 component trials and 24 native file transfers
passed. The native applications delivered **7.571 Mbps for C and 9.869
Mbps for Rust** with encrypted persistent custody on XFS.

## What each feature costs

Each row changes one setting. The two rates are medians of three trials
each. Δ is the change in median elapsed time per 4 MiB, including both
endpoints. The last three rows all end at the same fully enabled
configuration. Their costs overlap and cannot be added.

| Change | C Mbps before → after | C Δ ms | Rust Mbps before → after | Rust Δ ms |
| --- | ---: | ---: | ---: | ---: |
| AES alone, RAM | 499.235 → 208.198 | +94.0 | 550.741 → 295.263 | +52.7 |
| Signed custody alone, RAM | 499.235 → 210.004 | +92.6 | 550.741 → 323.254 | +42.9 |
| SQLite in RAM, AES + custody | 133.302 → 84.476 | +145.5 | 209.588 → 128.632 | +100.8 |
| Durable SQLite, AES + custody | 84.476 → 6.600 | +4687.0 | 128.632 → 6.722 | +4731.2 |
| AES with durable custody | 6.741 → 6.600 | +106.9 | 6.810 → 6.722 | +64.7 |
| Signed custody with AES on XFS | 9.515 → 6.600 | +1557.9 | 9.511 → 6.722 | +1463.9 |

With the other features enabled, moving SQLite to disk reduced throughput
by 92.2% for C and 94.8% for Rust. Enabling signed custody reduced it by
30.6% and 29.3%, respectively. The smaller AES differences (2.1% and
1.3%) fall within run-to-run variation. Encryption matters more when
storage is fast, as the first row demonstrates.

The fully enabled C runs took 4.881–5.536 s and Rust took 4.658–5.094 s.
At the median, source and sink storage calls consumed 3.557 and 1.130 s
for C, and 3.600 and 1.132 s for Rust. In comparison, measured source
encryption and destination decryption took 81.2 and 60.0 ms for C, and
27.5 and 37.8 ms for Rust. These are elapsed times around calls, including
any descheduling. Each endpoint's counters are independent. The custody
contrast includes tracking, pinning encrypted bytes for retries, authenticated
return traffic, verification and release. The storage contrast includes
changes in journaling and synchronization.

**How to read the C and Rust labels.** The component experiment uses the
C LTP induct and outduct plus BSL transforms on the C path and Rust LTP
plus software BPSec on the Rust path. Both use the same Rust BP codec,
custody matching, Store, transaction policy and one-record-at-a-time
driver. This holds storage and application behavior constant and explains
why both rates converge near 6.7 Mbps on XFS. Use the separate native
results below to compare whole implementations. No production options
were added to bypass encryption, custody or persistence.

## Native files from source to destination

These tests run the C cFS mission or the Rust CPU host at both ends.
Each sends the same 4 MiB plus 40-byte application headers and EOF.
The C mission overlaps synchronization and aggregates custody replies.
Rust uses its default 64-slot response queue with individual replies.
Both use encrypted data, authenticated custody and SQLite. On tmpfs the
entire runtime including input, database, traces and output is volatile.
That comparison measures the combined effect of moving files off XFS.

**Drain** ends when the source clears custody. **Both** ends at the
later of source drain and the appearance of every expected destination
record at its expected length plus EOF. The controller polls during
transfer and then about every millisecond as needed. Byte comparison is
outside the timer. File visibility does not prove survival of power loss.
This series enables up to eight Rust subscriber deliveries per wake. C
is unchanged. All resource columns cover the interval through source
drain, so they exclude work after that point.

| Stack | Medium | Drain Mbps | Both Mbps | Tx / Rx CPU % | CPU s/MiB | Ready / peak MiB | Useful % | Writes MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | xfs | 7.571 | 7.571 | 14.1 / 13.7 | 0.307 | 42.63 / 47.68 | 91.59 | 104.30 |
| C | tmpfs | 39.352 | 39.352 | 40.4 / 28.9 | 0.147 | 42.55 / 47.72 | 91.70 | 0.00 |
| Rust | xfs | 9.883 | 9.869 | 21.6 / 15.3 | 0.316 | 6.85 / 10.56 | 87.27 | 103.90 |
| Rust | tmpfs | 90.555 | 45.690 | 109.1 / 52.3 | 0.149 | 6.86 / 12.11 | 87.27 | 0.00 |

Rust delivered 30.4% more useful data per second on XFS in this series.
Its tmpfs source cleared custody in 0.371 s, while both conditions required
0.734 s. Using only the first clock would nearly double the reported
application rate. The native C receiver returned 17–19 custody checkpoints
on XFS and 3–4 on tmpfs, versus 1,025 in each Rust transfer. This helps
explain C's higher fraction of useful bytes. Neither receiver reported
would-block events.

The native adjacent-node timing is the interval from sending a data
checkpoint until sending the ACK for its returning report. The medians
of per-trial medians were 3.23 ms for C and 2.46 ms for Rust on XFS,
and 0.221 and 0.134 ms on tmpfs. One C XFS trace in each series had
1,026 checkpoints for 1,025 records. Its throughput remains included.
Phase matching requires unique checkpoints, so the C XFS latency
uses two traces. This round trip differs from the forward admission
time below.

### Original subscriber control

The initial series used the single-delivery Rust subscriber. Destination
bytes were verified after timing. Only source drain was timed, so a dash
is intentional. The second series above also changes the observation
method. Comparing rows across series cannot isolate subscriber speed.

| Stack | Medium | Drain Mbps | Both Mbps | Tx / Rx CPU % | CPU s/MiB | Ready / peak MiB | Useful % | Writes MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | xfs | 7.797 | — | 13.6 / 13.1 | 0.287 | 42.72 / 47.78 | 91.59 | 104.09 |
| C | tmpfs | 39.329 | — | 38.5 / 28.2 | 0.139 | 42.66 / 47.72 | 91.70 | 0.00 |
| Rust | xfs | 10.547 | — | 21.3 / 10.6 | 0.260 | 6.82 / 10.57 | 87.27 | 94.67 |
| Rust | tmpfs | 98.035 | — | 109.2 / 47.8 | 0.135 | 6.83 / 12.10 | 87.27 | 0.00 |

## Matched component measurements

Two processes exchange all-red LTP over IPv4 UDP loopback from
`ipn:10.1` to `ipn:50.1`, with 1,024-byte segment data. Checkpoint,
report and applicable custody timers are one second. Data is preloaded.
Each transfer contains 1,024 × 4,096 useful bytes, counted once.
The clock runs from source processing to the later endpoint finish,
including source release. File input and publication are excluded.

* **AES** enables an AES-256-GCM confidentiality block per bundle.
  Only the source encrypts and only the destination decrypts. There is
  no intermediate node in this test. On a longer route, routers can
  store and forward opaque payloads and handle hop custody independently.
  Do not multiply the encryption cost by the number of links.
* **CT** enables BP custody. The receiver admits each record before
  acknowledging LTP, then sends one authenticated custody signal per
  offer over reverse LTP. Without CT the source releases locally after
  LTP success. Reliable LTP remains enabled throughout.
* **Store** is either `none` (RAM buffers, no SQL), `memory` (SQLite
  in memory) or `xfs` (SQLite WAL with FULL synchronization on both
  nodes). The first two exercise protocol costs without durable custody.
  With CT and SQLite the source arms the offer with its peer and due
  time. The component driver fails the trial if the one-second custody
  deadline expires. It does not model BP retransmission after expiry.
  The native controls use the normal retry logic. No outage was injected.

| Stack | Store | AES | CT | Mbps | Tx / Rx CPU % | CPU ms/MiB | p50 / p95 µs | Useful % | Ready / peak MiB | Writes MiB |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | none | 0 | 0 | 499.235 | 31.1 / 23.6 | 8.99 | 31.2 / 50.5 | 95.20 | 11.48 / 15.64 | 0.00 |
| C | none | 0 | 1 | 210.004 | 40.2 / 38.7 | 31.58 | 31.8 / 51.1 | 89.83 | 11.47 / 18.21 | 0.00 |
| C | none | 1 | 0 | 208.198 | 47.8 / 30.7 | 31.71 | 58.0 / 94.3 | 94.02 | 11.50 / 18.45 | 0.00 |
| C | none | 1 | 1 | 133.302 | 47.5 / 37.9 | 53.92 | 67.6 / 106.3 | 88.76 | 11.47 / 18.57 | 0.00 |
| C | memory | 0 | 0 | 330.713 | 39.5 / 28.4 | 17.22 | 41.9 / 77.1 | 95.20 | 13.51 / 18.46 | 0.00 |
| C | memory | 0 | 1 | 119.306 | 54.4 / 31.8 | 60.57 | 60.4 / 100.7 | 89.83 | 13.57 / 21.06 | 0.00 |
| C | memory | 1 | 0 | 157.726 | 49.8 / 31.8 | 43.42 | 77.3 / 129.2 | 94.02 | 13.56 / 21.40 | 0.00 |
| C | memory | 1 | 1 | 84.476 | 56.9 / 31.6 | 87.84 | 100.8 / 152.9 | 88.76 | 13.57 / 21.62 | 0.00 |
| C | xfs | 0 | 0 | 9.917 | 5.6 / 3.4 | 75.74 | 1060.6 / 1416.5 | 95.20 | 13.53 / 15.74 | 83.83 |
| C | xfs | 0 | 1 | 6.741 | 8.5 / 4.4 | 154.16 | 1084.7 / 1620.5 | 89.83 | 13.53 / 19.75 | 120.59 |
| C | xfs | 1 | 0 | 9.515 | 7.8 / 4.9 | 111.73 | 1139.2 / 1518.3 | 94.02 | 13.53 / 18.44 | 83.83 |
| C | xfs | 1 | 1 | 6.600 | 10.0 / 5.0 | 191.16 | 1155.6 / 1582.1 | 88.76 | 13.54 / 20.19 | 141.02 |
| Rust | none | 0 | 0 | 550.741 | 26.3 / 27.0 | 8.03 | 27.2 / 40.7 | 95.20 | 11.26 / 15.11 | 0.00 |
| Rust | none | 0 | 1 | 323.254 | 37.7 / 38.5 | 19.65 | 19.9 / 38.5 | 89.83 | 11.19 / 18.13 | 0.00 |
| Rust | none | 1 | 0 | 295.263 | 27.9 / 46.3 | 20.99 | 54.5 / 75.7 | 94.02 | 11.27 / 18.22 | 0.00 |
| Rust | none | 1 | 1 | 209.588 | 33.4 / 46.2 | 31.87 | 55.5 / 90.4 | 88.76 | 11.26 / 18.61 | 0.00 |
| Rust | memory | 0 | 0 | 375.548 | 36.3 / 29.9 | 14.72 | 36.1 / 61.2 | 95.20 | 13.26 / 18.22 | 0.00 |
| Rust | memory | 0 | 1 | 167.044 | 53.3 / 29.3 | 41.45 | 43.3 / 77.8 | 89.83 | 13.26 / 21.26 | 0.00 |
| Rust | memory | 1 | 0 | 228.445 | 34.5 / 44.0 | 28.76 | 65.1 / 97.3 | 94.02 | 13.27 / 21.22 | 0.00 |
| Rust | memory | 1 | 1 | 128.632 | 50.1 / 35.8 | 56.10 | 74.4 / 124.9 | 88.76 | 13.26 / 21.52 | 0.00 |
| Rust | xfs | 0 | 0 | 9.697 | 5.3 / 3.4 | 74.45 | 1095.1 / 1443.7 | 95.20 | 13.32 / 15.54 | 83.83 |
| Rust | xfs | 0 | 1 | 6.810 | 8.1 / 3.8 | 149.34 | 1110.0 / 1546.8 | 89.83 | 13.35 / 18.34 | 120.59 |
| Rust | xfs | 1 | 0 | 9.511 | 6.0 / 4.6 | 95.04 | 1110.6 / 1528.2 | 94.02 | 13.29 / 18.30 | 83.83 |
| Rust | xfs | 1 | 1 | 6.722 | 8.5 / 4.3 | 150.33 | 1114.9 / 1571.4 | 88.76 | 13.32 / 18.72 | 141.02 |

### Metric definitions and verification

1. **CPU** uses process CPU time divided by elapsed wall time at each
   end. One busy core is 100%. CPU per useful MiB sums both processes.
   Native tables use seconds and component tables use milliseconds.
2. **Adjacent latency** in the component table starts immediately before
   the forward LTP send and ends after receiver validation and admission.
   It includes decryption and sink storage, excludes source preparation
   and the reply, and uses the shared monotonic clock. The columns give
   medians of trial p50 and nearest-rank p95 values.
3. **Bandwidth efficiency** divides useful bytes by both directions of
   successful UDP payload bytes, including BP, LTP, security and control
   traffic. IP, UDP headers and link framing are excluded. LTP/UDP is
   the only CLA here. The component test counted 6 forward and 1 reverse
   datagrams per record without CT, and 7 and 3 with CT. Native duplex
   metering includes reports sent from the destination induct. A pilot
   exposed missing reports in the original sender meter. Both final
   native series use the corrected meter.
4. **Memory** is proportional set size from Linux smaps, summed at
   readiness and shown at the highest sum of endpoint sample maxima.
   Maxima need not coincide and sampling can miss spikes. The component
   probes preload a 4 MiB fixture per endpoint and sample about every
   10 ms. Use native values for application sizing.
5. **Bottlenecks** are assessed using contrasts above, per-endpoint
   BCB, custody and store timers, and process write accounting. Writes
   are Linux write_bytes through timing completion, excluding later
   cleanup. They do not measure flash wear. Near-zero tmpfs writes
   still require memory bandwidth. Start optimization with source
   commit frequency and verify durable admission before positive
   custody responses. On fast storage also check subscriber backlog.
6. **Security** checks include payload and metadata comparison, CRC32C,
   and, where enabled, authenticated decryption and full-scope HMAC-SHA512
   integrity on custody signals from `ipn:50.0` to `ipn:10.0`. The
   source checks identities, lifetime, sequence and matching acceptance
   before release. After timing, component probes flip a byte in the
   last protected data bundle and last protected reply where applicable
   and require rejection. Expected BSL errors can appear here. XFS
   databases are reopened and checked for zero pending at source and
   1,024 at destination. Native trials verify delivered data and drain.
   The guest had FIPS mode enabled and SELinux enforcing. The account
   ran in `unconfined_t`. These runs do not establish provider
   certification, confined-domain behavior or crash recovery.
7. **Deployment** requires budgeting storage latency, memory, CPU and
   reverse-link capacity together. For small satellites and lunar
   vehicles, check sync latency, flash endurance and peak memory against
   the actual board. For lunar bases and ground stations, budget storage
   during contact gaps and size the return channel for custody traffic.
   For cloud and mission operations deployments, repeat on the target
   volume under concurrent load and include time to file publication.
   The measured C mission install subset plus security library occupied
   1,589,248 allocated bytes and the Rust host 4,681,728 bytes. These
   exclude shared dependencies, databases and test data. C requires
   cFS, BSL and QCBOR. Both builds use OpenSSL and SQLite. Power,
   thermal limits, radio delays and physical link capacity were outside
   this test.

## Reproduce on AlmaLinux

The shared AlmaLinux 10.3 VM had four vCPUs, inherited affinity, XFS
under /var/tmp and tmpfs at /dev/shm. One-minute guest load at trial
start ranged from 0.21 to 1.03 for components and 0.50 to 1.20 for native
transfers. Host contention remains possible. Three rounds with varied
order per configuration give descriptive medians. Small differences
need more repetitions on a reserved host.

Use this integration checkout with recursive submodules (baseline
`7f1bb01`) and [Rust b3a81b2](https://github.com/banderson777/bpsec-bplib-rust/commit/b3a81b2acfaaf76ec0d397c39d9ebf4e3a30b67a).
Follow the [AlmaLinux dependency setup](alma-ltp-mixed.md#reproduce-on-almalinux)
with this Rust revision. Set QCBOR and MLIB to absolute paths and provide
JANSSON_HEADER and JANSSON_LIB for a private installation. Use an isolated
test account with user and IPC namespaces, executable tmpfs and free
loopback ports in 24000–24240 and 26000–26288. Start from a clean shell
with no benchmark overrides. Use fresh directories for each series.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/ltpiso.XXXXXXXX)
mkdir "$lab/base" "$lab/publish"
export OUT="$lab/base"
LTP_DIRECT=1 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT:$OUT/native/integration:$OUT/src/BSL/build/default/src:$QCBOR/lib"
bash scripts/build_ltp_cost.sh
python3 scripts/ltp_file_controls.py "$OUT"
python3 scripts/compare_ltp_cost.py "$OUT"
export OUT="$lab/publish"
LTP_DIRECT=1 LTP_OVERLAP_SYNC=1 LTP_FIVE_DELIVERY=8 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT:$OUT/native/integration:$OUT/src/BSL/build/default/src:$QCBOR/lib"
python3 scripts/ltp_file_controls.py "$OUT"
mkdir "$lab/report"
cp "$lab/base/isolation.csv" "$lab/report/alma-ltp-isolation.csv"
cp "$lab/base/native-controls.csv" "$lab/report/alma-ltp-isolation-native.csv"
cp "$lab/publish/native-controls.csv" "$lab/report/alma-ltp-isolation-published.csv"
PYTHONPATH=scripts python3 -c 'import sys, pathlib, report_ltp_cost as r
r.report(pathlib.Path(sys.argv[1]))' "$lab/report"
```

To regenerate the checked-in tables without running the VM, run
`python3 scripts/report_ltp_cost.py` and `python3 scripts/test_compare_ltp.py`
from the integration root. See the [five-node comparison](alma-ltp-aggregation.md)
for the distinct end-to-end workload and the earlier 601.72 Mbps burst.
