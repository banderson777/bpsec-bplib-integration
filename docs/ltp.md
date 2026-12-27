# Optional LTP convergence layer

The rover code, documentation and results are available under the [Apache License, Version 2.0](../LICENSE). See [NOTICE](../NOTICE) for third-party attribution.

See [checkpoint timing and launch pacing](alma-rover-checkpoints.md) for the fixed-timer rover results and AlmaLinux regression summary.
See [signed custody response scheduling](alma-rover-replies.md) for the updated pipeline results and fixed-timer comparison.
See [pipelined LTP sessions](alma-rover-pipeline.md) for transmit windows, receiver sizing, signed custody retry costs and command priority.
See [shared contact scheduling](alma-rover-contact.md) for rate limits, service weights, command reservations and lunar delays.
See [concurrent rover operation](alma-rover.md) for simultaneous science, suit relay and command delivery under one BP identity.
See [group commits and custody releases](alma-ltp-groups.md) for source and release limits, per-endpoint sync activity and simultaneous rover roles.
For the [SQLite write and transaction comparison](alma-ltp-sqlite.md), see the paired encrypted file transfers and page-size controls.
See the [single-hop cost comparison](alma-ltp-isolation.md) for endpoint encryption, persistent storage, signed custody and destination file delivery on AlmaLinux.
For [single-hop file throughput and receiver scheduling](wsl-ltp.md), see the WSL comparison.
For [C custody-response latency](wsl-ltp-ccs.md) and the [AlmaLinux CLA grid](alma-cla-pairs.md), see the follow-up tests.
For the [worker wakeup fix and response timing breakdown](wsl-ltp-wakeup.md), see the paired queue tests.
For [C durable admission and custody aggregation](wsl-ltp-admission.md), see the burst timing results.
For the [C throughput investigation and durable write ordering](wsl-ltp-barriers.md), see the three-build comparison.
For [C source custody drain](wsl-ltp-drain.md), see the reply and storage wakeup measurements.
For [C socket readiness, CPU use and delayed custody replies](wsl-ltp-cpu.md), see the paired timing and stress tests.
For [C custody drain p95 and live CPU use](wsl-ltp-tail.md), see the maintenance and reply scheduling tests.
For [Rust-to-C throughput and C receiver file synchronization](wsl-ltp-mixed.md), see the paired transfers and three-build traces.
For the [AlmaLinux XFS investigation](alma-ltp-mixed.md) and [four-implementation relay matrix](alma-relays.md), see the persistent storage and convergence-layer measurements.
For the [ION delivery backlog fix and C/Rust receiver polling measurements](alma-hdtn-ion-ltp.md), see the AlmaLinux relay rerun.
For [Rust custody aggregation and SQLite reads](alma-ltp-aggregation.md), see the encrypted one-hop and five-node comparison.
For [CPU placement, LTP socket reuse, per-hop latency and CLA efficiency](alma-ltp-cost.md), see the deployment measurements.
For [Rust CPU cost during continuous contact](alma-ltp-live.md), see the five-node encrypted LTP comparison and storage controls.
For [Rust relay pacing and recovery CPU](alma-ltp-recovery.md), see the encrypted five-node comparison and controls.
For [paired relay commits and matched file subscriber limits](alma-ltp-paired.md), see the five-node encrypted LTP rerun.
For [durable handoff batching, CPU and sync measurements](alma-ltp-commits.md), see the durable write comparison.
For [Rust relay writer coordination and socket readiness](alma-ltp-relay.md), see the five-node encrypted rerun and SQLite timings.
For [five-node encrypted LTP with the 64-slot Rust default](alma-ltp-five.md), see the live and interrupted comparisons.
For [Rust custody reply queue sizing](alma-ltp-queues.md), see the encrypted throughput, CPU and memory comparison.
For [encrypted 2 MB and 4 MB files on AlmaLinux](alma-ltp-secure.md), see the CPU placement and persistent custody results.
For protected transfers and signed custody, see [C and Rust interoperability](ltp-interop.md).
For one LTP segment per CCSDS packet, see [EPP configuration and tests](epp.md).

