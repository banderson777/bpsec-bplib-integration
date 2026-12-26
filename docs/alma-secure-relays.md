# Protected DTN relay interoperability and Rust throughput

AlmaLinux 10.3 · 26 December 2026 UTC · Apache-2.0

[All 240 candidate pairs](alma-secure-coverage.csv) · [582 measured phases](alma-secure-relays.csv) · [100 relay option trials](alma-relay-options.csv) · [Raw counters](alma-secure-relays.jsonl) · [Plain 85-case comparison](alma-cla-resources.md)

The [SQLite follow-up](alma-custody-windows.md) reruns this matrix with grouped admissions
and peer-bound release, plus isolated LTP and native C and Rust file comparisons.

## Which paths work?

Each of 15 CLA profiles has 16 ordered combinations of C, Rust, HDTN and ION, including self pairs.
The lab can connect 85. The other 155 lack a transmit or receive adapter, identified in the coverage
file. Blank measurements mean unavailable or untested. They carry no zero throughput or failure score.
Every implementation can send to every implementation over UDP, STCP and LTP/UDP.

| Shared lab profile | Available relays | Directions | Encrypted | Direct custody request preserved | Opaque fallback passed | Inter-relay loss recovered |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| UDP, STCP, LTP/UDP | All four | 48 | 48 | 27 | 21 | 48 |
| TCPCLv4 | C, Rust, HDTN | 9 | 9 | 9 | 0 | 9 |
| TCPCLv3 | HDTN, ION | 4 | 4 | 1 | 3 | 4 |
| TLS over TCPCLv4 | Rust, HDTN | 4 | 4 | 4 | 0 | 4 |
| EPP | C, Rust, ION | 9 | 9 | 4 | 5 | 9 |
| LTP/EPP | C, Rust | 4 | 4 | 4 | 0 | 4 |
| DGR and BIBE | ION | 2 | 2 | 0 | 2 | 2 |
| IPC, encapsulation, LTP encapsulation | HDTN | 3 | 3 | 3 | 0 | n/a |
| SPP, file | ION | 2 | 2 | 0 | 2 | n/a |
| **Total** | | **85** | **85** | **52** | **33** | **80** |

All 85 recovered after ingress loss and termination of the source process. For 33 paths this required
an opaque wrapper around the custody bundle. The second loss campaign dropped forward traffic
on the actual middle link for all 80 IPv4 directions. The five local transports have access-loss
and restart coverage only. No physical disconnection, power loss, radio delay or multi-host link was simulated.

### What the endpoints and routers do

Two compiled Rust endpoints (IPN 10 and 50) straddle the two named relays (16 and 17).
Only the endpoints load security keys. The varied implementations forward protected data.
The matrix measures transit compatibility, **not** 85 independent native BPSec or hop-custody implementations.
CCS returns directly on a separate UDP path. The reverse relay direction is a separate trial.
The C and Rust relay executables are fixed-route peers. HDTN uses the patched transit mode.
The fixture keeps a separate SQLite database per endpoint with synchronous FULL.
At-rest protection of the lab databases is outside this test.

Each successful run checks a warm-up, three phases of 16 sequential 4,096-byte payloads
and a final probe for clean exit and extra delivery.

1. The source adds a BCB using AES-256-GCM. The sink rejects a modified input, decrypts the delivered
   bundle and checks its identity and exact plaintext. TLS sessions additionally use the
   [existing peer validation profile](alma-hdtn-mtls.md). Rust receivers require mutual TLS.
   HDTN receivers use server authentication.
2. The source commits a custody offer, protected retry and one-second deadline before transmission.
   The receiver persists the delivery before sending a full-scope HMAC-SHA-512 BIB-protected CCS.
   The source verifies the MAC, peer, destination, sequence and acceptance before release.
   A modified CCS must fail while the record remains pending. The HMAC is shared-key authentication.
3. On offer 34 a private network namespace drops traffic for at least 600 ms. The harness checks the
   drop counter and absence of delivery. For access loss or unreliable UDP, EPP and BIBE link loss,
   it kills and restarts the source, checks the persisted frame and original ciphertext, and waits
   until the original deadline before replay. Other middle links get one submission and recover through
   their transport. A 12 s observation limit allows transport-specific retries. No retry timer was extended.
   The test endpoint schedules its own resend only in the restart branch. It does not run a parallel BP
   retry loop during transport recovery. After each phase both stores reopen. Source pending count
   must be zero and the receiver must retain 0, 16 and 32 exact deliveries respectively.

### Gaps and corrections

