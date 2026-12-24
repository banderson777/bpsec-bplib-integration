# Sharing a durable relay commit on five encrypted LTP nodes

24 December 2026 UTC · [12 trials](alma-ltp-paired.csv) · [8 Rust controls](alma-ltp-paired-control.csv) · [Worker profiles](alma-ltp-paired-workers.csv)

**Rust reached 5.913 Mbit/s and C reached 5.895 Mbit/s** with continuous
contact. The 0.3% difference is smaller than the run-to-run variation.
After contact returned, Rust finished 2.233 seconds sooner. C used less
CPU per MiB in both scenarios, especially during the interruption.
Rust had the smaller memory footprint. All 12 transfers passed byte
comparison, persistent custody checks and stable drain.

These results use a Rust file subscriber that takes up to **eight**
deliveries per wake. The historical subscriber takes one. The controls
below show why this distinction matters when comparing the
[previous series](alma-ltp-commits.md) with this one.

| Contact | Build | Mbit/s | Range | First ms | Complete s | Drain s | Drain Mbit/s | Recovery s | CPU % | CPU s/MiB | PSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 5.895 | 5.753–6.026 | 104.8 | 5.692 | 5.744 | 5.842 | — | 49.9 | 0.710 | 104.65 / 119.46 |
| live | Rust | 5.913 | 5.403–6.015 | 58.3 | 5.674 | 5.678 | 5.910 | — | 57.3 | 0.805 | 13.21 / 22.51 |
| gap | C | 1.808 | 1.772–1.863 | 96.2 | 18.557 | 18.609 | 1.803 | 8.167 | 23.9 | 1.130 | 104.66 / 116.57 |
| gap | Rust | 2.096 | 2.022–2.125 | 58.2 | 16.011 | 16.014 | 2.095 | 5.934 | 46.7 | 1.869 | 13.23 / 29.30 |

Values are medians of three alternating rounds except the throughput
range and highest sampled peak PSS. Goodput counts the 4 MiB application
file once from source release through EOF and all outputs at full
length. The controller verifies the bytes afterward. First measures
record zero. Drain includes the wait for all custody stores to empty.
An additional six seconds of stable, live, empty stores are required
and excluded from timing. Gap includes the outage. Recovery starts
when the controller relaunches node 4 and ends at complete delivery.

CPU covers all five node processes and their replacement generations
through delivery, excluding the controller. One busy vCPU is 100%.
PSS is aggregate proportional memory at readiness and sampled peak,
in MiB. Sampling around every 50 ms can miss short peaks.
See the [original method](alma-ltp-five.md) for the measurement boundaries.

## How much came from the Rust changes?

| Rust | Deliveries per wake | Trials per scenario | Live Mbit/s | Live CPU s/MiB | Gap Mbit/s | Gap CPU s/MiB | Recovery s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| dc49c10 | 1 | 1 | 4.238 | 0.977 | 1.885 | 1.860 | 7.690 |
| 0fcc0b8 | 1 | 1 | 4.186 | 0.837 | 1.907 | 1.774 | 7.530 |
| dc49c10 | 8 | 2 | 4.484 | 1.096 | 1.974 | 2.007 | 6.920 |
| 0fcc0b8 | 8 | 3 | 5.913 | 0.805 | 2.096 | 1.869 | 5.934 |

With the same eight-delivery subscriber, live throughput increased
**31.9%**, live CPU time per MiB fell **26.5%** and recovery shortened
by **0.986 s**. The previous revision ran live and interrupted before
the comparison and in reverse order afterward. Its two live rates were
4.394 and 4.575 Mbit/s. These controls measure the combined relay and
destination changes. They cannot assign a separate percentage to each.

With one delivery per wake, live throughput was essentially flat
(1.2% lower in a single pair). The prior one-delivery control ran
before the series and the new one after it. Small samples on a
shared host limit precision. Guest one-minute load before the main
runs ranged from 0.87 to 1.65. Other host projects can affect storage
and scheduling without appearing in guest load.

## Where time went

Each relay had to persist the next outbound transmission before sending
it. It separately committed the previous verified custody release. On
this short link the response frequently acquired the same SQLite writer
just before the sender, leaving the sender queued behind a FULL commit.

