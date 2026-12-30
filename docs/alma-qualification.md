# TCPCL interoperability qualification on AlmaLinux

**All 114 direct cases passed** in two fresh sweeps of 85 and 29 cases.
The seven implementations delivered 5,586 bundles including 114 warm-ups.
All 5,472 timed bundles passed payload CRC checks. Five of the
[six earlier failures](alma-expanded.md#six-failures-and-follow-up-checks)
have specific protocol or capacity fixes. Hardy → Unibo-BP ran reliably
with one session, but the earlier loss at delivery 12 did not recur with
either configuration. Its exact cause remains open.

[All seven metrics by direction](alma-qualification/metrics.csv) ·
[Original 85 cases](alma-qualification/original.jsonl) ·
[Additional 29 cases](alma-qualification/expanded.jsonl) ·
[Separate diagnostic runs](alma-qualification/diagnostics.jsonl)

AlmaLinux 10.3 x86-64, 27 December 2026 UTC. Four shared vCPUs, XFS,
FIPS mode enabled and SELinux enforcing. The test user ran in
`unconfined_t` with private network namespaces. These measurements do
not qualify the confined BPNode service. Diagnostics overlapped portions
of the sweeps. One-minute load averages at case start ranged from
0.102 to 1.396. CPU contention on the host can change the rankings.

## What changed

* **Unibo-BP → C, TCPCLv4.** The original C reader rejected every nonempty
  transfer extension list. It timed out with no delivery from stock Unibo-BP.
  The new reader accepts exactly one [Transfer Length item](https://www.rfc-editor.org/rfc/rfc9174.html#section-5.2.5.1)
  with type 1, an eight-byte value and only the defined critical bit.
  It bounds the declaration by both MRUs applicable to the transfer
  (negotiated transfer limit and local bundle limit), checks each segment
  and requires END at exactly the declared length. The test collector also
  checks length before ACK. The C regression covers both critical bit values
  and nine invalid inputs. The original 512-byte C and 4,096-byte Unibo-BP
  segment settings work without increasing the reader size.
* **HDTN ↔ Unibo-BP, TCPCLv4.** Unibo-BP advertises a transfer MRU of
  2⁶⁴−1 with 4,096-byte segments. HDTN used that peer limit to size
  local acknowledgment storage in both session roles. The
  [HDTN fix](https://github.com/banderson777/HDTN/commit/aac08558acf105edfd9a899022d3c8d43144ff2e)
  checks zero limits, rounds up without overflowing, bounds the ring to
  65,536 outstanding segments plus one sentinel, and checks space for every
  segment before taking ownership. Transfers larger than this window require
  a larger negotiated segment size. The former allocation failure was
  diagnosed from the previous run and code review. We avoided repeating the
  unbounded allocation. Both directions passed against unmodified Unibo-BP.
* **HDTN → µD3TN, TCPCLv3.** Stock µD3TN left segment acknowledgments
  disabled. HDTN exhausted its 20 pending transfers and delivery stopped
  exactly there. The [opt-in patch](../patches/ud3tn-tcpclv3-rx.patch)
  negotiates [segment ACKs](https://www.rfc-editor.org/rfc/rfc7242.html#section-4.1)
  on inbound contacts and sends [cumulative byte counts](https://www.rfc-editor.org/rfc/rfc7242.html#section-5.3)
  only when both sides enable them. These acknowledge complete segments
  at the link layer. They confer no custody or BP acceptance.
* **Unibo-BP → µD3TN, TCPCLv3.** A 4 KiB payload plus BP overhead crossed
  the segment boundary. The stock parser expected a single START+END
  segment and delivered nothing. The new passive reader requires ordered
  DATA segments, validates flags and SDNV lengths, limits the complete
  serialized transfer to 65,536 bytes and presents a whole record to the
  original BP parser. It uses one bounded buffer per contact, permits
  keepalives, rejects truncation and prevents outbound DATA on that socket.
  Ordinary bidirectional contacts and originating connections keep their
  original behavior. This profile covers one-way ingress only.
* **Hardy → Unibo-BP and the additional Hardy → C timeout.**
  The first expanded sweep passed the original six but Hardy → C
  stalled at 48 deliveries. A debug run reproduced the problem at 16.
  C accepts one connection for the trial. Hardy tried another while the
  first was busy. The log shows 16 successful forwards and a second
  connection resetting at teardown before Hardy could fall back.
  The driver sets Hardy's `max-idle-connections` and
  `max-outstanding-transfers` to one when sending to C, Rust or
  Unibo-BP. It changes neither the timeout nor the acceptance criteria.
  We ran all 29 cases again. No failed rows were replaced individually.

## Hardy controls

The diagnostic file records failures separately, plus the verified counts,
elapsed nanoseconds per burst and observed Unibo-BP connection counts.
All rates below are arithmetic means of 16-bundle bursts. The diagnostic
runs differ in logging and system load. Use them to assess reliability
and approximate cost.

| Diagnostic prefix | Direction | Sessions | Runs × deliveries | Mean Mbps |
|---|---|---:|---:|---:|
| busy | Hardy → Unibo-BP | 6 | 10 × 481 | 4.58 |
| serial | Hardy → Unibo-BP | 1 | 10 × 481 | 0.85 |
| hsolo, CPU 0 only | Hardy → Unibo-BP | 6 | 16 × 49 | 4.10 |
| hcserial | Hardy → C | 1 configured | 10 × 97 | 90.68 |

Unibo-BP accepted six connections in every unrestricted long run.
It does not have the same single-accept constraint as the C test peer.
The single-session profile trades throughput for a predictable connection
budget. A control with 16 outstanding transfers allowed on one connection
still gave 0.85–0.86 Mbps in three short trials. More outstanding work
alone did not recover the multi-session rate. A future recurrence needs
per-transfer timestamps at both ends before assigning a cause.

## Reading the results

Each case has a warm-up followed by three bursts of 16 unique 4,096-byte
payloads. The tables use mean payload Mbps. The CSV includes median
`mbps` and minimum, arithmetic mean and maximum measurements.
The original 85 and added 29 are both current. No historical rates or
bridge paths contribute. These are uncapped loopback bursts, with no
simulated contact outage, persistent custody or general payload encryption.

1. **CPU.** Each 100% represents one vCPU. Combined mean usage ranged
   from 6.53% to 160.55%. CPU and link counters cover the first two bursts
   while both relay groups are live.
2. **Latency.** Submission to collector receipt includes both access
   legs, forwarding, queues and the adjacent relay link. The CSV includes
   first delivery, p50, p95 and timed min/mean/max. It cannot isolate
   propagation or one router's processing delay.
3. **Bandwidth.** Useful bytes divided by bytes at the central boundary
   includes both traffic directions. There are 109 IPv4 cases, two
   encapsulation frame counters and one each for LTP records, FIFO and
   archive sizes. The latter five have different accounting boundaries.
4. **Memory.** Per-node ready RSS/PSS and high-water readings complement
   the combined loaded snapshots. Mean combined RSS ranged from 5,760 to
   108,020 KiB. Summed RSS can count shared pages twice.
5. **Bottlenecks.** Flags mark a relay using at least 80% of a core,
   both below 25%, efficiency below 85%, or a twofold burst-rate spread.
   They identify candidates for profiling. Hardy → Unibo-BP combines
   low CPU with high latency. The wide range for Unibo-BP → C shows why
   peak throughput alone is misleading.
6. **Security.** The driver checks unique creation tuples and exact
   payloads, with CRCs on all timed payloads. CRCs do not authenticate
   peers. Two directions used mutual TLS, two used server TLS and 110
   verified delivery only. The TCPCL fixes leave chain, identity and
   certificate checks in place. FIPS mode alone cannot certify every
   dependency or establish end-to-end security.
7. **Deployment.** Combined samples peaked at 72 threads, 176 descriptors
   and 638,976 write bytes per sampled burst across different cases.
   Small flight platforms should budget per-contact buffers and worker
   counts alongside stores. Ground and cloud deployments should measure
   scheduler contention, durability and sustained throughput separately.

### Investigated directions

| CLA | From | To | Mbps min / mean / max | p95 ms | CPU % mean | Useful % | RSS KiB mean |
|---|---|---|---:|---:|---:|---:|---:|
| TCPCLv4 | Unibo-BP | C | 11.86 / 84.45 / 133.00 | 3.730 | 74.3 | 85.84 | 32,864 |
| TCPCLv4 | Unibo-BP | HDTN | 11.86 / 73.70 / 109.17 | 4.812 | 66.7 | 95.39 | 57,018 |
| TCPCLv4 | HDTN | Unibo-BP | 6.34 / 85.60 / 133.25 | 4.335 | 69.5 | 93.14 | 61,468 |
| TCPCLv3 | HDTN | µD3TN | 313.12 / 343.12 / 360.46 | 1.431 | 114.2 | 96.02 | 30,452 |
| TCPCLv3 | Unibo-BP | µD3TN | 11.62 / 93.20 / 147.59 | 3.546 | 81.2 | 94.39 | 32,138 |
| TCPCLv4 | Hardy | Unibo-BP | 0.84 / 0.86 / 0.89 | 583.899 | 6.8 | 90.86 | 74,554 |
| TCPCLv4 | Hardy | C | 66.97 / 88.38 / 121.66 | 6.537 | 117.4 | 79.91 | 54,786 |

### TCPCLv4

| From ↓ / To → | C | Rust | HDTN | Hardy | Unibo-BP |
|---|---:|---:|---:|---:|---:|
| C | 88.81 | 83.53 | 43.30 | 52.41 | 10.95 |
| Rust | 75.07 | 79.37 | 41.34 | 54.92 | 10.81 |
| HDTN | 792.44 | 386.12 | 598.87 | 124.16 | 85.60 |
| Hardy | 88.38 | 78.14 | 83.64 | 75.27 | 0.86 |
| Unibo-BP | 84.45 | 54.63 | 73.70 | 72.70 | 77.54 |

### TCPCLv3

| From ↓ / To → | HDTN | ION | µD3TN | Unibo-BP |
|---|---:|---:|---:|---:|
| HDTN | 195.10 | 12.18 | 343.12 | 39.63 |
| ION | 161.41 | 67.51 | 51.66 | 80.90 |
| µD3TN | 330.02 | 102.94 | 240.35 | 97.09 |
| Unibo-BP | 60.29 | 62.42 | 93.20 | 84.41 |

### MTCP

| From ↓ / To → | µD3TN |
|---|---:|
| µD3TN | 264.97 |

## Reproduction

Use the [85-case setup](alma-cla-resources.md#reproduction) and
[additional build instructions](alma-expanded.md#reproduction) with the
revisions below. Use clean private checkouts. The project code and new
measurements are available under Apache-2.0. Each third-party component
retains its own license, including the GPLv3 Unibo-BP and AGPLv3 µD3TN
distributions. The patched µD3TN file carries BSD-3-Clause OR Apache-2.0.

| Component | Tested revision or configuration |
|---|---|
| Integration | ffec36eb plus the changes accompanying this report |
| BPNode and Rust | ea2fcda1 and f2caf80f, mixed C peer and Rust relay with EPP and LTP |
| [HDTN fork](https://github.com/banderson777/HDTN/tree/aac08558acf105edfd9a899022d3c8d43144ff2e) | aac08558, metered disposable build with OpenSSL, BPSEC and CCSDS custody support |
| [ION fork](https://github.com/banderson777/ION-DTN/tree/235b8020127843b9fde48fe1ad9ce053dfcdafa4) | 235b8020, BSL and BIBE enabled |
| Hardy and Unibo-BP | 97533b6f and 756a2e8e, unmodified binaries, CGR 12752759 |
| µD3TN | 4805f05f with the passive reader below |

Start from the integration root. Use `scripts/build_relay_pairs.sh`
with the rebuilt integration library, an updated native flags file and
the matching Rust source. Keep QCBOR's lib64 and the BSL libraries in
the runtime search path. For HDTN, run `scripts/meter_hdtn_local.py`
on the disposable fork before building the metered executable. Do not
apply historical HDTN patches to the fork. Use the existing Python,
namespace and dependency setup from the linked instructions. Set
`UD3TN` to a fresh pinned checkout with its submodules, `STAGE` to
the Hardy and Unibo-BP staging root, and `OUT` to an unused private path.
`C_PEER` is the built mixed_cla_peer and `RUST_PEER` is rpeer.

```bash
set -euo pipefail
umask 077
mkdir "$OUT"
cp integration/tcpclv3_induct.h "$UD3TN/include/"
git -C "$UD3TN" apply --check "$PWD/patches/ud3tn-tcpclv3-rx.patch"
git -C "$UD3TN" apply "$PWD/patches/ud3tn-tcpclv3-rx.patch"
(cd "$UD3TN" && ARCH=x86-64 make posix -j2)
export PATH="$STAGE/new/bin:$UD3TN/build/posix:$PATH"
export LD_LIBRARY_PATH="$STAGE/new/lib:$STAGE/new/lib64:$STAGE/new/lib/Unibo-BP:${LD_LIBRARY_PATH:-}"
export PYTHONPATH="$UD3TN/python-ud3tn-utils:$UD3TN/pyd3tn:$PWD/scripts:${PYTHONPATH:-}"
export LAB_CUSTODY_WINDOW=4 LAB_PUBLISH=1 LAB_ION_DIRECT=1
cc -std=c11 -Wall -Wextra -Werror demo/test_tcpclv3_induct.c -o "$OUT/induct"
"$OUT/induct"
c++ -std=c++11 -Wall -Wextra -Werror "$H/common/tcpcl/test/AckWindowStandalone.cc" -o "$OUT/window"
"$OUT/window"
ctest --test-dir "$(dirname "$C_PEER")" -R '^tcp_(cla|queue)_regression$' --output-on-failure
common=(--ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H"
        --c-peer "$C_PEER" --rust-peer "$RUST_PEER")
python3 demo/compare_relays.py --resources --port 20500 "${common[@]}" --out "$OUT/base"
python3 demo/expanded_relays.py "${common[@]}" --out "$OUT/extra"
cp "$OUT/base/results.jsonl" "$OUT/original.jsonl"
cp "$OUT/extra/results.jsonl" "$OUT/expanded.jsonl"
python3 demo/report_qualification.py "$OUT"
python3 demo/test_hdtn_mtls.py --hdtn-root "$H" --rust-peer "$RUST_PEER"
```

The driver selects `UD3TN_TCPCLV3_RX_ONLY=1` only for µD3TN receiving
TCPCLv3. Use the unpatched binary for a stock control. Keep runtime logs,
keys and stores private. For diagnostic runs, use a disposable copy of
the expanded driver with `--select v4-Hardy-Unibo` or
`--select v4-Hardy-C`. Set `ROUNDS = 30` for the longer Unibo-BP
runs and 6 for the C stress runs. Clear Hardy's two limits for the
original pool. The busy and single-CPU controls used debug logging.
Count the receiver's `Connected to ipn:16` events to verify session use.

## Verification

The C TCPCL and queue regressions, the standalone HDTN ACK window test
and the µD3TN socket-pair test passed on AlmaLinux. The last test covers
split records, keepalives, cumulative and disabled ACKs, a two-byte
length, invalid flags, repeated START, noncanonical or oversized lengths,
truncation and cumulative overflow. The final patch applied to a clean
source export produced the exact files used by the measured binary.

The separate HDTN → Rust mutual TLS suite passed three positive runs
and rejected all nine negative cases on AlmaLinux. Missing and unknown
client certificates, the wrong node identity, an untrusted server, a
mismatched key, partial credentials, optional TLS, disabled SAN validation
and disabled chain validation all failed as expected. These controls are
outside the 114-case denominator.

To check the archived evidence locally, run the following from the
integration root with Python dependencies installed. The report rejects
missing or duplicate cases, failures, incomplete measurement windows,
missing CRCs and unexpected security labels. The archive replay checks
the data and cannot by itself attest to a live TLS session.

```bash
python3 demo/test_qualification.py
python3 demo/test_expanded.py
python3 demo/report_qualification.py docs/alma-qualification
python3 docs/check_documentation.py
```