* **ION custody transit remains incompatible.** All 33 direct ION paths delivered the encrypted phase
  and then changed the first custody request. The driver stopped before acceptance. Independent SQLite
  checks found one pending source record, one retry and zero sink records or retries in each case.
  The test restricts ION custody acceptance to an unrelated custodian (`ipn:999.0`).
  In ION `bf306f1`, `bpv7/library/ext/cteb/cteb.c` returns on refusal in
  `cteb_processOnAccept`, but `cteb_processOnDequeue` still rewrites the custodian for an existing
  scratchpad. Accepting custody would also change the requester. A transparent mode or a negotiated
  per-hop custody arrangement needs separate work. The fallback carries the entire protected bundle
  in an ordinary outer BP payload, checks its identity byte for byte and unwraps at the endpoint.
  This adds framing, hides custody metadata from relays and does not establish native ION custody.
  It is independent of the BIBE CLA.
* **ION LTP reports.** The initial middle-link run passed 78/80. With ION sending to C or Rust,
  the first unexpected delivery during loss of sequence 34 carried sequence 0 and 4,096 payload
  bytes instead of a 4,233-byte encapsulated bundle. This was a stale delivery. ION parses the
  report serial with `extractSmallSdnv` into an unsigned int in `ltp/library/libltpP.c`.
  The lab already constrained normally 63-bit random IDs for outbound sessions toward ION.
  The passive C and Rust receivers still generated wide report serials. Enabling the existing
  ION-compatible range in that direction fixed both paths. The receiver still answers the observed
  peer. No change to retry timing, acceptance or duplicate checks was needed. This adaptation
  lives in the lab peers built by `build_relay_pairs.sh`. Stock deployments need compatible ID widths.
* **Native checks outside the grid.** The patched HDTN unit suite passed 28 cases and 9,468 assertions.
  Native tests passed transit, refusal, replay, crash recovery, invalid CCS, retry, sparse and compact release,
  and expiry. Three five-node TCP mission checks passed C → C → HDTN → C → C,
  C → Rust → HDTN → C → C and C → C → HDTN → Rust → C. Each carried 1,024 encrypted bytes
  plus EOF and drained custody. These use the native fixture's own timing, including a three-second
  HDTN retry. The cFS controls used a private IPC namespace mapped to the current user because
  root mapping prevented queue creation. No host IPC limits were changed.

* **Endpoint regression.** A separate 20-node, 19-link mixed run passed all 48 deliveries,
  swapping C and Rust endpoints with BCB and BIB in separate passes through ION and HDTN.
  Both corrected ION LTP directions also passed two additional loss repeats each.
  The 9 radio and 4 rover regression tests passed on AlmaLinux with both native schedulers
  and the C BSL bridge enabled.

## Measurements and deployment limits

These are medians across directions, with equal weight per case. The encrypted row selects
`native` and `iondirect`. Custody and restart use `native` and `tunnel`.
The middle-link row selects only interrupted phases from `middle-*`. Repeated option
trials and repeated baseline phases are excluded.

| Phase | Cases | Mbps | Median of relay p50 / p95 ms | Useful bytes | TX / RX CPU % | Origin / destination CPU % | Recovery ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Encrypted | 85 | 68.643 | 0.302 / 0.552 | 94.40% | 15.00 / 15.91 | 6.91 / 11.71 | — |
| Plus persistent custody | 85 | 4.787 | 0.385 / 0.618 | 93.09% | 1.43 / 1.38 | 7.04 / 3.43 | — |
| Access loss and restart | 85 | 0.464 | 0.388 / 0.945 | 93.07% | 0.28 / 0.30 | 1.80 / 0.34 | 1,007 |
| Middle-link loss | 80 | 0.475 | 0.384 / 822.842 | 87.18% | 0.22 / 0.30 | 0.82 / 0.35 | 1,002 |

The slowest middle recovery was ION → C LTP at 2,966.743 ms. All four ION-originated LTP paths
took about 2.95 seconds with the ION contact and range model. Median time from rule removal
through verified release was 383 ms on access loss and 378 ms on middle loss.

1. **CPU.** Per-process Linux CPU clocks summed per role, 100% per vCPU. Includes the pre-crash
   sample and new source, excludes Python and system-wide network work. Percentages include wait
   time in the denominator. Use CPU µs per payload to compare work.
2. **Adjacent latency.** Monotonic ingress submission to relay-pair output, including loopback
   access and forwarding. This is an application observation across the adjacent pair.
   It excludes source protection and final acceptance. With 16 samples the nearest-rank p95
   is the maximum. Restarts measure the successful retry separately from recovery. Transport
   retries stay inside the original submission. Recovery ends at authenticated release.
3. **Bandwidth.** Mbps is 524,288 application bits divided by whole phase seconds and one million,
   including crypto, storage, control pipes, recovery and CCS where exercised. Efficiency divides
   65,536 bytes by middle-link bytes in both directions including retransmissions. Counters use
   IPv4 lengths or the named local boundary. Separate CCS bytes include UDP and IPv4, outside
   that denominator. No layer-2 or radio framing is estimated.
