# LTP control and signed custody priority on the AlmaLinux orbital route

**Priority shortened the wait for signed custody release.** At four
transmit sessions and 16 outstanding offers, verified goodput increased
from **100.88 to 117.48 kbit/s** (+16.5%) and p95 signed response fell
from **548 to 87 ms** (−84%). The last payload reached node 50 in 4.391 s
versus 4.378 s with FIFO. The gain comes from clearing the reverse path.
We used the same 256 kbit/s per physical direction and one-second timers.

![Median signed response by record, four sessions and 16 offers](alma-priority.svg)

All 20 passes across C, Rust, HDTN and ION delivered 320 encrypted
4 KiB records in total. Every signed acceptance came back over 19 hops.
No custody offers remained pending. For the separate two-node adapter
measurements see [why Rust sometimes trailed C](alma-stream-diagnosis.md).

## How the priority works

Both mixed peers opt in with `BPLTP_PRIORITY=1` (unset or 0 disables it).
C uses `BP_LtpSetThreadTraffic` and Rust uses `ltp::set_thread_traffic`
in the peer and its forwarding worker. Each dedicates its reverse route
to signed custody signals. Ordinary all-red data including checkpoints
uses CS0, data on that signal route including retries uses CS4 (DSCP 32)
and LTP control traffic including reports, acknowledgments and cancels
uses CS5 (40). This applies to LTP/UDP and LTP/EPP. A mark grants no
authority. Only deploy this mapping on trusted, dedicated routes.

The orbital link emulator checks the IPv4 mark against the socket's
route and segment type. Each direction has three FIFO queues. At each
packet boundary it calls the physical sender's native C or Rust selector
from a trusted local build. Control goes first. Waiting custody gets a
turn after four consecutive controls, subject to the bulk service bound.
Waiting bulk data gets a turn after eight consecutive priority packets.
Nothing interrupts a packet already serializing. Queued and in-flight
packets share the 256-packet emulator bound. All classes consume the
same transmission budget including IP and UDP headers.

The default driver policy is `off`. Both `fifo` and `priority` enable
classification and metering. Only the latter reorders packets. This
changes C and Rust LTP marking and the scheduling of the shared modeled
links. A physical radio or host traffic controller still needs a matching
queue discipline. No system qdisc, native cFS scheduler, ION or HDTN
configuration was changed to give priority.

## What blocked the response

A signed acceptance from 21 to 20 needs an LTP report from 20 to 21.
Under FIFO that report could wait behind several large forward data
packets. Each 4 KiB payload alone takes 128 ms to serialize. Until the
report returns the reverse worker can remain busy, and the destination
driver waits for verified release before consuming another record.

On **20 → 21**, priority advanced 112 of 192 control packets ahead of
older traffic at four sessions and 16 offers. Worst control queue wait
fell from 534 to 135 ms. The median first reverse send at node 21 fell
from 533 to 123 ms. The median signed response stayed near 68 ms.
The benefit was concentrated in the slow responses early in the pass.
The return lanes had no competing bulk payloads, so the orbital run
demonstrates control overtaking data. Custody overtaking bulk was
tested independently with mixed ready queues.

The first table counts control advances and reports packet-weighted
mean and maximum queue wait on 20 → 21. Reverse send and final release
are medians across passes. Windows count outstanding custody offers.

| Policy / window | Control advances | Control mean ms | Control worst ms | First reverse send ms | Signed release s |
|---|---:|---:|---:|---:|---:|
| FIFO ×4 / 16 | 0 of 192 | 150.32 | 534.18 | 532.73 | 5.197 |
| Priority ×4 / 16 | 112 of 192 | 99.68 | 134.57 | 122.72 | 4.463 |
| Priority ×1 / 16 | 0 of 64 | 56.42 | 124.94 | 123.43 | 4.475 |
| Priority ×2 / 16 | 14 of 64 | 84.98 | 132.95 | 126.08 | 4.477 |
| FIFO ×4 / 4 | 0 of 64 | 53.16 | 392.74 | 398.53 | 5.234 |
| Priority ×4 / 4 | 6 of 64 | 53.99 | 133.35 | 125.12 | 5.112 |

