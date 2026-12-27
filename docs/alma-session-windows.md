# Per-outduct LTP session windows on the 20-node orbital route

The [priority follow-up](alma-priority.md) compares FIFO and class-based
scheduling on the same contacts. The recommendation below applies to FIFO.

**Keep one session per outduct on this particular contact plan.** Four
sessions filled both moving links in parallel, but the last verified
custody release took **5.207 seconds** versus **4.464 seconds** with one
session. Delivery to the destination induct improved only 16 ms. All 16
passes delivered and reopened all 256 encrypted records in aggregate.
Each signed acceptance traversed the full reverse path. Zero offers
remained pending. [Uncapped two-node results](alma-uncapped.md) show
when concurrency helps without the modeled contacts.

## Why release slowed down

The contact emulator serializes packets in each physical direction at
256 kbit/s. A 4 KiB payload alone occupies 128 ms. Data from 20 to 21
and LTP reports acknowledging signed traffic from 21 to 20 **share the
same serialization queue**. Several forward checkpoints could be in
that queue before a report arrived. At node 21 the median duration of
the first reverse send increased from 120 to 526 ms as the maximum
window went from one to four. The next signed acceptance could then
wait behind the first transfer in the reverse worker.

The destination driver reads a record, commits it, publishes the file
and waits for source verification before reading the next one. This
makes return-path delays visible at the application even when TCP has
already received the data. At a 16-record custody window, p95 signed
response increased from 90.76 to 546.30 ms and verified throughput
fell 14.3%. A smaller custody window limited outstanding work and lowered
per-record latency, but also delayed admission of later records.

The four-session workers at nodes 19 and 20 reached four outstanding
sessions in every large-window pass. The first packet of each moving
data link encountered the expected outage. Across all 14 multi-session
passes, the workers counted 28 checkpoint repeats. One-session legacy
sends do not export a retry count. The slowdown did not require extending
the timers. To test mitigation, separately schedule small LTP control
packets on the modeled link and compare release latency at the same
aggregate bit rate.

## Results

Columns show maximum **transmit sessions / source custody window**.
Receiver capacity was fixed at four sessions and the forwarding queue
at 16 frames. Each pass transfers 16 × 4,096 useful bytes. Per-pass
medians are used for times, rates and CPU. Record timings pool samples
for p50 and nearest-rank p95. Peak resources are sample maxima.
The worker table reports maximum occupancy, total stalls, and pooled
median wait. TCP repeated bytes and LTP checkpoint repeats are totals.

| Measure by TX sessions / window | 1 / 16 | 2 / 16 | 4 / 16 | 4 / 4 |
|---|---:|---:|---:|---:|
| Passes | 2 | 2 | 6 | 6 |
| Node 19 last receive, ms | 92.86 | 68.76 | 58.16 | 4,498.55 |
| Node 50 last arrival, ms | 4,395.47 | 4,406.23 | 4,379.76 | 5,182.94 |
| Verified release, kbit/s | 117.44 | 105.87 | 100.69 | 99.84 |
| Including restart, kbit/s | 95.89 | 88.05 | 84.43 | 83.83 |
| All nodes, CPU ms | 235.80 | 251.30 | 252.52 | 296.33 |
| All nodes, % of one core | 5.28 | 5.07 | 4.85 | 5.63 |
| C CPU ms | 62.77 | 69.29 | 74.32 | 96.90 |
| Rust CPU ms | 112.44 | 116.72 | 117.39 | 139.00 |
| ION CPU ms | 41.23 | 43.52 | 43.23 | 40.95 |
| HDTN CPU ms | 19.37 | 21.76 | 20.20 | 19.48 |
| Destination read p50 / p95, ms | 3,308.43 / 4,293.79 | 4,169.69 / 4,815.39 | 4,593.16 / 5,073.57 | 614.97 / 2,829.85 |
| Verified release p50 / p95, ms | 3,381.47 / 4,363.00 | 4,379.09 / 4,885.21 | 4,662.07 / 5,143.05 | 684.33 / 2,901.91 |
| Signed response p50 / p95, ms | 69.71 / 90.76 | 107.25 / 288.07 | 69.76 / 546.30 | 71.36 / 340.95 |
| Step into 19 p50 / p95, ms | 0.87 / 1.12 | 0.88 / 1.16 | 0.95 / 1.12 | 1.01 / 1.15 |
| Step into 20 p50 / p95, ms | 2,160.26 / 3,139.24 | 2,172.87 / 3,147.76 | 2,155.29 / 3,127.88 | 404.17 / 1,527.30 |
| Step into 21 p50 / p95, ms | 1,136.97 / 1,138.39 | 1,161.88 / 1,189.01 | 1,161.27 / 1,201.44 | 142.18 / 1,180.02 |
| Ready PSS, KiB | 103,518 | 103,292 | 103,868 | 103,806 |
| Max PSS, KiB | 104,428 | 104,414 | 105,047 | 110,575 |
| Max RSS, KiB | 399,928 | 398,808 | 402,992 | 420,192 |
| Max threads | 149 | 149 | 149 | 150 |
| Max file descriptors | 522 | 523 | 523 | 543 |
| Max bytes written | 5,427,200 | 4,493,312 | 4,222,976 | 5,476,352 |

