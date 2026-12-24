# Five-node encrypted LTP over UDP with 64 Rust reply slots

24 December 2026 UTC · [12 measured transfers](alma-ltp-five.csv) · [12 earlier timing checks](alma-ltp-five-eof.csv)

**All 12 measured transfers passed with persistent custody and one-second
timers.** Across the four uninterrupted LTP/UDP hops, C delivered
5.429 Mbit/s and Rust 2.923 Mbit/s at the median. C sustained about
1.86 times the Rust rate. Rust delivered the first record sooner at
the median and used about 81% less aggregate peak proportional memory
on the live route. C used less CPU time per delivered MiB.

After a ten-second contact interruption, median recovery to complete
output was 7.869 seconds for C and 7.957 for Rust. The goodput ranges
overlap. A difference of 88 ms in three trials per build provides
little evidence of a recovery advantage on this shared machine.
All retained IDs survived the restart. C retained 30, 20 and 16
records at the three snapshots and Rust retained 4, 5 and 4. The
snapshot is taken after the backlog threshold is reached. Its size
depends on progress while stopping the relay.

## Measurements

| Contact | Build | Mbit/s | Range | First ms | Complete s | Drain s | Drain Mbit/s | Recovery s | CPU % | CPU s/MiB | PSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 5.429 | 4.719–5.925 | 120.4 | 6.181 | 6.182 | 5.428 | — | 54.9 | 0.848 | 104.67 / 119.47 |
| live | Rust | 2.923 | 1.983–3.048 | 64.4 | 11.481 | 11.485 | 2.922 | — | 49.9 | 1.432 | 12.84 / 22.45 |
| gap | C | 1.844 | 1.773–1.854 | 95.8 | 18.194 | 18.246 | 1.839 | 7.869 | 25.3 | 1.150 | 104.66 / 117.01 |
| gap | Rust | 1.861 | 1.766–1.872 | 53.1 | 18.029 | 18.033 | 1.861 | 7.957 | 52.8 | 2.387 | 12.84 / 26.88 |

Mbit/s counts 4,194,304 application bytes once, times eight divided
by elapsed seconds and one million. It excludes headers and repeated
traffic. Each cell has three independent runs. The table gives medians
and the observed goodput range. Run order alternates between builds and
scenarios. The six interruptions are included in the corresponding
elapsed times. All clocks are monotonic on the same Linux guest.

* **First** is time from opening the source gate until record zero appears.
  **Complete** requires the end marker and every expected output file at
  its full length. The controller then checks the bytes before accepting
  the trial. **Recovery** starts immediately before relaunching node 4
  and ends at complete output, including relay startup.
* **Drain** is time from release until the first observed empty custody
  state on all five nodes after complete output. Drain Mbit/s uses this
  longer interval. Each trial must stay empty and alive for another six
  seconds. The stability window is excluded from the displayed timings.
* **CPU** is aggregate process CPU time across all threads and nodes
  through complete output, including replacement generations and
  excluding the Python controller. One busy vCPU is 100%. The adjacent
  column shows aggregate CPU seconds per delivered MiB.
* **PSS** shows median ready memory / highest sampled aggregate in MiB.
  The controller sums proportional resident memory from smaps_rollup
  for the running nodes at readiness and roughly every 50 ms during
  delivery. Shared mappings are apportioned. Short peaks, kernel
  buffers and disk consumption are outside this measurement.

### Why the end marker is timed separately

The Rust test subscriber writes one file per authenticated record.
Unlike C's application completion marker, its end record can arrive
before earlier data has been published. The first series checked
the final bytes and stable drain but stopped the delivery timer at
the end marker. Those CSV rates, recovery intervals and CPU figures
are retained for diagnosis only. In its three interrupted Rust runs,
the end marker preceded observed drain by 3.58–5.07 seconds. The
second series used fresh processes and checked every output length
on both implementations before stopping the clock.

At the first file scan after EOF, the three interrupted Rust runs
still lacked 509, 672 and 382 full records. The remaining work took
3.900, 5.130 and 3.197 seconds respectively. The other nine runs
had no records outstanding at that scan. Every final output was
byte-verified.

The final logs across all Rust nodes contained six database-is-locked
messages during live runs and seven during disrupted runs, plus one
operation-would-block message in a live run. The slowest uninterrupted
Rust transfer took 16.925 seconds and logged five database lock
messages. C logged neither string. These are log counts, not counts
of dropped bundles or proof that the queue filled. The source of the
remaining live performance gap has not been isolated. No trial was
discarded on account of a slow result.

## What ran

The route was ipn:10 → 20 → 30 → 40 → 50 over four IPv4 loopback
contacts. Each run used one implementation throughout. Native C
used the cFS BPNode mission with LTP synchronization overlap. Rust
used release CPU software workers and the mixed file application
outside the cFE Software Bus. This comparison exercises the signed
LTP reply queue. The [earlier STCP study](wsl-secure.md) used a
different transport and endpoints. There is no GPU arm.