### Seven-metric comparison

| Measure by policy × sessions / window | FIFO ×4 / 16 | Priority ×4 / 16 | Priority ×1 / 16 | Priority ×2 / 16 | FIFO ×4 / 4 | Priority ×4 / 4 |
|---|---:|---:|---:|---:|---:|---:|
| Passes | 6 | 6 | 2 | 2 | 2 | 2 |
| Node 19 last receive, ms | 62.98 | 74.51 | 68.64 | 69.49 | 4,485.24 | 4,362.33 |
| Node 50 last arrival, ms | 4,378.21 | 4,391.02 | 4,394.20 | 4,403.44 | 5,168.33 | 5,044.37 |
| Verified release, kbit/s | 100.88 | 117.48 | 117.17 | 117.10 | 100.16 | 102.56 |
| Including restart, kbit/s | 84.57 | 95.91 | 95.72 | 95.67 | 84.06 | 85.73 |
| All nodes, CPU ms | 208.59 | 203.78 | 211.01 | 220.46 | 231.50 | 229.64 |
| All nodes, % of one core | 4.01 | 4.56 | 4.72 | 4.92 | 4.42 | 4.49 |
| C CPU ms | 55.70 | 51.09 | 55.40 | 59.45 | 67.35 | 65.83 |
| Rust CPU ms | 97.16 | 97.47 | 100.43 | 103.66 | 110.45 | 109.98 |
| ION CPU ms | 39.41 | 37.26 | 39.14 | 39.48 | 38.41 | 39.26 |
| HDTN CPU ms | 16.20 | 15.61 | 16.04 | 17.87 | 15.30 | 14.57 |
| Destination read p50 / p95, ms | 4,578.87 / 5,058.07 | 3,320.65 / 4,314.22 | 3,302.77 / 4,331.90 | 3,332.63 / 4,334.53 | 613.17 / 2,852.95 | 554.63 / 2,716.58 |
| Verified release p50 / p95, ms | 4,646.29 / 5,126.55 | 3,390.08 / 4,383.07 | 3,371.31 / 4,409.61 | 3,405.85 / 4,414.89 | 678.69 / 2,918.45 | 621.45 / 2,781.00 |
| Signed response p50 / p95, ms | 68.22 / 547.62 | 68.38 / 86.91 | 68.49 / 88.20 | 67.24 / 81.15 | 71.93 / 331.88 | 66.28 / 84.33 |
| Step into 19 p50 / p95, ms | 0.55 / 1.17 | 0.97 / 1.13 | 0.17 / 1.15 | 0.99 / 1.16 | 0.47 / 1.15 | 0.82 / 1.13 |
| Step into 20 p50 / p95, ms | 2,154.12 / 3,123.54 | 2,155.15 / 3,139.84 | 2,157.23 / 3,184.16 | 2,163.45 / 3,156.86 | 403.62 / 1,530.44 | 404.28 / 1,530.83 |
| Step into 21 p50 / p95, ms | 1,160.45 / 1,187.80 | 1,150.16 / 1,207.29 | 1,136.75 / 1,138.07 | 1,154.33 / 1,170.35 | 141.67 / 1,180.24 | 141.45 / 1,176.86 |
| Ready PSS, KiB | 103,571 | 103,384 | 103,620 | 102,996 | 102,910 | 103,434 |
| Max PSS, KiB | 104,417 | 104,673 | 104,584 | 103,927 | 108,517 | 108,422 |
| Max RSS, KiB | 405,096 | 402,736 | 399,488 | 397,228 | 415,100 | 415,156 |
| Max threads | 149 | 149 | 149 | 149 | 150 | 150 |
| Max file descriptors | 521 | 524 | 523 | 521 | 543 | 543 |
| Max bytes written | 4,276,224 | 5,443,584 | 5,427,200 | 5,427,200 | 5,476,352 | 5,476,352 |

### FIFO pressure by direction and node

