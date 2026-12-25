# Durable SQLite groups on encrypted LTP over UDP

25 December 2026 UTC · AlmaLinux 10.3 · [One hop](alma-ltp-groups.csv) · [Five nodes](alma-ltp-groups-five.csv) · [Hop probes](alma-ltp-groups-hops.csv) · [Process counters](alma-ltp-groups-hops.io.csv)

**All 54 direct and 12 five-node transfers passed.** With the receiver
policy held fixed within each stack, the highest observed median direct
rates were **7.898 Mbit/s for C** and **12.162 Mbit/s for Rust**.
Compared with forcing single-record commits for both operations, that
is +16.9% and +50.2%. These are useful file bytes through publication
and custody drain. They include application work at both ends.

The matching four-hop profile delivered 5.908 and 6.277 Mbit/s under
continuous contact. A faster source alone cannot eliminate relay or
destination work. The three rounds on a shared host provide tuning
candidates, not a universal optimum. Production defaults stay unchanged.

## What changed and what survives a restart

| Source control | C native LTP | Rust CPU host |
| --- | --- | --- |
| Admission | `BPLIB_SQL_ADMIT_GROUP`, 1–64, default 1 | `RUST_BPNODE_SQL_ADMIT_GROUP`, 1–64, default 1 |
| Verified releases | `BPLIB_SQL_RELEASE_GROUP`, 1–100, default 100 | `RUST_BPNODE_SQL_RELEASE_GROUP`, 1–32, default 32 |

The limits count records per transaction. A short group can commit.
Set the variables before startup on the source. No collection sleep
was added. Both paths retain SQLite WAL with FULL synchronization.
These settings are independent of how many acceptance records a
receiver puts in one authenticated response.