### FIFO pressure by direction and node

| Peak / total stalls / median wait ms | 1 / 16 | 2 / 16 | 4 / 16 | 4 / 4 |
|---|---:|---:|---:|---:|
| Data 19 | 16 / 0 / 2,022.606 | 16 / 0 / 1,968.232 | 16 / 0 / 1,700.401 | 4 / 0 / 131.762 |
| Data 20 | 9 / 0 / 999.332 | 10 / 0 / 958.105 | 12 / 0 / 828.848 | 4 / 0 / 4.186 |
| Data 21 | 1 / 0 / 0.117 | 1 / 0 / 0.145 | 1 / 0 / 0.168 | 1 / 0 / 0.128 |
| Data 22 | 1 / 0 / 0.081 | 1 / 0 / 0.135 | 1 / 0 / 0.111 | 1 / 0 / 0.089 |
| Return 20 | 1 / 0 / 0.067 | 1 / 0 / 0.065 | 1 / 0 / 0.073 | 2 / 0 / 0.087 |
| Return 21 | 1 / 0 / 0.047 | 2 / 0 / 26.893 | 2 / 0 / 0.065 | 2 / 0 / 0.051 |
| Return 22 | 1 / 0 / 0.051 | 1 / 0 / 0.046 | 1 / 0 / 0.053 | 1 / 0 / 0.051 |
| Return 23 | 1 / 0 / 0.057 | 1 / 0 / 0.054 | 1 / 0 / 0.060 | 1 / 0 / 0.056 |

### Route progress in kbit/s

| Hop · destination · last CLA | 1 / 16 | 2 / 16 | 4 / 16 | 4 / 4 |
|---|---:|---:|---:|---:|
| 1 · 11 · TCPCLv4 | 7,553.60 | 9,138.64 | 9,598.86 | 116.62 |
| 2 · 12 · TCPCLv4 TLS | 7,500.71 | 9,066.60 | 9,503.09 | 116.61 |
| 3 · 13 · STCP | 7,494.49 | 9,060.69 | 9,492.20 | 116.61 |
| 4 · 14 · BP/UDP | 6,237.86 | 7,892.19 | 9,438.16 | 116.60 |
| 5 · 15 · TCPCLv3 | 6,224.43 | 7,878.44 | 9,409.15 | 116.59 |
| 6 · 16 · BP/UDP | 6,203.53 | 7,847.59 | 9,353.21 | 116.59 |
| 7 · 17 · STCP | 6,181.55 | 7,811.12 | 9,297.69 | 116.58 |
| 8 · 18 · BP/EPP | 6,121.80 | 7,769.48 | 9,176.89 | 116.57 |
| 9 · 19 · BP/EPP | 6,040.57 | 7,653.57 | 9,085.15 | 116.55 |
| 10 · 20 · LTP/UDP | 160.98 | 161.77 | 163.73 | 104.14 |
| 11 · 21 · LTP/UDP | 119.40 | 119.07 | 119.79 | 101.20 |
| 12 · 22 · LTP/EPP | 119.38 | 119.06 | 119.78 | 101.20 |
| 13 · 23 · LTP/EPP | 119.37 | 119.05 | 119.78 | 101.19 |
| 14 · 24 · STCP | 119.36 | 119.05 | 119.76 | 101.19 |
| 15 · 25 · TCPCLv4 | 119.33 | 119.03 | 119.74 | 101.18 |
| 16 · 26 · TCPCLv4 | 119.30 | 119.01 | 119.73 | 101.17 |
| 17 · 27 · STCP | 119.30 | 119.00 | 119.73 | 101.17 |
| 18 · 28 · TCPCLv4 | 119.28 | 118.99 | 119.71 | 101.16 |
| 19 · 50 · STCP | 119.28 | 118.99 | 119.71 | 101.16 |

