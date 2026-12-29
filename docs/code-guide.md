# Code guide

## Requirements regression

The [C and Rust review](standards-review.md) combines the source audit in
`scripts/dig_review.py` with named checks from `scripts/standards_gates.py`.
Run `scripts/check_standards.sh` for the core suite. The paired packet test
uses `scripts/check_epp_requirements.sh` and `scripts/epp_requirements.rs`.
`scripts/test_standards_review.py` tests evidence handling.
`scripts/check_bsl_memcheck.py` verifies Memcheck and Unity outcomes.
`scripts/fips_gcm_order.c` isolates the EVP tag timing with the FIPS provider.
`scripts/check_cosmos_moc.rb` checks offline DTNFSW templates and IDs.
See the [BSL Memcheck gate](alma-bsl-memcheck.md) and [COSMOS readiness check](cosmos-moc.md).

## Architecture and boundaries

The local C path is `BPNode contact tasks -> BPLib CLA queues -> TCP adapter ->
peer`. BPLib owns decoded bundles, routing, and storage. The adapter transports
encoded bundle bytes, using either four-byte length-prefixed STCP or a limited
TCPCLv4 session implementation. BPNode integrates it per contact in
`bpnode/fsw/src/bpnode_cla_in.c` and `bpnode_cla_out.c`; contact state lives in
`bpnode_app.h`. The optional video sink extracts payload bytes from a decoded
bundle and appends them to an OSAL file.

The BSL metadata bridge is separate. `BSL_BundleRef_t.data` borrows a
`BPLib_Bundle_t`; callbacks copy selected metadata into BSL structures.
Endpoint IDs and extension-block enumeration are not translated by this bridge.
The Mock BPA wire round trip decodes and re-encodes a fixture through BSL; it
does not apply or verify BIB/BCB security blocks. The separate
`bplib_bsl_security` endpoint bridge uses Mock BPA host services plus BSL
AES-256-GCM and optional HMAC-SHA-512 to protect and accept wire bundles for the optional five-node lab.

The Python path is independent: source, relay, and ground threads exchange
AES-GCM-protected CBOR maps over loopback UDP. A `bp: 7` map field does not make
these records BPv7 bundles. All three participants possess the same key, so the
relay can authenticate/decrypt records. These client-test simulations do not call the C adapter or cFS. The separate
`demo/five_node.py` controller builds and launches five actual cFS processes.

## Requirements in the C implementation

The [DIG matrix](dig-requirements-trace.md) records the source edition and the
baseline for each review. The examples below identify specific C execution paths.
The matrix also includes candidate matches that still need verification.

| Requirement or contract | Implementation and verification |
| --- | --- |
| DTN.4.00010, application payload acceptance | `BPLib_PI_Ingress` and `BPLib_PI_TryIngress` share channel validation and bundle creation. `Test_BPLib_PI_TryIngress_FullQueue` checks the queue timeout and release of a refused allocation. |
| DTN.3.00080, DTN.3.00090 and DTN.3.00180, payload confidentiality, authentication and integrity | The endpoint checks its configured security source, target and RFC 9173 parameters. `demo/test_security.py` exercises the compiled adapter. These checks apply to the configured security profile. |
| DTN.3.00020, retention assurance | `integration/storage_recovery_regression.c` exercises stored bundle recovery. The five-node delivery test checks that custody is released after signal processing. These tests cover the lab retention policy. |
| BPNode restart and key rotation (local lifecycle contract) | `integration/bpnode_ingress_regression.c` checks when Software Bus unsubscribe is valid. The native restart test reloads the endpoint under cFS and checks the replacement key. |
| Ordered video playback (local application contract) | `demo/test_five_node_stream.py` checks delayed segments, corrupt payloads, cancellation and completion markers. |

## Local source inventory

This inventory covers project-owned integration code, demos, scripts, and
mission configuration.
Dependency modules retain their own source comments and guides linked from the
[root README](../README.md). Generated builds, staging trees, recordings, and
databases are outside this inventory.