* The [Rust change](https://github.com/banderson777/bpsec-bplib-rust/commit/304b21e37b240b520642c3c74c48ee2056289025)
  sets the protected LTP reply default to **64 pending signals plus
  one possible transmission**. Leave `RUST_BPNODE_LTP_REPLY_QUEUE`
  unset or set 1–1,024 explicitly on a relay or destination. For the
  former limit set it to 8. The transfer memory budget remains
  independent. The [single-hop sweep](alma-ltp-queues.md) motivated
  this change. This comparison measures the new default without an
  eight-slot five-node baseline.
* The harness removes inherited BPNode settings. It checks 64 slots
  at each Rust relay and destination startup, including both restart
  generations in gap runs. The three live runs check 12 startups and
  the interrupted runs check 18. An explicit downstream custodian
  lets intermediate relays authorize the next hop separately from the
  application destination. See the [Rust deployment guide](https://github.com/banderson777/bpsec-bplib-rust/blob/304b21e37b240b520642c3c74c48ee2056289025/docs/ltp-custody.md).
* The payload has 1,024 deterministic 4,096-byte records plus an
  authenticated EOF. A fresh AES-256-GCM key is present only at
  the endpoints. Each adjacent pair has its own 64-byte key for
  HMAC-SHA-512 BIB protection of compressed custody signals.
  The LTP data segment limit is 1,024 bytes. Custody retry,
  LTP checkpoint and report timers are all 1,000 ms. A transport
  acknowledgment alone cannot release custody.
* Each gap starts after the first record arrives and its custody
  clears. The controller stops node 4, releases the remaining records,
  waits for at least four committed outbound custody IDs on node 3,
  and stops node 3. It snapshots the retained IDs, starts node 3
  on its original SQLite files and checks the entire set after
  startup and again before restoring node 4. Record one must remain
  absent while the route is down. The outage lasts at least ten
  seconds. This tests process restarts on persistent storage, without
  simulating power failure.
* C verifies the manifest, exact receipt bytes and signed and verified
  custody log events across process generations. An early small-file
  check revealed a log truncation issue in the harness. It now keeps
  pre-restart evidence and checks readiness against fresh logs. Rust
  compares all 1,025 records, checks for duplicate delivery errors and
  verifies expected record totals and empty frame, retry, peer,
  protected wire, handoff and pending acceptance state in both
  databases per node.

### Wrong-neighbor control

An additional Rust run delivered eight data records and EOF with the
correct key, socket and engine settings. Only relay 20's authorized
downstream IPN identity changed from 30 to 40. The legitimate response
from 30 was rejected. All nine offers at relay 20 remained pinned
to ipn:40.0 with live frames and retry state across a 1.2-second
interval. The sink received the correct bytes without duplicate
publication. This deliberately undrained control is excluded from
the comparison.

## Reproduce on AlmaLinux

AlmaLinux 10.3 x86-64, four vCPUs with inherited scheduling, XFS
under /var/tmp, kernel FIPS flag 1, SELinux enforcing and a guest
account in the unconfined domain. These are shared-host performance
measurements outside the dedicated BPNode domain. They do not certify
cryptographic providers or predict physical link rates. Guest one-minute
load immediately before trials ranged from 0.78 to 2.17. Hypervisor contention
was unmeasured.

Start with this integration revision and its recursive submodules,
including BPNode 228c576, BPLib 1dc6597 and BSL 6dd7aea. Use the
[AlmaLinux prerequisites](alma-ltp-mixed.md#reproduce-on-almalinux)
and Rust 304b21e. Set QCBOR, MLIB and optional JANSSON_HEADER and
JANSSON_LIB. Allow child smaps_rollup reads, private user and IPC
namespaces and free loopback ports. The build modifies only a
disposable mission copy. It preserves the four native routes, enables
the file release gates and allows the Rust fixture to admit the full
record count. Use a fresh build for a new measured series.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/five64.XXXXXXXX)
mkdir "$lab/base"
OUT="$lab/base" LTP_FIVE=1 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$QCBOR/lib"
python3 scripts/compare_ltp_five.py --build "$lab/base" --port 35800 --records 1024 --trials 3
python3 scripts/compare_ltp_five.py --build "$lab/base" --port 36700 --check-peer
python3 scripts/compare_ltp_five.py --csv docs/alma-ltp-five.csv
python3 scripts/test_compare_ltp.py
```

Rust library tests passed (69). Native example suites passed with
software and LTP (15), software and EPP (20) and both adapters (22).
The combined release example suite also passed on AlmaLinux. The
mixed file test marked ignored in Cargo runs under the supervisor.
Clippy passed on the combined example and tests. Host tests cover the
default, explicit eight-slot override, capacity bounds, invalid roles
and invalid next-hop identities. Integration regression tests check
the route environment, byte counts, timing consistency, restart
retention, memory and table regeneration.
