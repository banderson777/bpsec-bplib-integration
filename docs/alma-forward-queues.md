# Concurrent reception and LTP forwarding on the 20-node route

The [session-window follow-up](alma-session-windows.md) tests simultaneous
LTP sessions and measures delay on the return path.

**The queue let the upstream sender finish early at node 19. The two
moving links still determined when delivery finished.** With a 16-record
custody window, 16 slots cut the median time to receive the full burst at
node 19 from 4,117 to 72 ms. The median step from node 18 to 19 fell from
3,030 to 1.05 ms. The time through final verified custody release changed
by only about 2 ms. All 256 encrypted records across 16 passes were
delivered, reopened and released with zero pending at the source.

![Burst progress at three queue capacities](alma-forward.svg)

## Where the wait went

* Node 19 read all 16 frames while its first LTP transfer was outstanding.
  Across the three passes per assignment, median burst receive completion
  was 63.34 ms with C at node 19 and 81.52 ms with Rust, versus single
  serial observations of 4,115.67 and 4,118.43 ms respectively. Each
  assignment also swaps other relays. The wide 55.5–140.4 ms range at
  16 slots includes upstream variation.
* Sixteen slots moved the wait into the forwarding FIFOs. Frames waited
  a median 2.017 s at node 19 and 0.997 s at node 20. With two slots each
  of those nodes stalled 14 times per pass. The data queues after node 20
  never exceeded one frame. The reverse workers peaked at two frames.
* Each of the two 256 kbit/s forward links lost a packet before acquisition
  in every pass. Payload serialization alone costs 128 ms per record per
  link. The 16-slot run gained about a second by node 20, but the second
  acquisition and serialization left the burst at node 21 at about 4.39 s
  for all three capacities. Increasing the buffer alone offers little
  reason to expect faster completion on this route.
* With four outstanding offers, the source waited for signed returns to
  send more. Node 19 peaked at four frames and took 4.34 s to receive the
  last one despite quick individual reads. That setting traded lower
  per-record release latency for lower overall throughput.

For burst absorption on this workload, use 16 slots at the first moving
outduct if RAM allows. Keep serial mode for minimal thread overhead.
These sequential runs on a shared development host used fresh serial and
two-slot controls with one pass per layout and three per layout for each
16-slot configuration. Small differences in CPU, memory and end-to-end
rate are descriptive. No sustained-rate improvement is established.

## Measurements

Column headings give **queue slots / custody window**. Each pass sends
16 × 4,096 bytes. Rates and elapsed times are separate medians of per-pass
measurements. Latency quantiles pool individual records. Resource peaks
are maxima over samples and passes. Run order was 16/16, 16/4, 2/16, 0/16.

| Measure by slots / window | 0 / 16 | 2 / 16 | 16 / 16 | 16 / 4 |
|---|---:|---:|---:|---:|
| Passes | 2 | 2 | 6 | 6 |
| Node 19 last receive, ms | 4,117.05 | 3,899.85 | 72.04 | 4,340.88 |
| Node 50 last arrival, ms | 4,395.05 | 4,393.69 | 4,393.50 | 5,026.82 |
| Verified release, kbit/s | 117.48 | 117.51 | 117.52 | 102.88 |
| Including restart, kbit/s | 95.92 | 95.95 | 95.96 | 85.97 |
| All nodes, CPU ms | 214.40 | 218.54 | 220.89 | 274.76 |
| All nodes, % of one core | 4.80 | 4.90 | 4.95 | 5.36 |
| C CPU ms | 54.96 | 57.90 | 56.47 | 81.22 |
| Rust CPU ms | 102.88 | 105.57 | 107.42 | 137.48 |
| ION CPU ms | 38.76 | 38.54 | 39.51 | 39.91 |
| HDTN CPU ms | 17.80 | 16.53 | 18.65 | 17.57 |
| Destination read p50 / p95, ms | 3,314.20 / 4,337.15 | 3,332.20 / 4,328.74 | 3,299.44 / 4,334.06 | 555.13 / 2,686.04 |
| Verified release p50 / p95, ms | 3,383.25 / 4,400.89 | 3,434.25 / 4,397.95 | 3,367.92 / 4,401.57 | 623.77 / 2,751.97 |
| Signed response p50 / p95, ms | 66.46 / 79.65 | 76.49 / 152.61 | 67.88 / 86.56 | 68.25 / 83.46 |
| Step into 19 p50 / p95, ms | 3,030.21 / 4,055.95 | 2,806.29 / 3,760.51 | 1.05 / 1.13 | 0.94 / 1.13 |
| Step into 20 p50 / p95, ms | 137.48 / 1,138.25 | 278.61 / 1,266.82 | 2,154.36 / 3,173.14 | 409.54 / 1,540.70 |
| Step into 21 p50 / p95, ms | 137.23 / 1,137.41 | 277.69 / 1,138.30 | 1,135.11 / 1,137.73 | 137.11 / 1,138.24 |
| Ready PSS, KiB | 103,698 | 103,796 | 103,774 | 103,835 |
| Max PSS, KiB | 104,184 | 104,297 | 104,992 | 108,414 |
| Max RSS, KiB | 395,796 | 396,056 | 401,924 | 419,980 |
| Max threads | 142 | 149 | 149 | 150 |
| Max file descriptors | 521 | 521 | 524 | 543 |
| Max bytes written | 5,427,200 | 5,427,200 | 5,431,296 | 5,476,352 |