| Source | Responsibility |
| --- | --- |
| `integration/bplib_bsl_adapter.h` | Public metadata/codec contracts |
| `integration/endpoint_restart_probe.c` | Test-only cFS app that requests a BPNode restart and verifies key rotation with the bridge kept resident |
| `integration/bplib_bsl_adapter.c` | Translate primary/payload metadata; Mock BPA decode/encode |
| `integration/bplib_bsl_security.h` | Endpoint wire-security API and ownership contract |
| `integration/bplib_bsl_security.c` | BCB confidentiality and optional BIB payload authentication with the configured demo endpoint policy |
| `integration/bplib_epp_cla.h` | Optional [EPP](epp.md) packet and host channel interface |
| `integration/bplib_epp_cla.c` | Managed EPI 1 and 4 headers, strict packet boundaries and duplex BP channel |
| `integration/epp_test_peer.c` | Native C echo peer for direct Rust EPP |
| `integration/epp_hdtn_compare.cpp` | Standalone HDTN encoder comparison |
| `integration/test_epp.py` | Header, invalid packet, size and peer isolation tests |
| `scripts/build_ltp_direct.sh` | Private two-node [LTP benchmark](wsl-ltp.md) build via `scripts/build_secure.sh` |
| `scripts/build_ltp_cost.sh` | Build the single-hop component experiment inside a disposable direct build |
| `scripts/ltp_cost.c` | Bind native C LTP and BSL operations and count UDP sends |
| `scripts/ltp_cost.rs` | Exercise both implementations with the same BP codec, storage and validation |
| `scripts/compare_ltp_cost.py` | Schedule encryption, custody and storage combinations and sample both endpoints |
| `scripts/ltp_file_controls.py` | Measure native encrypted file transfers on XFS and tmpfs |
| `integration/rover_contact.h` | Byte scheduler ABI and three class service state |
| `integration/rover_contact.c` | C weighted service and command reservation |
| `integration/rover_contact_test.c` | Cross-language byte shares and decision transcript |
| `integration/rover_radio.c` | Shared UDP gateway and propagation queues |
| `scripts/build_rover_radio.sh` | Link either native policy with the same gateway |
| `scripts/run_rover_radio.sh` | Compare FIFO and priority service on four independent radios |
| `scripts/rover_radio.py` | Direct peers to the contact and audit serialized traffic |
| `scripts/report_rover_radio.py` | Check and report constrained link trials |
| `scripts/test_rover_radio.py` | Exercise session routing and measurement validation |
| `scripts/rover.py` | Run concurrent protected rover traffic and negative controls |
| `scripts/report_rover.py` | Validate and summarize per-flow, worker and hop measurements |
| `scripts/test_rover.py` | Check mission topology, BSL key roles and published evidence |
| `scripts/compare_ltp_groups.py` | Pair the prior application and configurable source and release groups on encrypted LTP |
| `scripts/report_ltp_groups.py` | Validate raw timing and sync events and rebuild the [group commit report](alma-ltp-groups.md) |
| `scripts/compare_ltp_sqlite.py` | Run alternating encrypted native file tests and matched WAL page-size controls |
| `scripts/report_ltp_sqlite.py` | Verify and regenerate the [SQLite performance results](alma-ltp-sqlite.md) |
| `scripts/report_ltp_cost.py` | Validate all 96 trials and regenerate the [single-hop cost tables](alma-ltp-isolation.md) |
| `scripts/ltp_meter.c` | Linux UDP send timing, ACK-thread syncs and optional receiver sync or delayed CCS probes |
| `scripts/compare_ltp_five.py` | Five-node protected LTP comparison, custody restart checks and measurements |
| `scripts/compare_ltp_queues.py` | Protected LTP reply capacity sweep, process memory sampling and results |
| `scripts/compare_ltp.py` | LTP custody trial driver, endpoint CPU clocks, validation and tables |
| `scripts/build_cla_pairs.sh` | Build both transport adapters for the [AlmaLinux grid](alma-cla-pairs.md) in a private export |
| `scripts/cla_meter.c` | Linux benchmark socket-byte counts and LTP session timings |
| `scripts/measure_offer_reads.rs` | SQLite custody offer selection and read-count control |
| `scripts/ltp_outduct.rs` | Isolated comparison of per-session and persistent LTP sockets |
| `scripts/cla_pair.c` | C adapter bindings and loopback datagram control |
| `scripts/cla_pair.rs` | Two logical endpoints with authenticated BP delivery and durable custody |
| `scripts/ltp_syncs.py` | [C receiver sync timing](wsl-ltp-barriers.md) across three builds and all six run orders, plus [Rust-to-C sync overlap](wsl-ltp-mixed.md) |
| `scripts/ltp_drain.py` | [C source custody drain](wsl-ltp-drain.md) from the last reverse signal to committed release and observed cleanup, plus [worker CPU and delayed replies](wsl-ltp-cpu.md) and [tail latency](wsl-ltp-tail.md) |
| `scripts/ltp_stages.py` | [Trace final custody response](wsl-ltp-wakeup.md) from data send through collection, worker and egress |
| `scripts/test_compare_ltp.py` | Offline timing, rate and dataset regression checks |
| `integration/bplib_ltp_cla.h` | Optional [LTP](ltp.md) induct lifecycle and sender API |
| `integration/bplib_ltp_cla.c` | Bounded all-red UDP exchange, socket readiness, checkpoint replay and report matching |
| `integration/ltp_test_peer.c` | Loopback C peer for the native Rust Software Bus test |
| `scripts/check_packet_bindings.sh` | Build and run the [LTP and SPP checks](packet-profile.md), including service 4 and APID continuity |
| `demo/test_ltp_requirements.py` | Independent LTP wire peer for reports, extensions, cancellation and multi-bundle admissions |
| `demo/test_lunar_ltp.py` | [Delayed LTP](ltp-lunar.md) mixed transport supervisor and native duplex data/custody impairment link |
| `integration/test_ltp.py` | Independent wire, admission, refusal, retry and size checks |
| `integration/bplib_tcp_cla.h` | Protocol configuration, context lifetime, public transport API |
| `integration/bplib_tcp_cla.c` | Socket setup, handshake, STCP framing, TCPCLv4 dispatcher, transfer ACKs and peer session termination |
| `integration/bplib_socket_compat.h` | POSIX/Winsock handle types, errors, polling, socket close |
| `integration/bplib_tcp_cla_bplib.c` | One-bundle ingress/egress queue bridge with temporary buffers |
| `integration/main.c` | BSL metadata/codec/data smoke executable |
| `integration/tcp_cla_smoke.c` | Basic adapter socket smoke executable |
| `integration/tcpclv4_chain_smoke.c` | Three-node local TCPCLv4 smoke topology |
| `integration/tcpclv4_stcp_chain_smoke.c` | Local mixed-protocol relay smoke topology |
| `integration/tcpclv4_stcp_hdtn_chain_smoke.c` | Extended local mixed-protocol smoke topology |
| `integration/tcp_queue_regression.c` | STCP queue bridge success and failure regressions |
| `integration/tcp_cla_regression.c` | Framing, concurrent dispatch, failure, size, lifecycle regressions |
| `scripts/meter_hdtn_local.py` | Add length counters to a disposable HDTN build for the three local transports |
| `scripts/build_relay_pairs.sh` | Build the isolated two-node relay test peers and ION packet providers |
| `integration/ion_epp_provider.c` | ION EPI 4 provider for the private loopback datagram link |
| `integration/mixed_cla_peer.c` | C test process for the mixed 20-node route with BSL endpoints and native CLA forwarding |
| `integration/memory_regression.c` | Allocation failure cleanup, pool buffer bounds, and blob/reader range regressions |
| `integration/demo_scheduler_regression.c` | Exercises the native link loop with virtual time, checking four-MOC work wakeups, contact retry cadence and scheduler ownership |
| `integration/demo_delivery_regression.c` | Real demo data/EOF delivery, read/close/sync error injection, receipt/output consistency, immutable replay, and missing-output reconstruction |
| `integration/storage_recovery_regression.c` | Real SQL/CBOR/CRC recovery, origin metadata, crash durability, constructed ADUs, encoder boundaries, CCS disposition labels, [direct and grouped numeric CCS decoding](rust-custody.md), and outgoing span, identity and conflict handling |
| `integration/storage_error_regression.c` | Real SQLite cleanup, egress, custody failure/rollback/accounting and stored-bundle recovery, concurrent custody updates, and CCS sequence bounds |
| `integration/storage_binding_regression.c` | Actual SQLite chunk bindings: buffer release, bind/step errors, invalid lengths, retry and statement cleanup |
| `integration/sql_ownership_regression.c` | Real SQLite selection, local/remote egress, discard and scalar counts: instance overlap, rollback and cleanup; database-size geometry/query failures and failed-selection rollback |
| `integration/custody_parallel_regression.c` | Real SQLite custody operations on independent instances: deterministic overlap, preparation/update/COMMIT failures, statement cleanup and outer-transaction preservation |
| `integration/storage_parallel_regression.c` | Real SQLite stores across instances: deterministic overlap, parallel payload isolation, preparation failure and statement cleanup |
| `integration/storage_commit_regression.c` | Real two-bundle insert/COMMIT failures; observe custody refusal, no forwarding, and successful post-commit acceptance |
| `integration/storage_init_regression.c` | Real SQLite startup contention, bounded failure, and statement/handle cleanup |
| `integration/crc_regression.c` | Known CRC vectors and 712 independent bitwise comparisons; strict callback type checking |
| `integration/cbor_bounds_regression.c` | Actual canonical decoder: excess extension rejection and final valid extension/payload slots |
| `integration/custody_admission_regression.c` | Actual custody admission and indexes; duplicates under resource pressure, byte limits, pending commit protection and storage-mutex contention |
| `integration/custody_db_regression.c` | Actual custody indexes and red-black trees; allocation/duplicate rollback, sequence retry, counts, and mixed-order deletion |
| `integration/custody_regression.c` | Durable allocator failures and CCS mutex ownership |
| `integration/bpnode_demo_window_test.c` | Exercises custody-window parsing, role defaults and admission arithmetic at unsigned-long boundaries. |
| `integration/ltp_reply_regression.c` | Short LTP reply window, clock rollback, contact isolation, suspension and late send completion |
| `integration/bpnode_ingress_regression.c` | Ingress task regression for idle and failed receives, TCPCLv4 burst rechecks, bit-budget exhaustion, failed yields, STCP and subscription cleanup |
| `integration/video_sink_regression.c` | Sink regression with OSAL/decoder stubs |
| `integration/CMakeLists.txt` | Adapter object library, smoke/regression targets, conditional test registration |
| `client-test/secure_records.py` | Shared record codec, validation, atomic persistence, ground receipts |
| `client-test/bpnode_video_demo.py` | Synthetic frames or opaque file chunks; ordered reassembly |
| `client-test/continuous_video_demo.py` | FFmpeg segment creation and completion-driven UDP playback |
| `client-test/custody_video_demo.py` | Durable relay spool, custody ACKs, retransmission and replay |
| `client-test/segment_viewer.py` | Poll contiguous segment filenames; optional remux/player pipeline |
| `client-test/test_security.py` | Authentication/storage/CLI regression suite |
| `client-test/requirements.txt` | Python package requirements |
| `demo/five_node.py` | Native mission build, runtime preparation, input queue, process launch, live playback, and output verification |
| `demo/native_startup.cmake` | Linux five-node simulator startup configuration |
| `demo/bundle_residence.py` | Correlates native node logs to measure bundle residence time |
| `demo/measure_five_node.py` | Runs the five-node performance workload and records its measurements |
| `demo/node_profile.c` | Collects native BPNode processing timings |
| `demo/profile_node_build.py` | Builds a native BPNode with profiling enabled |
| `demo/summarize_node_profile.py` | Summarizes native BPNode timing records by processing stage |
| `demo/test_report_archive.py` | Tests report archive persistence and validation |
| `demo/test_five_node.py` | Baseline transfer, custody drain, and optional security, storage, and endpoint restart scenarios |
| `demo/test_five_node_faults.py` | Link outage, relay restart, and retained duplicate replay scenarios |
| `demo/test_custody_edges.py` | Native storage recovery, outage expiration, mixed-security rejection and mid-transfer disconnect with bounded listener recovery |
| `demo/test_lunar_four.py` | Four protected lunar sources, shared or dedicated MOCs, per-hop routing, outage and payload verification |
| `demo/test_lunar_load.py` | Timed ten-node mixed-size traffic, per-node sampling, MOC verification and custody drain |
| `demo/lunar_load_metrics.py` | Correlates native monotonic-clock events with offered records and computes throughput, latency and queue measurements |
| `demo/lunar_resources.py` | Compares native resource and throughput samples by node and exports offline charts and CSV |
| `demo/saturation_probe.py` | Measures backlog at each hop, native source custody admission decisions and the slowest orbital ACKs during a two-minute run. |
| `demo/orbital_egress.py` | Joins orbital queue attempts with final TCPCL ACKs and ground worker intervals on a shared monotonic clock |
| `demo/test_orbital_egress.py` | Checks attribution of overlapping transfers, identity collisions, missing events and mismatched ACKs |
| `demo/orbit_contact_trace.py` | Correlates the two orbital peers, monotonic close times, per-bundle custody and storage waits |
| `demo/test_orbit_contact_trace.py` | Verifies listener attribution, missing peer ports, observation boundaries and wait units |
| `demo/test_lunar_resources.py` | Checks resource units, timing boundaries, relay deduplication and contact attribution |
| `demo/test_five_node_stream.py` | Streaming record encoding, growing playlist, and archive verification tests |
| `demo/test_child_startup.py` | Repeated cold native starts, with child identity, readiness and delayed publication checks after host line buffering |
| `demo/delay_task_publication.c` | Linux test preload that holds the CLA Out 1 creator before OSAL publishes its task ID |
| `demo/test_node_health.py` | Host process and BPNode application readiness tests |
| `demo/test_endpoint_restart.py` | Launch an isolated native mission and verify same-process BPNode restart and key rotation |
| `demo/test_epp_custody.py` | Independent HMAC and rejection tests for protected direct EPP custody signals |
| `demo/test_security.py` | Endpoint wire security tests against the compiled BSL bridge |
| `scripts/build_ion.sh` | Build pinned ION and BSL releases under a private prefix for optional UDP testing |
| `scripts/bootstrap.sh` | Validate prerequisites, build dependencies and native targets, then run the selected checks |
| `scripts/package_source.py` | Export committed source and pinned submodules with a file hash manifest |
| `docs/check_documentation.py` | Check source inventory, public Python docstrings, and relative links |
| `cfs-buildconfig/targets.cmake` | Mission identity, CPU assignments, and application selection |
| `cfs-buildconfig/global_build_options.cmake` | Shared compiler diagnostics and optional sanitizer settings |
| `cfs-buildconfig/mission_build_custom.cmake`, `cfs-buildconfig/arch_build_custom.cmake` | Mission and architecture customization hooks |
| `cfs-buildconfig/install_custom.cmake`, `cfs-buildconfig/extra_install.cmake` | Mission install hooks and extra runtime files |
| `cfs-buildconfig/default_osconfig.cmake`, `cfs-buildconfig/native_osconfig.cmake` | OSAL defaults and native platform overrides |
| `cfs-buildconfig/cfe_es_startup.scr`, `cfs-buildconfig/cfe_perfids.h` | Application startup entries and performance ID assignments |
| `cfs-buildconfig/tables/sch_lab_table.c`, `cfs-buildconfig/tables/to_lab_sub.c` | Scheduler and telemetry subscription tables |
| `cfs-buildconfig/inc/ci_lab_topicids.h`, `cfs-buildconfig/inc/to_lab_topicids.h` | Command-ingest and telemetry-output topic IDs |

