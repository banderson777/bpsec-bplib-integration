# Goodput across 19 forward and 19 return links

See the [bounded queue follow-up](alma-forward-queues.md) for a comparison of
serial and concurrent LTP forwarding on this same route.

27 December 2026 UTC · [Apache License 2.0](../LICENSE) for this work. Dependencies retain their licenses.

[All 228 hop measurements](alma-return-links.csv) · [Four outstanding](alma-return-4.json) ·
[Sixteen outstanding](alma-return-16.json) · [Direct-return baseline](alma-orbit.md)

**192 of 192 encrypted bundles arrived. All 192 signed custody signals returned
over the complete reverse route.** All 12 source restarts recovered the original
ciphertext and deadline. The source reopened with no outstanding offers and the
sink verified every saved record and published file. The 20 logical node IDs
carried 3,648 forward and 3,648 return bundle hops.

With all sixteen bundles in flight, median application goodput fell from
**9.635 Mbps at the first receiver to 0.119 Mbps at the destination**. The
largest fall occurred at the relay feeding the first constrained link. The
median within-pass decrease was 98.76%. First-hop rates ranged from 2.285 to
10.705 Mbps, while the destination ranged from 119.29 to 119.45 kbit/s. The
short early intervals are sensitive to scheduling and storage on this shared
development host. The late intervals are dominated by contact availability
and the configured link rate.

![Application goodput through every receiver at two custody windows](alma-return.svg)

## Reading the route

Each column of rates follows the **same sixteen 4 KiB payloads** from IPN
node 10. For each receiver divide 524,288 useful bits by the elapsed seconds
from the first post-restart dispatch to receipt of all sixteen at that node.
A row labelled 11 → 12 therefore describes throughput from 10 through 11 to
12. It does not isolate the capacity of 11 → 12. Each rate is the median of
six passes. The two time columns use the 16-bundle window. The CSV also gives
per-pass change from the preceding receiver and median and p95 step delays.

| Hops | Last link | CLA | Window 4 kbit/s | Window 16 kbit/s | First ms | Last ms |
|---:|---|---|---:|---:|---:|---:|
| 1 | 10 → 11 | TCPCLv4 | 120.87 | 9,634.97 | 0.522 | 54.476 |
| 2 | 11 → 12 | TCPCLv4 TLS | 120.85 | 9,553.23 | 1.238 | 54.940 |
| 3 | 12 → 13 | STCP | 120.85 | 9,544.98 | 1.307 | 54.987 |
| 4 | 13 → 14 | BP/UDP | 120.84 | 9,370.68 | 2.309 | 56.066 |
| 5 | 14 → 15 | TCPCLv3 | 120.83 | 9,348.20 | 3.219 | 56.201 |
| 6 | 15 → 16 | BP/UDP | 120.83 | 7,323.40 | 4.287 | 71.795 |
| 7 | 16 → 17 | STCP | 120.82 | 7,283.46 | 5.150 | 72.183 |
| 8 | 17 → 18 | BP/EPP | 120.80 | 7,202.24 | 5.766 | 73.001 |
| 9 | 18 → 19 | BP/EPP | 110.40 | 127.35 | 6.758 | 4,116.959 |
| 10 | 19 → 20 | LTP/UDP | 107.31 | 123.24 | 1,144.814 | 4,254.079 |
| 11 | 20 → 21 | LTP/UDP | 104.41 | 119.40 | 2,282.249 | 4,390.953 |
| 12 | 21 → 22 | LTP/EPP | 104.40 | 119.40 | 2,282.516 | 4,391.167 |
| 13 | 22 → 23 | LTP/EPP | 104.39 | 119.39 | 2,282.735 | 4,391.332 |
| 14 | 23 → 24 | STCP | 104.38 | 119.39 | 2,282.858 | 4,391.462 |
| 15 | 24 → 25 | TCPCLv4 | 104.36 | 119.38 | 2,283.419 | 4,391.801 |
| 16 | 25 → 26 | TCPCLv4 | 104.35 | 119.36 | 2,283.949 | 4,392.580 |
| 17 | 26 → 27 | STCP | 104.34 | 119.35 | 2,284.036 | 4,392.753 |
| 18 | 27 → 28 | TCPCLv4 | 104.33 | 119.34 | 2,284.503 | 4,393.225 |
| 19 | 28 → 50 | STCP | 104.33 | 119.34 | 2,284.562 | 4,393.271 |