When upgrading an LTP-enabled mission to BPNode 97f36c5, rebuild
with the matching integration adapter. Its `BP_LtpWatch` helper lets
the input worker sleep until UDP input is ready or a report or burst
deadline arrives. A short custody timer (1–1000 ms) enables a 75 ms
reply window after successful sends, with a 25 ms per-cycle budget.
The burst budget defaults to 12 ms. After the burst, the worker
can still use the remaining reply budget. The receive worker keeps the
existing admission and signature checks. Rebuild BPLib and BPNode
together for the new storage and notification fields. Short reclamation
still deletes released rows. Automatic compaction waits for a full
maintenance pass with empty storage.

The Linux C and Rust builds leave Licklider Transmission Protocol (LTP)
out by default. Compiling it in adds a transport choice. Existing TCPCL,
STCP and contact selections stay in effect until LTP is selected explicitly.
No HDTN, ION or external LTP engine is required.

## CPU placement for local LTP pairs

The Linux `mixed_cla_peer` accepts an optional `BPLTP_CPU` decimal CPU
index for LTP/UDP and LTP inside EPP. Unset it to inherit the scheduler's
placement. The single-threaded peer checks that the CPU is already
permitted and that the index fits the fixed Linux CPU mask before binding
itself. Invalid or disallowed values fail startup. There is no priority
change, dedicated CPU reservation or persistent host configuration.

In the integration repository, `demo/compare_relays.py` sets this variable
itself. Choose `--ltp-cpus paired` to place the two synchronous C/Rust
peers on one vCPU and the feeder/collector on another, preferring a
different guest core. With only one eligible CPU the automatic policy
leaves the inherited placement intact. The default `inherit` keeps the
existing behavior. To select each CPU explicitly, pass
`--ltp-cpus TX,RX,DRIVER`, e.g. `--ltp-cpus 2,2,0`. A dash in a field
keeps that role unpinned. Only links with two C/Rust peers using LTP
or LTP over EPP are eligible. Other adapters and external routers keep
their original placement. Existing datagram, session and wait limits
are independent of CPU placement.

The paired policy targets two cooperating processes on one Linux host.
Use separate CPUs for independent pairs when available. The driver
restores its allowed set after each case. Actual deployments on separate
machines should measure scheduling locally. The CLI does not set CPU
affinity for the cFS mission or other applications.

See the [AlmaLinux placement and concurrency study](alma-ltp-multicore.md).

## Event-driven LTP reception

The Linux mixed CLA peers use socket readiness on LTP/UDP and LTP
inside EPP. After an empty poll the receiver sleeps until input, an
earlier report retry or incomplete-session expiry, or its configured
wait limit. Each receive still has a 30-second outer deadline. Arrival
wakes the receiver immediately even with a long wait limit. Acknowledgments,
duplicates and rejected input all consume the work budget. Processing
stops at the first complete block so local admission still precedes
a positive report. The one-second transfer timer is independent of
the receive wait.

| Peer environment setting | Driver flag | Range | Default | Effect |
| --- | --- | ---: | ---: | --- |
| `BPLTP_RX_BUDGET` | `--rx-budget` | 1–32 | 32 | Maximum datagrams processed per poll |
| `BPLTP_RX_SESSIONS` | `--rx-sessions` | 1–16 | 2 | Concurrent incomplete blocks and retained receipts per induct |
| `BPLTP_RX_WAIT_MS` | `--rx-wait-ms` | 1–30,000 | 1,000 | Maximum idle wait in milliseconds |

Set these decimal values on the receiving `mixed_cla_peer` process.
The integration repository's `demo/compare_relays.py` passes its flag
values explicitly, overriding the inherited environment. Invalid
values fail startup. Other callers choose the library limits directly.
Existing nonblocking and fixed 32-datagram APIs remain available.

