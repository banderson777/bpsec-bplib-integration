# Measuring native BPNode stage latency

Use a disposable recursive C integration checkout on Linux with the native
build dependencies prepared. The instrumentation script edits four source
files in that checkout. Run it once, then rebuild the mission before launching
any node. Keep a separately built uninstrumented mission for comparison.

```bash
python3 demo/profile_node_build.py "$SCRATCH_CHECKOUT"
python3 "$SCRATCH_CHECKOUT/demo/five_node.py" build --build-dir "$PROFILE_BUILD"
python3 "$SCRATCH_CHECKOUT/demo/test_five_node.py" --build-dir "$PROFILE_BUILD" --run-dir "$PROFILE_RUN" --port-base 49500
python3 demo/summarize_node_profile.py "$PROFILE_RUN"/node*.log > node-performance.csv
```

Individual terminals work too. Redirect each node's stderr to its own file
and pass those files to the summarizer. Each timing line gives the node,
function, inclusive elapsed nanoseconds and monotonic start time.
The CSV groups call counts, cumulative milliseconds, median, nearest-rank
p95 and maximum by node and function.

| Function | What the measurement includes |
| --- | --- |
| TCPCLA_Receive or TryReceive | Contact read, idle polling, timeouts and receive processing |
| BI_RecvFullBundleIn | Bundle decode, validation and ingress dispatch |
| STOR_StoreBundle | Admission to storage, including any synchronous flush |
| STOR_FlushPendingUnlocked | Pending storage batch processing |
| STOR_EgressForID | Searching for and releasing eligible bundles for a contact or channel |
| BPNode_DemoWire | Demo endpoint security and application handling in either direction |
| TCPCLA_Send | Convergence-layer send including serialization and acknowledgment waits |

Calls can overlap across workers and nest within storage operations. Stage
totals cannot be added to obtain bundle residence time. Samples include
administrative traffic, unsuccessful calls and empty polls. Per-call logging
adds scheduling and I/O overhead. Collect an uninstrumented control and
repeat on representative link and storage hardware before setting thresholds.

## Changes to evaluate

Start with the CLA input scheduler. When no complete bundle or readable socket
is available, return promptly from the scheduled poll. Preserve the frame
deadline once reception starts and service queued inbound transfers first.
Compare send-tail latency and delivery under simultaneous traffic in both
directions. Check timeout, disconnect, custody retry and restart cases.

For a higher input rate, sweep the storage batch size and measure durable
commit latency, peak queued bytes and goodput. Keep upstream custody acceptance
behind the durable commit. A timed-out receive includes idle time, and a slow
send can include remote scheduling. Compare neighboring node traces before
attributing either delay to local CPU or SQLite.

## Comparing scheduled receive policies

For each instrumented build, use a fresh run directory and an unused port
range. The measurement starts at node 1's first store call and ends when
the observer sees node 5's completed output (10 ms polling interval). The
harness separately waits for custody release and verifies the reconstructed
bytes. Run each trial separately on the same host.

```bash
python3 demo/measure_five_node.py "$SCRATCH_CHECKOUT/demo/test_five_node.py" "$PROFILE_BUILD" "$PROFILE_RUN" 49500
python3 demo/bundle_residence.py "$PROFILE_RUN"/node*.log > residence.csv
```

The residence CSV joins the first ingress and first attempted egress of a
data bundle on the same node. The interval includes time queued between
workers. Send-call duration separately includes the acknowledgment wait.
Repeated attempts appear in the egress count. Blank intervals identify
unmatched or out-of-order observations, including locally sourced and
locally delivered data. The local diagnostic key hashes the primary block
of a bounded lab bundle. Identical primaries or a hash collision can merge
observations. Analyze one run per CSV.

On WSL loopback, two trials per policy used three segments, seven records
and 17,017 application bytes. Trial order was idle poll, blocking, blocking,
idle poll. Both instrumented builds used the same underlying native mission.
The published baseline is integration commit `c682794`. The idle-poll build
uses the scheduled receive change in this revision.
The scheduled receive change checks for queued transfers or socket readiness
before entering the existing frame read with its deadline.

| Receive policy | Delivery seconds | Application bytes/s | Relay 3 send p95, ms |
| --- | --- | --- | --- |
| Blocking | 17.72, 8.65 | 961, 1,968 | 2,406, 2,003 |
| Idle poll | 1.83, 1.63 | 9,297, 10,470 | 201, 167 |

All four runs delivered exact bytes and released custody. A separate idle-poll
run dropped a custody signal at node 3 and recovered. A destination-restart
run matched all seven primary fingerprints on node 3 with one ingress and
one egress attempt each. First ingress to first egress ranged from 2.52 to
6.69 ms there. These small instrumented trials measure latency on the lab
workload. Saturation throughput and performance under mission link delays
require larger repeated runs. The native C integration suite passed all 39
tests with idle polling enabled, including partial-frame handling and
bidirectional transport.

### BPNode worker pacing

Set `BPNODE_WORKER_SLEEP_MS` before launching a node. Both native cFS BPNode
implementations default to 1 ms. Set 0 to disable worker pacing.

```sh
export BPNODE_WORKER_SLEEP_MS=125
```

C accepts decimal milliseconds through 4,294,967,295, the OSAL task-delay
argument limit. It paces each child work cycle and checks for shutdown between
slices of at most 100 ms. Rust uses the same limit and slice size for ingress and egress pacing.
A stop signal wakes the Rust workers immediately. Invalid settings fail startup.
Longer waits can reduce polling frequency and throughput and increase
queueing latency. Link and protocol timeouts are independent.
