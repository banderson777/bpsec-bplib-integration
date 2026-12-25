# Concurrent rover operation over encrypted LTP

25 December 2026 UTC · AlmaLinux 10.3 · [Main trials](alma-rover.jsonl) · [C window control](alma-rover-window.jsonl)

**One logical rover at ipn:20 ran three services at once.** All 18
positive trials delivered the three streams byte for byte, including
nine trials that crashed the forwarding worker while it held custody.
Both wrong-key controls passed. During continuous contact the first
command arrived in a median **60.0 ms in C and 33.0 ms in Rust**.
No claim about command deadlines on a radio link follows from loopback.

## Operating model

| Flow | Service 1 application path | Rover's work | Keys provisioned at rover |
| --- | --- | --- | --- |
| Science | 20 → 50 (Earth MOC) | Originate, encrypt and retain until authenticated acceptance | Science AES and downstream custody verifier |
| Suit | 10 → 20 → 40 (orbital receiver) | Check routing metadata, accept durable custody, forward ciphertext and process hop signals | Upstream and downstream custody keys only |
| Command | 50 → 20 | Verify authenticated encryption, decrypt and deliver locally | Command AES and upstream custody signer |

The implementation uses **three concurrent native processes sharing a
BP node number**, with separate LTP engines, contacts, working
directories, stores and worker threads. This avoids sharing the C
bridge's process-wide security context or a single Rust role and SQLite
writer. A role restart reopens its own store. The test used seven
processes across four logical nodes because the MOC also sends and
receives independently. The Python driver launches and measures the
workers. Native code does bundle, crypto, routing and custody work.

This is a fixed contact plan. Each directed port selects a configured
worker whose policy pins the expected application pair. It does not
multiplex all roles on a single socket, use a shared routing database
or schedule access to one physical radio. Coordinate aggregate resource
limits across workers. All processes ran under the same test account.
Provisioning different keys to each worker does not isolate files from
another process with the same OS permissions.

