# HDTN to Rust mutual TLS on AlmaLinux

26 December 2026 UTC · [HDTN patch](../patches/hdtn-mtls.patch) · [Live TLS tests](../demo/test_hdtn_mtls.py) · [Rover observations](alma-hdtn-mtls.jsonl)

**All 85 relay cases passed on the first attempt**, including the
previously failing HDTN client to Rust server. This change supplies
the missing client identity in HDTN. Rust's production TLS module
and the peer's configured node check are unchanged.

The [full resource matrix](alma-cla-resources.md) adds per-direction counters for all 85 cases using the [combined fork](https://github.com/banderson777/HDTN/tree/072b5518094dba4b079bfc0ad310585acee6e8ef).

## Why the connection failed

In the [previous run](alma-rover-checkpoints.md#regression-evidence),
HDTN verified the Rust server, then Rust logged
`peer did not return a certificate`. The TCPCLv4 outduct at NASA HDTN
`f92cec5` loaded trust anchors for the server but had no outgoing
credential settings. The test already issued a certificate for node 16.
Only the incoming HDTN role could load a certificate and private key.
A trusted server alone could never satisfy this Rust listener.

The [relay driver](../demo/compare_relays.py) now gives the HDTN
outduct its own chain and key for this direction. It still pins the
newly generated server leaf for node 17 because this HDTN verifier
checks the next-hop EID at each depth. The Rust listener still trusts
the separate lab CA for the client. Each run creates fresh P-256
keys. Both peers negotiate TLS 1.3. HDTN verifies the chain and
next-hop identity `ipn:17.0`. [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/8ba15389e185b4d4ffbbc57f222d1c169673a683/src/tcpcl_tls.rs)
requires a verified client certificate and checks its BundleEID
against the node ID in SESS_INIT. The relay then checks for the
configured neighbor `ipn:16.0`. The negative test with a correctly
issued certificate for node 18 distinguishes these checks from
mere possession of a key signed by the test CA.

## Configuration and deployment

Add the following fields to the existing TCPCLv4 outduct for a
mutually authenticated next hop. Replace the example paths with the
actual node's files.

```json
{
  "tryUseTls": true,
  "tlsIsRequired": true,
  "useTlsVersion1_3": true,
  "doX509CertificateVerification": true,
  "verifySubjectAltNameInX509Certificate": true,
  "certificationAuthorityPemFileForVerification": "/etc/hdtn/node17-trust.pem",
  "clientCertificateChainPemFile": "/etc/hdtn/node16-chain.pem",
  "clientPrivateKeyPemFile": "/etc/hdtn/node16.key"
}
```

The patch accepts the two client paths together and requires mandatory
TLS, chain and subjectAltName checks and a trust file. It clears old
credentials on reparse, rejects duplicate client fields and loads
and checks the key before connecting. A TLS context error fails
outduct initialization. The client key loader does not prompt.
Omitting both fields retains the existing client behavior for
deployments that use server authentication alone. That mode cannot
connect to this Rust listener.

Use separate per-node identities, restrict key access to the service
account and provision trust updates before rotating a pinned leaf.
The generated one-day lab credentials are disposable. This patch
changes outgoing HDTN connections only. HDTN acting as a server
in the other lab cases still uses server authentication.

## Qualification and coverage

The full driver passed all 85 relay cells, delivered 48 of 48
bundles across 19 links in the 20-node topology, and completed
546 C/Rust pair trials in the expected order. The mixed test
covered C and Rust sources with confidentiality and integrity
profiles, 12 bundles each. The pair runs cover 182 combinations
three times each, with 75 custody-off and 471 custody-on observations.
Each positive relay cell validates a warm-up and three bursts of
16 independent 4 KiB payloads with unique creation tuples.
The grid covers the supported directions of C, Rust, HDTN and ION.

The table reports **application goodput in Mbit/s**. Relay values
are medians of direction medians. Pair columns pool trials by
outgoing data CLA across the eligible C and Rust pairs, including
all supported reverse links with custody enabled. Pair timing includes bundle work, encryption, persistence and, where
enabled, signed custody. It starts after link setup. The TLS pair
entry is Rust to Rust. Dashes mean the pair harness has no such
profile. The driver records elapsed time and useful bytes. It does
not measure transport byte efficiency, CPU and memory for every
cell. Detailed counters below cover the changed TLS direction and
the separate rover LTP/UDP controls.

| Data CLA | Relay directions | Relay | Pair, custody off | Pair, custody on |
| --- | ---: | ---: | ---: | ---: |
| bibe | 1 | 56.25 | — | — |
| dgr | 1 | 1.29 | — | — |
| encap | 1 | 627.70 | — | — |
| epp | 9 | 119.00 | 17.89 | 5.79 |
| file | 1 | 71.41 | — | — |
| ipc | 1 | 364.36 | — | — |
| ltp | 16 | 118.30 | 17.66 | 5.82 |
| ltpencap | 1 | 468.51 | — | — |
| ltpepp | 4 | 285.03 | 17.59 | 5.87 |
| spp | 1 | 78.10 | — | — |
| stcp | 16 | 229.44 | 17.48 | 5.90 |
| tcp | 4 | 24.36 | — | — |
| tls | 4 | 89.71 | 20.57 | 6.08 |
| udp | 16 | 376.82 | 17.52 | 5.94 |
| v4 | 9 | 67.19 | 14.41 | 5.57 |

In addition, 27 native C and 143 Rust tests passed in the selected
LTP, storage, custody, security and application suites. All ten additional Rust TCPCL tests passed,
including the TLS identity, downgrade and trust-anchor checks. The one
ignored mixed-file Rust fixture ran separately via its driver in
all four roles over LTP/UDP with C peers, signed custody, exact
delivery and zero outstanding obligations. Separate Rust EPP and
LTP feature checks passed. The C and Rust scheduler transcripts
matched across 4,097 lines. The rover and CLA Python suites passed
9, 4, 3 and 11 tests. HDTN passed three native outduct configuration
tests with 27 assertions including serialization, reparse and invalid
credential fields.

## Mutual TLS verification and cost

The [live tests](../demo/test_hdtn_mtls.py) checked three fresh
sessions. Nine additional cases each required a specific rejection
diagnostic and no successful delivery. A timeout alone fails the test.

| Deliberate fault | Observed rejection |
| --- | --- |
| No outgoing credentials | Rust required a peer certificate |
| Client signed outside listener trust | Rust failed chain verification |
| Trusted client for node 18 claiming 16 | Rust rejected the SESS_INIT identity |
| Incorrect server trust anchor | HDTN rejected the server certificate |
| Certificate and key from different nodes | HDTN refused key loading |
| Missing key, optional TLS, disabled name check or disabled chain check | HDTN rejected all four configurations |

The full driver recorded **156.04 Mbit/s** for this direction in
its three-burst sweep. In the separate [instrumented trials](alma-hdtn-tls.json)
each session sent one initial bundle and three bursts of 16.
Timing covers the UDP injection into HDTN, the adjacent TLS hop
and UDP receipt from Rust. It excludes connection setup, certificate
exchange and post-delivery verification. The single-bundle time
is an application-path measurement across the adjacent pair.

Median first delivery was **0.732 ms**. The nine complete bursts
took 1.442–2.058 ms, with a median of 1.775 ms or **295.29 Mbit/s**.
These runs include 100 ms settling intervals between measured
bursts for socket counters. The driver sweep sends bursts back to
back. The two samples have different pacing and host load, so their
difference cannot be attributed to the code change. The baseline
had no authenticated delivery to time.

| Process | Live CPU | Ready RSS MiB | Peak RSS MiB | Threads |
| --- | ---: | ---: | ---: | ---: |
| HDTN sender | 96.77% | 28.92 | 29.28 | 22 |
| Rust receiver | 35.23% | 10.21 | 10.34 | 1 |

CPU includes every thread of each relay process, with 100% equal to
one logical CPU. Rates use summed process CPU time divided by summed
wall time across six nonterminal bursts. The receiver can exit on
final delivery. Ready RSS is the median before warm-up. The peak
is the maximum Linux VmHWM through the second burst. RSS can count
shared pages at both nodes and excludes the Python driver.
The HDTN executable was built at -O1 with the web interface disabled.
The Rust endpoint is a release test peer. Their roles and features
differ. Use these figures for this path only.

Each measured 65,536-byte burst used 72,784 forward and 5,760
reverse TCP data bytes, giving **83.44%** useful payload efficiency.
This uses the sender's Linux `ss -tin` byte deltas after warm-up
and both nonterminal bursts. It includes TCPCL framing, TLS records
and return messages. It excludes TCP/IP headers, pure TCP ACKs,
the setup handshake and the UDP test interfaces. At this small
burst size the HDTN process consumed nearly a core. Frame processing
and reverse traffic warrant attention before raising concurrency on
small devices. The test cannot isolate TLS cost from routing and
scheduling or establish sustained link capacity.

## Concurrent rover control

The TLS test above is a short TCPCLv4 transfer. The following
separate encrypted LTP/UDP runs exercise a busy rover, durable custody
and constrained links. No HDTN or TLS process sits on these paths.
All 18 live, six restart and six wrong-key trials passed. With three
outstanding science sessions Rust delivered 20.90 kbps and C 20.70 kbps
in the median live run. The rover used 2.15% and 3.89% of one CPU,
respectively. The width-two Rust setting drained slightly faster than
width three and left more command headroom in the single restart run.

* Rover 20 sent twelve 4 KiB science files to MOC 50 and forwarded
  48 encrypted 4 KiB suit files from 10 to orbiter 40 without a
  payload key. It also received two 256-byte commands. Each flow
  includes EOF. The shared half-duplex radio served 128 kbps with
  weights 1/1/4, a 25% command reservation and 128 slots per class.
  Command traffic competed with bulk traffic in every positive trial.
* One-way delay was 1,300 ms to Earth, 1 ms from the suit and 8 ms
  to the orbiter. Earth checkpoint/report and custody timers stayed
  at 3.6 and 8 seconds, respectively. Local timers stayed at one
  second. Rust science alone used 64 kbps launch pacing above one
  session. This compares the deployed policies, including that
  asymmetry. No LTP or custody code changed for the TLS fix.
* Each live row shows three-trial medians except for maximum sampled
  peak memory. Restart rows are single trials. First and burst track
  command release to first receipt and complete publication. Goodput
  counts each application byte once through publication. Recovery
  starts at orbiter relaunch and ends at suit publication. Drain ends
  at the first empty observation and excludes a 3.6 s stability check.
* Rover CPU covers its three workers and radio. All includes the
  remaining four workers. CPU and Linux write counts exclude restart
  startup before readiness. Writes include instrumentation. PSS is
  sampled about every 25 ms with gaps across restarts. IPv4 efficiency
  credits useful bytes per traversal against all radio bytes including
  28 header bytes per datagram.
* The adjacent-link table covers live runs. It measures first segment
  submission to first report submission including outward propagation
  and queueing. UDP efficiency uses both directions without IP and UDP
  headers. The checkpoint table pools live and restart runs. ACK time
  includes return propagation up to sender report acknowledgment,
  before any separate signed custody confirmation.

| Mode | Stack | Window | First ms | Burst s | Cmd queue p95 ms | Science kbps | Suit kbps | Command kbps | Recovery s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 1 | 1456 | 6.892 | 64.7 | 9.88 | 46.02 | 0.594 | — |
| live | C | 2 | 1432 | 6.856 | 65.5 | 16.19 | 45.30 | 0.597 | — |
| live | C | 3 | 1421 | 6.861 | 66.6 | 20.70 | 44.32 | 0.597 | — |
| live | Rust | 1 | 1428 | 6.883 | 81.5 | 10.01 | 46.57 | 0.595 | — |
| live | Rust | 2 | 1398 | 6.768 | 67.6 | 16.29 | 46.10 | 0.605 | — |
| live | Rust | 3 | 1410 | 6.803 | 69.7 | 20.90 | 45.43 | 0.602 | — |
| restart | C | 1 | 1465 | 6.885 | 66.2 | 9.91 | 44.80 | 0.595 | 24.32 |
| restart | C | 2 | 1406 | 6.822 | 61.6 | 16.37 | 43.95 | 0.600 | 24.56 |
| restart | C | 3 | 1408 | 6.773 | 61.4 | 20.87 | 42.72 | 0.605 | 26.14 |
| restart | Rust | 1 | 1424 | 6.879 | 75.7 | 10.00 | 45.19 | 0.595 | 24.05 |
| restart | Rust | 2 | 1380 | 6.854 | 72.8 | 16.34 | 44.92 | 0.598 | 24.27 |
| restart | Rust | 3 | 1399 | 6.781 | 110.1 | 20.90 | 44.79 | 0.604 | 24.45 |

| Mode | Stack | Window | CPU % rover / radio / all | PSS MiB ready / peak | Writes MiB | IPv4 useful % | Drain s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| live | C | 1 | 3.79 / 0.19 / 8.10 | 61.51 / 66.55 | 3.13 | 80.98 | 42.15 |
| live | C | 2 | 3.81 / 0.22 / 8.23 | 61.52 / 66.20 | 2.97 | 80.52 | 34.76 |
| live | C | 3 | 3.89 / 0.23 / 8.30 | 61.50 / 66.32 | 3.04 | 78.65 | 35.53 |
| live | Rust | 1 | 2.03 / 0.20 / 4.55 | 5.57 / 11.07 | 3.37 | 81.64 | 40.64 |
| live | Rust | 2 | 2.14 / 0.24 / 4.78 | 5.61 / 10.56 | 3.28 | 81.65 | 34.18 |
| live | Rust | 3 | 2.15 / 0.24 / 4.74 | 5.61 / 10.67 | 3.26 | 80.53 | 34.69 |
| restart | C | 1 | 5.88 / 0.23 / 12.87 | 61.47 / 67.04 | 3.25 | 78.04 | 42.02 |
| restart | C | 2 | 4.94 / 0.21 / 10.96 | 61.51 / 66.24 | 3.04 | 77.93 | 35.82 |
| restart | C | 3 | 4.98 / 0.22 / 10.86 | 61.53 / 66.33 | 3.11 | 74.97 | 37.19 |
| restart | Rust | 1 | 2.54 / 0.23 / 5.68 | 5.57 / 10.80 | 3.41 | 79.06 | 40.67 |
| restart | Rust | 2 | 2.08 / 0.21 / 4.56 | 5.59 / 10.71 | 3.29 | 79.49 | 35.08 |
| restart | Rust | 3 | 2.11 / 0.21 / 4.71 | 5.61 / 10.81 | 3.29 | 79.24 | 35.17 |

| Stack | Window | IPN link | p50 ms | p95 ms | UDP useful % |
| --- | --- | --- | ---: | ---: | ---: |
| C | 1 | 20→50 | 1888.9 | 1930.7 | 86.15 |
| C | 1 | 10→20 | 595.4 | 886.0 | 86.30 |
| C | 1 | 20→40 | 346.2 | 690.1 | 86.21 |
| C | 1 | 50→20 | 1389.6 | 1407.9 | 24.15 |
| C | 2 | 20→50 | 1937.3 | 2517.5 | 85.99 |
| C | 2 | 10→20 | 606.8 | 1042.6 | 85.79 |
| C | 2 | 20→40 | 345.2 | 648.2 | 85.80 |
| C | 2 | 50→20 | 1400.2 | 1407.7 | 24.14 |
| C | 3 | 20→50 | 2056.3 | 3122.3 | 71.63 |
| C | 3 | 10→20 | 599.3 | 1094.8 | 85.69 |
| C | 3 | 20→40 | 345.7 | 653.5 | 85.73 |
| C | 3 | 50→20 | 1376.8 | 1398.4 | 24.15 |
| Rust | 1 | 20→50 | 1846.1 | 1885.4 | 86.59 |
| Rust | 1 | 10→20 | 448.0 | 689.8 | 87.19 |
| Rust | 1 | 20→40 | 386.1 | 892.1 | 86.74 |
| Rust | 1 | 50→20 | 1392.0 | 1399.1 | 24.98 |
| Rust | 2 | 20→50 | 1882.5 | 1973.9 | 88.14 |
| Rust | 2 | 10→20 | 326.5 | 799.8 | 86.91 |
| Rust | 2 | 20→40 | 585.6 | 893.3 | 86.66 |
| Rust | 2 | 50→20 | 1370.5 | 1392.5 | 24.98 |
| Rust | 3 | 20→50 | 1889.4 | 2026.8 | 88.94 |
| Rust | 3 | 10→20 | 445.4 | 682.8 | 86.34 |
| Rust | 3 | 20→40 | 358.4 | 960.1 | 84.55 |
| Rust | 3 | 50→20 | 1375.7 | 1381.2 | 24.98 |

| Stack | Window | Launch bps | Runs | Science sessions | Repeats | ACKs after 3.6 s | Max ACK ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | 1 | off | 4 | 52 | 0 | 0 | 3281.7 |
| C | 2 | off | 4 | 52 | 24 | 24 | 3889.8 |
| C | 3 | off | 4 | 63 | 34 | 34 | 4509.3 |
| Rust | 1 | off | 4 | 52 | 0 | 0 | 3312.1 |
| Rust | 2 | 64000 | 4 | 52 | 0 | 0 | 3329.5 |
| Rust | 3 | 64000 | 4 | 52 | 0 | 0 | 3379.7 |

At widths two and three C sent 24 and 34 repeated science checkpoints
respectively. The same counts of first report acknowledgments came
after the 3.6 s deadline. Rust had no science repeats and its longest
observed wait was 3.380 s. These counts only cover forward science
sessions. Slower queues and return propagation still matter even with
low CPU demand. The six restart cases retained four or five committed
custody IDs through transit worker restart and drained after recovery.
The wrong-key controls rejected invalid commands and signed custody
responses without unauthorized delivery or release.

Provision for peaks and persistent writes on a constrained platform.
This four-vCPU XFS guest ran on shared development hardware. The six
radio configurations overlapped each other and other lab work,
including compilation. One-minute guest load samples ranged from
3.19 to 7.92. A single restart and millisecond-scale bursts do not
establish a performance ranking for flight or ground systems.
Power and flash endurance were outside this measurement.

## Reproduction

Use an ordinary account with a private work directory and available
loopback ports. The guest ran AlmaLinux 10.3, kernel
`6.12.0-264.25.1.el10_3.x86_64` and Rust 1.100.1. FIPS mode was
enabled and SELinux was enforcing. The account ran in
`unconfined_t`. This is application interoperability evidence,
without a claim of confined-domain qualification or validation of
a cryptographic module.

Start at the integration root with the pinned inputs from the
[checkpoint run](alma-rover-checkpoints.md). Use C BPNode
`8ec0858` and Rust `8ba1538` (verified Git tree
`9b34f03f34a2673ffb5b66612e1cdf2908b8d151`). Build the
mission and run the [radio matrix](alma-rover-checkpoints.md)
with only the current build, omitting the original build, unpaced
control and three rate pilots. Use the same `T` for the following
steps. Prepare the [HDTN dependencies](ion-interop.md#reproduce),
set `PREFIX` to the dependency prefix containing include/ and
lib64/, and point `H` at a clean HDTN source checkout with no other
patches. Use a separate build directory for other HDTN profiles.

```bash
set -euo pipefail
umask 077
export H PREFIX T
export CPATH="$PREFIX/include${CPATH:+:$CPATH}"
export LD_LIBRARY_PATH="$PREFIX/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
test "$(git -C "$H" rev-parse HEAD)" = f92cec5cad507cb69a3a05188334ba29ffdbbf5e
patch="$PWD/patches/hdtn-mtls.patch"
echo "90fde7d7bc581f1ccfe22bf986c2ad6f7b30ab0a84e9cbb06e8e57b588bfa20b  $patch" | sha256sum -c -
git -C "$H" apply --check "$patch"
git -C "$H" apply "$patch"
(
cd "$H"
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG -g0" -DCMAKE_PREFIX_PATH="$PREFIX" \
  -Dlibzmq_INCLUDE="$PREFIX/include" -Dlibzmq_LIB="$PREFIX/lib64/libzmq.so" \
  -DENABLE_OPENSSL_SUPPORT=ON -DENABLE_BPSEC=ON -DUSE_WEB_INTERFACE=OFF \
  -DLOG_TO_ERROR_FILE=OFF -DLOG_TO_PROCESS_FILE=OFF \
  -DLOG_TO_SUBPROCESS_FILES=OFF -DDO_STATS_LOGGING=OFF
cmake --build build --target hdtn-one-process -j3
export HDTN_SOURCE_ROOT=$PWD
g++ -std=c++17 -DBOOST_TEST_DYN_LINK -DBOOST_TEST_MODULE=OutductTests \
  -Icommon/config/include -Icommon/util/include -Icommon/logger/include -Icommon/include \
  -Ibuild/common/config -Ibuild/common/util -Ibuild/common/logger \
  common/config/test/TestOutductsConfig.cpp -o "$T/config-tests" \
  build/common/config/libconfig_lib.a build/common/util/libhdtn_util.a build/common/logger/liblog_lib.a \
  -L"$PREFIX/lib64" -lboost_unit_test_framework -lboost_log -lboost_filesystem -lboost_thread \
  -lboost_regex -lboost_chrono -lboost_atomic -lboost_date_time -lcrypto -lpthread
"$T/config-tests" --report_level=short
)
```

Build the [relay peers](alma-relays.md#reproduce), separate
[20-node peers](mixed20.md) and [pair driver](alma-cla-pairs.md).
Use the supplied local `run_alma.py` with SHA-256
`fbc70da81a794b5f6885830cea4e2b81a78c6e2f4f17fc4d0ea53655ac75c43b`.
Follow the [regression invocation](alma-rover-checkpoints.md#regression-evidence)
with this patched `H` and a copy of the driver using relay base
20500 instead of 42000 to stay below ephemeral ports. The original
file and all pass criteria remain unchanged. Include the shared
QCBOR path in the ION library list. Check the summary and the entire
ordered custody CSV. Run the live TLS checks separately with Linux
iproute2, OpenSSL and the relay Python dependencies installed.

```bash
cargo test --manifest-path "$RUST_REPO/Cargo.toml" --locked --release --features ltp,epp --test tcpcl --test tcpcl_tls
python3 demo/test_hdtn_mtls.py --hdtn-root "$H" --rust-peer "$T/peers/rpeer" --runs 3
(cd "$RUST_REPO" && python3 examples/check_mixed_epp.py "$OLDPWD" "$T/mission/native" --ltp udp --base 18100)
python3 scripts/report_rover_radio.py --pipeline docs/alma-hdtn-mtls.jsonl
```

The first full invocation passed the relay and mixed stages, then
aborted at custody trial 10. A concurrent diagnostic had reserved
UDP 18036, exactly the C sender port for base 18037. The diagnostic
now defaults to 16500. The reported qualification uses a fresh
sequential run. Keep private reports, certificates, keys and the
supplied driver out of version control.

The original patch additions, tests, documentation and published
measurements are available under the [Apache License, Version 2.0](../LICENSE)
(SPDX `Apache-2.0`). See [NOTICE](../NOTICE) and
[third-party attribution](../THIRD_PARTY.md). External components
and the separately supplied driver retain their own terms.