| Peak / total stalls / median wait ms | FIFO ×4 / 16 | Priority ×4 / 16 | Priority ×1 / 16 | Priority ×2 / 16 | FIFO ×4 / 4 | Priority ×4 / 4 |
|---|---:|---:|---:|---:|---:|---:|
| Data 19 | 16 / 0 / 1,700.912 | 16 / 0 / 1,671.676 | 16 / 0 / 2,019.807 | 16 / 0 / 1,958.736 | 4 / 0 / 131.685 | 4 / 0 / 131.172 |
| Data 20 | 12 / 0 / 821.984 | 12 / 0 / 830.083 | 9 / 0 / 999.433 | 10 / 0 / 948.267 | 4 / 0 / 3.869 | 4 / 0 / 3.988 |
| Data 21 | 1 / 0 / 0.123 | 1 / 0 / 0.104 | 1 / 0 / 0.128 | 1 / 0 / 0.167 | 1 / 0 / 0.113 | 1 / 0 / 0.112 |
| Data 22 | 1 / 0 / 0.081 | 1 / 0 / 0.080 | 1 / 0 / 0.083 | 1 / 0 / 0.109 | 1 / 0 / 0.075 | 1 / 0 / 0.084 |
| Return 20 | 1 / 0 / 0.068 | 1 / 0 / 0.061 | 1 / 0 / 0.068 | 1 / 0 / 0.061 | 2 / 0 / 0.106 | 1 / 0 / 0.092 |
| Return 21 | 2 / 0 / 0.057 | 1 / 0 / 0.048 | 1 / 0 / 0.045 | 1 / 0 / 0.047 | 2 / 0 / 0.054 | 1 / 0 / 0.050 |
| Return 22 | 1 / 0 / 0.054 | 1 / 0 / 0.048 | 1 / 0 / 0.046 | 1 / 0 / 0.045 | 1 / 0 / 0.051 | 1 / 0 / 0.050 |
| Return 23 | 1 / 0 / 0.054 | 1 / 0 / 0.050 | 1 / 0 / 0.053 | 1 / 0 / 0.049 | 1 / 0 / 0.060 | 1 / 0 / 0.055 |

### Route progress in kbit/s

| Hop · destination · last CLA | FIFO ×4 / 16 | Priority ×4 / 16 | Priority ×1 / 16 | Priority ×2 / 16 | FIFO ×4 / 4 | Priority ×4 / 4 |
|---|---:|---:|---:|---:|---:|---:|
| 1 · 11 · TCPCLv4 | 8,806.47 | 8,126.85 | 8,039.17 | 8,675.27 | 116.95 | 120.27 |
| 2 · 12 · TCPCLv4 TLS | 8,733.63 | 8,043.81 | 7,965.41 | 8,597.73 | 116.94 | 120.26 |
| 3 · 13 · STCP | 8,725.71 | 8,036.92 | 7,959.82 | 8,590.59 | 116.93 | 120.26 |
| 4 · 14 · BP/UDP | 8,677.53 | 7,981.12 | 7,911.52 | 7,901.89 | 116.92 | 120.24 |
| 5 · 15 · TCPCLv3 | 8,657.44 | 7,963.07 | 7,894.83 | 7,886.10 | 116.92 | 120.24 |
| 6 · 16 · BP/UDP | 8,598.07 | 7,214.81 | 7,859.49 | 7,854.86 | 116.91 | 120.23 |
| 7 · 17 · STCP | 8,554.93 | 7,182.64 | 7,820.11 | 7,816.56 | 116.90 | 120.22 |
| 8 · 18 · BP/EPP | 8,460.58 | 7,123.10 | 7,762.03 | 7,784.86 | 116.90 | 120.20 |
| 9 · 19 · BP/EPP | 8,326.90 | 7,061.45 | 7,639.72 | 7,686.06 | 116.89 | 120.19 |
| 10 · 20 · LTP/UDP | 164.16 | 163.11 | 161.14 | 161.64 | 104.41 | 107.01 |
| 11 · 21 · LTP/UDP | 119.82 | 119.47 | 119.45 | 119.12 | 101.48 | 104.01 |
| 12 · 22 · LTP/EPP | 119.81 | 119.47 | 119.43 | 119.12 | 101.48 | 104.00 |
| 13 · 23 · LTP/EPP | 119.81 | 119.46 | 119.42 | 119.11 | 101.47 | 104.00 |
| 14 · 24 · STCP | 119.80 | 119.45 | 119.40 | 119.11 | 101.47 | 103.99 |
| 15 · 25 · TCPCLv4 | 119.78 | 119.44 | 119.37 | 119.10 | 101.46 | 103.97 |
| 16 · 26 · TCPCLv4 | 119.77 | 119.42 | 119.34 | 119.08 | 101.45 | 103.95 |
| 17 · 27 · STCP | 119.76 | 119.42 | 119.34 | 119.08 | 101.45 | 103.95 |
| 18 · 28 · TCPCLv4 | 119.75 | 119.40 | 119.32 | 119.07 | 101.44 | 103.94 |
| 19 · 50 · STCP | 119.75 | 119.40 | 119.31 | 119.06 | 101.44 | 103.94 |