### FIFO pressure by direction and node

| Peak / total stalls / median wait ms | 0 / 16 | 2 / 16 | 16 / 16 | 16 / 4 |
|---|---:|---:|---:|---:|
| Data 19 | — | 2 / 28 / 140.415 | 16 / 0 / 2,017.038 | 4 / 0 / 271.041 |
| Data 20 | — | 2 / 28 / 139.864 | 9 / 0 / 997.444 | 4 / 0 / 0.141 |
| Data 21 | — | 1 / 0 / 0.125 | 1 / 0 / 0.115 | 1 / 0 / 0.147 |
| Data 22 | — | 1 / 0 / 0.088 | 1 / 0 / 0.078 | 1 / 0 / 0.086 |
| Return 20 | — | 2 / 13 / 0.147 | 1 / 0 / 0.065 | 1 / 0 / 0.078 |
| Return 21 | — | 1 / 0 / 0.050 | 1 / 0 / 0.045 | 1 / 0 / 0.051 |
| Return 22 | — | 1 / 0 / 0.050 | 1 / 0 / 0.044 | 1 / 0 / 0.054 |
| Return 23 | — | 1 / 0 / 0.050 | 1 / 0 / 0.049 | 1 / 0 / 0.053 |

### Route progress in kbit/s

| Hop · destination · last CLA | 0 / 16 | 2 / 16 | 16 / 16 | 16 / 4 |
|---|---:|---:|---:|---:|
| 1 · 11 · TCPCLv4 | 9,692.10 | 8,898.93 | 8,667.90 | 120.87 |
| 2 · 12 · TCPCLv4 TLS | 9,605.66 | 8,802.90 | 8,588.06 | 120.85 |
| 3 · 13 · STCP | 9,597.52 | 8,795.56 | 8,580.04 | 120.85 |
| 4 · 14 · BP/UDP | 9,543.52 | 8,741.65 | 8,523.76 | 120.84 |
| 5 · 15 · TCPCLv3 | 9,518.89 | 8,721.54 | 8,506.57 | 120.83 |
| 6 · 16 · BP/UDP | 9,470.24 | 7,405.10 | 7,574.42 | 120.82 |
| 7 · 17 · STCP | 9,416.46 | 7,371.98 | 7,542.01 | 120.81 |
| 8 · 18 · BP/EPP | 9,339.04 | 7,294.79 | 7,462.80 | 120.79 |
| 9 · 19 · BP/EPP | 127.35 | 134.47 | 7,352.25 | 120.78 |
| 10 · 20 · LTP/UDP | 123.24 | 125.54 | 160.98 | 107.30 |
| 11 · 21 · LTP/UDP | 119.40 | 119.41 | 119.39 | 104.40 |
| 12 · 22 · LTP/EPP | 119.38 | 119.40 | 119.38 | 104.38 |
| 13 · 23 · LTP/EPP | 119.37 | 119.39 | 119.37 | 104.38 |
| 14 · 24 · STCP | 119.36 | 119.38 | 119.37 | 104.37 |
| 15 · 25 · TCPCLv4 | 119.33 | 119.37 | 119.36 | 104.34 |
| 16 · 26 · TCPCLv4 | 119.31 | 119.35 | 119.34 | 104.32 |
| 17 · 27 · STCP | 119.31 | 119.34 | 119.34 | 104.31 |
| 18 · 28 · TCPCLv4 | 119.29 | 119.33 | 119.33 | 104.30 |
| 19 · 50 · STCP | 119.29 | 119.33 | 119.33 | 104.30 |

### Useful byte-hop efficiency in percent