Use the [C mission](https://github.com/banderson777/bp/commit/7e0d5f839449418fe596ee7a94e5ac0e95f4c6bd)
with this integration revision and the
[Rust host](https://github.com/banderson777/bpsec-bplib-rust/commit/b81b401a4954a5088c58ddfbd775653bb3735e99).
Set `BPNODE_ROVER_FLOW` or `RUST_BPNODE_ROVER_FLOW` to `science`,
`suit` or `command`. Leave it unset for the existing mission.
The [driver](../scripts/rover.py) provides the matching roles, peer
engine IDs, hop credentials and ports. C slots 1, 2 and 5 identify
source, relay and sink workspaces only. The rover owns science slot 1,
suit slot 2 and command slot 5. Rust uses the corresponding source,
relay and destination roles. Applications must supply the actual
configured endpoints. Never reuse a store for a different flow.

## What was measured

The shared VM had four vCPUs, XFS and IPv4 loopback. The C build uses
the native cFS mission, BPLib, BSL and QCBOR. The Rust CPU build uses
the software/EPP/LTP host fixture outside cFE. Both paths use SQLite
and OpenSSL. The Rust file callback delivers complete ADUs and the C
sink persists files and receipts. The runtime and publication costs
differ. This is a comparison of these application paths.

* Three alternating C/Rust rounds ran live and restart cases. Each
  released 1,024 × 4,096 bytes of random science data and the same
  volume from the suit. After record 7 was visible in both sinks, the
  MOC injected 64 simulated commands of 256 bytes each. Each flow added
  40-byte application headers and a separate EOF record. The driver
  checked all expected lengths and then exact content. Command delivery
  ends at the file callback. No actuator was invoked.
* Bulk SQL admission and release caps were 8/8, commands 1/8. Rust
  bulk receivers used up to eight signed responses within 25 ms and
  command responses used individual signals. C used its existing
  aggregation. All links used all-red LTP over UDP, 1,024-byte maximum
  segments and **1,000 ms checkpoint, report and custody retry timers**.
  SQLite retained WAL and FULL synchronization. The C 64 control changes
  only the suit source's outstanding custody window from 1,024 to 64.
  It ran separately after the main series.
* A successful trial required at least one new forward session on **each
  of the four links** between command release and complete command
  delivery. Neither bulk file could have completed at the command
  completion check. The recorded minimum over all links and trials was
  57 sessions. This demonstrates concurrent traffic during the burst.
  It does not establish maximum parallelism or bounded worst-case latency.
* The restart case killed the orbiter after the command burst, waited
  for a forwarding backlog, killed and reopened only the rover transit
  worker, verified the committed outbound identifiers were still held,
  and relaunched the orbiter after at least two seconds offline.
  Science and command workers stayed up. Recovery starts at orbiter
  relaunch and ends with complete suit delivery. Commands were not
  injected a second time during the outage.
* The main series saw guest one-minute load 0.90–2.13 and the separate
  control 0.67–2.44. No exclusive host reservation was made. Ranges and
  small sample sizes matter when comparing these results.

## Measurements

Medians are across three runs per row except where indicated.
Rates divide useful file bits by seconds from each flow's own gate
through publication including EOF. Suit throughput counts the file
once over two hops. It includes the interruption in restart cases.
First command is gate to visibility of the first full command. Burst
includes all 64 commands and EOF. The final polling interval is about
2 ms plus measurement work. This is application latency on the VM.

CPU percentages use one logical CPU as 100%. The rover columns sum its
three workers. All CPU includes both remote endpoints of the suit path
and the two MOC workers. Drain runs from first bulk release to observed
clearance of all obligations. CPU and writes use that window and include
stopped generations. Baselines for restarted workers are taken at
readiness, excluding their startup CPU and writes. PSS is median
readiness and largest sampled simultaneous sum, nominally every 25 ms
during delivery. Sampling pauses during synchronous restart operations.
Linux write_bytes includes diagnostic and application I/O. It cannot
determine flash wear.

Hop latency measures first segment send to first receiver report send,
including local processing. The columns give medians of per-run p50
and p95 values for sessions with a report. Unanswered attempts count
toward bytes. A report may precede BP custody acceptance, especially
on the C transit worker. Useful percentage divides payload bytes by all
successfully sent UDP payload bytes in both directions, including LTP
control, retries and signed custody traffic. IP, UDP and radio framing
are excluded. Only the LTP/UDP CLA was exercised.

| Mode | Stack | Science Mbps (range) | Suit Mbps (range) | First command ms | Burst ms | Command Mbps | Recovery s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 5.140 (5.03–5.21) | 5.215 (5.11–5.27) | 60.0 | 763.6 | 0.172 | — |
| live | Rust | 8.087 (7.54–8.81) | 7.086 (6.69–7.57) | 33.0 | 403.8 | 0.325 | — |
| live | C 64 | 4.724 (4.64–5.27) | 4.799 (4.72–5.35) | 59.8 | 613.4 | 0.214 | — |
| restart | C | 5.937 (5.89–5.96) | 3.228 (3.23–3.24) | 60.8 | 804.5 | 0.163 | 7.410 |
| restart | Rust | 9.648 (9.23–9.95) | 5.676 (5.47–5.86) | 30.8 | 393.9 | 0.333 | 3.432 |
| restart | C 64 | 5.124 (4.86–5.77) | 2.807 (2.76–2.94) | 48.9 | 636.9 | 0.206 | 9.168 |

| Mode | Stack | Rover CPU % | All CPU % | Rover CPU s | Ready / peak PSS MiB | Rover writes MiB | Drain s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 17.1 | 44.9 | 1.110 | 62.07 / 70.72 | 73.10 | 6.534 |
| live | Rust | 21.5 | 47.6 | 1.006 | 6.45 / 12.98 | 73.74 | 4.739 |
| live | C 64 | 18.5 | 46.7 | 1.317 | 62.06 / 69.46 | 73.18 | 7.111 |
| restart | C | 13.2 | 35.2 | 1.364 | 62.03 / 70.75 | 75.27 | 10.403 |
| restart | Rust | 18.8 | 40.5 | 1.093 | 6.46 / 14.88 | 73.94 | 5.919 |
| restart | C 64 | 14.9 | 36.6 | 1.726 | 62.05 / 69.62 | 74.36 | 11.964 |

| Mode | Stack | IPN hop | p50 ms | p95 ms | Useful % | Min concurrent starts |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| live | C | 20 → 50 | 4.893 | 7.476 | 91.55 | 80 |
| live | C | 10 → 20 | 0.067 | 4.917 | 60.79 | 573 |
| live | C | 20 → 40 | 5.046 | 7.549 | 91.56 | 86 |
| live | C | 50 → 20 | 7.074 | 9.632 | 44.69 | 65 |
| live | Rust | 20 → 50 | 3.039 | 5.242 | 91.48 | 68 |
| live | Rust | 10 → 20 | 1.933 | 4.287 | 91.55 | 87 |
| live | Rust | 20 → 40 | 2.018 | 4.242 | 91.36 | 58 |
| live | Rust | 50 → 20 | 4.455 | 6.218 | 32.87 | 65 |
| live | C 64 | 20 → 50 | 4.933 | 8.184 | 91.53 | 73 |
| live | C 64 | 10 → 20 | 0.071 | 0.221 | 91.57 | 126 |
| live | C 64 | 20 → 40 | 5.065 | 8.458 | 91.54 | 83 |
| live | C 64 | 50 → 20 | 5.522 | 8.001 | 44.41 | 65 |
| restart | C | 20 → 50 | 3.815 | 7.642 | 91.57 | 82 |
| restart | C | 10 → 20 | 0.068 | 2.639 | 42.96 | 568 |
| restart | C | 20 → 40 | 3.283 | 7.596 | 82.94 | 92 |
| restart | C | 50 → 20 | 7.475 | 11.047 | 44.40 | 65 |
| restart | Rust | 20 → 50 | 2.314 | 4.561 | 91.53 | 69 |
| restart | Rust | 10 → 20 | 1.576 | 3.497 | 91.48 | 87 |
| restart | Rust | 20 → 40 | 1.648 | 3.768 | 90.74 | 57 |
| restart | Rust | 50 → 20 | 4.465 | 6.627 | 32.87 | 65 |
| restart | C 64 | 20 → 50 | 4.303 | 9.034 | 91.54 | 76 |
| restart | C 64 | 10 → 20 | 0.075 | 0.238 | 77.38 | 130 |
| restart | C 64 | 20 → 40 | 4.698 | 10.361 | 84.82 | 85 |
| restart | C 64 | 50 → 20 | 5.941 | 9.753 | 45.01 | 65 |

## Bottlenecks and deployment implications

* Rust used more rover CPU per second during continuous contact but
  consumed 1.006 CPU seconds per mission compared with C's 1.110.
  It completed the three flows and drained sooner. The forwarding
  worker used the most CPU in both stacks (0.533 s C, 0.612 s Rust)
  and accounted for 42.39 and 46.54 MiB of charged writes respectively.
  No database-locked or would-block log events were observed.
* The C suit uplink used 1,544, 1,572 and 1,028 sessions for 1,025
  records. Rust used 1,025 each time. C's early LTP reports permit a
  rapidly growing pipeline before downstream custody catches up.
  With a 64-record source window C used exactly 1,025 sessions each
  time. Median useful bandwidth on that hop increased from 60.79% to
  91.57%, while median suit goodput fell 8.0% and recovery took 9.168
  instead of 7.410 seconds. The change is consistent with reducing
  outstanding work exposed to retry. The meter does not attribute
  every extra session to a specific timer. Keep this tradeoff optional.
* Counting useful bytes once per hop, network efficiency was 78.24%
  C, 91.25% Rust and 91.42% C 64 live. Restart values were 65.07%,
  91.05% and 84.39%. Small commands had a larger relative cost,
  especially with individual Rust custody replies. Retain low-latency
  replies when responsiveness is more important than airtime.
* At readiness the rover used 76 C threads or 17 Rust threads across
  three processes. The CPU1 tree plus bridge occupied 1,658,880 bytes
  allocated on disk and the Rust host executable 4,694,016 bytes.
  These are partial build footprints. Budget shared dependencies,
  any per-worker copies, database and WAL growth, input spools and
  contact backlog separately. The C local group is volatile before
  commit. Keep original science data until durable acceptance.
* For small satellites and lunar rovers, measure power, thermal
  limits and storage endurance on hardware. Reserve radio bandwidth
  and disk capacity for command responses. For lunar bases and ground
  stations, test simultaneous contacts against real shared modems.
  For cloud and MOC deployments, measure storage tail latency, CPU
  quotas and multiple rovers per host. The test did not enforce
  per-role CPU quotas or a command deadline.

## Security and restart evidence

Only the originating endpoint encrypts and only the final destination
opens the AES-256-GCM payload. The rover's suit worker receives no AES
key. Each adjacent pair gets a distinct HMAC-SHA-512 BIB key for CCS.
The worker verifies custody responses separately from LTP reports.
The driver checks actual source, destination and local identities and
rejects a payload key in the transit workspace. The wrong-key controls
supplied a different command decryption key and a different science
custody verifier key. Both stacks reported both authentication failures,
delivered no command records, retained outstanding custody and made
progress on the positive controls. The test covered hop authentication
and endpoint protection. It adds no transit sender signature policy,
command authorization service or mission-level replay ledger.

The nine interrupted transfers retained 110–172 identifiers at the
restart check. The driver checked every recorded ID after reopening.
All positive runs passed exact delivery and two seconds of repeated
clear-store checks. Rust logged 17, 17 and 22 connection refusals
during the scheduled outages and none during live operation. These
were process crashes with functioning storage, not physical power cuts.

AlmaLinux reported FIPS mode 1 and SELinux Enforcing. The login ran
under unconfined_t. This run provides no confined-domain or module
certification. The native regression selection passed 27 C checks and
136 Rust tests. The normally ignored Rust file worker was explicitly
launched by the driver.

Fresh 4 MiB C and Rust single-hop transfers also passed with the original
direct topology, including byte comparison and custody drain.

## Reproduce

Use a clean recursive integration checkout with this report and a
sibling Rust checkout at the revision above. Use the
[AlmaLinux dependencies](alma-ltp-mixed.md#reproduce-on-almalinux),
Rust 1.100.1, Python 3.12, GNU tools, user and IPC namespaces, XFS
under /var/tmp and available loopback UDP ports 33000–33055. Set
QCBOR and MLIB to absolute paths and configure private Jansson paths
if needed. Use a clean environment without mission or tracing overrides.
The build script archives the Rust checkout's HEAD and copies the C
mission into a private workspace. Keep the installed libraries available.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = b81b401a4954a5088c58ddfbd775653bb3735e99
lab=$(mktemp -d /var/tmp/rover.XXXXXXXX)
export OUT="$lab/build"
mkdir "$OUT"
LTP_FIVE=1 LTP_DIRECT=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
cc -O2 -Wall -Wextra -Werror -shared -fPIC scripts/cla_meter.c -o "$lab/hops.so"
export LD_LIBRARY_PATH="$OUT/native/integration:$OUT/src/BSL/build/default/src:$QCBOR/lib:${LD_LIBRARY_PATH:-/usr/lib64}"
python3 scripts/rover.py "$OUT" "$lab/hops.so" "$lab/full.jsonl" --modes negative live restart
python3 scripts/rover.py "$OUT" "$lab/hops.so" "$lab/window.jsonl" --arms C --suit-window 64
python3 scripts/report_rover.py "$lab/full.jsonl" "$lab/window.jsonl"
ROVER_BSL="$OUT/native/integration/libbplib_bsl_security.so" python3 scripts/test_rover.py
```

The negative controls run once per stack. Each measured series runs
three rounds. The driver creates and removes private per-trial runtime
directories. Keep the output files and choose fresh names for a rerun.
To check the committed evidence offline run `python3 scripts/report_rover.py`
and `python3 scripts/test_rover.py`. The native key-loader test requires
ROVER_BSL. Run the supporting regressions with the same build.

```bash
export CMAKE_PREFIX_PATH="$QCBOR"
cmake --build "$OUT/native/integration" -j3 --target bplib_ltp_cla \
    storage_init_regression storage_commit_regression storage_binding_regression \
    storage_error_regression storage_parallel_regression storage_recovery_regression \
    custody_parallel_regression sql_ownership_regression
ctest --test-dir "$OUT/native/integration" --output-on-failure \
    -R '^(ltp_|storage_|custody_|epp_custody|endpoint_security|sql_ownership)'
(cd "$RUST_REPO" && cargo test --release --locked --no-default-features \
    --features software,epp,ltp --lib --example cfs_bpnode_app \
    --test host_custody --test custody --test retention)
```
