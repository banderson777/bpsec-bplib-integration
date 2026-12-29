<!-- SPDX-License-Identifier: Apache-2.0 -->
# Unibo-BP to C TCPCLv4 latency on AlmaLinux

**The 41 ms stalls disappeared in the matched trials.** On 29 December 2026, ten paired runs of the same two peers increased aggregate payload throughput from **55.00 to 137.46 Mbps**. The slowest delivery fell from **42.29 to 10.91 ms**. CPU utilization rose and useful byte fraction fell slightly. These loopback results do not establish a flight timing bound.

[Matched measurements](alma-tcpcl-latency/comparison.csv) · [Header timing](alma-tcpcl-latency/header-gaps.csv) · [All 114 cases](alma-tcpcl-latency/metrics.csv) · [Main sweep](alma-tcpcl-latency/original.jsonl) · [Expansion](alma-tcpcl-latency/expanded.jsonl)

## Cause and correction

The [previous fix](alma-tcpcl-progress.md) removed two progress failures. A separate timing issue remained. The Unibo-BP sender wrote the preamble, optional transfer extension list, length and data separately. Encoders flushed incomplete segments. A small leading write could leave unacknowledged data outstanding while TCP held the remaining bytes under Nagle's algorithm. The C receiver needed the rest of the segment before it could send its TCPCL acknowledgment. Its own TCP_NODELAY setting applied to the opposite direction.

We recorded TCP header timing inside the isolated loopback namespace in four six-burst trials per build. The central listener used port 24534. We counted a 10- or 17-byte leading write followed 30–60 ms later by an empty reverse TCP ACK covering those bytes, then contiguous forward data within 1 ms. The original build showed 12 such sequences, with ACK delays of 40.147–40.967 ms and data resuming 3–47 microseconds later. The new build showed zero. Ordinary delayed ACKs during idle intervals still occurred. This pattern and the controlled change implicate the small writes interacting with delayed TCP acknowledgments. No kernel tuning was required.

The [cumulative Unibo patch](../patches/unibo-tcpcl-progress.patch) now stages one complete XFER_SEGMENT in a bounded 4,131-byte array per active sending worker. It uses the existing encoder and the negotiated output stream, including the TLS adapter when configured. The array covers the existing 4,096-byte read chunk, 10-byte preamble, at most 17 bytes for the currently supported extension list and 8-byte length. The sender still splits at the peer's segment limit. A complete logical write can still take multiple system calls. No wait for subsequent bundles was added.

The C receiver, 512-byte lab segment setting, transfer MRU checks, extension parsing, ACK checks, certificate policy and all deadlines stayed unchanged. The extra buffer is a stack cost even when RSS changes little. Account for it when sizing small systems.

## Alternating comparison

Each variant delivered 960 timed 4,096-byte payloads and ten warm-ups. Each of ten pairs ran six bursts of 16, alternating which build went first. These runs did not use the packet observer. Every timed payload passed the CRC and identity checks. The prior 41.09 ms p95 came from one short sweep. In these longer controls the stall was intermittent and more apparent at p99.

| Metric | Prior build | Complete segment writes |
|---|---:|---:|
| Payload Mbps, min / mean / max of 60 bursts | 11.38 / 112.37 / 175.49 | 40.53 / 144.09 / 195.38 |
| Aggregate Mbps, total timed bytes divided by summed burst time | 55.00 | 137.46 |
| Burst rate coefficient of variation | 38.54% | 16.14% |
| Bursts taking over 30 ms | 8/60 | 0/60 |
| Mean / p95 / p99 / worst latency, ms | 3.13 / 3.93 / 41.37 / 42.29 | 1.76 / 3.32 / 8.84 / 10.91 |
| Combined CPU, mean | 121.73% | 157.82% |
| Useful fraction, mean | 81.59% | 79.76% |
| Combined loaded RSS, mean KiB | 33,024 | 33,017 |

The mean burst rate gives equal weight to each burst. Aggregate Mbps gives more weight to the stalls that consumed most of the elapsed transfer time. The data still show scheduling variation. Higher live CPU reflects more work per second. It does not by itself measure CPU cost per bundle.

## Full interoperability rerun

All **114/114** direct cases passed in fresh 85- and 29-case sweeps without replacements. There were 5,586 deliveries including warm-ups and 5,472 CRC-checked timed payloads. This was AlmaLinux 10.3 x86-64, four shared vCPUs, FIPS enabled and SELinux enforcing. Lab processes ran as `unconfined_t`. The [previous run](alma-tcpcl-progress.md) identifies the unchanged C, Rust, HDTN, ION, Hardy and µD3TN builds. The 85-case sweep overlapped some diagnostics. One-minute load at case start ranged from 0.231 to 1.073.

