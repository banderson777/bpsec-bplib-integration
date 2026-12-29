<!-- SPDX-License-Identifier: Apache-2.0 -->
# TCPCL interoperability and progress on AlmaLinux

[Follow-up timing investigation and current 114-case rerun](alma-tcpcl-latency.md)

29 December 2026 UTC · AlmaLinux 10.3 x86-64 · four shared vCPUs · FIPS enabled · SELinux enforcing · lab user in `unconfined_t`.

[Per-case metrics](alma-tcpcl-progress/metrics.csv) · [Main sweep](alma-tcpcl-progress/original.jsonl) · [Expansion](alma-tcpcl-progress/expanded.jsonl) · [Stress runs](alma-tcpcl-progress/stress.jsonl) · [Unpatched controls](alma-tcpcl-progress/controls.csv) · [Thread and ACK evidence](alma-tcpcl-progress/diagnostics.txt)

**All 114 matrix cases and all 30 focused regressions passed.** The fixes are in the separate Unibo-BP TCPCL test peer. The C and Rust flight implementations were unchanged.

## Why the four cases failed

The [earlier sweeps](alma-packet-qualification.md#repeatability-and-setup) recorded three timeouts and one delivery mismatch across three routes. All involved Unibo-BP. The original logs did not include thread stacks or per-transfer ACK state. We reproduced the same symptoms with the same binaries and collected those details on the failing paths. The attribution below is based on those reproductions.

**µD3TN → Unibo-BP, TCPCLv3, two timeouts.** The incoming v3 connection had completed its handshake. Unibo forwarded the bundles over a v4 collection link. That v4 sender stopped making progress. The earlier runs stopped at 38 and 41 deliveries. In a new run stopping at 37, both Unibo processes were still alive. Their [blocked calls](alma-tcpcl-progress/diagnostics.txt) show the following cycle.

1. The v4 ACK handler held the session mutex while reporting transmission success to the bundle process.
2. The inbound thread held the CLA-to-BP IPC mutex while waiting for a reply in the file descriptor handoff.
3. The BP handler needed the CLA manager lock. The link multiplexer was already waiting for the opposite BP-to-CLA handoff.
4. That handoff needed `send_pdu` to acquire the session mutex held in step 1.

**Unibo-BP → C, TCPCLv4, one timeout.** The same lock cycle involved the direct v4 session with C. In the reproduction, the injector timed out reading the next access ACK. The C receiver's line 137 failure was a downstream symptom. The test did not require changing the C segment limit or relaxing the Transfer Length checks.

**Unibo-BP → HDTN, TCPCLv3, one delivery mismatch.** The sender updated its sent-byte count after the socket write returned. An ACK could run first, reach the invalid-length branch and trigger a resend of an already delivered bundle. A one-vCPU reproduction returned a previous creation tuple before the next burst's expected tuples. In a separate instrumented run the final ACK for transfer 96 reported 4,156 bytes while Unibo still recorded 4,096 sent and acknowledged. The [new end-of-test check](alma-tcpcl-progress/tail-check.txt) detected an extra delivery after the expected count. This also explains how stopping at exactly the target count could overlook a retry.

## What changed

The [patch](../patches/unibo-tcpcl-progress.patch) applies to [Unibo-BP 756a2e8e](https://gitlab.com/unibo-dtn/unibo-bp/-/tree/756a2e8eff9b2f1da568e59c02588e9d1ac9f964). It updates acknowledgment state while locked and releases the session mutex before reporting success or failure over IPC. Shutdown detaches pending queues before notifying the manager. The v4 transfer ID, monotonically increasing length and sent-byte checks remain in force.

The v3 sender records the permitted end of the segment being written. An early cumulative ACK can be held provisionally only within that bound. It cannot complete the transmission until the matching write returns the exact length. Invalid cumulative ACKs fail the session because v3 cannot safely reassign an ACK to a different transfer. Short writes cannot authorize completion. Retransmission timers and access deadlines are unchanged.

The expanded driver also watches direct UDP collectors for 200 ms after the last timed burst. Any additional datagram fails the run. This check is outside the rate measurement. It does not extend the deadline for any required delivery or guarantee detection of arbitrarily late retries.

## Focused regressions

| Directed route | Unpatched diagnostic failures / runs | Patched passes / runs |
|---|---:|---:|
| µD3TN → Unibo-BP v3 | 5/13 | 10/10 |
| Unibo-BP → C v4 | 1/26 | 10/10 |
| Unibo-BP → HDTN v3 | 2/9 | 10/10 |

The unpatched set contains nine six-burst sweeps with alternating CPU placement, then directed unpinned runs through the next timeout on each timeout route. These are diagnostic counts with different stopping rules. They cannot estimate production failure probabilities. The separate logging build reproduced four premature ACK decisions in eight three-burst runs. With six bursts and the new extra-delivery check it failed on the second run. An initial 24-burst diagnostic exceeded the C peer's 100-delivery limit and was excluded. The driver now caps focused tests at six bursts.

The final build passed ten six-burst sweeps, five on normal affinity and five pinned to CPU 1. Each run carried a warm-up and 96 timed bundles per route. All 2,880 timed payload CRC checks passed. The [C++ regression](../demo/test_unibo_progress.cpp) exercised both ACK orderings, two early ACKs, invalid bounds, repeat and regression, short write and overrun. Five expanded-driver tests and six matrix-validator tests passed. The stress runs are separate from the 114 cases.

## Full matrix and seven deployment metrics

**114/114 passed** in fresh, unpinned 85- and 29-case sweeps. There were no per-route replacements. Seven implementations delivered 5,586 bundles including warm-ups. All 5,472 timed payloads passed CRC validation. Each case used three uncapped bursts of 16 unique 4,096-byte payloads. These are short loopback measurements without simulated contact loss, persistent custody or general payload encryption. The main sweep overlapped some diagnostics. One-minute load at case start ranged from 0.649 to 2.965. Host contention may affect the rates.

| Route | Payload Mbps min / mean / max | Mean CPU | Mean / p95 latency ms | Mean useful bytes | Mean loaded RSS KiB | Peak sampled threads / FDs |
|---|---:|---:|---:|---:|---:|---:|
| µD3TN → Unibo-BP v3 | 116.83 / 134.63 / 156.85 | 133.12% | 3.38 / 3.98 | 90.50% | 32,196 | 48 / 31 |
| Unibo-BP → C v4 | 11.87 / 84.13 / 128.35 | 79.46% | 4.69 / 41.09 | 83.19% | 33,062 | 37 / 28 |
| Unibo-BP → HDTN v3 | 151.80 / 157.17 / 160.82 | 158.16% | 1.76 / 3.16 | 95.91% | 52,422 | 58 / 107 |

1. **CPU.** Combined mean CPU ranged from 2.65% to 179.38% across the matrix. One fully occupied vCPU is 100%. The CSV distinguishes arithmetic means across bursts from time-weighted per-peer usage.
2. **Latency.** Timestamps match creation tuples from submission to collection, including both access legs and forwarding. They do not isolate propagation on the middle link. Per-case p95 ranged from 0.143 to 709.759 ms.
3. **Bandwidth efficiency.** The useful fraction divides payload bytes by measured central-link bytes in both directions. The table uses the arithmetic mean of per-burst percentages. The CSV also gives the pooled fraction. Compare cases with the same accounting boundary.
4. **Memory.** Combined mean loaded RSS ranged from 5,698 to 108,402 KiB. RSS can double-count shared pages. Ready PSS, sampled PSS and per-peer high-water RSS are included.
5. **Bottlenecks.** Unibo-BP → C had a 10.8-fold rate spread and 41.09 ms p95. Its time-weighted CPU was low and useful fraction below 85%. Queueing and ACK timing warrant further profiling. The other two affected routes each had a Unibo process group using more than 80% of a core. The slowest mean rate in the full matrix was Hardy → Unibo-BP at 0.87 Mbps. A delivery pass does not imply predictable latency.
6. **Security.** Every case required the expected endpoint identities, creation tuples and exact payloads, plus all timed CRCs. Of the 114 cases, two used mutual TLS, two used server TLS and 110 established delivery only, including the three affected routes. In [additional HDTN → Rust checks](alma-tcpcl-progress/mtls.txt), three valid TLS 1.3 sessions passed. All nine negative cases failed for the expected reason, including absent or unknown clients, wrong node, untrusted server, key mismatch and incomplete or weakened verification settings. No fallback was added.
7. **Deployment resources.** The largest combined observations were 72 threads, 176 descriptors and 643,072 bytes written per sampled interval. These maxima need not coincide. The [CSV](alma-tcpcl-progress/metrics.csv) provides per-case minimum, mean and maximum rates, CPU, delay, efficiency, RSS, PSS, thread and descriptor counts and writes. Resource samples and link counters cover the first two bursts while both process groups remain alive. The third contributes rate and latency.

## Reproduce

The lab used the [C integration](https://github.com/banderson777/bpsec-bplib-integration/commit/252da1840aa160edae7e3086ee9cd2a11ebf9c61) and [Rust peer](https://github.com/banderson777/bpsec-bplib-rust/commit/e9ff774c3ee01f8f6074dc06fd36b5d21d9d71cf) from the packet qualification, with this revision's driver. HDTN used the aac08558 metered build, Hardy 97533b6f, µD3TN 4805f05f with the passive reader and ION the same qualified installation as the [packet tests](alma-packet-qualification.md). The ION revision was not independently established.

Prepare the [seven-implementation lab](alma-qualification.md#reproduction), including the private namespaces, metered HDTN build, dependencies and peer paths. Use a fresh Unibo checkout with its pinned CGR submodule 12752759. The test used a Release build in Ubuntu WSL and ran it on AlmaLinux. The patch changes the separate Unibo process only. Set `C` to the integration root, `U` to the Unibo tree and `STAGE` to an absolute private staging directory.

```bash
set -euo pipefail
test "$(git -C "$U" rev-parse HEAD)" = 756a2e8eff9b2f1da568e59c02588e9d1ac9f964
git -C "$U" apply --check "$C/patches/unibo-tcpcl-progress.patch"
git -C "$U" apply "$C/patches/unibo-tcpcl-progress.patch"
cmake -S "$U" -B "$U/build" -DCMAKE_BUILD_TYPE=Release \
  -DWITH_QUICCL=OFF -DWITH_BSL=OFF -DWITH_TCPCL_TLS=OFF
cmake --build "$U/build" -j2
DESTDIR="$STAGE" cmake --install "$U/build" --prefix /new
```

Use the same Unibo cleartext test profile as the control. Do not use this build for a link requiring TLS. Copy the staged test installation and the new `tcpclav3_ack.h` to the VM. During the experiment only `libcla.so.1` was overlaid on the identical baseline installation. Verify resolution with `ldd`. The patched library SHA-256 was `a40015231856a22d06b7e337c303491fd59f34bb0e5da4c6d827101118312ebd`. The lab build path and toolchain can affect binary digests.

On AlmaLinux, use the peer variables and `common` array from the [matrix setup](alma-qualification.md#reproduction). Set `ACK_DIR` to the header directory and `OUT` to a new private results directory. Keep raw logs, keys and stores private.

```bash
set -euo pipefail
cd "$C"
mkdir -m 700 "$OUT"
export LAB_CUSTODY_WINDOW=4 LAB_PUBLISH=1 LAB_ION_DIRECT=1
ldd "$(command -v unibo-bp-tcpcl)" | grep libcla
c++ -std=c++20 -Wall -Wextra -Werror -I"$ACK_DIR" demo/test_unibo_progress.cpp -o "$OUT/ack"
"$OUT/ack"
python3 demo/test_expanded.py
python3 demo/test_qualification.py
for i in {1..10}; do
  pin=()
  if (( i % 2 == 0 )); then pin=(taskset -c 1); fi
  "${pin[@]}" python3 demo/expanded_relays.py "${common[@]}" --out "$OUT/t$i" \
    --rounds 6 --select tcp-ud3tn-Unibo v4-Unibo-C tcp-Unibo-HDTN
done
python3 demo/compare_relays.py --resources --port 20500 "${common[@]}" --out "$OUT/base"
python3 demo/expanded_relays.py "${common[@]}" --out "$OUT/extra"
cp "$OUT/base/results.jsonl" "$OUT/original.jsonl"
cp "$OUT/extra/results.jsonl" "$OUT/expanded.jsonl"
python3 demo/report_qualification.py "$OUT"
python3 demo/test_hdtn_mtls.py --hdtn-root "$H" --rust-peer "$RUST_PEER"
```

The normal validator requires the standard three bursts per case. Keep the six-burst diagnostics separate. For a control, repeat the selected routes with the original Unibo installation. On a stall, capture both test processes with `eu-stack` before teardown. The ACK diagnostics logged the transfer ID, incoming cumulative length, prior acknowledged bytes, sent bytes and total length at the original v3 invalid-ACK branch.

The integration tests and report are Apache-2.0. The Unibo-BP patch retains [Unibo's GPL-3.0-or-later terms](../THIRD_PARTY.md#unibo-bp-interoperability-patch).