* [C storage implementation](https://github.com/banderson777/bplib/commit/9480362fbe34e1f1ea403488049abfa56d4da6eb) —
  rebuild the library and consumers with `BPLIB_STOR_HOST_GROUPS=1`
  and the same insert capacity. The native LTP build uses 64. Only
  local custodial data can wait in the pending list. Other arrivals
  force a flush. Existing maintenance drains short tails. **A local
  enqueue is volatile until commit.** Keep a durable input or spool
  until acceptance is confirmed and drain before shutdown. This matters
  for science data that cannot be recreated. Use admission 1 if the
  producer cannot accommodate that window.
* [Rust host implementation](https://github.com/banderson777/bpsec-bplib-rust/commit/e0af4dc28bb0e43cc1cf7c17023a188eafdf0edf) —
  the file producer supplies ready records to `RustBpNode_AdmitGroup`.
  One IMMEDIATE transaction allocates the sequence range and stores
  all framed offers. An error rolls the group back before success
  or sender notification. The caller keeps the buffers valid until
  return. Existing single-record callers, including an unmodified
  cFE producer, must supply groups explicitly to gain that benefit.
* Remote custody acceptance still requires durable storage. A transport
  report alone cannot release BP custody. A verified acceptance can be
  split into several SQL commits. Only successful chunks retire offers.
  If a later commit fails, its offers remain eligible for retry without
  reversing earlier durable releases. No relay needs the file key.

## One hop, including publication and custody drain

Each trial transferred 1,024 × 4,096 useful bytes plus 40-byte application
headers and EOF, over IPv4 loopback in all-red LTP sessions with
1,024-byte segments. Checkpoint, report and custody retry timers were
each 1,000 ms. Both databases used 1,024-byte pages on XFS. C ran the
native cFS mission with BSL. Rust ran the CPU software/EPP/LTP host
fixture outside cFE. These are measurements of the deployed paths in
the lab, including their different runtime overheads.

Each row summarizes three interleaved rounds in seeded shuffled order.
Group means admission/release cap. Prior uses the binaries before this
change with their normal policies. Rust prior used individual replies.
**All new Rust points, including 1/1, group up to eight replies within
25 ms with a 64-slot queue.** C uses its existing aggregation. To
isolate SQL settings compare the new rows within a stack. The +8.6%
C and +26.9% Rust changes from prior include any profile differences.
C's observed ranges overlap. Guest one-minute load ranged from 0.56
to 1.71 on four virtual CPUs. Other host projects could also interfere.

| Stack | Group | Mbps | Range | CPU % Tx/Rx | CPU s/MiB | ACK ms (n) | Useful % | PSS MiB ready/peak |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | Prior | 7.274 | 6.87–7.71 | 13.4/13.0 | 0.296 | 3.305 (2) | 91.58 | 42.42/47.78 |
| C | 1/1 | 6.757 | 5.77–7.21 | 13.3/11.3 | 0.301 | 3.220 (1) | 91.49 | 42.32/47.83 |
| C | 1/8 | 7.593 | 7.45–7.79 | 12.9/12.4 | 0.273 | 3.179 (3) | 91.59 | 42.46/47.82 |
| C | 4/4 | 7.259 | 6.48–7.45 | 11.9/13.4 | 0.292 | 3.277 (2) | 91.56 | 42.39/47.78 |
| C | 8/1 | 7.021 | 6.93–7.37 | 11.1/11.6 | 0.258 | 3.006 (2) | 91.56 | 42.33/47.80 |
| C | 8/8 | 7.026 | 6.98–7.12 | 11.3/13.4 | 0.292 | 3.302 (2) | 91.58 | 42.33/47.74 |
| C | 16/16 | 7.280 | 6.51–7.77 | 10.3/12.7 | 0.266 | 3.318 (3) | 91.58 | 42.42/47.79 |
| C | 32/32 | 7.508 | 6.72–7.85 | 10.5/13.0 | 0.256 | 3.179 (3) | 91.59 | 42.46/47.79 |
| C | 64/64 | 7.898 | 7.45–8.16 | 9.9/12.4 | 0.234 | 3.144 (2) | 91.59 | 42.33/47.77 |
| Rust | Prior | 9.586 | 8.55–9.67 | 20.1/13.9 | 0.297 | 2.501 (3) | 87.27 | 6.65/10.45 |
| Rust | 1/1 | 8.098 | 7.94–8.82 | 14.0/10.3 | 0.256 | 2.078 (3) | 91.54 | 6.65/10.66 |
| Rust | 1/8 | 11.194 | 9.80–11.25 | 14.6/13.2 | 0.207 | 2.048 (3) | 91.54 | 6.62/10.67 |
| Rust | 4/4 | 10.777 | 8.77–10.91 | 13.7/14.6 | 0.216 | 2.097 (3) | 91.54 | 6.68/11.18 |
| Rust | 8/1 | 9.753 | 8.62–11.99 | 14.5/12.7 | 0.222 | 1.921 (3) | 91.56 | 6.67/11.51 |
| Rust | 8/8 | 11.832 | 11.29–12.63 | 12.3/14.5 | 0.184 | 1.981 (3) | 91.56 | 6.68/11.65 |
| Rust | 16/16 | 10.786 | 10.73–12.09 | 13.0/15.9 | 0.216 | 2.035 (3) | 91.55 | 6.66/11.46 |
| Rust | 32/32 | 11.508 | 11.49–11.82 | 11.5/14.4 | 0.183 | 1.970 (3) | 91.55 | 6.67/12.27 |
| Rust | 64/32 | 12.162 | 10.42–12.48 | 12.3/15.1 | 0.177 | 2.012 (3) | 91.56 | 6.65/12.42 |

| Stack | Group | Sync calls Tx/Rx | Sync ms Tx/Rx | Writes MiB | Writes/payload | Reverse checkpoints |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | Prior | 2137/4100 | 1247/4910 | 54.39 | 13.60 | 20 |
| C | 1/1 | 3164/4102 | 1761/4868 | 64.94 | 16.24 | 21 |
| C | 1/8 | 2253/4100 | 1317/4624 | 55.97 | 13.99 | 18 |
| C | 4/4 | 1595/4100 | 1001/4830 | 45.68 | 11.42 | 22 |
| C | 8/1 | 2245/4100 | 1240/4582 | 51.31 | 12.83 | 25 |
| C | 8/8 | 1329/4100 | 897/4917 | 41.90 | 10.48 | 21 |
| C | 16/16 | 1199/4100 | 742/4986 | 39.84 | 9.96 | 20 |
| C | 32/32 | 1131/4100 | 661/4756 | 38.71 | 9.68 | 18 |
| C | 64/64 | 1096/4100 | 636/4503 | 37.14 | 9.28 | 16 |
| Rust | Prior | 2280/2095 | 3039/2895 | 79.42 | 19.85 | 1025 |
| Rust | 1/1 | 2389/2096 | 2983/2656 | 80.93 | 20.23 | 133 |
| Rust | 1/8 | 1470/2079 | 1884/2473 | 67.74 | 16.93 | 133 |
| Rust | 4/4 | 826/2096 | 1164/2577 | 62.48 | 15.62 | 133 |
| Rust | 8/1 | 1478/2096 | 1803/2403 | 71.77 | 17.94 | 129 |
| Rust | 8/8 | 558/2071 | 706/2312 | 60.11 | 15.03 | 130 |
| Rust | 16/16 | 493/2039 | 760/2571 | 58.05 | 14.51 | 133 |
| Rust | 32/32 | 453/2041 | 619/2345 | 57.70 | 14.42 | 132 |
| Rust | 64/32 | 436/2031 | 569/2183 | 56.57 | 14.14 | 129 |

* Throughput uses 33.554432 Mbit divided by seconds from input release
  to the later of complete file publication and observed source drain
  with the LTP exchange complete. Byte comparison follows. CPU, packet
  and storage counters cover the source drain window. CPU percentages
  use 100% for one logical CPU. CPU seconds per useful MiB sum both ends.
* ACK is the median of trial medians from sending a data checkpoint to
  sending its report ACK. Only unambiguous ordered traces qualify.
  Parentheses give the number of qualifying trials. All trials count
  for throughput, including those with extra checkpoints (1,025–1,027
  total). There were no checkpoint gaps above 950 ms or receiver
  would-block messages.
* Useful percentage divides file bytes by successful UDP payload bytes
  in both directions, including reverse custody and transport traffic.
  Excludes IP, UDP and link headers. Only LTP over UDP was measured.
  PSS adds endpoint proportional set sizes at readiness and uses the
  largest sum of sampled endpoint peaks. Peaks can occur at different
  times and brief spikes between samples may be missed.
* Sync counts and summed milliseconds cover completed fsync and
  fdatasync calls inside the window, including file and database work.
  Times can overlap. The preload meter writes sync traces to tmpfs.
  These counts do not map one-to-one to SQL commits. Writes are Linux
  process write_bytes charged to both endpoints, including test I/O.
  Physical flash writes and energy require device measurements.

### Where batching helps

With admission fixed at one, raising the release cap from one to eight
moved C from 6.757 to 7.593 Mbit/s and Rust from 8.098 to 11.194.
Changing only admission to eight gave 7.021 and 9.753 respectively.
The effects do not add linearly. A release cap cannot combine unrelated
signed responses. Rust 8/8 delivered 97.3% of the highest Rust median
with a smaller working set and is a reasonable starting point for
a constrained producer.

Compared with prior, the highest-rate profiles cut source sync calls
from 2,137 to 1,096 for C and 2,280 to 436 for Rust. The receivers
still issued 4,100 and 2,031 calls, consuming 4.50 and 2.18 summed
seconds. Receiver persistence and publication remain important costs.
Lower CPU utilization alone does not demonstrate spare throughput
when workers wait for storage.

## Five nodes and interrupted contacts

Both sources used **64/32**, the largest common pair. Node 10 sent to
50 via 20, 30 and 40. Rust nodes 20–50 used the same 8/25 ms reply
policy as the new direct sweep. The rest retained their normal SQL
limits. The first rate counts the file once through final publication.
Drain includes observed custody clearance across the route. First is
time to first delivery. Recovery runs from restoring contact through
complete delivery. CPU covers the route through completion. PSS is
median ready / highest sampled peak in MiB. Guest load was 0.71–1.14.

| Contact | Build | Mbit/s | Range | First ms | Complete s | Drain s | Drain Mbit/s | Recovery s | CPU % | CPU s/MiB | PSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 5.908 | 5.904–6.058 | 133.4 | 5.680 | 5.732 | 5.854 | — | 51.8 | 0.736 | 104.09 / 119.65 |
| live | Rust | 6.277 | 6.077–6.835 | 63.9 | 5.345 | 5.349 | 6.272 | — | 49.2 | 0.679 | 11.89 / 23.21 |
| gap | C | 1.851 | 1.839–1.887 | 121.7 | 18.124 | 18.176 | 1.846 | 7.750 | 21.7 | 0.989 | 104.08 / 117.14 |
| gap | Rust | 2.388 | 2.310–2.398 | 57.7 | 14.051 | 14.113 | 2.378 | 3.975 | 20.4 | 0.714 | 11.91 / 26.97 |

| Build | Runs | Pre-restore CPU s | Recovery CPU s | Recovery CPU % | Recovery s | Total CPU s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | 3 | 1.843 | 2.178 | 28.1 | 7.750 | 3.957 |
| Rust | 3 | 1.454 | 1.402 | 36.1 | 3.975 | 2.856 |

After the first record drained, the driver stopped node 40, resumed
input and restarted node 30 with queued custody. It verified 7–26
retained offers across restart and no premature progress before bringing
40 back after 10.005–10.012 s. All stores stayed drained for a further
six seconds. No database locked or would-block messages were observed.
Rust logged 96, 96 and 97 connection refusals during interrupted trials.
At EOF it still lacked 63, 68 and 70 records. Completion waited for
every expected length and verification checked every byte. Rust used
more CPU per second during recovery but fewer total CPU seconds.

The [previous five-node series](alma-ltp-aggregation.md) measured
5.845 and 6.071 Mbit/s live and 8.365 and 3.920 s recovery for C and
Rust respectively. Rust recovery here was 55 ms longer. These historical
runs were not interleaved controls for the current changes.

### Adjacent links and network cost

One separate instrumented continuous run per stack timed the first
data segment send through the receiver's first report send for each
session. This includes local processing. C relays can report transport
receipt before completing BP custody work. These values cannot establish
one-way propagation time, custody latency or authorization.

| Adjacent nodes | C p50/p95 ms | C useful % | Rust p50/p95 ms | Rust useful % |
| --- | ---: | ---: | ---: | ---: |
| 10 → 20 | 0.070 / 0.113 | 91.64 | 2.036 / 4.185 | 91.57 |
| 20 → 30 | 0.067 / 0.131 | 91.63 | 1.883 / 3.455 | 91.41 |
| 30 → 40 | 0.070 / 0.145 | 88.75 | 1.863 / 3.612 | 91.38 |
| 40 → 50 | 3.323 / 7.084 | 91.54 | 2.195 / 4.021 | 91.32 |

Four useful file traversals divided by all duplex UDP payload bytes
gave 90.88% for C (18,461,770 bytes) and 91.42% for Rust (18,352,049).
C used 1,057 forward sessions on 30 → 40, 32 more than the other
links. The probe does not establish why. Total charged writes in the
separate probes were 165.87 MiB C and 190.32 MiB Rust. Relays each
wrote roughly 42–47 MiB despite never decrypting file data.

## Security and durability checks

The guest reported FIPS mode 1 and SELinux Enforcing. The test login
ran in unconfined_t. This run does not qualify a confined BPNode
domain or certify a cryptographic module. The profile used endpoint
AES-256-GCM and distinct per-neighbor HMAC-SHA-512 integrity keys
for custody responses. In the Rust negative control, relay 20 expected
a different downstream identity with the correct key. All nine offers
remained held across retry even though the file arrived intact.
A hop authenticator establishes neither the original sender's identity
nor permission to use a rover as a router.

* 27 selected C checks passed, including invalid limits, immediate
  remote admission, rollback and retry, and 101 accepted subjects split
  into 13 commits at cap eight. The last commit handled the short tail.
* 135 Rust tests passed across library, custody, host, retention and
  example suites. An abrupt child exit in a second group left the
  first eight offers recoverable, next sequence nine and a clean SQLite
  integrity check. A failed middle release chunk retained pending work.
  The drivers explicitly exercised the ignored file fixture. The
  separate historical SQLite upgrade fixture was outside this run.
* A pilot exposed a driver variable collision between the EOF timestamp
  and the SQL log label. The corrected driver ran the complete series
  from scratch. No pilot rows are included. Process interruption and
  rollback tests do not establish physical power-loss behavior on
  a particular storage controller.

## Can one rover perform all three roles?

**The tested profiles do not run all three roles concurrently in one
node.** There is useful concurrency but no evidence of maximum parallelism.
The C mission has separate cFS link, processing and maintenance work.
The [security adapter](../integration/bplib_bsl_security.c) takes a
shared mutex around BSL operations, including custody protection.
The file demo uses configured source and sink identities. The Rust
[protected host](https://github.com/banderson777/bpsec-bplib-rust/blob/e0af4dc28bb0e43cc1cf7c17023a188eafdf0edf/examples/support/secure_epp.rs)
selects a single role per plan. Its offer worker handles source
encryption, ingress handles destination decryption, and LTP custody
replies have a separate worker. Per-database SQLite writes serialize
and delivery has ordering constraints. Larger commits reduce barriers
without adding parallel crypto workers.

A future mixed-role rover should choose the path per bundle and local
service. These are proposed requirements for a concurrent test.

| Traffic | Required processing on the rover | Resource policy |
| --- | --- | --- |
| Science to Earth MOC | Retain the original, create bundles, encrypt once for the MOC and track custody | Bound bulk groups and transmit windows |
| Astronaut suits to orbital relay | Check routing headers, lifetime, limits and custody peer. If required, verify sender authorization over protected immutable metadata and ciphertext before admission. Forward without the payload key | Bound transit storage per sender and schedule fairly across contacts |
| MOC commands for the rover | Check destination, command authority, freshness and replay protection. Authenticate and decrypt before dispatch | Reserve queue, storage, CPU and contact capacity for commands and acknowledgments |

Use independent bounded queues and keep network and crypto waits
outside writer transactions. A header CRC can detect corruption but
cannot authorize a sender. A sender signature policy needs a trust
store, explicit coverage and rules for mutable hop fields. The lab
does not add that policy. Test all flows simultaneously with one node
identity, saturated science traffic, an unauthorized transit sender,
replayed commands, contact loss and restart. Measure command tail
latency and custody survival alongside throughput.

## Platform sizing

The C CPU1 install plus bridge occupied 1,974,272 allocated bytes on
this filesystem and the Rust host executable occupied 4,689,920.
These are partial artifacts with different runtimes. Include shared
libraries, configuration, keys, WAL growth, temporary files and the
largest retained contact backlog in a deployment budget. C also uses
cFS, BSL and QCBOR. Both paths need SQLite and OpenSSL.

For small satellites and lunar vehicles, budget at least 256 KiB
of payload for 64 ready 4 KiB records plus headers, frames, queues
and application buffers. Test flash wear, power cuts, radio overhead,
thermal limits and battery draw on flight hardware. For a lunar
base or ground station, measure competing links, writer fairness and
storage latency under backlog. For cloud and mission operations
centers, measure noisy neighbors, volume sync tails and CPU quotas.
Do not size a flight link from shared-VM loopback results.

## Reproduce on AlmaLinux

Use a clean recursive checkout of this integration revision, the
[AlmaLinux prerequisites](alma-ltp-mixed.md#reproduce-on-almalinux)
including QCBOR, MLIB and any private Jansson paths, a sibling Rust
clone with both revisions, user and IPC namespaces, /dev/shm, XFS
under /var/tmp and free loopback ports 24000–25080 and 31600–32420.
The scripts build disposable source copies. The prior binary needs the
same new measurement library. Run from the integration root.

```bash
set -euo pipefail
umask 077
lab=$(mktemp -d /var/tmp/ltpgroup.XXXXXXXX)
rust=$(realpath ../bpsec-bplib-rust)
for build in base current five; do
    tree="$lab/src-$build"
    export OUT="$lab/$build" RUST_REPO="$lab/rust-$build"
    mkdir "$tree" "$OUT"
    if [[ $build == base ]]; then
        integration=7504ead3fb5ea605b4bb1bd5a306c2d1eed0bd16
        lib=5a2b0ef29bdd7c735d89bf6d664d93e695b69f21
        rev=3e35cc30ba205d9e0e774f20d91fc644b2569740
    else
        integration=HEAD
        lib=9480362fbe34e1f1ea403488049abfa56d4da6eb
        rev=e0af4dc28bb0e43cc1cf7c17023a188eafdf0edf
    fi
    git archive "$integration" | tar xf - -C "$tree"
    git -C bplib archive --prefix=bplib/ "$lib" | tar xf - -C "$tree"
    tar --exclude=.git --exclude=BSL/build --exclude=BSL/testroot -cf - \
        BSL bpnode cfs-bundle | tar xf - -C "$tree"
    git clone --quiet --no-checkout "$rust" "$RUST_REPO"
    git -C "$RUST_REPO" checkout --quiet --detach "$rev"
    five=0
    if [[ $build == five ]]; then five=1; fi
    LTP_FIVE="$five" LTP_DIRECT=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 \
        bash "$tree/scripts/build_secure.sh"
    cc -std=gnu11 -shared -fPIC -O2 -Wall -Wextra -Werror \
        scripts/ltp_meter.c -o "$OUT/meter.so"
done
python3 scripts/compare_ltp_groups.py "$lab"
export LD_LIBRARY_PATH="$lab/five/src/BSL/build/default/src:$QCBOR/lib:${LD_LIBRARY_PATH:-/usr/lib64}"
export PYTHONPATH="$PWD/scripts:${PYTHONPATH:-/usr/lib64}"
opts=(--build "$lab/five" --groups 64,32 --replies 8,25)
python3 scripts/compare_ltp_five.py "${opts[@]}" --port 31600 --check-peer
python3 scripts/compare_ltp_five.py "${opts[@]}" --port 31800
cc -O2 -Wall -Wextra -Werror -shared -fPIC scripts/cla_meter.c -o "$lab/hops.so"
for lang in C Rust; do
    unshare --user --map-current-user --ipc -- python3 demo/profile_cla.py \
        "$lab/$lang.csv" --meter "$lab/hops.so" --arm "$lang" --label "$lang" \
        --port 32400 "${opts[@]}"
done
python3 -c 'from pathlib import Path
import sys, report_ltp_groups as groups
groups.report(Path(sys.argv[1]))' "$lab/groups.csv"
python3 scripts/compare_ltp_five.py --csv "$lab/five/five.csv"
```

To validate the published data offline run `python3 scripts/test_compare_ltp.py`.
Run the [C integration tests](build-and-test.md) with the ordinary
neighbor configuration. In the Rust checkout run
`cargo test --release --locked --no-default-features --features software,epp,ltp --lib --example cfs_bpnode_app --test host_custody --test custody --test retention`.