The driver kept the destination at 50 throughout. It observed all prefixes of
a working route without shortening the route or terminating custody at each
relay. A test that removed downstream nodes would change the workload and
backpressure. A single-hop saturation benchmark would answer a different
question.

**Why the sharp drop at 19?** In both native peers the loop receives one
bundle, records its completion, then synchronously sends it before reading
another. Node 19 must finish an outbound LTP transfer over the first moving
link before it can consume the next EPP packet. In the first 16-wide run,
node 19 completed reads 1, 2 and 3 around 5, 1,145 and 2,288 ms. The last
read was around 4,112 ms. The measurement includes time waiting in receive
queues. It cannot attribute that delay to EPP transmission alone. The
first bundle's median progress tells the complementary story. It reached
19 in 6.76 ms, 20 in 1,144.81 ms and 21 in 2,282.25 ms. The last eight
links added about 2.31 ms to that first arrival.

**Why is even the first hop slower with four outstanding?** A sender with
four slots must wait for all four signed releases before offering the next
group. Three such waits enter every cumulative rate, including node 11.
Sixteen slots let the source submit this whole batch before waiting.
Moving from four to sixteen raised median goodput through final verified
release by 14.23%, at the cost of increasing median per-record release time
from 624 ms to 3,376 ms.

### Measurement boundaries

The C and Rust peer timestamps come immediately after the native receive
returns. For the ION, HDTN and sink inducts, kernel timestamps identify the
packet completing the unique final 24 ciphertext bytes, including across
TCP reads. Those timestamps precede application consumption. The program
requires one unique marker per record at those inducts, ordered completion
at all receivers and zero packet capture drops. The common clock for this
single guest is CLOCK_REALTIME. Exchange and release intervals use a monotonic
clock. No clock synchronization between machines was tested. No captured
payloads, keys or databases are published.

## Seven deployment measurements

For each window these are medians of six passes unless a peak is stated.
Receipt, release and response percentiles pool 96 records per window.

| Measure | Window 4 | Window 16 |
|---|---:|---:|
| At destination induct, kbit/s | 104.33 | 119.34 |
| Through final verified release, kbit/s | 102.92 | 117.57 |
| Including access failure and restart, kbit/s | 86.00 | 95.98 |
| Exchange through final release, s | 5.094 | 4.459 |
| Node CPU seconds / % of one vCPU | 0.260 / 5.10% | 0.212 / 4.76% |
| Median / p95 STCP read completion, ms | 555.75 / 2,697.17 | 3,296.33 / 4,337.89 |
| Median / p95 time through source release, ms | 624.06 / 2,765.71 | 3,375.65 / 4,404.40 |
| Median / p95 durable response, ms | 68.02 / 84.56 | 66.85 / 92.12 |
| Ready PSS / highest sampled PSS, KiB | 103,462 / 108,142 | 103,571 / 104,901 |
| Highest sampled RSS, KiB | 416,512 | 400,956 |
| Data route / signed return route, IPv4 bytes across six passes | 9,016,731 / 690,240 | 9,009,568 / 688,555 |
| Weighted useful byte-hop efficiency | 76.97% | 77.04% |

1. **CPU utilization.** Process clocks include the helpers in each node
   directory and recently exited workers before reaping. Combined node CPU
   excludes the driver, link emulator, setup, restart wait and teardown.
   The JSON gives per-node seconds. Window 16 group medians for C, Rust,
   ION and HDTN were 55.30, 97.33, 38.21 and 17.25 ms. Only Rust also ran
   the two cryptographic endpoints. Group sizes and jobs differ.
2. **Latency.** Step delays are differences between adjacent observations of
   the same bundle. The CSV preserves all 19 steps per pass. STCP read and
   release time start at that record's source operation after restart. The
   response clock starts after the controller checks the received encrypted
   frame and includes decryption, storage, publication, signing, return and
   verified source release. It is not a pure one-way link delay.
3. **Bandwidth.** Each CLA uses useful application bytes on the forward
   hops divided by IPv4 bytes in both directions, including signed signals,
   ACKs, reports and original outage attempts. Emulator copies count once.
   Capture starts during the retry wait and includes connection overhead
   observed in that interval through a short settling period. Signed traffic
   added 7.64% to measured forward bytes at window 16. Loopback coalescing
   and transport overhead affect the results. RF framing is excluded.
4. **Memory.** Ready means all directional workers initialized during retry
   wait. Proportional set size apportions shared pages. Summed RSS counts
   them repeatedly. Samples roughly every 75 ms may miss transients.