| Forward and return IPv4 traffic | 0 / 16 | 2 / 16 | 16 / 16 | 16 / 4 |
|---|---:|---:|---:|---:|
| TCPCLv4 | 61.52 | 61.52 | 61.52 | 61.47 |
| TCPCLv4 TLS | 50.88 | 50.87 | 50.88 | 50.76 |
| STCP | 86.25 | 86.28 | 86.24 | 86.14 |
| BP/UDP | 91.38 | 91.37 | 91.38 | 91.38 |
| TCPCLv3 | 84.10 | 84.09 | 84.10 | 83.76 |
| BP/EPP | 91.63 | 91.63 | 91.63 | 91.63 |
| LTP/UDP | 79.51 | 80.59 | 81.70 | 81.70 |
| LTP/EPP | 86.08 | 86.08 | 86.08 | 86.08 |
| All links | 77.04 | 77.14 | 77.25 | 77.18 |

## What the counters mean

1. **CPU.** CPU seconds cover the measured exchange, summed over the node
   processes and their helpers. Percent uses one vCPU as the denominator.
   The controller, link emulator, retry wait and teardown are excluded.
   Only Rust also runs the two security endpoints. The groups differ in
   size and function, so their totals cannot rank the languages.
2. **Adjacent latency.** The [link CSV](alma-forward-links.csv) records p50
   and nearest-rank p95 for the difference between consecutive observations
   of each bundle. A step can include waiting in the previous node. The
   elapsed time to the last arrival starts at the first handoff after
   restart. C and Rust timestamp native receive completion. For ION, HDTN
   and node 50 the meter locates the last unique ciphertext bytes at the
   kernel. See [timestamp boundaries](alma-return.md#measurement-boundaries).
   Response time includes destination processing, signed return and source
   verification. It starts after the controller checks the encrypted frame.
3. **Bandwidth.** Each prefix rate divides 524,288 useful bits by elapsed
   seconds to that receiver, including any source window stalls. It measures
   burst goodput. Each step change compares cumulative rates in the same pass.
   Efficiency divides useful forward byte-hops by observed IPv4 bytes on
   both routes including protocol feedback, retries and signed returns.
   It counts an emulated crossing once and excludes RF framing.
4. **Memory.** Ready is the initialized cohort during retry wait. Peak is
   the largest sample with roughly 75 ms resolution. PSS apportions shared
   pages and RSS counts them in each process. Short spikes can be missed.
5. **Bottlenecks.** The [worker CSV](alma-forward-workers.csv) separates
   receipt to send start, including test capture, from the blocking send
   through completion. A stall counts a credit request that could not
   complete immediately. Peak counts accepted frames still awaiting send
   completion, including the active one. A slot reserved during an empty
   read consumes credit but has no frame yet.
6. **Security.** SELinux was enforcing and the guest FIPS flag was set.
   The original source and all 81 processes in each replacement cohort
   were checked in `container_t` with a common MCS category pair per run.
   An otherwise readable file with different categories was denied. This
   confines the node cohort together. The driver and emulator run outside
   it. No claim of per-node isolation, `bpnode_t` execution or FIPS module
   certification is made. Only the endpoints hold payload keys. Each pass
   rejected a modified BCB and signed custody signal, checked 240 protected
   field/CTEB and 240 BIB comparisons, and verified delivery and release.
7. **Deployment resources.** Eight eligible directional processes each add
   one thread. Plan for stacks, channels, sockets and CLA state in addition
   to frames. At 16 slots a C ring reserves 272,128 bytes on this ABI
   (16 × 17,008 including lengths). Rust transfers owned vectors with a
   17,000-byte frame limit. Memory touched depends on actual frame sizes.
   File descriptor and write peaks cover the sampled processes. Writes are
   Linux `write_bytes` counters including setup and lab captures. Flash
   endurance would require separate measurements. A full queue pauses reads. UDP may drop
   traffic once socket buffers fill. On a small platform size the queue
   against the allowed burst, RAM and scheduling budget before enabling it.

## Implementation and test conditions

The [C peer](../integration/mixed_cla_peer.c) uses a fixed FIFO ring and
POSIX semaphores. The [Rust peer](https://github.com/banderson777/bpsec-bplib-rust/blob/8bc86ab89a471110d6bf738a25d7a5f89f7f139c/examples/mixed_cla_peer.rs)
uses a scoped worker and bounded frame and credit channels. In both, the
original thread reserves a slot before receiving. One worker owns the
outgoing LTP or LTP/EPP link and sends in FIFO order. Completion returns
the credit. The batch drains and joins before success. Transfer failures
fail the peer. A Rust receive already in progress may wait for its native
timeout. This separates reception and forwarding in the fixed-route mixed
peers. It leaves production cFS scheduling and the number of simultaneous
sessions per outduct unchanged.

Use `BPLTP_FORWARD_SLOTS` with a peer directly. Unset or `0` preserves serial
operation. Values 1 through 64 include the active send, so one slot allows
no read-ahead. The orbital driver sets this from `--forward-slots` and
requires `--routed` for positive values. The source custody window is
independent. Relay queues are volatile. The source retains durable offers
through a forced restart until authenticated positive acceptance from the
destination over all 19 reverse hops. The destination commits and publishes
before signing. The test checks all 16 records on reopen.

AlmaLinux 10.3, x86-64 kernel 6.12.0-264.25.1.el10_3.x86_64, four shared
vCPUs, 7,762,768 KiB reported RAM and XFS. The [orbital model](alma-orbit.md)
uses 100 km altitude, 4° station separation, 5° elevation mask, 80× motion,
light-time propagation and 256 kbit/s in each direction on both moving
links. Other hops use loopback. Each run alternates C and Rust assignments
at nodes 17–28. Nodes 13, 15 and 16 use ION, 14 uses HDTN, and 10–12
and 50 use Rust. This fixed route exercises all eight CLA profiles.

LTP checkpoint and report timers and the custody retry deadline remain
1,000 ms. The source retries the persisted offer after an initial refusal
and restart. After successful submission the harness waits for the signed
return without periodic custody resubmission. The test exercises forward
acquisition outages on both moving hops. It does not induce loss of a
signed return, a reverse outage, a sink crash or a power cut.

## Reproduction

Follow the [build prerequisites](alma-return.md#reproduction) through
`secure_relay` with this integration revision and its pinned submodules,
[Rust 8bc86ab](https://github.com/banderson777/bpsec-bplib-rust/commit/8bc86ab89a471110d6bf738a25d7a5f89f7f139c),
[HDTN 5fce01b7](https://github.com/banderson777/HDTN/commit/5fce01b7b0631b077033f89436a57cf1bd2e8cbc)
and [ION 235b8020](https://github.com/banderson777/ION-DTN/commit/235b8020127843b9fde48fe1ad9ce053dfcdafa4).
Rebuild both port-bound peers. Use an authorized guest account with private
network and mount namespaces, MCS labeling and `container_t` transitions.

```bash
set -euo pipefail
export T
umask 077
cd "$C"
mkdir "$T/forward"
peers=(--c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer")
args=("${peers[@]}" --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H"
      --secure-endpoint "$T/peers/target/release/examples/secure_relay")
unshare --user --map-root-user --fork python3 demo/test_forward_queue.py "${peers[@]}"
for config in '16 16 3' '16 4 3' '2 16 1' '0 16 1'; do
    read -r slots window rounds <<< "$config"
    python3 demo/test_orbit_custody.py "${args[@]}" --routed --forward-slots "$slots" \
        --window "$window" --rounds "$rounds" > "$T/forward/alma-forward-q${slots}w${window}.json"
done
python3 demo/report_forward_queues.py "$T/forward"
python3 demo/test_forward_report.py
cmake --build "$T/peers/build" --target ltp_reply_regression
unshare --user --map-root-user --net --fork bash -ec \
    'ip link set lo up; ctest --test-dir "$T/peers/build" -R "^ltp(_reply)?_regression$" --output-on-failure'
```

Offline replay uses `python3 demo/report_forward_queues.py docs` with
[16/16](alma-forward-q16w16.json), [16/4](alma-forward-q16w4.json),
[2/16](alma-forward-q2w16.json) and [serial](alma-forward-q0w16.json).
The [driver](../demo/test_orbit_custody.py) validates each worker log
before exporting only aggregate counts and relative timings. The report
checks the full route and rejects missing workers, invalid bounds and
incomplete trials.

The live queue tests passed 640 records in both directions combined,
including wraparound, LTP/EPP, serial and 1, 2 and 64 slots. Both peers
rejected six invalid settings each. Suppressing reports with two slots
stopped admission at two and produced a failing exit. Native LTP and reply
tests passed after updating the reply fixture for synchronous sends with
the current ticket API and trapping unexpected deferred completion.
AlmaLinux also passed 91 Rust library tests and 16 orbital reporting
checks. Ubuntu and AlmaLinux regenerated identical CSVs and SVG.
Ubuntu Rust release tests passed 207 with two driver-only cases ignored.
The no-default-features library check passed.

New code and measurements are available under Apache-2.0. Third-party
components retain their own licenses.