Local dependency additions include the block-access API in
`bplib/ci/mem/inc/bplib_mem.h` and `bplib/ci/mem/src/bplib_mem.c`, the BPNode TCP
contact changes above, and `bpnode/fsw/src/bpnode_video_sink.c`/`.h`.
`bpnode/CMakeLists.txt` includes the adapter and sink in the cFS application.
`cfs-buildconfig/` contains mission-specific headers and tables; it must agree
with contact addresses, destination routes, telemetry topic IDs, and the target's
file-system mapping. See [contact configuration](../integration/README.md) and
the [mixed-protocol example](../integration/bpnode-tcpclv4-example.md).

## Five-node streaming records

The controller queues application data units in `node1/input` as numbered
`.adu` files. Each record starts with a four-byte ASCII tag and the 16-byte
run session ID. The remaining integers are unsigned 32-bit values in network
byte order. These are demo payloads carried by BPv7, not BPv7 block formats.

| Tag | Fields after the session ID | Consumer |
| --- | --- | --- |
| `BPD1` | Segment index, part index, part count, total segment count, payload byte count, then payload bytes | Node 5 retains the authenticated parts and publishes a segment when all parts are present. Streaming records use zero for the unknown total. |
| `BPE2` | One-based video number, first segment index, segment count | Node 5 concatenates the published segment range into one replay archive. |
| `BPF1` | One-based video number | Node 1 advances `file-ack` after accepting the preceding records. This marker never goes on the wire. |
| `BPE1` | Final segment count, zero, zero, final segment count, zero | Node 5 validates the full segment set and publishes `output/complete`. An idle stream can close with zero segments. |