5. **Bottlenecks.** Each moving link lost one forward packet and recovered
   in every pass. Both also carried actual return LTP sessions and reports.
   At window 16 the two moving links had a pooled median adjacent step of
   137.39 ms. Serializing 4 KiB alone takes 128 ms at 256 kbit/s. Summed
   destination SQLite acceptance and file publication medians per pass were
   62.61 ms and 36.14 ms. At window 4 they were 70.86 ms and 45.02 ms.
6. **Security.** The VM reported FIPS enabled and SELinux enforcing. All 81
   measured workers per pass and the original source before its forced exit
   were checked in `container_t` with the run's MCS category pair. The
   negative label probe failed to read a different category as expected.
   This is a common confined domain for the node cohort. It does not isolate
   individual nodes from one another. The trusted controller, packet meter
   and emulator remained outside it. No custom `bpnode_t` policy or container
   image was used. No FIPS validation of individual cryptographic modules
   is claimed. Each pass rejected a corrupt BCB and a corrupt signed CCS
   while the source retained its pending offer. Across both windows the
   driver verified 2,880 forward protected fields/CTEB comparisons and 2,880
   BIB comparisons. It checked source, scope, freshness, pending identity,
   positive disposition and exact payload. Every ION forward worker logged
   two policy refusals per record for the static exit and no acceptance.
7. **Other resources.** The two directions together reached 142 threads,
   543 file descriptors and 5,476,352 bytes of summed process write charges.
   These counts include snapshots and the lab's directional workers.
   Provision additional headroom for longer outages and retained data. A
   four-slot sender bounds queued work and had much lower per-record wait.
   A sixteen-slot sender favored batch completion. This lab cannot establish
   power, thermal, flash endurance or flight hardware requirements.

| CLA | Efficiency, 4 | Efficiency, 16 | Median step ms, 4 | Median step ms, 16 |
|---|---:|---:|---:|---:|
| TCPCLv4 | 61.47% | 61.52% | 0.719 | 0.569 |
| TCPCLv4 mutual TLS | 50.75% | 50.87% | 0.587 | 0.576 |
| STCP | 86.14% | 86.26% | 0.098 | 0.088 |
| BP/UDP | 91.38% | 91.38% | 0.360 | 0.357 |
| TCPCLv3 | 83.76% | 84.10% | 0.153 | 0.147 |
| BP/EPP | 91.63% | 91.63% | 1.024 | 1.099 |
| LTP/UDP | 79.51% | 79.51% | 136.875 | 137.390 |
| LTP/EPP | 86.08% | 86.08% | 0.235 | 0.201 |

Each median pools the per-record steps on that CLA. The BP/EPP median
combines two placements. The node-specific tail at 19 is visible in the
CSV and in the elapsed time to the last bundle.

## What changed

* The original endpoint UDP shortcut is absent in routed mode. The sink sends
  the signed CCS over STCP to 28. It follows 28 through 11 in descending order
  and reaches 10 over TCPCLv4. Every forward CLA is mirrored, including mutual
  TLS on 12 → 11 and TCPCLv3 on 15 → 14. Both reverse orbital paths share
  visibility, geometry and the physical directional queues with forward
  traffic and LTP feedback. Return traffic began after acquisition.
* There are 20 BP identities. Nodes 11–28 have one worker group per direction,
  including separate ION stores and HDTN processes with the same logical IDs.
  This isolates locally generated ION refusals from the return route for
  authorized, signed destination acceptances. It tests keyless forwarding and
  persistent endpoint custody, not a single integrated duplex daemon or a
  chain of intermediate custodians. Only node 10 encrypts and 50 decrypts.