### Useful byte-hop efficiency in percent

| Forward and return IPv4 traffic | FIFO ×4 / 16 | Priority ×4 / 16 | Priority ×1 / 16 | Priority ×2 / 16 | FIFO ×4 / 4 | Priority ×4 / 4 |
|---|---:|---:|---:|---:|---:|---:|
| TCPCLv4 | 61.51 | 61.52 | 61.52 | 61.52 | 61.47 | 61.47 |
| TCPCLv4 TLS | 50.88 | 50.87 | 50.88 | 50.88 | 50.75 | 50.75 |
| STCP | 85.26 | 86.28 | 86.24 | 86.26 | 86.14 | 86.14 |
| BP/UDP | 91.37 | 91.38 | 91.38 | 91.38 | 91.38 | 91.38 |
| TCPCLv3 | 84.65 | 84.10 | 84.10 | 84.10 | 83.95 | 83.79 |
| BP/EPP | 91.63 | 91.63 | 91.63 | 91.63 | 91.63 | 91.63 |
| LTP/UDP | 81.70 | 81.70 | 81.70 | 81.70 | 81.70 | 81.70 |
| LTP/EPP | 86.08 | 86.08 | 86.08 | 86.08 | 86.08 | 86.08 |
| All links | 77.06 | 77.25 | 77.25 | 77.25 | 77.19 | 77.18 |

## Reading the seven measurements

1. **CPU.** All node processes together spent 203.78 CPU ms with priority
   versus 208.59 ms with FIFO in the main comparison. A shorter exchange
   raised utilization from 4.01% to 4.56% of one vCPU. Controller and
   emulator CPU are excluded. Rust also runs endpoints, so totals reflect roles.