Run one watcher per run. Queue files and the manifest are replaced atomically
so live readers do not see partial writes. A `.sent` suffix means node 1
accepted the input; it does not establish BP custody or delivery to node 5.
Node 5 publishes authenticated output separately, and `verify` checks each
segment hash and archive byte range against the manifest and published segments.
Live playback serves the contiguous prefix of available segments through an HLS
event playlist on loopback. The playlist ends after the completion marker and
the last listed segment are both present. See the
[operator runbook](five-node-video-test.md#watch-a-folder) for startup and recovery.

## Transport lifetime, ownership, and errors

Keep a successfully initialized `BPLib_TCPCLA_t` at a stable address. It owns
its sockets, receive buffer, pending queue, and lock; do not copy it, clear it,
or initialize it again during that lifetime. Configuration/setup/handshake
require exclusive ownership before I/O workers start.

1. Initialize with `Init` (STCP defaults) or `InitConfig` (explicit protocol).
2. Connect actively, or listen then accept passively, or attach a connected socket.
3. For TCPCLv4, call `SessionStart` with the appropriate active/passive role.
   STCP starts transferring directly and must not call `SessionStart`.
4. Send/receive bundles, or use the queue bridge helpers.
5. Stop workers and call `Close` before reconnecting. `Destroy` releases the
   lock/Winsock lifetime after all users have stopped.

Successful `Attach` transfers socket ownership to the context; on failure the
caller retains it. Send/receive borrow the caller's buffer only for the call.
Do not change public context fields during I/O; they include internal state.

`TimeoutMs == 0` waits indefinitely. Send/receive/session I/O use monotonic
deadlines after beginning socket work. Interrupted polling recomputes the
remaining finite wait, including in connect/accept. Waiting for the send mutex and name
resolution are not bounded by that socket deadline; connect can try multiple
resolved addresses, each with its own wait. `Close` acquires the same mutex and
does not interrupt a blocked sender immediately.

BPNode TCP send/receive use `BPNODE_TCPCLA_IO_TIMEOUT_MSEC` (default 1000 ms),
independently of the shorter `BPNODE_DATA_TIMEOUT_MSEC` queue-poll budget. A peer
may dispatch acknowledgements on a later task wakeup. Missions should configure
TCP I/O timeouts for their scheduling and link latency.

Send calls serialize socket parsing. A concurrent Receive can take the oldest completed
TCPCLv4 transfer under a separate queue lock while Send waits for its acknowledgment.
With no completed transfer and a busy dispatcher, Receive returns `BPLIB_CLA_TIMEOUT`.
At four queued transfers, the dispatcher waits for the ingress worker to make space under
the existing operation deadline. A finite timeout after partial framing closes the socket.
Already completed transfers remain readable after a wire error until explicit Close or Destroy.
Deployments using an infinite I/O timeout need a consumer to drain bidirectional traffic.

| Status | Typical meaning |
| --- | --- |
| `BPLIB_SUCCESS` | Operation completed |
| `BPLIB_INVALID_CONFIG_ERR` | Invalid configuration or setup sequence |
| `BPLIB_NULL_PTR_ERROR` | Missing required pointer; send also uses it for zero length |
| `BPLIB_APP_STATE_ERR` | Socket unavailable or TCPCLv4 session not ready |
| `BPLIB_CLA_TIMEOUT` | Deadline elapsed or dispatcher busy with no completed transfer |
| `BPLIB_BUF_LEN_ERROR` | Bundle, caller-buffer or negotiated MRU limit exceeded |
| `BPLIB_OS_ERROR` | Socket, allocation, or protocol processing failed in transport |
| `BPLIB_NO_STOR_ERR` | Queue bridge temporary buffer allocation failed |

Ingress/egress allocate one `MaxBundleSize` buffer per call and propagate queue
or transport status. Queue wait and socket transfer each receive `TimeoutMs`;
the helper's total duration can exceed it. An egress send failure does not
automatically requeue or retransmit the dequeued bundle. TCPCLv4 ACKs indicate
transport progress, not BP custody or durable ground receipt. The implementation
does not provide TLS, nonzero extensions, or an autonomous keepalive scheduler.

## Decoder bounds

BPLib stores at most `BPLIB_MAX_NUM_EXTENSION_BLOCKS` extension records. The
extra canonical slot is reserved for the payload. An extension at that index
is rejected with `BPLIB_CBOR_DEC_CANON_BLOCK_INDEX_ERR` before its metadata or
block-specific data is written. See [October 29 fixes](review-2026-10-29.md).

## Block and sink contracts

Block readers borrow a decoded BPLib bundle and its offset metadata. Keep the
bundle alive and unchanged throughout access. Readers need no close operation;
read until `remaining == 0`, or discard the reader to stop early.
Blob reads validate the complete requested range against each memory block's
`used_len` before copying. Out-of-range reads fail without modifying output;
a zero-byte read at the exact end of the blob succeeds. Allocation slack is
never part of the readable blob.
Writers allocate a staging buffer and accept only the original BTSD length.
After a successful open, call close exactly once: `false` discards staging;
`true` requires every byte and copies into the existing blob, marking it for
re-encoding. These APIs do not create/remove blocks, resize BTSD, or synchronize
concurrent mutations. Their offsets must refer to a valid decoded blob.

The video sink borrows encoded input bytes, allocates/decodes a temporary bundle
in the supplied instance pool, and releases it before returning. A mutex
serializes writes and close; open seeks to the existing end rather than
truncating. Errors can leave an appended payload prefix; there is no rollback,
frame decoding, decryption, reordering, or durable custody acknowledgement.
Disabled builds return success without writing. The enabled sink currently uses
pthreads in addition to OSAL file APIs. Rotate recordings while contacts are stopped.

## Storage startup and deployment health

SQLite connections use `sqlite3_busy_timeout` with a default 1000 ms contention
budget, configurable at compile time with `BPLIB_SQL_BUSY_TIMEOUT_MSEC`. This
allows transient read-only monitoring locks to clear during WAL/schema setup.
Batch storage preserves the original insert/COMMIT failure even when rollback
succeeds. Rolled-back byte/duplicate/custody counts are cleared, and the storage
finalizer refuses custody and frees the failed batch without forwarding it.
Successful custody acceptance and enqueueing occur only after commit.

Initialization errors include SQLite diagnostics and release the failed handle;
initialization count/size queries finalize statements on failed steps as well as
success.

Cleanup and update batches preserve the first SQL failure and roll back all
partial changes. Byte/egress accounting and custody-record removal follow
successful commit. Garbage collection preserves its first failure rather than
replacing it with a later successful size query. Cleanup stages custody IDs in a bounded temporary heap
allocation rather than on a task stack; failure preserves the original state.
The compatibility custody enqueue API commits synchronously under the storage
mutex; success means durable SQL commit and failure preserves caller ownership.
New storage records use version 2: complete encoded wire chunks and explicit
SQL origin metadata, with no serialized C structs or pointers. Loading rebuilds
owned objects with the real CBOR decoder and CRC checks. Legacy admin pointers
are ignored and rebuilt from wire; absent legacy origin metadata uses safe
unknown defaults. See the [completion report](storage-completion-2026-10-29.md)
for compatibility, memory/throughput costs, crash tests, and current validation.

The five-node controllers wait for the current BPNode process's recovery/ready
marker before reading live custody databases. `demo/five_node.py` provides
`check_nodes` and `wait_for_nodes`; the checks catch an application initialization
failure even when the cFS host stays alive. Restart checks ignore old log bytes.
`demo/test_node_health.py` covers these health and log-generation boundaries.
Successful transfer tests require custody to stay drained for six seconds; the
outage tests exclude the intentionally stopped source from that check.

## Python record and persistence contracts

`Codec.encode` CBOR-encodes the complete map and returns `12-byte random nonce ||
AES-GCM ciphertext-and-tag`, with fixed associated data `bpnode-video-demo-v2`.
Decode checks a 28..65507-byte envelope, authentication, map type, and optional
session binding. Authentication failure raises `InvalidTag`; invalid size/type/
session raises `ValueError`. Map schemas are validated by the consumers.
`load_key` creates/reuses exactly 32 raw key bytes or generates an ephemeral key.
POSIX creation uses mode 0600; Windows privacy depends on the directory ACL.

| Demo | Authenticated map fields |
| --- | --- |
| Simple data | `bp`, `src`, `dst`, `seq`, `total`, `payload`, `session` |
| Continuous data | `bp`, `src`, `dst`, `segment`, `part`, `count`, `payload`, `session` |
| Simple EOF | `eof: true`, `session` |
| Continuous EOF | `eof: true`, `segments` (nonnegative integer), `session` |
| Custody data | `kind: bundle`, 16-byte `session`, `segment`, `part`, `count`, `seq`, `payload` |
| Custody ACK | `kind: custody_ack` or `ground_ack`, `session`, `seq` |
| Custody end | `kind: eof` or `eof_ack`, `session` |

Custody sequence is `(segment << 32) | part`. Segment is unsigned 32-bit; part
is 0..65535; count is 1..65536; payload is bytes. The filename identity is
`session.hex()-seq`, validated before file operations. `RelayStore` authenticates
and validates every spool record on startup and verifies its filename.
Invalid or old records fail startup; they are not migrated.

Custody ordering is: persist relay record -> ACK source -> forward/retry ->
persist ground receipt -> ACK relay -> delete/synchronize relay record.
Ground publishes `ground-NNNNNN.ts` after all parts of that segment are present
and consistent. It retains encrypted receipts under `.custody/SESSION/SEGMENT/`
for duplicates and replay. Output names contain no session ID: use a distinct
output directory per recording to avoid overwriting an earlier recording.

`durable_write` creates a temporary file in the destination directory, flushes
and fsyncs it, then atomically replaces the destination. POSIX also fsyncs the
directory; Windows skips directory fsync. No hardware power-loss guarantee was
tested. `GroundStore.accept` expects `message` to be the decoded form of `blob`;
it validates and persists, but the caller must authenticate before calling it.

Simple ground reorders chunks by sequence, including live contiguous writes.
Continuous ground assembles parts in order but publishes/plays **segments in
completion order**; it has no retransmission. Both fail incomplete transfers at
EOF. Continuous EOF declares the exact segment count; ground requires all IDs
from zero through that count minus one and no partial segments. An empty segment
uses one empty part. Zero segments is a valid protocol-level empty transfer;
the CLI still requires at least one input file. Old continuous EOF records
without the count are rejected. Custody retries source exchanges up to 20 times with 0.5-second ACK windows;
the relay resends pending records approximately every 0.2 seconds until stopped.
The viewer waits for contiguous filenames starting at zero and does not infer EOF.

## Maintaining coverage

Run `python3 docs/check_documentation.py` after adding/changing local sources.
The checker verifies the source inventory, Python module/public callable
docstrings, and relative Markdown links in local guides. It parses Python without
importing third-party packages. A pass establishes those structural checks;
it cannot prove that prose is accurate or every dependency is fully documented.
Update API contracts and this guide whenever behavior changes, inspect CLI help,
and run relevant regressions using [build and validation](build-and-test.md).

The [CRC follow-up](crc-review-2026-10-29.md) removes incompatible digest callback
casts and records the subsequent 27-entry suite and focused native validation.

The [custody-signal review](ccs-review-2026-10-30.md) documents integer-label
validation, full-width sequence bounds, the per-collection mission work limit,
and the associated parser/SQLite regressions in the existing storage test files.

The [sender follow-up](ccs-sender-review-2026-10-30.md) documents outgoing span
limits, safe sequence exhaustion, durable duplicate replay, and idempotent
ground publication. The optional fault-controller flag
`--replay-retained-duplicates` exercises original stored IDs with ADU feeding
gated and acknowledgement release controlled by a demo-only file gate.

The [publication durability follow-up](publication-durability-review-2026-10-30.md)
requires directory sync on matching replay records and adds real post-rename
error injection to the existing delivery regression.

The [completion-validation follow-up](completion-validation-review-2026-10-30.md)
shares segment validation between data and EOF and requires retained receipts
for completion. The helper reuses the existing scratch buffer.

The [file-read review](file-read-error-review-2026-10-30.md) requires a clean EOF
probe before successful file loads and records stdio error/close coverage.

The [custody-index review](custody-index-review-2026-10-30.md) documents staged
index/count/state publication, failed insertion cleanup, and the new real-tree
regression. The caller continues to own CT locking and custody acceptance counts.

The [admission review](custody-admission-review-2026-10-30.md) documents duplicate
precedence, overflow-safe byte checks, pending batch reservations and rejection
cleanup outside the storage mutex. It adds the admission regression to the inventory.

The [concurrent-storage review](storage-parallel-review-2026-10-30.md) replaces
process-global prepared-statement ownership with a context owned by each store
invocation. It documents private helper changes and the new parallel regression.

The [SQLite binding review](sqlite-bindings-review-2026-10-31.md) releases borrowed
wire-buffer parameters before return and documents error/cleanup guarantees in
the private chunk writer. The new direct regression uses real SQLite bindings.

The [SQL completeness review](storage-completeness-review-2026-10-31.md) requires
one metadata row, recovery row and each blob row before success, and performs
transactional duplicate lookup before writing. Existing transaction and parallel
fixtures now exercise suppressed writes, unrelated UNIQUE failures and lookup
preparation failures without adding source files.

The [custody SQL review](custody-transactions-review-2026-10-31.md) removes shared
statement/query state from custody operations and makes filtered retransmission
scheduling transactional. Its regression checks overlap, rollback and ownership;
SQL loading/maintenance helpers remain a separate concurrency review item.

The [SQL ownership review](sql-ownership-review-2026-10-31.md) closes the previously
listed shared-statement work in loading and maintenance helpers. Calls own prepared
statements and generated selection queries; each instance still requires storage
serialization. The new regression checks 25 deterministic overlap/failure rounds.

The [database-size review](db-size-review-2026-11-01.md) expands the existing SQL
regression with real-file geometry, failed query execution/preparation, null-input
and cleanup checks. Size telemetry uses actual page geometry and fails closed.

The [selection rollback review](selection-review-2026-11-01.md) adds six cases
for interrupted queries and exhausted append capacity. Failed selections preserve
the published batch bounds and existing prefix, allowing a clean retry.

The [egress retry review](egress-retry-review-2026-11-01.md) expands
`integration/storage_error_regression.c` with actual storage-caller retries after
SQL marking failures. Consumed batches remain intact until marking succeeds; tests
check local/remote rollback, lock release and no repeated loading/queueing.

The [startup accounting review](accounting-review-2026-11-01.md) expands
`integration/storage_init_regression.c` with persisted-field validation, failed
recovery publication and retry cases. Counters publish from one validated snapshot
after successful query completion and cleanup.

The [scalar accounting review](scalar-accounting-review-2026-11-01.md) expands
`integration/storage_init_regression.c` with direct getter validation, completion
errors, count boundaries and output preservation. Exported raw SQL text stays
compatible; the validated helpers use private immutable queries.

Publication tooling lives in `scripts/bootstrap.sh` (dependency checks, native build
and integration/native tests), `scripts/package_source.py` (committed recursive
source export) and `.github/workflows/ci.yml` (clean Ubuntu validation/artifacts).
See [quick start](quickstart.md) and [publishing](publishing.md).

### Native BSL verification fixtures

- `demo/bsl_reference_peer.py` constructs and verifies the fixed test profiles with Python cryptographic primitives and CBOR. See the [endpoint tests](../demo/test_security.py).
- `integration/bsl_boundary_test.c` exercises native metadata ownership, partial failures, shutdown and key rotation using test-only link wrappers.
- `scripts/verify-rhel9-bsl.sh` qualifies a native build under the operator's RHEL 9 FIPS and SELinux deployment policy.

### AlmaLinux lab and transport benchmarks

See [confined DTN reproduction and measurements](alma10-confined.md).
- `scripts/verify-alma10-confined.sh` prepares a private cFS runtime with the policy in `scripts/selinux/bpnode_lab.te`.
- `scripts/stcp_chain.c` exercises the C STCP adapter across four loopback links.
- `scripts/build_x25.sh` builds three Linux workers for the [WSL receive benchmark](wsl-x25-rx.md).
- `scripts/x25_node.c` encodes and validates BPv7 with BSL over the BPLib STCP adapter.
- `scripts/compare_x25.py` controls five processes and measures complete transfers.
- `scripts/report_x25.py` verifies the balanced matrix and prints median performance tables.
- `scripts/build_secure.sh` prepares a disposable [encrypted WSL mission](wsl-secure.md) and three builds.
- `scripts/large_mission.py` resizes the temporary cFS build for up to 1 MiB of data per segment.
- `scripts/run_segment_sweep.py` runs the [encrypted segment and GPU batch comparison](wsl-gpu-segments.md) and [optimized CUDA follow-ups](wsl-gpu-optimized.md).
- `scripts/compare_streams.py` alternates and verifies [one- versus two-stream CUDA controls](wsl-gpu-streams.md).
- `scripts/compare_pipeline.py` measures [final-hop and four-hop custody on the same GPU build](wsl-gpu-pipeline.md).
- `scripts/compare_application.py` runs and reports the [repeated checksummed application trials](wsl-gpu-application.md).
- `scripts/compare_recovery.py` alternates [GPU recovery controls](wsl-gpu-recovery.md) and compares recovery gaps across full application runs.
- `scripts/test_compare_application.py` checks trial rotation, input bounds and measurement validation offline.
- `scripts/report_segment_sweep.py` verifies the sweep CSVs and compares each build with Rust CPU.
- `scripts/run_secure.sh` schedules the standard and nested comparisons.
- `scripts/run_gcm_control.sh` measures one launch per target with the same [final-hop window as the batched GPU trials](wsl-gpu-gcm-batch.md).
- `scripts/compare_secure.py` controls five live processes and verifies custody across a relay restart.
- `scripts/secure_x25.py` carries checksummed application bundles through the encrypted mission.
- `scripts/audit_custody_trace.py` correlates [late acceptances](wsl-custody-replay.md) with assignments, downstream signals and commits.
- `scripts/audit_secure_gcm.py` independently verifies Rust sink archives for the [CUDA AES-GCM comparison](wsl-gpu-gcm.md).
- `scripts/report_secure.py` validates and summarizes the encrypted trial CSVs.
- `scripts/compare_pq.py` runs a confined five-node signed transfer with fresh keys.
- `scripts/check_pq_interop.py` checks C and Rust package agreement and 22 rejection cases.
- `scripts/pqcheck.c` provides the C sender and receiver for the standalone package test.
- `scripts/compare_stcp.py` alternates the C and Rust benchmark executables and writes raw rates.

### Upstream interoperability

- `demo/test_upstream_ipn_routing.py` compares destination decoding, SQLite route keys and live UDP egress across two native BPNode installations. See the [IPN routing regression](upstream-ipn-routing.md).

- `demo/test_hdtn_profiles.py` exercises the extended HDTN security roles with both compiled peers.
- `demo/test_hdtn_native.py` tests native HDTN transit and custody, including refusal and recovery. See the [runbook](hdtn-native.md).
- `demo/test_ion.py` runs the [ION interoperability matrix](ion-interop.md) using C and Rust endpoints and native ION and HDTN UDP nodes.
- `demo/report_qualification.py` combines the [114 current results](alma-qualification.md). `demo/test_qualification.py` checks the evidence gates and TCPCLv4 collector.
- `integration/tcpclv3_induct.h` reassembles bounded TCPCLv3 records on optional passive contacts with [the µD3TN patch](../patches/ud3tn-tcpclv3-rx.patch). `demo/test_tcpclv3_induct.c` exercises the reader using socket pairs.
- `demo/expanded_relays.py` tests Hardy, µD3TN and Unibo-BP. `demo/report_expanded.py` exports the [expanded matrix](alma-expanded.md). `demo/test_expanded.py` verifies framing and case coverage.
- `demo/test_unibo_progress.cpp` tests the [Unibo-BP TCPCL patch](../patches/unibo-tcpcl-progress.patch) with early, invalid and repeated ACKs and a short write.
- `demo/report_unibo_latency.py` checks the 20 matched Unibo-BP to C latency trials and exports the burst comparison.
- `demo/compare_relays.py` runs the [two-node relay grid](alma-relays.md) with C, Rust, HDTN and ION.
- `scripts/alternate_custody_windows.sh` rotates protected LTP offer windows. `demo/report_custody_windows.py` exports the [storage measurements](alma-custody-windows.md) and `demo/test_custody_windows.py` verifies both campaigns.
- `demo/secure_relays.py` coordinates the [protected relay matrix](alma-secure-relays.md) with the Rust endpoints in `scripts/secure_relay.rs`.
- `scripts/qualify_secure_relays.sh` exercises access loss and restart. `scripts/interrupt_relays.sh` interrupts the IPv4 CLA.
- `scripts/compare_relay_options.sh` and `scripts/compare_secure_options.sh` alternate Rust peer settings.
- `demo/collect_secure_relays.py` checks rejected offers. `demo/report_secure_relays.py` validates the matrix and exports CSV. `demo/test_secure_relays.py` checks evidence integrity.
- `demo/relay_metrics.py` measures adjacent bytes, CPU and memory for the [full resource matrix](alma-cla-resources.md).
- `demo/report_relay_metrics.py` validates every case and generates the CSV and CLA summary. `demo/test_relay_metrics.py` tests its coverage and rejection checks.
- `demo/test_hdtn_mtls.py` checks [HDTN client identity, rejection and TLS resource use](alma-hdtn-mtls.md) with real Rust and HDTN peers. Apply `patches/hdtn-mtls.patch` first.
- `demo/report_relays.py` validates and reports the archived bursts. `demo/test_report_relays.py` checks the tables and rejection cases.
- `scripts/compare_delivery.py` compares [durable file publication on AlmaLinux](alma-delivery.md) with one-second timers.
- `demo/test_delivery_publication.py` injects staging, name and directory failures into the C publication path.
- `scripts/probe_hdtn_startup.py` forces and verifies the [HDTN startup race](alma-hdtn-startup.md) in disposable builds.
- `scripts/repeat_hdtn_startup.sh` checks twelve fresh HDTN to ION sessions with link loss.
- `demo/report_hdtn_startup.py` validates the scheduling evidence and all encrypted matrix measurements.
- `demo/test_hdtn_startup.py` rejects missing or mixed startup evidence.
- `demo/report_ion_cteb.py` checks the [direct ION custody matrix](alma-ion-cteb.md), its upstream failure controls and the updated CLA map.
- `demo/test_ion_cteb.py` verifies refusal evidence and rejects changed blocks or incomplete direct runs.
- `scripts/interrupt_ion_wrapped.sh` reruns the earlier opaque ION link-loss controls alongside the direct cases.
- `demo/report_delivery.py` checks encrypted transfers, publication timing and the directional CLA map.
- `demo/test_delivery_metrics.py` checks coverage, timing, native trials and simulated contacts.
- `demo/confined_orbit.py` prepares an isolated SELinux runtime. `demo/orbit_evidence.py` checks signed returns and times each completed hop.
- `demo/test_forward_queue.py` drives live mixed LTP queue tests. `demo/test_forward_report.py` checks worker evidence.
- `integration/bplib_ltp_priority.h` selects the next LTP class. `scripts/build_priority.sh` builds C and Rust selectors for the shared contact emulator.
- `demo/test_priority.py` checks marking and service order. `demo/report_priority.py` audits [orbital priority results](alma-priority.md). `demo/test_priority_report.py` tests both priority and stream evidence.
- `demo/matched_duration.py` selects test durations and CPU sets. `demo/report_matched.py` produces the [matched CLA and sustained results](alma-matched.md). `demo/test_matched.py` checks interval and resource calculations.
- `demo/compare_readiness.py` runs matched binaries. `demo/report_readiness.py` audits [event-driven packet results](alma-readiness.md). `demo/test_readiness.py` checks evidence and build labels.
- `demo/diagnose_stream.py` and `demo/report_stream_diagnosis.py` isolate [uncapped adapter costs](alma-stream-diagnosis.md).
- `demo/report_session_windows.py` generates the [LTP window results](alma-session-windows.md). `demo/test_session_report.py` checks TCP overlap and session evidence.
- `demo/test_ltp_windows.py` drives both LTP outducts with reordered, missing and duplicate reports.
- `demo/stream_cla.py` measures uncapped adapters. `demo/report_stream_cla.py` compares [sustained rates](alma-uncapped.md) and `demo/test_stream_cla.py` checks the accounting.
- `demo/report_forward_queues.py` generates the [bounded forwarding comparison](alma-forward-queues.md) and its link and worker tables.
- `demo/report_return.py` exports the [cumulative throughput report](alma-return.md), chart and per-hop measurements. `demo/test_return_report.py` exercises negative controls.
- `demo/test_orbit_custody.py` exercises encrypted [orbital custody](alma-orbit.md) with the compiled endpoints in `scripts/secure_relay.rs`.
- `demo/orbit_meter.py` records IPv4 and process measurements in the private network namespace.
- `demo/report_orbit.py` validates the orbital records and exports hop measurements. `demo/test_orbit_report.py` checks rejection of incomplete results.
- `demo/orbital_links.py` applies range, visibility and a finite link rate to two real UDP paths.
- `demo/test_mixed_cla.py` drives the [20-node regression](mixed20.md) and checks protected blocks and native relay counters across 19 links.
- `demo/cla_certs.py` issues short-lived TLS identities for the loopback tests.
- `demo/profile_cla.py` measures [adjacent-hop latency, socket efficiency and resource use](alma-ltp-cost.md).
- `demo/compare_cla.py` collects or validates [AlmaLinux CLA measurements](alma-cla-pairs.md).
- `demo/test_compare_cla.py` verifies the grid and published tables offline.
- `demo/test_hdtn_ground.py` exchanges bundles between the compiled BSL bridge and NASA's HDTN UDP ground station. See the [HDTN interoperability test](hdtn-ground.md).
- `demo/test_hdtn_custody.py` passes protected data through HDTN between two native C custodians, preserves all six extension blocks at C ingress, and verifies delivery and custody drain after storage recovery. See the [five-node runbook](hdtn-ground.md#five-node-protected-custody-through-hdtn).

## Standalone SPP and mission operations

- [SPP wire profile and ION matrix](spp.md). `integration/bplib_spp_cla.h` and `integration/bplib_spp_cla.c` implement the managed packet channel. `integration/spp_peer.c` is the stream adapter. `integration/spp_api_test.c` checks buffer and API behavior. `demo/check_spp.py` drives packet vectors and the live matrix.
- [COSMOS ground node](cosmos-moc.md). `demo/moc/package.py` selects the BPNode plugin profile. `demo/moc/monitor.c` handles cFE commands and telemetry. `demo/moc/configure.sh`, `demo/moc/stage.sh` and `demo/moc/strip.cmake` prepare a private lab.
- `demo/moc/units.sh`, `demo/moc/start-stack.sh` and `demo/moc/monitor.sh` launch the services. `demo/moc/first_login.py` initializes access. `demo/moc/probe.py` and `demo/moc/check_delivery.py` verify fresh telemetry and five-node delivery.
- [Five-node flight SPP](spp-flight.md) uses `demo/moc/run_spp.sh` to attach the test mission to the active operator. `demo/spp_flight.py` coordinates ION, file verification, custody drain and resource observations. `scripts/spp_meter.c` records packet timestamps without payloads.
- [C SPP buffering and qualification](spp-receive.md) covers configurable receive limits. Use `demo/report_spp_receive.py` to check for loss and regenerate the tables.

## Concurrent lunar video mission

See [Houston replay and the 11-node measurements](lunar11.md).
`demo/lunar/run.sh` builds disposable sources with `demo/lunar/lab.patch`,
then `demo/lunar/mission.py` launches the mission with the delayed TCPCL
switch in `demo/lunar/contact.py`. The checks are in
`demo/lunar/test_lunar.py` and `demo/lunar/verify_suit.rs`.
`demo/lunar/replay.sh` packages `demo/lunar/index.html` using
`demo/lunar/plugin.txt` and `demo/lunar/openc3-cosmos-lunarvideo.gemspec`.
Only the loopback MOC should host the static replay.

## Live RTP playback

The [live lunar report](lunar-live.md) covers the standalone
`demo/lunar/rtp_input.rs` and `demo/lunar/rtp_output.c` adapters.
`demo/lunar/rtp.py` manages the paced source and checks the stream.
`demo/lunar/install.sh` prepares the private runtime.
`demo/lunar/pass.sh` and `demo/lunar/start.sh` launch each pass.
`demo/lunar/hub.py` serves local playback. `demo/lunar/liveplayer/install.sh`
deploys `demo/lunar/liveplayer/index.html` using
`demo/lunar/liveplayer/plugin.txt` and
`demo/lunar/liveplayer/openc3-cosmos-lunarlive.gemspec`.
`demo/lunar/watch.py` samples guest Firefox.
`demo/lunar/verify_live.py` checks the completed trial.
`demo/lunar/test_media.py` exercises UDP input, output and invalid records.

## Three-camera channel

The [independent astronaut experiment](lunar13.md) uses `demo/lunar/crew/independent.patch`
on the exported C and Rust sources. `demo/lunar/crew/stage.sh` stages a separate runtime.
`demo/lunar/crew/check_keys.py` checks C decapsulation, `demo/lunar/crew/verify_crew.rs`
checks the Rust pins, and `demo/lunar/crew/test_results.py` checks [both runs](lunar13.json) and the [orbital custody regression](lunar13-custody.json).
The [crew comparison](lunar13-comparison.md) and [measurements](lunar13-comparison.json)
cover the two custody modes. `demo/lunar/test_rollover.py` checks the session boundary,
`demo/lunar/crew/threads.py` samples CPU and scheduling, and
`demo/lunar/crew/check_handoff.rs` checks durable noncustodial relay admission.
The [timing study](lunar13-custody.md) describes the loss hook, CCS range accounting and corrected configuration.

See [Live Video](live-video.md) for the COSMOS channel and measurements.
`demo/lunar/crew/encode.sh` prepares distinct fixtures, `demo/lunar/crew/camera.py`
paces each source, `demo/lunar/crew/channel.py` supervises capture and
`demo/lunar/crew/receiver.py` decodes completed frames.
The [4K streaming comparison](lunar13-uhd.md) uses `demo/lunar/crew/encode_uhd.sh`
to prepare a UHD feed and `demo/lunar/crew/uhd_results.py` to reduce frame timestamps
into [timing and deployment measurements](lunar13-uhd.json).
The [adaptive 4K comparison](lunar13-adaptive.md) adds the rover feedback controller
and timestamp-driven playout in `demo/lunar/crew/adaptive.py`.
`demo/lunar/crew/test_adaptive.py` covers controller and buffer behavior.
`demo/lunar/crew/compare_adaptive.py` replays the controller and reduces verified
delivery and timing data to [per-pass results](lunar13-adaptive.json).
The [playback interruption investigation](lunar13-stalls.md) adds a configurable
receiver age check and bounded playout stretch, `demo/lunar/crew/diagnostics.py` to correlate five-hop
timing, and `demo/lunar/crew/compare_stalls.py` to verify the runs and generate
[comparison evidence](lunar13-stalls.json).
The [20 and 30 fps study](lunar13-fps.md) adds all-camera feedback, time-based
reserve settings and an exact 90 kHz RTP clock. `demo/lunar/crew/test_fps.py`
tests stalled views, pacing, marker handling and timing.
`demo/lunar/crew/compare_fps.py` matches the five stages to the affected frames
and verifies the [eight full runs](lunar13-fps.json).

The [three-camera 4K30 comparison](lunar13-triple.md) uses independent VP9
fixtures and a common bitrate controller. `demo/lunar/crew/compare_triple.py`
checks both custody modes and retains [measurements](lunar13-triple.json)
from the higher bitrate trials, including an incomplete run.
`demo/lunar/crew/server.py` shares the live pictures and schedules
`demo/lunar/crew/pass.sh`. `demo/lunar/crew/install.sh` installs
`demo/lunar/crew/lunar-video.service`, `demo/lunar/crew/index.html`,
`demo/lunar/crew/plugin.txt` and `demo/lunar/crew/openc3-cosmos-livevideo.gemspec`.

The [COSMOS wall](lunar-wall.md) uses `demo/lunar/crew/tracker.py` to group
switch observations by hop and source. `demo/lunar/crew/test_tracker.py`
checks compact sequence ranges and `demo/lunar/crew/watch_wall.py` exercises
the signed-in browser workflow in a separate Firefox profile.

See [secondary traffic measurements](lunar-downlink.md) for the shared
contact budget in `demo/lunar/crew/downlink.py`, the tests in
`demo/lunar/crew/test_downlink.py` and the reducer in
`demo/lunar/crew/compare_downlink.py`.

The [native lunar test](lunar-native.md) and [four runs](lunar-native.json)
cover the in-process workers in `demo/lunar/crew/aux.c` and
`demo/lunar/crew/aux.rs`. Build them with `demo/lunar/crew/build_aux.sh`.
The scheduler adapter is `demo/lunar/crew/native.py` and
`demo/lunar/crew/test_native.py` checks the native libraries.

[Moonbase routing](lunar-multipath.md) and the [campaign measurements](lunar-multipath.json)
cover `demo/lunar/routing.py`, the matching selectors
`demo/lunar/crew/route.c` and `demo/lunar/crew/route.rs`, the lab-only
`demo/lunar/crew/multipath.patch`, the loader fix in `demo/lunar/crew/relocate.cmake`, configuration tests in
`demo/lunar/crew/test_routes.py` and the route and custody checks in
`demo/lunar/crew/compare_routes.py`.

The [continuous visibility and playback tests](lunar-visibility.md) cover Moonbase contact gating in `demo/lunar/contact.py`, the orbital clock in `demo/lunar/routing.py` and Houston scheduling in `demo/lunar/crew/receiver.py`.

The [5 Mbps playback experiment](lunar-playback.md) uses `audit_agency.py` to check directed bandwidth, custody and live browser evidence. The [agency flight profile](lunar-flight.md) uses `flight.py` to boot cFE, `radio.py` to reserve shared bands and `agency_video.py` to publish verified frames. The [scenario console](lunar-scenarios.md) uses `demo/lunar/crew/scenario.py` to launch native workers and `scenario_bridge.py` to isolate external transit routers. The [recovery tests](lunar-recovery.md) cover shared TCPCL receive limits, final record ordering and custody under load.

The [telemetry latency investigation](lunar-telemetry.md) covers the independent worker pipeline, [finite timings](lunar-telemetry.json), [diagnostic probes](lunar-telemetry-probes.json) and two live verifications with `demo/lunar/crew/compare_telemetry.py`.

The [TCPCLv4 and BPSec lunar experiment](lunar-secure.md) includes
[the four comparison runs](lunar-secure.json) and
[one lost acceptance](lunar-loss.json). Native hosts share
`demo/lunar/crew/wire.h` and `demo/lunar/crew/custody.h`. The Rust transport
bridge is `demo/lunar/crew/tcp.rs` and the private standalone C transport
definitions are in `demo/lunar/crew/standalone/bplib_cla.h`.
`demo/lunar/crew/audit_custody.py` independently verifies the stored data
and reverse signals after shutdown.
