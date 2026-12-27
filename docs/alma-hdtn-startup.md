# HDTN startup and encrypted relay qualification

27 December 2026 UTC · [Apache License 2.0](../LICENSE). Third-party projects retain
their own licenses.

[Per-phase measurements](alma-hdtn-startup.csv) · [All 240 directions](alma-hdtn-map.csv) ·
[Raw matrix](alma-hdtn-startup.jsonl) · [Forced ordering and repeat evidence](alma-hdtn-probe.jsonl)

## Why HDTN missed the link

The [previous run](alma-ion-cteb.md#attempts-and-exclusions) failed while starting
HDTN node 16 for UDP HDTN → ION with middle-link interruption. The process was
alive. Ingress reported out-of-bounds index zero and never announced that the
outduct was usable. This happened before any timed traffic or injected loss.

The router announces a link transition and egress sends the outduct capabilities
on different ZeroMQ sockets. In `ReadZmqAcksThreadFunc`, the egress receive step
queues capability processing for the next iteration. The worker can handle the
router socket in the current iteration even when both messages arrived together.
With no installed outducts the old handler discarded link-up for index zero.
The first capability install then initialized that link down. A contact already
in progress might never send another link-up. The harness correctly waited for
both route and ingress readiness and eventually hit its 20-second startup guard.

The [HDTN change](https://github.com/banderson777/HDTN/commit/5fce01b7b0631b077033f89436a57cf1bd2e8cbc) retains
the latest event per configured outduct in each worker. It validates the full
ordinal sequence before indexing and checks the installed bound on replay.
Ingress applies the pending state under the route lock before starting inducts
or recovered custody traffic. Live link reads and updates use an atomic flag.
Storage previously remembered early down as up. It now uses the same bounded
state and preserves down. Both workers clear pending entries after the initial
install. Missing state defaults to down. There is no added sleep or retry loop.

## Reproduction and controls

A disposable test build delayed the first capability install until the router
socket was serviced. No synthetic link was sent. The original code at
`8656d924` reproduced the index-zero error before capability installation
and failed the unchanged readiness gate. With the same forced order, the patch
installed the table and enabled index zero. It completed the encrypted transfer,
32 verified custody acceptances and middle-link recovery. This reproduces the
specific failure mode without attributing it to VM contention.

The production scheduling run used the normal source with only the lab's local
byte counters. A binary check caught a stale object when archive extraction
preserved timestamps. Forcing recompilation and verifying the absence of the
probe marker preceded the timed matrix. Every measured HDTN log was checked
for capability installation before link readiness and absence of the test
marker, index errors and invalid snapshots. The independent HDTN interoperability
executable passed 31/31 cases and 13,591 assertions, including three new tests
covering early transitions, repeated events, invalid indexes and snapshot order.

## Results on AlmaLinux

The full run passed **229/229 without a rerun**. It included 83 runs using
HDTN and 98 HDTN process starts. All 85 available ordered CLA pairs carried
encrypted traffic, direct custody and access interruption with source restart.
All 80 IPv4 directions also recovered from middle-link loss. Another 33 access
and 31 middle-link runs checked opaque ION compatibility separately. The
[map](alma-hdtn-map.csv) identifies 155 untested combinations with missing
lab adapters. The five local interfaces have no IP middle-link test.

In the original UDP HDTN → ION middle-loss case, one packet was dropped as
planned. Recovery took 1,006.154 ms from loss and 387.021 ms from reopening.
The interrupted phase delivered 16 records at 0.4794 Mbps. Another 12 fresh
launches of that case all passed, with recovery of 1,003.605–1,415.092 ms
and a median of 1,013.714 ms. The 12 repeats and two forced-order probes are
outside the matrix. They establish repeatability under these conditions.
They cannot establish a zero failure rate in production.

### Seven measurements

AlmaLinux 10.3, four vCPUs, 6,058,832 KiB guest memory, XFS and private
loopback networks. Timers stayed at 1,000 ms for application custody and the
applicable C and Rust LTP settings. ION and HDTN retained their own transport
settings. The source used four outstanding offers and the sink synchronized
files before confirming custody. Each phase sent 16 × 4,096 useful bytes.
Independent directions ran concurrently on a shared host, with some overlap
with unit tests and repeat trials. These are short-burst observations. No
causal speedup is inferred from comparisons with previous campaigns.

The following medians count each direct direction once per scenario, excluding
repeated baseline phases and opaque controls. CPU columns follow the order
origin, transmitting relay, receiving relay, destination. PSS is in KiB.

| Direct phase | Pairs | Mbps | Adjacent p50 / p95 ms | Useful % | CPU % by role | Ready / max PSS |
|---|---:|---:|---:|---:|---:|---:|
| Encrypted | 85 | 62.549 | 0.318 / 0.629 | 94.40 | 6.68 / 15.56 / 16.31 / 10.94 | 15939 / 18519 |
| Persistent custody | 85 | 8.284 | 0.346 / 0.700 | 93.76 | 5.19 / 1.56 / 1.67 / 7.01 | 15939 / 18872 |
| Access loss | 85 | 0.483 | 0.373 / 0.826 | 93.73 | 1.50 / 0.26 / 0.32 / 0.42 | 15939 / 19059 |
| Middle loss | 80 | 0.486 | 0.393 / 823.682 | 87.58 | 0.42 / 0.20 / 0.27 / 0.44 | 14391 / 17003 |
| Encrypted involving HDTN | 35 | 70.642 | 0.265 / 0.607 | 94.08 | 7.89 / 29.59 / 29.12 / 12.11 | 21557 / 25051 |
| Custody involving HDTN | 35 | 7.748 | 0.280 / 0.711 | 93.48 | 4.40 / 2.90 / 2.42 / 6.09 | 21557 / 25323 |
| Access loss involving HDTN | 35 | 0.483 | 0.317 / 0.626 | 93.46 | 1.51 / 0.33 / 0.33 / 0.43 | 21557 / 25214 |
| Middle loss involving HDTN | 32 | 0.502 | 0.301 / 825.657 | 79.46 | 0.42 / 0.31 / 0.32 / 0.45 | 20262 / 24373 |

1. **CPU.** The CSV gives percent of one core and microseconds per bundle for
   each process group. Outage time includes idle waiting.
2. **Latency.** Adjacent samples span submission through the two relays back
   to the harness, before final publication. Nearest-rank p95 is the maximum
   of sixteen. Mid-flight loss can enter that sample. Full median recovery
   was 1,009.392 ms on access loss and 1,005.913 ms on middle loss.
3. **Bandwidth.** Throughput includes endpoint work and any interruption.
   Efficiency divides useful bytes by measured adjacent bytes per CLA. The CSV
   distinguishes IPv4, local LTP records, encapsulation frames, FIFO and archive
   bytes. Reverse custody-signal traffic is reported separately.
4. **Memory.** Summed per-role ready and sampled maximum proportional set sizes
   can miss short peaks. The CSV also includes RSS high-water values.
5. **Bottlenecks.** Continuous median file publication was 26.161 ms per burst.
   Median source and sink SQLite work was 14.357 and 7.049 ms. Contact recovery
   dominated interrupted wall time. The startup fix protects route availability.
6. **Security.** All 229 cases rejected damaged ciphertext and modified custody
   acceptance. All 7,328 offer comparisons and authenticated signals passed.
   The 157 restart phases checked saved ciphertext. Reopening the destination
   verified persistence. Common endpoints own keys and use a separate reverse
   UDP signal path. The intervening pair routes protected bundles. This verifies
   relay interoperability, without claiming native custody exchange by every
   relay. FIPS mode was enabled and SELinux enforcing. Workers ran in
   `unconfined_t`. This is not confined-domain or crypto-module certification.
7. **Deployment.** Four-role totals reached 190 descriptors and 46 threads.
   Median Linux write charges for continuous custody were 479,232 bytes at
   source and 307,200 at destination. Spacecraft and rovers can limit startup
   state through configured outduct count. Budget for WAL, queued records and
   long outages separately. Ground, cloud and mission operations sites should
   verify concurrent link starts under local CPU and I/O quotas. Power, media
   endurance, radio propagation and flight hardware are unmeasured.

## Reproduction

Use the [private relay lab](alma-ion-cteb.md#reproduction) with integration base
`6dc577c` plus this change, Rust `a0a9977`, ION fork `235b80201` with BIBE enabled,
and the pinned C submodules. Use the [metered HDTN build](alma-cla-resources.md#reproduction)
with the two HDTN revisions below in separate disposable source trees. Apply
`meter_hdtn_local.py` once per tree. Use a fresh lab directory `T` containing
the compiled peers and security endpoint. Export the absolute paths `I`,
`ION_BSL`, `H_OLD`, `H_NEW` and the same library and Python paths as the relay lab.
Use `8656d924` for H_OLD and `5fce01b7` for H_NEW. Run from the integration root.
The probe modifies disposable ingress sources. Never deploy an instrumented binary.

```bash
set -euo pipefail
umask 077
export LAB_CUSTODY_WINDOW=4 LAB_PUBLISH=1 LAB_ION_DIRECT=1
unset LAB_LTP_REUSE LAB_TCPCL_SEGMENT
for stage in before after; do
    H=$H_OLD
    if [[ $stage == after ]]; then H=$H_NEW; fi
    export H HDTN_SOURCE_ROOT="$H"
    source_file=$H/module/ingress/src/receive.cpp
    cp "$source_file" "$T/$stage.cpp"
    python3 scripts/probe_hdtn_startup.py inject "$H"
    cmake --build "$H/build" --target hdtn-one-process -j2
    rc=0
    python3 -u demo/compare_relays.py --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
        --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer" --port 20500 \
        --out "$T/$stage" --secure-endpoint "$T/peers/target/release/examples/secure_relay" \
        --custody-window 4 --interrupt-link --select udp-HDTN-ION || rc=$?
    cp "$T/$stage.cpp" "$source_file"
    touch "$source_file"
    if [[ $stage == before ]]; then test "$rc" = 1; else test "$rc" = 0; fi
    python3 scripts/probe_hdtn_startup.py "$stage" "$T/$stage"
done
cmake --build "$H/build" --target hdtn-one-process hdtn-interop-tests -j2
if grep -aFq 'LAB forcing router' "$H/build/module/hdtn_one_process/hdtn-one-process"; then exit 1; fi
mkdir "$T/ut" "$T/final" "$T/export"
(cd "$T/ut" && "$H/build/tests/unit_tests/hdtn-interop-tests" --report_level=short)
ln -s "$T/peers" "$T/final/peers"
(
    export T=$T/final
    bash scripts/qualify_secure_relays.sh
    bash scripts/interrupt_relays.sh
    bash scripts/interrupt_ion_wrapped.sh
)
bash scripts/repeat_hdtn_startup.sh
python3 demo/report_hdtn_startup.py "$T/export" --collect "$T"
```

The example schedules campaigns sequentially to reduce host contention. Keep
the temporary keys, databases and node directories private. To regenerate the
published tables offline with Python and cbor2, run the following commands.

```bash
set -euo pipefail
work=$(mktemp -d)
cp docs/alma-hdtn-{startup,probe}.jsonl "$work/"
python3 demo/report_hdtn_startup.py "$work"
for file in alma-hdtn-{startup,map}.csv; do cmp "$work/$file" "docs/$file"; done
python3 demo/test_hdtn_startup.py
```