### Useful byte-hop efficiency in percent

| Forward and return IPv4 traffic | 1 / 16 | 2 / 16 | 4 / 16 | 4 / 4 |
|---|---:|---:|---:|---:|
| TCPCLv4 | 61.51 | 61.51 | 61.51 | 61.47 |
| TCPCLv4 TLS | 50.88 | 50.87 | 50.86 | 50.76 |
| STCP | 86.30 | 85.27 | 85.25 | 86.14 |
| BP/UDP | 91.38 | 91.37 | 91.37 | 91.38 |
| TCPCLv3 | 84.10 | 84.43 | 84.63 | 83.86 |
| BP/EPP | 91.63 | 91.63 | 91.63 | 91.63 |
| LTP/UDP | 81.70 | 81.70 | 81.70 | 81.70 |
| LTP/EPP | 86.08 | 86.08 | 86.08 | 86.08 |
| All links | 77.26 | 77.05 | 77.05 | 77.18 |

### Return-path pressure

| Sessions / window | Node 21 first return send ms | Last return ms | Checkpoint repeats | TCP repeated bytes |
|---|---:|---:|---:|---:|
| 1 / 16 | 119.91 | 4464.40 | unmetered | 0 |
| 2 / 16 | 253.40 | 4952.34 | 4 | 8,506 |
| 4 / 16 | 526.12 | 5206.79 | 12 | 25,518 |
| 4 / 4 | 389.13 | 5251.12 | 12 | 0 |

## Reading the seven measurements

1. CPU time includes all node processes and their threads during the
   exchange. CPU percentage is relative to one vCPU. Four sessions used
   252.52 CPU ms versus 235.80 ms with one despite the lower percentage
   over the longer exchange. The controller and emulator are excluded.
   Rust also runs the endpoints. Group totals reflect different roles.
2. [Adjacent delays](alma-session-links.csv) are differences between
   receive observations of the same record. They include waiting for
   forwarding at the prior node. The [worker table](alma-session-workers.csv)
   separates FIFO wait and time until the entire dispatch drains. Members
   of a dispatch have the same start and completion timestamps. These are
   credit lifetimes, not individual report RTTs.