* The first routed pilot correctly failed closed. ION converted the null
  report-to from `ipn:0.0` to `dtn:none` and inserted Previous Node 3 and
  Bundle Age 4. Rust had admitted that pair on data bundles only.
  [Rust 437c715](https://github.com/banderson777/bpsec-bplib-rust/commit/437c71505d84b5fd737d43225e8f5133fc188d0b)
  emits the stable null form before signing and validates both hop blocks
  on administrative delivery. It rejects malformed metadata or an expired
  administrative age and leaves the signed primary untouched. There is no
  fallback to a weaker scope or alternate primary at verification.
* A subsequent pilot completed 16 releases, then the collector looked for a
  TCP transfer acknowledgment on HDTN's reverse UDP outduct. The corrected
  check uses the UDP send-completion count, downstream ION counters and the
  source's authenticated receipt. UDP completion alone cannot prove delivery.
  A two-layout pilot then passed. None of the pilot runs enters these figures.

## Test conditions and limits

AlmaLinux 10.3 x86-64, kernel 6.12.0-264.25.1.el10_3.x86_64, four shared
vCPUs, 6,062,928 KiB RAM and local XFS. The setup uses the
[previous orbital model](alma-orbit.md) with a 100 km circular orbit, two
surface stations 4° apart, a 5° elevation mask, 80× simulated motion and
256 kbit/s per direction per orbital link. Propagation uses real light time.
All other links use loopback. This is a fixed route with modeled contact
windows, without Doppler, terrain, live ephemerides or dynamic path selection.

C and Rust LTP checkpoint and report timers were 1,000 ms in both directions.
Each source admission armed a 1,000 ms custody deadline. The harness refused
the initial connection, killed the source and explicitly requested the
persisted retry from its replacement. Once TCPCL accepted a submission, the
harness waited for the signed return and let LTP repair the moving links.
No independent custody scanner resubmitted in-flight offers. This run covers
source process loss and both forward acquisition outages. It did not inject
a lost signed CCS, a second reverse blackout, a sink crash or a power cut.

Each window ran three rounds with alternating C/Rust assignments at 17–28
in C/Rust, Rust/C, C/Rust order. Nodes 11–12 and both endpoints ran Rust,
13, 15 and 16 ran ION, and 14 ran HDTN. Window 16 ran first. The series
are adjacent measurements on a shared host. They do not establish isolated
language speed differences.

## Reproduction

Use the [previous clean-build recipe](alma-orbit.md#reproduction) through
the build of `secure_relay`, with this integration revision, the Rust commit
above, [HDTN 5fce01b7](https://github.com/banderson777/HDTN/commit/5fce01b7b0631b077033f89436a57cf1bd2e8cbc)
and [ION 235b80201](https://github.com/banderson777/ION-DTN/commit/235b8020127843b9fde48fe1ad9ce053dfcdafa4).
Use a fresh workspace and the pinned integration submodules. The disposable
native binaries must be rebuilt from both updated repositories. Run only
trusted lab builds. Keep `patchelf`, `runcon`, `chcon`, `ldd`, `nft` and the
AlmaLinux dependencies on PATH. The guest account must be authorized for
a transition to `container_t`, MCS file labeling and private namespaces.

```bash
set -euo pipefail
umask 077
cd "$C"
mkdir "$T/returns"
args=(--ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H"
      --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer"
      --secure-endpoint "$T/peers/target/release/examples/secure_relay")
for window in 16 4; do
    python3 demo/test_orbit_custody.py "${args[@]}" --routed --window "$window" --rounds 3 \
        > "$T/returns/alma-return-$window.json"
done
python3 demo/report_return.py "$T/returns"
python3 demo/test_return_report.py
```

The driver binds a private MCS-labelled semaphore directory over `/dev/shm`
inside its private mount namespace only. It labels temporary executable and
library copies, verifies that an otherwise readable file with different
categories is denied and checks the actual process contexts. No global policy
change, permissive mode or root login is required. A failed check aborts the
run. For offline replay, copy both JSON files into an empty directory and
pass that directory to `demo/report_return.py` to regenerate the chart and CSV.

## Additional validation

AlmaLinux passed 91 Rust library tests and 29 Python checks for the
measurement, custody, ION, HDTN and orbital reports. The guest and Ubuntu
regenerated identical CSV and SVG files. A separate Ubuntu Rust test run
passed 207 tests with two driver-only cases excluded by Cargo. The SQLite
upgrade driver passed against the historical writer on Ubuntu. The
HDTN/native cFS driver delivered both test records on AlmaLinux and verified
both queues drained. Its first attempt mapped the guest to root inside a
private namespace. OSAL then requested more than the namespace's 10-entry
queue limit. Mapping the existing guest UID restored the non-root queue
limit behavior without changing the host. This separate compatibility
test retains its stock 1,500 ms setting. It contributes no orbital data.

```bash
# From the Rust checkout on Ubuntu with the historical writer in Git
cargo test --release --locked --features ltp,epp
bash examples/check_sqlite_upgrade.sh
# From the Rust checkout on the guest with the absolute paths exported
unset CARGO_TARGET_DIR
unshare --user --map-current-user --keep-caps --net --ipc --mount --propagation private --fork \
    bash -ec 'ip link set lo up; mount -t tmpfs -o size=32m,nosuid,nodev,noexec tmpfs /dev/shm; exec python3 examples/check_hdtn_custody.py "$C" "$T/old/native" "$H"'
cargo test --locked --lib --features ltp,epp
```