For one serial sender on a constrained platform, try a budget and
session count of one with a 30,000 ms wait. This minimizes work per
call and idle wakeups. It returns more often under load, and a single
incomplete block can occupy the only slot. Increasing the session limit
allows more overlapping work and retains completed receipts longer.
Size it against actual memory and concurrency. These limits do not
impose a sustained CPU quota. Schedule other work between bounded
calls when sharing a task. Avoid holding an application lock across
a wait. Shorten the cap for application deadlines or shutdown needs.

For a single owner, configure `BP_LtpOptions.sessions` before the
first poll. Call `BP_LtpPollLimited` with the desired budget. On a
positive return decide admission and call `BP_LtpFinish` exactly once.
On zero, call `BP_LtpWait` with the remaining time cap, then poll again
on readiness, timeout or interruption. Handle negative results as
errors. Handle paused links through the contact owner. Shared owners
should keep using `BP_LtpWatch` across concurrent close. Each C slot
contains two 17,000-byte arrays plus report and session state. Opening
allocates two default slots and reconfiguration allocates replacement
slots before releasing the old ones. Budget for this startup peak.

See the [AlmaLinux CPU and throughput measurements](alma-ltp-events.md).

## Wire profile and deployment limits

Both implementations implement the same subset of
[RFC 5326 sections 3 and 6](https://www.rfc-editor.org/rfc/rfc5326)
using [BP client service 1](https://www.iana.org/assignments/ltp-parameters/).
Use one sending engine per receiving port on an isolated IPv4 UDP network.
Use assigned engine numbers on operational networks. The examples use
private engine numbers. A sender uses a fresh UDP source port for each
block. Permit replies to that port.

* One encoded bundle (1–17,000 bytes) is one all-red LTP block. BP
  fragmentation is unchanged. Ordinary segments carry offset and length
  (type 0). Only the last segment is the end-of-red-part and end-of-block
  checkpoint (type 3). Each segment, including control traffic, travels in
  one UDP datagram or one EPI 1 encapsulation packet on the lab channel.
* Receivers check the engine, source IP, session and source port. The
  byte map accepts reordering and identical overlaps. Inconsistent overlap
  cannot overwrite received data. No wire length selects an allocation.
  Capacity applies per induct. An incomplete session holds its slot until
  completion, cancellation or inactivity. At capacity, the oldest completed
  receipt can be replaced. A new session cannot evict an incomplete one.
* An incomplete checkpoint elicits a type 8 report of contiguous received
  ranges. After checking the scope, session, checkpoint and nonoverlapping
  claims, the sender acknowledges the report (type 9) and resends gaps.
  The final repair segment is a type 1 checkpoint referencing the report
  that requested the repair. A timer expiry repeats only the checkpoint.
  The receiver repeats a cached report for a matching duplicate checkpoint.
  Only successful local admission authorizes a complete positive report.
* Transfers use one synchronous report covering [0, EOB) with up to 136
  coalesced claims. A 64-byte sender limit needs at most 266 data segments
  and 133 disjoint runs for this block ceiling. The peers do not implement
  multi-report partitioning, green data, LTP authentication extensions,
  aggregation, persistent mid-block recovery or arbitrary external LTP
  profiles. Control datagrams can exceed a small data segment limit.
* Checkpoint or repair exhaustion produces a sender cancel (CS, type 12).
  Its acknowledgment (CAS, type 13) stops cleanup retries. An expired
  incomplete receive session sends a best-effort receiver cancel (CR,
  type 14). A live sender returns CAR (type 15). Teardown can interrupt
  cleanup. Application rejection withholds a positive report. A link
  failure leaves the caller responsible for a later fresh session.
  Receiver state is volatile, so BP replay protection remains necessary.
  A link report never authorizes BP custody release.
* The C `BP_LtpTransfer` and Rust `ltp::transfer` APIs implement this
  configurable profile. Existing `BP_LtpSend`, `BP_LtpSendEpp`,
  `ltp::send` and `ltp::send_epp` callers retain their explicit timeout
  and single-segment behavior. Configure both inducts as well as senders.
* Use the [lunar replay and configuration guide](ltp-lunar.md) for
  per-contact timer calculations, link-state cues and test results.
* Engine IDs and address checks do not authenticate a peer. Use an isolated
  network and a separately validated security policy. The C five-node lab
  retains its existing BSL transforms. The Rust endpoint handles ordinary
  plaintext data by default and supports an explicit protected custody role. This is a transport interoperability
  check, with no flight qualification or general LTP conformance claim.

## C integration and native BPNode

Start from the C integration root with the normal Linux prerequisites,
BSL and cFS dependencies prepared. Use separate output directories to
avoid stale modules. The standalone CMake option builds the library and
test peer. The mission build has its own switch.

```bash
work=$(mktemp -d)
cmake -S integration -B "$work/cla" -DBPNODE_ENABLE_LTP=ON
cmake --build "$work/cla" --target ltp_test_peer -j2
ctest --test-dir "$work/cla" -R '^ltp_regression$' --output-on-failure
python3 demo/five_node.py build --ltp --build-dir "$work/native"
BPNODE_DEMO_LTP=1 python3 demo/test_five_node.py \
  --build-dir "$work/native" --run-dir "$work/run" \
  --port-base 25630 --bundles 12 --timeout 80
```

The linear five-node mission uses UDP ports base + 2 through + 5
for outbound data and base + 12 through + 15 for reverse BP traffic.
Reserve those ports and use a base no larger than 65520. Each node uses
engine 2097152 plus its node number. Look for `DEMO LTP/UDP enabled`
in **every** node log. The lunar and four-MOC demo generators do not
select LTP. Omit `BPNODE_DEMO_LTP` for the existing TCP lab, and omit
`--ltp` to compile the mission without LTP.

For a custom cFS mission set `BPNODE_ENABLE_LTP` ON in the BPNode target's
CMake configuration. Configure each duplex contact as `BPLib_LTP_CLA`
with the local IPv4 address and port in `ClaInAddr` and `ClaInPort`, and
the neighbor's IPv4 address and listening port in `ClaOutAddr` and
`ClaOutPort`. Set `BPNODE_LTP_ENGINE_ID` to a positive local engine number
and `BPNODE_LTP_PEER_0`, `BPNODE_LTP_PEER_1`, etc. to the remote engine
number for each zero-based LTP contact. Peers must agree on both directions.
The native C headers are `integration/bplib_ltp_cla.h` and
`bpnode/fsw/src/bpnode_ltp.h`. The disabled build rejects LTP contact
startup and fails any attempted egress ticket.

Use `BPNODE_LTP_RX_BUDGET` to cap C input processing at 1 through 32
datagrams per poll (default 32). For example, `BPNODE_LTP_RX_BUDGET_0=4`
overrides the default for contact zero. One completed admission ends the
poll, even if credits remain. This setting does not change retransmission
timers or the transmit window. See [matched CLA results](alma-matched.md).

## Rust library and native BPNode

From the Rust checkout choose the required features. The Make variables
are independent of the C mission option. Point `CFE_FLAGS` at the generated
BPNode `flags.make` for the native cFE core.

```bash
# Add LTP alongside the default features
cargo build --locked --features ltp --example cfs_bpnode_app
# LTP only
cargo test --locked --no-default-features --features ltp --lib --example cfs_bpnode_app
make -f examples/Makefile.cfs cfs_bpnode_app CFE_FLAGS="$CFE_FLAGS" \
  BPNODE_LTP=1 BPNODE_STCP=0 BPNODE_TCPCL=0 BPNODE_PAUSE=0
```

The library exposes `ltp::send` and `ltp::Receiver`. The native endpoint
uses one static destination, honors the primary contact schedule and
stores accepted bundles in SQLite. Set the following variables before
launching the native processes. The example shows one direction.

```bash
# Sending process
export RUST_BPNODE_PEER=127.0.0.1:21113
export RUST_BPNODE_LTP_ENGINE_ID=2097153

# Receiving process, in a separate environment and working directory
export RUST_BPNODE_LISTEN=127.0.0.1:21113
export RUST_BPNODE_LTP_PEER_ID=2097153
export RUST_BPNODE_LTP_PEER_IP=127.0.0.1
```

For duplex deployments configure both directions with distinct local and
remote engines. Omit the LTP settings to select the existing transports.
Without a protected role, do not mix the native LTP endpoint with TCPCL identities, TLS, BCB keys,
transit, contact graph routing or BP custody offers. Drain prior queues
before switching. Outstanding custody records must be serviced using
their original transport. The ordinary LTP sender refuses to transmit or retire
them. The native app rejects oversized locally generated bundles before
queueing. An unsupported record already at the queue head can block later
work. See [protected LTP](ltp-interop.md) for static custody or use TCPCL for dynamic routing.

## Interoperability regression

Run this from the Rust checkout after the C builds above, using the same
absolute `work` path. The optional test peer is a loopback wire echo and
does not claim BP custody. Omit `BP_TEST_LTP_RELAY` for Rust loopback.

```bash
core="$work/native/install/cpu1/core-cpu1"
flags="$work/native/cfs/native/default/apps/bpnode/CMakeFiles/bpnode.dir/flags.make"
BP_TEST_LTP=1 BP_TEST_LTP_RELAY="$work/cla/ltp_test_peer" \
  BPNODE_LTP=1 BPNODE_STCP=0 BPNODE_TCPCL=0 BPNODE_PAUSE=0 \
  bash examples/check_cfs_bpnode.sh "$core" "$flags"
```

The test starts native Rust BPNode, sends three encoded bundles through
the C CLA, checks exact Software Bus delivery, reopens the databases
after restart and requires three receipts and zero pending frames in each.
The separate five-node C test requires byte-for-byte delivery **and** a
zero BP custody count on every node. The two checks exercise different
retention policies.

## Local verification on December 15, 2026

Ubuntu 26.04 under WSL2, IPv4 loopback, native Linux cFE processes and
SQLite files. No injected propagation delay or external network. The
C and Rust modules were built from their respective Linux checkouts.
These cases measure functional behavior rather than link performance.

| Case | Observed |
| --- | --- |
| Default C mission | No LTP symbols in BPNode. Eight exact segments and EOF, all five nodes drained using the existing TCP path. |
| LTP C mission | Eight and then twelve exact segments plus EOF. All five logs confirmed LTP. Zero outstanding BP custody after each run. |
| C packet fixtures | Three tests passed normally and under ASan/UBSan. Leak detection was disabled for the Python host. |
| C regression | 56/56 integration tests passed. The ten existing HDTN interoperability tests use their original transports. The separate BPNode ingress, egress and maintenance runners passed. |
| Rust LTP only | Four LTP unit tests and the native Software Bus loopback passed. Rejection followed by retry delivered a 17,000-byte block. |
| Native Rust via C echo peer | Three 1,165-byte BP blocks crossed both implementations. Software Bus delivery and restart checks passed with zero pending frames. |
| Rust all-feature release | 200 tests passed, excluding nested replays. Four driver-only cases were excluded from this command. |

The original ten-build Rust feature matrix (now [13 with EPP](epp.md)) checks the compiler's source list
and runs all eligible targets. The first disk-backed run encountered
TCPCL socket timeouts in the combined build. The same two TCPCL tests
also failed in a build without LTP. Serializing the cases still missed
a scheduled handover gap once. Three isolated repetitions of the
concurrency group passed, and the complete BPNode example suites for
all three affected selections passed again on disk with the original
deadlines. The entire ten-build matrix passed in one run using a private
RAM-backed temporary directory for test databases. These results suggest
timing sensitivity but do not isolate the cause. RAM-backed tests do
not establish disk durability.

```bash
# From the Rust repository, use the default filesystem first
bash examples/check_build_features.sh
# Linux timing comparison, using temporary databases on tmpfs
scratch=$(mktemp -d /dev/shm/bpnode-tests.XXXXXXXX)
TMPDIR="$scratch" bash examples/check_build_features.sh
```