3. Prefix rates divide 524,288 bits by time from first handoff after
   restart to final arrival at each node. Efficiency weights useful
   forward byte-hops by observed IPv4 traffic on both paths including
   signaling, ACKs, retransmissions and outages. See the [measurement
   boundaries](alma-return.md#measurement-boundaries).
4. Ready and peak PSS apportion shared memory. Summed RSS counts shared
   pages repeatedly. Sampling at about 75 ms intervals can miss spikes.
   The new send path uses the same eight forwarding workers. It does
   not create threads or sockets per concurrent session.
5. [Actual dispatch sizes and retries](alma-session-windows.csv) distinguish
   queue capacity from in-flight work. The first record probes the contact
   alone. The worker then takes available frames in FIFO order up to the
   configured limit without waiting for a batch to fill. The slowest
   pending report gates the next dispatch. In the 16-offer cases the two
   moving links dominate delay. Reverse workers usually had only one frame.
6. SELinux was enforcing with FIPS mode enabled. Each original source
   and the 81 processes in each restarted cohort ran in `container_t`
   under a common MCS category pair. Access to a mismatched label failed.
   This confines the group together. The driver and link emulator run
   separately. No individual cryptographic module certification is implied.
   Only endpoints hold payload keys. All trials rejected corrupted payload
   protection and forged acceptance. The driver verified 3,840 protected
   field/CTEB and 3,840 BIB comparisons. Custody survives source restart
   and ends only after the destination commits and publishes, signs the
   acceptance and the source verifies it.
7. A worker uses a single connected UDP socket per dispatch. The C worker
   borrows the existing ring (272,128 bytes at 16 slots on this ABI) and
   adds bounded metadata, control scratch and up to 16 descriptors. Rust
   borrows queued vectors and encodes one datagram at a time, including
   an extra bounded wrapper for EPP. Budget stacks and kernel buffers too.
   The write counters are simultaneous Linux process `write_bytes`
   snapshots including setup and captures. Earlier peer exits can reduce
   sampled totals. They cannot establish a storage saving.

### Meter correction

Two initial attempts failed the ciphertext uniqueness check. The diagnostic
run saw the ninth ciphertext twice at node 50 after successful application
delivery. The packet meter had concatenated TCP payloads without their
sequence numbers. It now accounts for every IP transmission, but counts
an overlapping TCP byte only once for arrival timing after verifying byte
equality on the same flow. It rejects gaps, conflicting overlaps, a source
port change, duplicate application markers and capture drops. The final
sweep recorded 34,024 repeated TCP bytes. Only successful runs after this
correction are included. Tests cover wraparound and application repeats.

## Configuration

The fixed-route [C](../integration/mixed_cla_peer.c) and
[Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/548ddae522385de10cf7897f4bf891340cb5c191/examples/mixed_cla_peer.rs)
peers accept `BPLTP_TX_SESSIONS=1..16` per outduct. Default 1 preserves
the existing sender. Above 1 reserve at least that many
`BPLTP_FORWARD_SLOTS` (up to 64) and size the adjacent
`BPLTP_RX_SESSIONS` accordingly. Use the driver's switches below to
select a common profile. Incompatible alternate ION report ports and
Rust's separate socket reuse switch are rejected in concurrent mode.

The C `BP_LtpSendWindow` and Rust `Outduct::send_window` APIs target
single-segment all-red LTP/UDP and LTP/EPP. Each session has independent
identifiers, a checkpoint deadline and a retry budget. Valid reports
may arrive in any order. Only still-pending sessions retry. Cancellation
or exhaustion fails the group, possibly after partial delivery. LTP
reports cannot release BP custody. No segmentation policy, native cFS
scheduler or durable custody rule changed. The lab checks actual FIFO
delivery. Independent sessions do not guarantee arrival order under
arbitrary packet loss.

## Reproduction and scope

Follow the [previous build recipe](alma-forward-queues.md#reproduction)
with this integration revision and its submodules, [Rust 548ddae](https://github.com/banderson777/bpsec-bplib-rust/commit/548ddae522385de10cf7897f4bf891340cb5c191),
HDTN 5fce01b7 and ION 235b8020. AlmaLinux 10.3 x86-64 ran on four shared
vCPUs with variable available RAM and XFS. Both moving links use the
[same geometry](alma-forward-queues.md#implementation-and-test-conditions).
The driver exercises forced source restart after initial connection refusal,
a one-second custody retry and one-second LTP checkpoint/report timers.
After submission it awaits the signed return without periodically
resubmitting the offer. There was no deliberate loss of a signed signal
or destination power failure.

Each pair of passes swaps C and Rust assignments at nodes 17–28. The
four-session groups have three pairs each, controls one pair each.
Runs were sequential by configuration on a shared development platform.
Some short regression, build and external relay checks overlapped the
orbital sweep. The sustained CLA sweep followed the orbital tests.
Do not infer a language ranking from small CPU or timing differences.

```bash
set -euo pipefail
umask 077
cd "$C"
mkdir "$T/sessions"
peers=(--c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer")
args=("${peers[@]}" --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H"
      --secure-endpoint "$T/peers/target/release/examples/secure_relay")
for config in '4 16 3' '1 16 1' '2 16 1' '4 4 3'; do
    read -r tx window rounds <<< "$config"
    python3 demo/test_orbit_custody.py "${args[@]}" --routed --forward-slots 16 \
        --tx-sessions "$tx" --rx-sessions 4 --window "$window" --rounds "$rounds" \
        > "$T/sessions/alma-session-s${tx}w${window}.json"
done
python3 demo/report_session_windows.py "$T/sessions"
python3 demo/test_session_report.py
for test in test_ltp_windows test_forward_queue; do
    unshare --user --map-root-user --fork python3 "demo/$test.py" "${peers[@]}"
done
```

Offline replay uses [1/16](alma-session-s1w16.json), [2/16](alma-session-s2w16.json),
[4/16](alma-session-s4w16.json) and [4/4](alma-session-s4w4.json) with
`python3 demo/report_session_windows.py docs`. Both mixed peers passed
live duplicate, reordered, malformed and incomplete report checks,
selective retry, cancellation, invalid settings and bounded FIFO tests.
The two native C LTP tests and 93 Rust library and window tests passed
on AlmaLinux. Ubuntu Rust release tests passed 209 with two driver-only
cases ignored. The minimal library build passed.

New work and measurements are available under Apache-2.0. Third-party
components retain their licenses.
