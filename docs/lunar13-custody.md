# Moonbase custody timing across orbital handovers

The [subsequent CPU and custody comparison](lunar13-comparison.md) covers rover rollover and the latest build.

**Zero Moonbase repeats across 45 handovers.** All three simulated camera feeds delivered
3,600 frames each. [Run data](lunar13-custody.json) include the 180-second pass, matched short
tests, missing-report recovery and a separate signed-in COSMOS session on AlmaLinux 10.3.
Open [Live Video](http://127.0.0.1:2900/tools/staticlivevideo/index.html) in the guest to view
the three streams. Select **Start simulation** in the [current viewer](lunar-wall.md).

| Three-minute result | Previous | Corrected |
|---|---:|---:|
| Original bundles | 12,545 | 12,545 |
| Moonbase transmissions | 12,995 | 12,545 |
| Extra Moonbase transmissions | 450 | 0 |
| Orbiter custody reports to Moonbase | 182 | 691 |
| Two-way BP bytes on this stage | 57,844,301 | 55,857,500 |
| Stage efficiency | 89.43% | 92.61% |
| Peak sampled Moonbase pending | 83 | 25 |
| Ground-to-Houston transmissions | 12,643 | 12,545 |
| Delivery / custody drain in seconds | 181.724 / 183.181 | 181.724 / 183.094 |
| Aggregate application Mbps | 2.277 | 2.277 |

The additional small reports saved **1,986,801 net BP bytes** on the Moonbase stage.
The payload digests match the earlier pass. Throughput stayed tied to the three paced sources.
The experiment did not measure maximum link speed.

## Diagnosis

The [original three-minute run](lunar13.md) sent 12,545 unique records and made 12,995 forward
transmissions from Moonbase. The original per-link counters identified 351 same-link media repeats.
A repeat through a different orbiter looks new to a per-link counter, and setup traffic is counted separately.
The original measurements did not include per-sequence timestamps. The new experiment reproduces
the timing failure and tests the correction with the original media. It cannot reconstruct the
individual causes of all 450 historical events.

The [lunar mission patch](../demo/lunar/lab.patch) assigned both orbiter contacts a 6,000 ms
retransmission interval. Only contact 1 carries traffic toward Earth. Contact 0 receives
Moonbase offers and returns consolidated custody signals (CCS). BPLib uses the inbound contact
to set an upper bound on CCS aggregation in BPLib_CT_AddToOpenCcs. It uses the smaller of
CSTimeTrigger (1,000 ms) and one quarter of the configured retry interval. Consequently
the original upper bound was 1,000 ms. Contiguous custody numbers compress into one run,
so a large group can stay below the encoded size trigger. Moonbase's own retry becomes
eligible at 1,000 ms. Processing and return travel leave no margin when the timer flushes a group.

For example, a preliminary wire trace saw the first offer at about 0.195 s and the first
CCS at 1.215 s covering sequence 1, numbers 0 through 72. The next report included numbers
0 and 1 again. The corrected profile uses the 1,000 ms local retry setting on contact 0
and keeps the 6,000 ms space retry on contact 1. The resulting local aggregation budget is
250 ms. The bundle retry deadline at Moonbase, durable admission and release checks,
security profile, sizes, link delays and contact schedule are unchanged.

## Controlled verification

All three 20-second tests used identical framed RTP bytes (5,740,835 bytes each, same SHA-256),
three suits, 1,404 original bundles and a common instrumented switch. Only bpnode.so differed
between the two compiled native installation trees. Each campaign used fresh cryptographic keys.

| Run | Reports | First acceptance ms, min / mean / max | At least 1 s | Repeats | Peak pending at base |
|---|---:|---:|---:|---:|---:|
| Original timers | 22 | 13.63 / 540.86 / 1,031.26 | 58 | 59 | 82 |
| Corrected | 77 | 2.88 / 158.23 / 306.44 | 0 | 0 | 27 |
| Corrected with first CCS dropped at orbiter 4 | 77 | 3.16 / 178.71 / 1,281.18 | 24 | 30 | 41 |

The original control repeated 48 offers to the same orbiter and 11 to another orbiter.
All 59 retries followed the previous offer by 1,001–1,026 ms. In 25 cases the switch
had already seen an acceptance when it saw the retry. A report still has to reach
Moonbase and change its durable state, and a retry may already be queued. Observation
at the switch does not imply that storage has released custody. More frequent reports
reduced two-way BP traffic on this stage from 6,503,980 to 6,213,042 bytes.

The fault run used the existing one-shot C drop hook. All 1,404 offers eventually
received positive reports and all stores drained. Repeat spacing ranged from 41.5 to
1,034.1 ms under loss. BPLib can explicitly request retransmission for gaps within
a consolidated signal. The trace counts all repeats and cannot assign individual
requests to that path. The fault run is excluded from normal performance figures.

## Three-minute rerun and seven deployment measurements

| Camera | RTP packets | First packet at Houston | First decoded picture | Frames decoded |
|---|---:|---:|---:|---:|
| Habitat | 16,461 | 1.461 s | 1.522 s | 3,600 |
| Sampling | 16,373 | 1.469 s | 1.534 s | 3,600 |
| Rover operations | 15,799 | 1.533 s | 1.549 s | 3,600 |

1. **CPU** — Summed utilization of the 13 node processes was 0 / 48.90 / 137.34% min / mean / max
   of one vCPU over 1,789 intervals, time-weighted 49.00% versus 39.02% previously.
   The short matched control and correction measured 42.85% and 43.22%. More reports add work.
   These single runs on a shared four-vCPU guest cannot isolate the CPU cost of the change.
   The highest time-weighted consumers were the rover (7.73%), Houston (6.49%) and Moonbase (5.45%).
2. **Adjacent latency** — The table shows ranges of mean switch scheduling-to-arrival times by link.
   All 12,545 first positive custody responses were observed before one second, taking
   2.72 / 155.52 / 324.79 ms min / mean / max from the first offer to the report at the switch.
   The report still has to return to Moonbase. Local TCPCL confirmations and modeled propagation
   are recorded separately in the evidence.
3. **Bandwidth** — Unique framed RTP totaled 51,729,561 bytes, divided by time to delivery
   for application throughput. Stage efficiency uses that byte count divided by forward plus
   reverse encoded BP bytes. It excludes lower-layer headers and local transfer confirmations.

| Forward stage | Mean arrival ms | Forward bundles | Two-way BP bytes | Efficiency |
|---|---:|---:|---:|---:|
| Three suits → rover | 0.092–0.112 | 12,546 | 56,637,083 | 91.34% |
| Rover → Moonbase | 0.662 | 12,545 | 55,842,913 | 92.63% |
| Moonbase → orbiters | 1.335–1.362 | 12,545 | 55,857,500 | 92.61% |
| Orbiters → Earth | 1,258.21–1,261.96 | 12,545 | 56,056,410 | 92.28% |
| Earth → Houston | 8.34–95.62 | 12,545 | 55,910,017 | 92.52% |

Native links use TCPCLv4. Houston legs through HDTN UDP and µD3TN MTCP measured 92.23%
and 92.62% BP efficiency, with Madrid C and Canberra Rust at 92.63% and 92.64%.
The external stations forward data only. Return reports bypass their data processes.
Full per-node and per-link min / mean / max arrays are in the JSON.

4. **Memory** — Aggregate RSS was 270.70 / 324.15 / 332.45 MiB min / mean / max.
   Shared pages may be counted more than once. These process metrics exclude the switch,
   adapters, camera processes, decoders, browser and COSMOS.
5. **Bottlenecks** — Space flight time continues to dominate first-picture latency.
   The switch observed one media repeat on the third suit's separate rover link,
   one unconfirmed local transfer, four rover and 35 Canberra socket closes.
   These counters do not identify the socket for the unconfirmed transfer. No duplicate
   reached Moonbase. Peak sampled pending at an orbiter was 209, versus 25 at Moonbase.
   Nothing in this correction disables retries, masks duplicates or extends a deadline.
6. **Security and durability** — FIPS flag 1, SELinux Enforcing, container_runtime_t for
   all nodes under the same account. No dedicated per-suit SELinux boundary was tested.
   The [experimental security profile](lunar13.md) retains separate signed ML-DSA-65
   and ML-KEM-768 setups, AES-256-GCM and HMAC-SHA-512 traffic keys, peer-checked
   loopback custody controls and endpoint authentication. Each store passed SQLite
   quick_check and all pending counts reached zero. Source records, digests, decoded
   counts, distinct keys and sessions passed. The full-run credentials passed C and Rust
   positive tests and 33 C plus 45 Rust rejection checks.
7. **Deployment** — Four-second scheduled slots used all three orbiters and all four
   stations, with accelerated handovers and distance-based flight delays. Peak modeled
   in-flight count was 201. SQLite and sidecars totaled 78,395,536 bytes at reporting.
   The private pass occupied 364,826,624 allocated bytes at exit. Allow room for overlapping
   passes at renewal. The one-minute load average ended at 2.97. No power or flash endurance
   measurements were made.

## Deployed COSMOS check

In a separate Firefox session, the signed-in Live Video tool drew the three feeds at
1.659, 1.710 and 1.612 s after source release. Timings use the guest clock offset and exclude
login and node startup. Switching focus to Astronaut 02 left all three live. Houston decoded
724, 724 and 725 frames. The browser favors freshness and skipped some intermediate pictures.
A Rust test build ran concurrently with this browser check. The installed channel sent 2,533
unique Moonbase offers with zero repeats and drained by 39.709 s. The JSON "cosmos" switch
controls the separate housekeeping probe. "browser_pass" records actual viewer verification.

## Reproduction and interpretation

Use the [13-node prerequisites and build procedure](lunar13.md). For the original control only,
use the lab.patch from integration commit ecc66f7 with the current mission and contact scripts.
Keep separate clean exports and staged runtimes. The original Rust aa7f850 crew binary, HDTN,
µD3TN, adapters and media were reused on the guest. The C build used the same native options
(--ltp --epp --spp) for both versions. Set OLD and FIXED to the absolute staged kit paths.
Use a private directory RUNS with enough room for the retained test outputs.

```bash
set -eu
umask 077
run_pass() {
    mkdir "$RUNS/$1"
    LUNAR_DROP_FIRST_ORBITAL_CCS="$4" CREW_SECONDS="$3" \
        bash "$2/crew/pass.sh" "$RUNS/$1" >"$RUNS/$1.log" 2>&1
}
run_pass control "$OLD" 20 0
run_pass corrected "$FIXED" 20 0
run_pass loss "$FIXED" 20 1
grep 'dropped one CCS' "$RUNS/loss/pass/node4.log"
run_pass full "$FIXED" 180 0
cat "$RUNS/full/pass/"{metrics,crew}.json
python3 demo/lunar/crew/test_results.py
```

The final command checks the published evidence offline. Run test_lunar.py and test_media.py
with the native test dependencies and adapters as in the [channel guide](live-video.md).
The switch observes custody extension block 13 at the Moonbase output and decodes the
CCS disposition map at the orbiter output. It follows sequence ID and number across
handovers, checks source and creation identity, skips excluded ranges and counts only
the first positive report per offer. The measurement is specific to the crew profile's
nonzero sequence IDs. The independent store checks remain the release criterion.
The optional loss flag is off by default and applies only to the first orbiter.

Private pass directories contain secret material and video. Retain only reviewed aggregates.
New code and documentation are under [Apache 2.0](../LICENSE). Footage and dependencies retain their terms.
