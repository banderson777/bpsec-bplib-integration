# Direct custody forwarding through ION

26–27 December 2026 UTC · [Apache License 2.0](../LICENSE) for the integration
changes, tests and results. The fork retains ION's [Caltech license and notices](https://github.com/banderson777/ION-DTN/blob/235b8020127843b9fde48fe1ad9ce053dfcdafa4/license.txt).

**All 85 available directions passed direct encrypted custody**, including the
33 previously requiring encapsulation. All 85 recovered from access loss and a
source restart. All 80 IPv4 directions recovered from middle-link loss. The
opaque controls are reported separately. No failed direct transfer is replaced
with a successful wrapper result.

[240-cell map](alma-ion-map.csv) · [687 phase measurements](alma-ion-cteb.csv) ·
[229 raw runs](alma-ion-cteb.jsonl) · [Before and after controls](alma-ion-control.json) ·
[ION fix](https://github.com/banderson777/ION-DTN/commit/235b8020127843b9fde48fe1ad9ce053dfcdafa4)

## Why the block changed

The previous [delivery run](alma-delivery.md) used a policy under which only
the endpoints could accept these offers. A relay denies custody from
`ipn:10.0` while still routing the bundle. The expected next custodian is
the destination. Rewriting the offer would bind an acceptance to the wrong
custodian.

JPL's default branch is `integration`. Its [tested tip](https://github.com/nasa-jpl/ION-DTN/commit/ef327965ca13ebc971084650591fadcd9ac031f0)
was 66 commits beyond the old pin. With that unmodified tip, the first durable
UDP offer retained its sequence fields but changed admin EID. C → ION and
ION → ION returned `ipn:17.0`. ION → Rust returned `ipn:16.0`. On the two-ION
path, relay 17 even logged a refusal from 16. The endpoint rejected the changed
offer. Each source retained all four pending records and four protected retries.
Every destination had zero receipts and zero retries.

In `bpv7/library/ext/cteb/cteb.c`, `cteb_processOnAccept` had already made the
policy decision. The old `cteb_processOnDequeue` unconditionally substituted
the local admin EID even after refusal. The fix preserves the recorded block
on refusal and retransmission. It serializes the local EID and newly tracked
sequence together on successful intermediate acceptance. Local offers still
serialize on their first dequeue. Inconsistent stored block state fails closed.
No scratchpad layout, acceptance policy or cryptographic validator changed.

All three controls passed after the patch. The [standalone UDP regression](https://github.com/banderson777/ION-DTN/blob/235b8020127843b9fde48fe1ad9ce053dfcdafa4/tests/cbr-ct-orange-book/check_forwarded_cteb.py)
also exercised refusal followed by authorized acceptance on the same relay.
ION's native allowlist suite passed 6/6 checks. The multi-hop suite delivered
five bundles and drained source custody, passing 2/2.

## Coverage

C, R, H and I mean BPNode C, Rust CPU, HDTN and ION. Columns are ordered
TX → RX relay pairs. D includes encryption, direct custody and access restart.
D* covers the five local interfaces without an IPv4 middle-link outage.
A dash marks one of 155 missing adapter combinations in the lab. See the
CSV for which endpoint is missing. The 15 profile names follow the
[adapter definitions](alma-secure-relays.md).

| CLA | C→C | C→R | C→H | C→I | R→C | R→R | R→H | R→I | H→C | H→R | H→H | H→I | I→C | I→R | I→H | I→I |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| udp | D | D | D | D | D | D | D | D | D | D | D | D | D | D | D | D |
| stcp | D | D | D | D | D | D | D | D | D | D | D | D | D | D | D | D |
| v4 | D | D | D | – | D | D | D | – | D | D | D | – | – | – | – | – |
| tcp | – | – | – | – | – | – | – | – | – | – | D | D | – | – | D | D |
| ltp | D | D | D | D | D | D | D | D | D | D | D | D | D | D | D | D |
| tls | – | – | – | – | – | D | D | – | – | D | D | – | – | – | – | – |
| epp | D | D | – | D | D | D | – | D | – | – | – | – | D | D | – | D |
| ltpepp | D | D | – | – | D | D | – | – | – | – | – | – | – | – | – | – |
| ipc | – | – | – | – | – | – | – | – | – | – | D* | – | – | – | – | – |
| encap | – | – | – | – | – | – | – | – | – | – | D* | – | – | – | – | – |
| ltpencap | – | – | – | – | – | – | – | – | – | – | D* | – | – | – | – | – |
| dgr | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | D |
| spp | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | D* |
| file | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | D* |
| bibe | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | D |

## Metrics and interpretation

AlmaLinux 10.3, four virtual CPUs, 6,323,024 KiB RAM, XFS and isolated loopback
networks. The common application endpoints protect and open bundles. The named
pair forwards without endpoint keys. A separate UDP return path carries authenticated
custody signals. Direct success means transparent routing through the named CLAs.
Native ION custody acceptance is exercised separately. This run cannot establish
native bilateral custody negotiation between all four implementations.

Each phase sends sixteen 4,096-byte payloads. Durable phases use SQLite, a four-offer
window and synchronized destination files. The source's retry deadline is 1,000 ms.
C and Rust use their one-second LTP settings where applicable. ION and HDTN retain
their own transport and contact parameters. No retransmission timer was extended.
Medians use one observation per direction and scenario. Repeated warm-up phases
from other scenarios and wrapped controls are excluded.

| Direct scenario | Directions | Mbps | Adjacent p50 / p95 ms | Useful % | CPU % origin / TX / RX / destination | PSS ready / observed max KiB |
|---|---:|---:|---:|---:|---:|---:|
| Encrypted | 85 | 66.682 | 0.289 / 0.545 | 94.40 | 7.07 / 15.49 / 17.05 / 11.75 | 15839 / 18098 |
| With persistent custody | 85 | 9.348 | 0.326 / 0.523 | 93.77 | 5.54 / 1.84 / 1.61 / 7.31 | 15839 / 18274 |
| Access interruption | 85 | 0.485 | 0.366 / 0.806 | 93.75 | 1.51 / 0.25 / 0.30 / 0.42 | 15839 / 18389 |
| Middle-link interruption | 80 | 0.489 | 0.360 / 822.329 | 87.58 | 0.41 / 0.20 / 0.30 / 0.44 | 14915 / 18274 |

### ION directions only

| Scenario | Paths | Direct / wrapped Mbps | Direct / wrapped useful % | Direct / wrapped median link bytes |
|---|---:|---:|---:|---:|
| Persistent custody | 33 | 8.250 / 5.357 | 94.029 / 92.751 | 69698 / 70658 |
| Access interruption | 33 | 0.486 / 0.471 | 94.010 / 92.733 | 69712 / 70672 |
| Middle-link interruption | 31 | 0.485 / 0.465 | 88.216 / 87.063 | 74290 / 75274 |

Removing the wrapper reduced the median continuous link count by 960 bytes per
16 records. Execution order, storage and shared-host contention also affect the
rates. These single bursts support an interoperability conclusion. They cannot
isolate a sustained throughput improvement attributable to the patch.

1. **CPU.** Per-process-group CPU is percent of one core. The CSV includes
   microseconds per bundle and separates both endpoint processes, TX and RX.
   Direct ION custody medians were 5.07 / 6.08 / 6.22 / 6.60 percent in that order.
2. **Latency.** Adjacent timing spans loopback injection through the relay pair to
   receipt at the harness, before publication. p95 is the largest of 16 observations.
   Access retries start a new adjacent sample. In-flight loss can enter a middle-link
   sample. Full recovery medians were 1,011.08 ms for access and 1,006.30 ms for
   link loss. From reopening they were 385.20 and 383.82 ms.
3. **Bandwidth.** Throughput divides useful bits by phase wall time. Efficiency
   divides useful bytes by measured adjacent traffic. The CSV specifies the
   boundary per CLA, including IPv4, encapsulation frames, LTP records, FIFO and
   archive bytes. Reverse CCS traffic is separate.
4. **Memory.** Reported PSS totals sum the four ready or largest sampled readings.
   Brief peaks can be missed. The archive includes per-role RSS high water and
   process counts. Direct continuous ION paths had median 16,865 / 20,020 KiB PSS.
5. **Bottlenecks.** Across direct custody runs, median destination file publication
   took 24.75 ms per burst, versus 6.77 ms of destination SQLite work and 12.28 ms
   at origin. Interrupted throughput primarily reflects waiting for recovery.
6. **Security.** All 229 retained runs rejected damaged ciphertext and a modified
   custody signal. The harness required one complete matching decoded type-13
   block including its exact data bytes, flags and CRC, then the endpoint checked
   the offer, destination and payload. All 7,328 offer checks and authenticated
   custody signals passed. Publication precedes acceptance. Reopen checks compared
   persisted frames and files. All 157 restart phases verified saved ciphertext.
   Across 80 direct ION relay instances, 72 logged 32 refusals and eight logged
   33, including repeat processing. None logged an acceptance or a different
   predecessor. Wrapped instances saw zero inner offers. The CSV's
   `run_ion_refusals` is a run total repeated on its three rows. FIPS mode was
   enabled and SELinux enforcing. Workers ran in `unconfined_t`. No certification
   of a confined deployment or individual crypto module is implied.
7. **Deployment.** Continuous direct median origin and destination write charges
   were 479,232 and 307,200 bytes. Peak four-role totals reached 190 descriptors
   and 46 threads. Small satellites and rovers need headroom for the offer window,
   WAL and retry storage. Lunar nodes should size persistent queues for sustained
   outages. Ground stations, cloud and mission operations sites should measure
   concurrent links under realistic CPU and I/O quotas. Power, flash wear,
   RF propagation and long-delay operation were outside this loopback test.

## Attempts and exclusions

* The first patched build used upstream's default BIBE setting. Four BIBE runs
  timed out. The log reported missing `bibeadmin` and `bibeclo`. Upstream
  [made the deprecated adapter opt-in](https://github.com/nasa-jpl/ION-DTN/commit/a7776094d).
  We enabled it explicitly and repeated all 229 runs. No first-build performance
  sample enters this report. The focused UDP before/after controls used the original
  build configuration. An early standalone check stalled at shutdown with Python
  as namespace PID 1. The check passed on both builds with normal child reaping.
* The BIBE-enabled run passed 228/229 on the first attempt. In `middle-1-1`,
  UDP HDTN → ION never reached HDTN ingress readiness. Its log reported an
  out-of-bounds outduct index on link-up. No payload timing began for that case.
  The entire 17-case group was repeated with identical parameters and passed 17/17.
  The archive uses that whole repeat with the other eight successful groups.
  The initial HDTN startup failure remains a reliability observation. Its cause
  was not established. No retry was counted as a first-attempt success.

## Reproduction

The integration base was `4e7d280` with this change. Rust `a0a9977` and
HDTN `8656d924` were current on their public main branches. Use the
[private build environment](alma-cla-resources.md#reproduction) and
[file and peer build](alma-delivery.md#reproduction). Set absolute paths
for the metered HDTN build, stock C and Rust relay peers, compiled
`secure_relay` endpoint, BSL libraries, imported dependencies and a fresh
private XFS directory `T`. Use the current scripts, the fork pinned in
`scripts/build_ion.sh` and BSL `3e536c49`. The tested guest used that BSL
installation and clean Autotools builds with `--disable-man-pages --with-bsl`,
adding `--enable-bibe` for the complete matrix. Rebuild the native programs
after changing this flag. The optional profile is for the interoperability lab.

For the diagnostic only, prepare two additional prefixes `STOCK` and `FIXED`
from JPL `ef327965c` and fork `235b80201` respectively, both without BIBE.
Run from the integration checkout. The first control must exit 1 and the
collector must confirm the exact refusal state. The accepted matrix needs
no exception for any direction. In the lab the groups overlapped. Run
sequentially as below to reduce scheduling pressure.

```bash
set -euo pipefail
umask 077
lab=$T
export LAB_CUSTODY_WINDOW=4 LAB_PUBLISH=1 LAB_ION_DIRECT=1
unset LAB_LTP_REUSE LAB_TCPCL_SEGMENT
test -x "$I/bin/bibeadmin" && test -x "$I/bin/bibeclo" || exit 1
for stage in before check; do
    peer=$FIXED
    if [[ $stage == before ]]; then peer=$STOCK; fi
    rc=0
    python3 -u demo/compare_relays.py --ion-root "$peer" --ion-libs "$ION_BSL" \
        --hdtn-root "$H" --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer" \
        --port 20500 --out "$T/$stage" --custody-window 4 \
        --secure-endpoint "$T/peers/target/release/examples/secure_relay" \
        --select udp-C-ION udp-ION-Rust udp-ION-ION || rc=$?
    if [[ $stage == before ]]; then test "$rc" = 1; else test "$rc" = 0; fi
done
mkdir "$lab/final" "$lab/export"
ln -s "$lab/peers" "$lab/final/peers"
export T=$lab/final
bash scripts/qualify_secure_relays.sh
bash scripts/interrupt_relays.sh
bash scripts/interrupt_ion_wrapped.sh
export T=$lab
python3 demo/report_ion_cteb.py "$lab/export" --collect "$lab"
```

The collector requires the exact 229 case keys, diagnostics, refusal counts,
successful direct and opaque results, clocks and group sizes. Keep keys,
databases, plaintext and logs private. To check the published data offline
with Python and cbor2, use the following commands.

```bash
set -euo pipefail
work=$(mktemp -d)
cp docs/alma-ion-{control.json,cteb.jsonl} "$work/"
python3 demo/report_ion_cteb.py "$work"
for file in alma-ion-{cteb,map}.csv; do cmp "$work/$file" "docs/$file"; done
python3 demo/test_ion_cteb.py
python3 demo/test_secure_relays.py
python3 demo/test_custody_windows.py
python3 demo/test_delivery_metrics.py
```