| Deployment metric | Unibo-BP → C v4 | Matrix context |
|---|---|---|
| CPU | 176.43% mean combined | Means ranged from 1.84% to 199.90%. Each 100% is one vCPU. |
| Latency | 1.90 ms mean, 3.44 ms p95 | Per-case p95 ranged from 0.159 to 601.052 ms. Includes ingress and egress. |
| Bandwidth | 80.78% pooled useful fraction | Central link bytes include both directions. Compare like accounting boundaries. |
| Memory | 32,964 KiB mean combined RSS | Mean RSS ranged from 5,692 to 107,958 KiB. PSS and high-water values are in the CSV. |
| Throughput and bottlenecks | 123.85 / 140.43 / 159.84 Mbps min / mean / max | Sender used 150.71% time-weighted CPU. Segment acknowledgments and headers still cost bandwidth. |
| Security | Cleartext TCPCLv4 with identity, payload and CRC checks | 110 delivery-only, two server TLS and two mutual TLS cases. [Three valid HDTN → Rust sessions and all nine rejection tests passed](alma-tcpcl-latency/mtls.txt). |
| Other deployment costs | Up to 37 threads, 28 descriptors, 294,912 written bytes per sampled interval | Separate maxima were 72 threads, 176 descriptors and 602,112 written bytes. |

The three-burst matrix samples resources and link counters during the first two bursts while both peers are live. Rate and latency use all three. See [measurement definitions](alma-qualification.md#reading-the-results). These are uncapped, short relay transfers. There is no general payload encryption, persistent custody or contact disruption in this matrix. The Unibo cleartext build did not exercise its optional TLS code path. The independent TLS tests cover HDTN and Rust.

Other paths still vary. µD3TN → Unibo-BP **v3** reached 42.50 ms p95. Hardy → Unibo-BP v4 averaged 0.91 Mbps. The change targets Unibo v4 transmission. These results do not establish the cause of slowdowns in other directions.

## Reproduce

Use the [previous peer build and lab instructions](alma-tcpcl-progress.md#reproduce) and the same Unibo-BP 756a2e8e source and CGR 12752759. For the baseline use the [previous patch](https://github.com/banderson777/bpsec-bplib-integration/blob/8397b789a4ee1360abae97c1bcfbd97c31bff9ac/patches/unibo-tcpcl-progress.patch). For the new build apply only the current cumulative patch to a second clean checkout. Keep both installations separate. This run used Release libraries rebuilt in Ubuntu WSL and the same AlmaLinux binaries with a private library overlay. The respective SHA-256 digests of libcla.so.1 were `a40015231856a22d06b7e337c303491fd59f34bb0e5da4c6d827101118312ebd` and `6d82d8cc91d5e8d28c42e8454f643dcb47c3a714cd39f6047d8bd862e4fbfc6a`.

From the C checkout, set `OLD` and `NEW` to the directories containing those libraries. Use the lab environment, the `common` array and a private, empty `OUT` directory. Include the Unibo runtime libraries on the search path. Check resolution with `ldd` on the TCPCL executable.

```bash
set -euo pipefail
export LAB_CUSTODY_WINDOW=4 LAB_PUBLISH=1 LAB_ION_DIRECT=1
for i in {1..10}; do
  order=(baseline packed)
  if ((i % 2 == 0)); then order=(packed baseline); fi
  for method in "${order[@]}"; do
    lib="$OLD"
    if [[ "$method" == packed ]]; then lib="$NEW"; fi
    LD_LIBRARY_PATH="$lib:$LD_LIBRARY_PATH" python3 demo/expanded_relays.py \
      "${common[@]}" --select v4-Unibo-C --rounds 6 --out "$OUT/$method-$i"
  done
done
python3 demo/report_unibo_latency.py "$OUT"
export LD_LIBRARY_PATH="$NEW:$LD_LIBRARY_PATH"
python3 demo/compare_relays.py --resources --port 20500 "${common[@]}" --out "$OUT/base"
python3 demo/expanded_relays.py "${common[@]}" --out "$OUT/extra"
cp "$OUT/base/results.jsonl" "$OUT/original.jsonl"
cp "$OUT/extra/results.jsonl" "$OUT/expanded.jsonl"
python3 demo/report_qualification.py "$OUT"
python3 demo/test_hdtn_mtls.py --hdtn-root "$H" --rust-peer "$RUST_PEER"
```

To recheck the published files, run both report scripts on a writable copy of [this directory](alma-tcpcl-latency). Keep raw runtime logs and key material private. The separate Unibo patch retains its upstream license. Integration additions are Apache-2.0.