In a separate live trace on dc49c10, the signal reached the relay a
median 55 µs after the outgoing LTP call returned (p95 248 µs).
The next sender became ready a median 78 µs after that signal
(p95 315 µs). It was earlier in 329 of 3,072 transitions. These are
monotonic timestamps aligned by ordinal within each relay on a successful
in-order path, an estimate of overlap rather than a protocol guarantee.
In separate before and pairing-only traces, the three median waits
from ready to entering the arm operation fell from 1,880 / 1,936 /
1,865 µs to 5 / 5 / 5 µs. The relay traces each covered 1,025 visits.

Faster forwarding exposed another limit. The Rust test application
slept 5 ms after every delivery, adding 5.12 s of requested sleeps
between 1,025 records in addition to publication and durable retirement.
A pairing-only pilot still took 8.677 s end to end. The optional
`LTP_FIVE_DELIVERY=8` build fixture calls the same delivery API up to
eight times, stops on empty, fails on error and keeps the sleep between
passes. It changes only the disposable five-node Rust test subscriber.
The default remains one. C, the cFE interface and two-node tests are
unchanged. Use eight for **both** Rust revisions to reproduce the
matched comparison.

## Durability and CPU

The [Rust change](https://github.com/banderson777/bpsec-bplib-rust/commit/0fcc0b81b4a3c5f85b509c03f0856e22ccda66a3)
allows a verified response and the next transmission to share a FULL
outbox commit. It also schedules destination admission and retirement
through the inbox writer FIFO and reuses the release statement.
Each destination write retains its own durable boundary. Application
callbacks and socket I/O stay outside writer turns.

* After full-scope signature verification, the response worker offers
  one custody signal to its egress generation, retaining its memory
  lease. The sender never waits for a response. The worker waits up
  to 500 µs for a partner and then takes the independent path. Once
  claimed, the worker waits for a definitive result before acknowledging
  admission. The search interval does not cap SQLite commit time.
* The sender rechecks peer, destination, scope and lifetime. Inside
  the transaction it selects up to 32 matching previously offered
  identities **before** arming the exact next frame and retry deadline.
  LTP reports cannot authorize release. A stale selection, overlap with
  the selected retry, a 33rd match or commit failure leaves both changes
  unapplied. The response can proceed independently.
* On eligible automatically paced Unix protected LTP relays with
  separate receive workers, handoff batching, zero configured one-way
  propagation and custody retry of at least one second, set
  `RUST_BPNODE_LTP_RELEASE_WAIT_US` to 0–1000. Zero keeps the commits
  separate. Omit it on other profiles. No schema migration, new thread
  or payload queue is needed. See the
  [configuration and crash semantics](https://github.com/banderson777/bpsec-bplib-rust/blob/0fcc0b81b4a3c5f85b509c03f0856e22ccda66a3/docs/ltp-custody.md).

Separate live profiles counted fsync and fdatasync calls by thread.

| Rust | Deliveries per wake | Relay sender syncs | Relay signal syncs | All relay syncs | All node syncs | Worker CPU ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| dc49c10 | 1 | 3,130 | 3,131 | 11,131 | 15,621 | 4,490 |
| dc49c10 | 8 | 3,124 | 3,139 | 11,077 | 15,568 | 3,947 |
| 0fcc0b8 | 8 | 3,146 | 717 | 8,376 | 12,840 | 3,243 |

With matched subscribers the signal worker made 77.2% fewer sync calls
and relay totals fell 24.4%. The sender still paid roughly one sync
per transmission. These counts include checkpoints and other file
operations. They are not exact transaction counts. CPU here sums
rounded per-worker scheduler runtime from one instrumented transfer
per build. No probe ran during the main or control trials.

## Restart and peer checks

After one delivered, drained record the controller stopped node 4,
resumed input and waited for at least four committed identities on
node 3. It restarted node 3 from disk and verified the same identities
on restart and again before relaunching node 4 after at least ten
seconds. The next record had to remain absent during the outage.
C retained 21, 21 and 13 identities. Rust retained 6, 6 and 7. This
tests process restart on XFS, without simulating power failure.

No main trial logged a database lock or would-block error. At the first
scan after interrupted EOF, Rust had 970, 27 and 87 incomplete records.
The controller included the remaining 5.927, 0.092 and 0.334 seconds
in completion time. All other runs already had all records at that scan.
In a separate wrong-neighbor control, relay 20 expected node 40 instead
of 30. All nine records arrived intact and all nine custody offers
remained pinned across retries despite the signed response from 30.

An initial series starting at port 35800 stopped after two live
transfers when node 4 could not bind its ingress socket during restart
(address already in use). The port block overlapped the guest ephemeral
range. The owner was undetermined. We discarded that incomplete series,
checked for available ports and repeated the entire schedule at 26000.
The table includes every trial of the fresh series.

## Reproduction

Use this integration revision with recursive submodules (BPNode
228c576, BPLib 1dc6597, BSL 6dd7aea) and Rust 0fcc0b8. The lab used
integration 75e1db5 with the eight-delivery fixture shown here.
The measured Rust build preceded the final regression-test additions.
Runtime sources matched and the generated subscriber matched byte
for byte. The legacy subscriber control also ran the final test build.

AlmaLinux 10.3 x86-64, four vCPUs with inherited affinity, XFS in
/var/tmp, kernel FIPS flag 1, SELinux enforcing and a guest process in
unconfined_t. This measures loopback performance outside the dedicated
BPNode domain and does not qualify a FIPS provider. Native C ran in cFS
with LTP sync overlap. Rust ran the CPU release host with software,
EPP and LTP outside the cFE Software Bus. Each homogeneous path was
ipn:10 → 20 → 30 → 40 → 50 over four IPv4 LTP/UDP hops.
Each transfer used 1,024 records of 4,096 bytes plus authenticated EOF,
fresh endpoint AES-256-GCM protection, per-hop HMAC-SHA-512 custody
signals and persistent storage. The LTP segment limit was 1,024 bytes.
Custody retry, checkpoint and report timers were all 1,000 ms.
All 30 Rust receiver starts checked the default 64 pending responses.

Follow the [AlmaLinux prerequisites](alma-ltp-mixed.md#reproduce-on-almalinux).
Set QCBOR, MLIB and any necessary JANSSON_HEADER and JANSSON_LIB.
Allow private user and IPC namespaces and child smaps_rollup reads.
Select free loopback port blocks outside the local ephemeral range.
Run from the integration checkout.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/ltppair.XXXXXXXX)
mkdir "$lab/base"
OUT="$lab/base" LTP_FIVE=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$QCBOR/lib"
python3 scripts/compare_ltp_five.py --build "$lab/base" --port 26000 --records 1024 --trials 3
python3 scripts/compare_ltp_five.py --build "$lab/base" --port 26500 --check-peer
python3 scripts/compare_ltp_five.py --csv docs/alma-ltp-paired.csv
python3 scripts/test_compare_ltp.py
```

For each control build use a fresh lab, the indicated Rust checkout
and delivery limit, and the same integration revision. Replace the
full schedule and peer check with these commands. Repeat for the
older eight-delivery build in reverse order with fresh ports after
the full schedule.

```bash
export LD_LIBRARY_PATH="$lab/base/src/BSL/build/default/src:$QCBOR/lib"
unshare --user --map-current-user --ipc -- python3 scripts/compare_ltp_five.py --build "$lab/base" --port 27000 --records 1024 --index 1
unshare --user --map-current-user --ipc -- python3 scripts/compare_ltp_five.py --build "$lab/base" --port 27100 --records 1024 --index 2
```

For separate [worker profiles](alma-ltp-sync-probe.md), use the probe
block with **this** integration revision for all three fresh builds.

Ubuntu checks passed for the Rust library (73), custody (27), memory
(12), LTP host (16), EPP host (20), combined host (23), handoff
batching (16), default plus EPP and LTP (81) and Clippy. On AlmaLinux
the final software/EPP/LTP release build passed 64 library and 23 host
tests. The supervisor ran the ignored file fixture explicitly.
The constellation and old-WAL scenarios were outside this comparison.
Tests cover rollback, stale retries, wrong peers, the 32/33 boundary,
timeouts, failed pairing and configuration limits. Integration checks
validate raw trial order and timing, regenerate the comparison table
and check worker totals against the profiles.