4. **Memory.** Ready RSS/PSS, sampled PSS maxima and cumulative process RSS high-water marks are
   separate. In custody phases the median summed ready PSS was 16,876 KiB and median sum of
   sampled maxima 19,212 KiB. The largest sum reached 43,869 KiB. Sums need not be simultaneous.
   RSS can count shared mappings repeatedly. Kernel buffers and file cache need additional budget.
5. **Bottlenecks.** Durable rates ranged from 0.550 to 6.480 Mbps with low relay utilization.
   Signals flag individual roles at ≥80% of one CPU, all below 25%, efficiency below 85% and
   injected loss. These are diagnostics. They cannot attribute all wall time to a single cause.
6. **Security.** The VM reported kernel FIPS mode 1 and SELinux Enforcing. Lab processes ran
   as `unconfined_t` in private namespaces. These results establish the positive and negative
   checks above. They confer neither FIPS module certification nor confined-domain qualification.
7. **Deployment resources.** Median summed custody-phase threads and FDs were 20 and 82,
   reaching 46 and 190. Median Linux write accounting was 1,712,128 bytes at the origin and
   471,040 at the sink per 64 KiB. This includes SQLite work and is not physical flash wear.
   For a small satellite or rover, bound queues, segment memory, durable backlog and flash writes
   against the longest outage. For a lunar base or relay, test actual delay, contact windows and
   command reservation. Ground stations, cloud hosts and MOCs should budget concurrent sessions,
   descriptors and storage latency under contention. Power and radiation tolerance were unmeasured.

## Why the Rust rate changes