2. **Adjacent latency.** [Per-hop observations](alma-priority-links.csv)
   include forwarding delay. [Worker timings](alma-priority-workers.csv)
   separate queue wait from dispatch completion. A dispatch drains as a
   group. Record p50 and p95 pool samples. Times and rates per pass use
   medians. See [timing boundaries](alma-return.md#measurement-boundaries).
3. **Bandwidth.** Prefix rates use 524,288 useful bits from first handoff
   after restart to last arrival at each hop. Verified rate waits for
   source release. Including restart the latter rose from 84.57 to
   95.91 kbit/s. Useful byte-hops divided by observed bidirectional IPv4
   bytes changed little. Both LTP efficiencies were unchanged.
4. **Memory.** Peak sampled PSS rose 256 KiB to 104,673 KiB. RSS double
   counts shared pages. Sampling about every 75 ms can miss brief peaks.
5. **Bottlenecks.** [Directional counters](alma-priority-lanes.csv)
   record queue depth, waits, dispatches and advances by class. Count
   lane IP bytes once per direction, since the value repeats on each
   class row. Both moving links still encounter acquisition loss. Each
   of the 18 multi-session passes counted two checkpoint repeats.
   Single-session retries are unmetered. At four outstanding offers the
   smaller backlog leaves less opportunity for improvement (+2.4%).
6. **Security.** SELinux enforced `container_t` for the source and the
   81-process restarted cohort with shared MCS categories. The mismatched
   label check failed closed. The controller and emulator run separately.
   FIPS mode was on. This does not certify a module. Only endpoints had
   payload keys. Corrupted protection and forged acceptance were rejected.
   Persistent custody survived forced source restart. Release required
   destination commit, publication and a verified signed return. An LTP
   report cannot release custody. No deliberate destination power loss
   or signed-signal loss was injected.
7. **Deployment.** The main groups peaked at 149 threads, 521 versus
   524 open descriptors and 4.28 versus 5.44 MB written. Provision for
   peaks and measure storage on the target. One priority session reached
   117.17 kbit/s in two passes, close to four sessions at 117.48. On
   this contact plan start with one on memory-constrained nodes. Use
   priority when concurrency is needed for other contacts.

## Reproduction

Use this integration revision with its submodules and the
[confined build procedure](alma-forward-queues.md#reproduction) with
[Rust ee7238e](https://github.com/banderson777/bpsec-bplib-rust/commit/ee7238eadd63f3aa08bfc022eff11ea9dc53b293),
HDTN 5fce01b7 and ION 235b8020. Set `RUST_REPO` to the absolute Rust
source path. Retain the [session setup](alma-session-windows.md#reproduction-and-scope)
including the one-second custody retry and LTP checkpoint/report timers.
Each round swaps C and Rust at nodes 17–28. The AlmaLinux 10.3 x86-64
VM had four shared vCPUs, variable available RAM and XFS. Runs in two
isolated network namespaces were staggered by about 17 seconds. Some
builds and short probes overlapped. Expect variation on a shared host.
The following recipe runs configurations sequentially for isolation.

```bash
set -euo pipefail
umask 077
cd "$C"
export RUST_REPO
bash scripts/build_priority.sh "$T/selectors"
mkdir "$T/priority"
peers=(--c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer")
args=("${peers[@]}" --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H"
      --secure-endpoint "$T/peers/target/release/examples/secure_relay")
unshare --user --map-root-user --fork python3 demo/test_priority.py \
    "${peers[@]}" --priority-libs "$T/selectors"
for spec in 'fifo 4 16 3' 'priority 4 16 3' 'priority 1 16 1' \
            'priority 2 16 1' 'fifo 4 4 1' 'priority 4 4 1'; do
    read -r policy tx window rounds <<< "$spec"
    flags=(--link-policy "$policy")
    if [[ "$policy" == priority ]]; then flags+=(--priority-libs "$T/selectors"); fi
    python3 demo/test_orbit_custody.py "${args[@]}" --routed "${flags[@]}" \
        --forward-slots 16 --tx-sessions "$tx" --rx-sessions 4 \
        --window "$window" --rounds "$rounds" \
        > "$T/priority/alma-priority-${policy}${tx}w${window}.json"
done
python3 demo/report_priority.py "$T/priority"
python3 demo/test_priority_report.py
```

Replay the archived [FIFO 4/16](alma-priority-fifo4w16.json),
[priority 4/16](alma-priority-priority4w16.json),
[priority 1/16](alma-priority-priority1w16.json),
[priority 2/16](alma-priority-priority2w16.json),
[FIFO 4/4](alma-priority-fifo4w4.json) and
[priority 4/4](alma-priority-priority4w4.json) using
`python3 demo/report_priority.py docs`. The audit checks class counts,
sender identity, IP accounting, actual advances and session evidence.

Both native selectors passed conformance and live marking tests, and
both peers passed the session and forwarding queue regressions. Two
native C LTP tests and 94 Rust library and session tests passed on
AlmaLinux. Ubuntu Rust release tests passed 210 with two driver-only
cases ignored. The minimal library build passed.

New code and measurements are available under Apache-2.0.
Third-party dependencies retain their licenses.
