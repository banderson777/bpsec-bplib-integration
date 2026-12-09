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

## Larger workloads

Use `--bundles` to set the number of 4 KiB data chunks. The harness adds a
completion record. Source pacing is configurable through the BPNode
environment. For example, this workload offers up to four records per feed
interval with a 400 ms minimum interval.

```bash
BPNODE_DEMO_FEED_BATCH=4 BPNODE_DEMO_FEED_DELAY_MS=400 \
  python3 demo/measure_five_node.py "$SCRATCH_CHECKOUT/demo/test_five_node.py" \
  "$PROFILE_BUILD" "$PROFILE_RUN" 49500 --bundles 120
```

Compare the measured rate of distinct source egress attempts with configured
pacing. The completion record is included. Source storage call counts also
include repeated and unsuccessful calls. The output includes application
goodput, time from the last new source send to delivery, and each node's send and
storage flush p95 and p99. Correlated relay records provide residence
p95 and repeated egress attempts. The observer samples SQLite custody
counts every 200 ms and writes `custody-samples.jsonl` for successful runs
and timed-out runs with samples. Time is relative to the first custody sample. These are sampled peaks of committed custodial
records. They do not include the transport or in-memory work queues.

### 120-chunk WSL loopback sweep

Each trial used 15 segments and 491,520 application bytes. Rates include the
completion record. These are single trials with the instrumented idle-poll
build and the same 150-second harness deadline.

| Source batch / minimum gap | Distinct source sends/s | Delivery time | Goodput | Relay 3 sampled peak custody |
| --- | ---: | ---: | ---: | ---: |
| 1 / 400 ms | 2.47 | 49.34 s | 9,961 bytes/s | 52 |
| 4 / 400 ms | 3.94 | Deadline exceeded | — | At least 121 |
| 8 / 0 ms | 5.48 | 22.91 s | 21,450 bytes/s | 121 |

Both completed trials verified the exact bytes and released custody on all
five nodes. The deadline trial wrote 107 of 120 data receipts and recorded
940 repeated data send calls at relay 3. The fastest trial recorded one
repeat at that relay. Its relay 3 storage flush p95 was 15.0 ms, send-call
p95 was 200.7 ms, and ingress-to-first-egress p95 was 385.5 ms.

The non-monotonic result calls for repeated trials at each pacing setting.
Trace custody signal send, receipt, and database release alongside data
retries. That will show whether retry scheduling or delayed custody
processing explains the sustained backlog before changing commit batching.

The destination-restart harness deliberately switches the source to one
record per feed with a 1,000 ms minimum delay. A 120-chunk restart trial
used a 90-second deadline and timed out after 87 receipts. That deadline
was shorter than the configured minimum feed span. A 24-chunk rerun with
a 75-second deadline finished in 27.03 seconds, delivered all 98,304 bytes
exactly, and released custody. The time from the last new source send to
completed delivery was 1.12 seconds. This case restarts the destination
after its first receipt. Link impairment and intermediate relay outage
measurements are separate from these loopback results.

### Five-node 16 MiB endurance run

The C/cFS fixture staged 4,096 chunks of 4,096 bytes and one completion record.
Source feed used eight ADUs per scheduler tick with zero added delay, and the
deadline was 1,200 seconds. The baseline delivered 281 chunks before timeout.
With source custody pacing, TCP_NODELAY, bounded egress work during ingress
and a 30-second retransmission timeout, the next run reached 2,850 receipts
and published nine of 15 segments. Its mission still used the default queue
depth and storage load batch.

Rebuilding with both BPLIB_QM_TX_QUEUE_DEPTH and BPLIB_STOR_LOADBATCHSIZE set
to 64 delivered all 15 segments byte for byte and drained custody on every
node. The source custody window was 32. This is a single successful loopback
trial of the combined configuration. The independent effect of each limit
and behavior over multi-hour contacts remain unmeasured.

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