The [Rust change](https://github.com/banderson777/bpsec-bplib-rust/commit/abef36195ca50fbdcf28e64b199d3b39cce16480)
adds opt-ins to the fixed-route peer. Defaults remain unchanged. These are medians of five trials per
arm, three bursts of 16 × 4 KiB per trial. Controls use their existing lab settings. The table
shows useful **application Mbps**, excluding framing from the numerator.

| Same implementation at both relays | C | HDTN | Rust stock | Rust tuned | Rust TX CPU µs per bundle | Rust link efficiency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| TCPCLv4 | 89.16 | 572.39 | 86.91 | 457.31 | 71.30 → 17.44 | 64.38% → 92.87% |
| TCPCLv4 with TLS | n/a | 599.05 | 65.88 | 376.51 | 127.32 → 26.37 | 58.88% → 91.50% |
| LTP/UDP | 389.30 | 475.65 | 383.24 | 440.03 | 28.61 → 19.17 | 94.73% → 94.73% |
| LTP/EPP | — | n/a | 382.19 | 336.75 | 31.96 → 27.95 | 94.55% → 94.55% |

A dash means no five-trial control. Stock Rust and C rates were close in these matched runs.
HDTN still led on TCPCL. Its TLS receiver uses a different authentication profile.
The results do not isolate language cost.

* **Small segments cost CPU and bandwidth.** The regression peer deliberately used 512-byte TCPCL
  segments. A 4 KiB application plus BP headers normally needs nine segments with associated ACKs.
  `LAB_TCPCL_SEGMENT=8192` on both peers allows one segment, bounded by the negotiated MRU.
  TCPCL rose 5.26× and mutual TLS 5.72×. The slowest tuned trials (399 and 284 Mbps) exceeded
  the fastest controls for stock Rust (102 and 77). Rust to C still measured 93.93 Mbps with
  the smaller receiver limit. The next TCP experiment should isolate acknowledgement pacing
  with equal MRUs, bidirectional verification and bounded in-flight bytes.
* **Socket setup and placement matter for LTP.** `LAB_LTP_REUSE=1` reuses the connected outduct
  across serial sessions. Rust to C rose from 364.15 to 414.60 Mbps. Rust to Rust improved 14.8%
  with less TX CPU, but the ranges overlapped. C to Rust fell from 418.95 to 294.00 Mbps with
  unchanged receive logic. LTP/EPP also regressed. Treat these as noisy observations.
  Pairing both relays on one vCPU with a separate driver reached 866.15 Mbps for tuned Rust
  and 767.69 for C. This loopback scheduling result need not transfer to physical nodes.
  Single tuned compatibility checks also delivered Rust to ION and HDTN over LTP, and Rust
  to HDTN over TCPCLv4 and TLS.
* **Durability changes the limiting operation.** With encryption and one outstanding application
  offer, three trials per arm gave the following medians. Synchronous persistence and a verified
  response gate the next offer. Segment tuning alone did not consistently improve this path.
  A next experiment should separately time SQLite commit and queue waits, then vary bounded
  group size while keeping the commit-before-acceptance and authenticated release checks.

| Rust → Rust | Encryption Mbps stock → tuned | Plus custody | Plus ingress outage |
| --- | ---: | ---: | ---: |
| TCPCLv4 | 57.71 → 104.10 | 4.85 → 4.11 | 0.448 → 0.424 |
| Mutual TLS | 51.78 → 142.02 | 0.87 → 2.78 | 0.461 → 0.420 |
| LTP/UDP | 108.71 → 117.11 | 5.49 → 4.29 | 0.471 → 0.416 |

The plain and protected workloads differ in concurrency and endpoint work. Subtracting their
rates does not measure encryption cost. Option trials alternated order. Shared development
projects, guest scheduling and XFS activity can shift the results. Use the raw trial spread
and load readings before making a deployment decision.

## Reproduction

Start from integration `ca4be1f` with this change, BPNode `8ec0858`, Rust `8ba1538` for stock,
Rust `abef361` for the option peer, ION `bf306f1` and [HDTN `8656d92`](https://github.com/banderson777/HDTN/commit/8656d924f853ebf1f2ff4c9c393f7953e8767ddf).
The fork corrects a misplaced byte order mark in the attributed source.
Use the [private AlmaLinux build and counter setup](alma-cla-resources.md#reproduction)
and [relay build](alma-relays.md#reproduce) with a new XFS workspace, four vCPUs,
the installed ION libraries, patched HDTN, C peer and stock Rust peer at `$T/peers/rpeer`.
Export absolute `T`, `I`, `ION_BSL`, `H`, and `RUST_REPO`. Keep the workspace private.
Run from the integration root. The copied Rust tree must include the lab LTP adapter.
The option peer replaces only the example source. Keep the original rpeer binary.

```bash
set -euo pipefail
umask 077
git -C "$RUST_REPO" show abef361:examples/mixed_cla_peer.rs > "$T/peers/rust/examples/mixed_cla_peer.rs"
cp scripts/secure_relay.rs "$T/peers/rust/examples/"
(cd "$T/peers/rust" && CARGO_TARGET_DIR="$T/peers/target" cargo build --locked --release \
    --features ltp,epp --example mixed_cla_peer --example secure_relay)
cp "$T/peers/target/release/examples/mixed_cla_peer" "$T/peers/tuned"
unset LAB_LTP_REUSE LAB_TCPCL_SEGMENT
# The direct ION cases intentionally retain a failing exit when the gap reproduces.
if ! bash scripts/qualify_secure_relays.sh; then
    grep -v ' OK$' "$T"/{native,iondirect,tunnel}.out
fi
bash scripts/interrupt_relays.sh
bash scripts/compare_relay_options.sh
bash scripts/compare_secure_options.sh
python3 demo/collect_secure_relays.py "$T" > "$T/evidence.jsonl"
python3 demo/report_secure_relays.py "$T/evidence.jsonl" "$T"
python3 demo/test_secure_relays.py
unshare --user --map-root-user --net --fork bash -ec 'ip link set lo up
python3 demo/test_mixed_cla.py --ion-root "$I" --hdtn-root "$H" --ion-libs "$ION_BSL" \
    --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/tuned" --repeat 3'
```

The collector and validator reproduce this specific evidence set. They reject a changed failure
pattern for review, even if an upstream fix improves the result. The 18 protected tuning runs
checked the exact single packet drop at run time before the raw loss counter was added. Their
drop count cells are left blank. The two main campaigns used independent output directories,
with concurrent workers on the shared VM. The report uses the final corrected middle-link sweep.
An intervening attempt read the ION log before sender startup and was discarded. The passive
adapter now selects the existing size limit without waiting for that log.

For native checks use the [HDTN runbook](hdtn-native.md), a separate non-LTP cFS build and
`demo/test_hdtn_native.py "$H"`. Repeat in `unshare --user --map-current-user --ipc --fork`
with `--build "$OUT/native" --append-tag`, then add `--rust "$RUST_REPO"`, then also
`--rust-upstream`. The [Rust runbook](https://github.com/banderson777/bpsec-bplib-rust/blob/abef36195ca50fbdcf28e64b199d3b39cce16480/docs/alma-relay-options.md)
lists the 95 passing library and TCPCL tests.

Regenerate the published tables with
`python3 demo/report_secure_relays.py docs/alma-secure-relays.jsonl /path/to/existing/output`.
The raw lab folders contain disposable keys, database contents and credentials. Never publish them.
The new code, results and documentation are available under the [Apache License, Version 2.0](../LICENSE).
Retain [NOTICE](../NOTICE) and the [upstream licenses](../THIRD_PARTY.md).
