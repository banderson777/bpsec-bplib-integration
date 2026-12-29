# Live 4K30 playback at a 5 Mbps station limit

[Lab user guide](user-guide.md) · [Agency hop counts and Firefox timing](lunar-firefox.md)

SPDX-License-Identifier: Apache-2.0

**Worst server gap fell from 367.2 ms in the matched baseline to 80.3 and 116.4 ms in the final runs.** Only two of the 5,394 final intervals exceeded 100 ms. The original 309 ms interruption did not recur in either run. Playback began at 2.50 s instead of 2.25 s. Average video chunk latency fell from 5.50 s to 1.55–1.60 s. Network goodput rose 22.6% to 5.05 Mbps.

Firefox still showed occasional pauses of up to 208 ms. Using bitmap transfer instead of canvas drawing reduced the number of visible updates, so the deployed version keeps canvas drawing. The monitor observed frame 900 on every final panel. These measurements do not guarantee uninterrupted display under host contention.

## Reproduce on the guest

1. Open [COSMOS](http://127.0.0.1:2900/) → **Live Video** → **Agency video** → **Configure & launch**, or open the [console](http://127.0.0.1:46882/) and [viewer](http://127.0.0.1:46882/video) separately.
2. **Import JSON** from `~/dtn-moc/Scenarios/Mixed-links-4K30.json` or use [the mixed configuration](lunar-interfaces.json) and set **Source duration** to 30 seconds. Keep **cFS flight** and leave **Playback target (ms)** blank. The three-agency button alone loads the faster reference network.
3. Launch, switch back immediately, and watch NASA, ESA and JAXA simultaneously. Inspect **Actual links and negotiated limits** and **Save evidence** after completion. Inspect `views` for frame counts, release intervals and delay. Each `arrival_ms` measures when an in-order frame becomes available after custody commit. Each `ready_ms` includes waiting for a decoder slot and JPEG preparation. `latency_ms` under each view ends at publication. All three start at the intended source frame timestamp.

The [earlier 309.4 ms result](lunar-flight.md) was the longest interval between server preview publications. It did not measure the Firefox display. The new signed-in monitor separately times updates to each panel's draw counter with the browser clock. This measures the application's canvas submissions, excluding physical monitor scanout. Each 1080p preview samples the latest image. The 4K30 source and decode rate do not imply 30 browser draws per second.

## Diagnosis

The same mixed mission on the previous commit reproduced the interruption. Each sender chose the highest visible station even when its receiver calendar was full and another station was idle. The network offered 5.50 Mbps of nonlocal application traffic during generation. Only part of this crossed the lunar downlink, which also carried protocol overhead. The Earth-facing links collectively needed about 34.15 receiver-seconds at 5 Mbps. One station alone cannot serve that load in 30 seconds. The fix uses existing overlapping contacts. There is no increase to any individual receiver, and no new station, band, codec, reduced video rate or synthetic frame.

The scheduler now compares the finish times of compatible visible stations, breaks ties by elevation and checks visibility through the reservation. It preserves return-path checks, queue bounds and oldest-first scheduling. The flight controller can reserve up to 72 ms ahead on the Earth leg to cover variable commit times. Other legs retain 24 ms. In the final runs 2,174 and 2,221 of the 5,264 downlink reservations began while another station already had the same band booked beyond that start time. Every reservation still charges both endpoint calendars. This is a simulated BP-layer bandwidth limit on **each** station. Simultaneous independent stations can exceed 5 Mbps in aggregate. A single shared 5 Mbps cap across the entire Earth was not tested.

Routing alone reduced completion time but left late frames. Synchronous cFE exchanges competed with VP9 decoding and Firefox on the four-vCPU VM. During the long-buffer diagnostic the rover held 508 records and even the first hop averaged 536 ms. The 5.25 s target still missed frames arriving as late as 6.76 s. Placing the controller and cFE processes together, leaving the other three CPUs for the decoders, brought the latest in-order arrival down to 2.21 s in the next trial. Browser polling also changed in that trial. The timing evidence supports contention in the dispatch path. It does not isolate context switches from every other source of host load.

## Operating choices

* Automatic playback uses 2,500 ms when the sum of the fixture bitrates, counted once per subscription, exceeds 90% of the slowest compatible Earth link's fastest band. Otherwise it uses 2,250 ms. The additional 250 ms for this workload covers short single-station peaks. Override with an integer `playout_ms` from 1,500 to 5,500. This field changes the source-to-preview target only. It never changes contact rates, security settings or retransmission timers.
* With at least four permitted CPUs, video flights use the last permitted CPU for the controller and flight workers. Decoder processes use the remaining CPUs. Set `AGENCY_AFFINITY=off` in the scenario service to disable placement. It does not reserve cores from other projects. Smaller machines use the OS scheduler. The controller, decoder subprocesses and Firefox consume resources beyond the 18 cFE processes.
* A dedicated FIFO publisher stages up to eight verified images per feed, waits on source timestamps and atomically replaces the preview. The small publisher threads share the controller CPU. The browser staggers requests and includes download and decode time in the 50 ms polling interval. Late or lost contacts can still drain any finite playback reserve.

## AlmaLinux 10.3 results

Each run used the [same mixed 18-node configuration](lunar-interfaces.json) with 30 seconds of traffic, nine C and nine Rust flight applications and three 3840×2160 VP9 feeds at 30 fps. All published **900 frames per feed**, with matching camera digests across trials and against the prior run. All delivered 5,894 of 5,894 records and drained 23,215 custody releases. The [trial evidence](lunar-playback.json) includes all seven metric categories.

| Build | Drain time, s | Mbps | Worst publication gap, ms | Publications over 100 ms apart | Worst panel gap, ms | Panel draws over 100 ms apart |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Previous commit | 40.029 | 4.121 | 367.2 | 137 | 355 | 187 |
| Station selection | 35.540 | 4.641 | 566.9 | 101 | 550 | 155 |
| Decoder queue and 45 ms preview polling | 35.763 | 4.612 | 382.5 | 103 | 377 | 137 |
| 5.25 s target and longer reservation | 35.834 | 4.603 | 405.6 | 55 | 388 | 76 |
| CPU placement and 60 ms polling | 32.721 | 5.041 | 67.6 | 0 | 161 | 33 |
| 2.50 s target and staggered 50 ms polling | 32.655 | 5.051 | 94.6 | 0 | 164 | 34 |
| Same settings, repeat | 32.671 | 5.049 | 101.5 | 1 | 214 | 33 |
| Timed writer placement and bitmap transfer | 32.665 | 5.050 | 94.2 | 0 | 209 | 182 |
| Bitmap repeat | 32.670 | 5.049 | 101.7 | 1 | 219 | 184 |
| Final, canvas drawing restored | 32.657 | 5.051 | 80.3 | 0 | 208 | 49 |
| Final repeat | 32.657 | 5.051 | 116.4 | 2 | 192 | 43 |

The deployed trials are named `canvas` and `verify` in the JSON. The intermediate `final` and `confirm` entries are the rejected bitmap trials. Each row builds on the preceding changes unless marked as a repeat or restoration. A long publication interval is measured between adjacent frames, including the nominal 33.3 ms frame period. Counts sum all three feeds. Goodput uses the actual nonlocal application bytes through network drain (20,617,825–20,618,368 bytes across these trials). Variable-length telemetry values change the byte count slightly. Startup of the cFE instances and time spent finishing any remaining playback after drain are excluded. The runs share the host with other projects and are paired engineering checks, not a statistical guarantee.

### Final playback by camera

| Trial and MOC | First frame, s | Publication interval, ms | Publication lag, ms | Panel draws | Draw interval, ms |
| --- | ---: | --- | --- | ---: | --- |
| canvas NASA | 2.501 | 6.7 / 33.3 / 80.3 | 2500.1 / 2504.4 / 2639.5 | 517 | 21.0 / 58.1 / 156.0 |
| canvas ESA | 2.5 | 0.4 / 33.3 / 79.5 | 2500.1 / 2500.6 / 2548.2 | 521 | 21.0 / 57.6 / 208.0 |
| canvas JAXA | 2.5 | 7.1 / 33.3 / 78.9 | 2500.1 / 2501.8 / 2596.5 | 519 | 18.0 / 57.7 / 189.0 |
| verify NASA | 2.501 | 1.0 / 33.3 / 112.6 | 2500.1 / 2500.7 / 2585.9 | 507 | 19.0 / 59.1 / 192.0 |
| verify ESA | 2.501 | 0.3 / 33.3 / 116.4 | 2500.1 / 2500.7 / 2588.8 | 507 | 21.0 / 59.1 / 138.0 |
| verify JAXA | 2.501 | 1.1 / 33.3 / 63.9 | 2500.1 / 2500.7 / 2553.7 | 507 | 18.0 / 59.2 / 152.0 |

### Resources and latency

Triples are minimum / mean / maximum. CPU and RSS sum the cFE processes sampled about every 400 ms. One core is 100%. Shared mappings can be counted multiple times. The CPU samples use process tick counters, so quantization and non-simultaneous reads can push short peak estimates above 100% even with single-core placement. Decoder CPU includes publication. Browser and COSMOS resource use is outside these process counters. Nonlocal generation-to-verified-receipt means are weighted by record count.

| Metric | Baseline | Final | Repeat |
| --- | ---: | ---: | ---: |
| cFE CPU, % | 5.0 / 32.5 / 111.3 | 0.0 / 38.4 / 112.0 | 2.5 / 37.7 / 91.7 |
| cFE RSS, MiB | 396.0 / 428.3 / 437.1 | 401.3 / 433.4 / 442.9 | 401.1 / 433.3 / 443.0 |
| Controller CPU, s | 5.49 | 4.56 | 4.49 |
| Video CPU, s | 44.5 | 45.7 | 45.1 |
| Sum of video process peaks, MiB | 305.0 | 316.1 | 316.5 |
| SQLite files incl. sidecars, bytes | 217,535,008 | 216,981,160 | 216,879,048 |
| Largest sampled held count | 1127 | 249 | 269 |
| Commit barrier, ms | 0.5 / 2.8 / 128.7 | 0.5 / 2.6 / 66.3 | 0.5 / 2.3 / 22.0 |
| Source lag, ms | 0.0 / 11.7 / 113.3 | 0.0 / 6.3 / 193.4 | 0.0 / 4.8 / 100.8 |
| Video chunk latency, ms | 5496 | 1548 | 1599 |
| Telemetry latency, ms | 2102 | 966 | 980 |
| Science latency, ms | 5294 | 1520 | 1564 |
| Guest one-minute load | 1.23 → 3.74 | 3.45 → 7.53 | 4.96 → 8.68 |
| Suit 1 → rover, ms | 3.9 / 36.8 / 153.9 | 3.8 / 18.5 / 200.8 | 3.6 / 16.7 / 162.5 |
| Rover → Moonbase, ms | 4.1 / 35.1 / 149.2 | 3.6 / 16.8 / 119.0 | 3.3 / 15.1 / 120.6 |
| Moonbase → orbiter 2, ms | 19.1 / 37.2 / 154.3 | 19.7 / 32.5 / 123.3 | 20.0 / 30.5 / 124.4 |
| Orbiter 2 → White Sands, ms | 1254.0 / 1295.6 / 1359.9 | 1251.8 / 1306.2 / 1368.3 | 1254.1 / 1311.6 / 1436.3 |
| White Sands → NASA, ms | 30.6 / 54.6 / 154.6 | 30.4 / 39.2 / 123.6 | 31.1 / 38.4 / 168.9 |

Adjacent latency starts at dispatch and ends with the native response before the next commit barrier. See the JSON for every directed leg.

### Bandwidth efficiency by transmitting CLA

Useful forwarded bytes as a percentage of serialized BP bytes, including reverse custody on its transmitting CLA. These are workload shares within each protocol, excluding link framing and lower-layer control.

| CLA | Baseline | Final | Repeat |
| --- | ---: | ---: | ---: |
| EPP | 94.455 | 94.455 | 94.455 |
| LTP/EPP | 93.677 | 93.583 | 93.582 |
| LTP/UDP | 93.746 | 93.679 | 93.695 |
| MTCP | 93.824 | 93.767 | 93.785 |
| SPP | 96.198 | 96.184 | 96.176 |
| STCP | 96.213 | 96.084 | 96.074 |
| TCPCLv4 | 93.76 | 93.76 | 93.76 |
| UDPCL | 88.694 | 88.989 | 88.992 |
| All | 93.852 | 93.852 | 93.851 |

## Integrity and deployment limits

The AlmaLinux host reported FIPS enabled and SELinux enforcing. All 18 cFE processes reached OPERATIONAL with the expected modules. The application domain remained `unconfined_t` inside the private namespaces. This does not establish confined execution or FIPS certification. The [mission security model](lunar-flight.md#security-and-deployment) still uses ephemeral pair keys, endpoint AES-256-GCM, authenticated custody and FULL-synchronized SQLite. No changes to the native security, custody or timer implementations were required. The runner checked delivery bytes, zero outstanding custody, disposition totals and SQLite integrity before accepting each sample.

For deployment, allow room beyond the database quota for sidecars, decoder queues, the 1080p previews and COSMOS. The eight-image queue bounds decode-ahead memory per feed. Its frames can still be late if the input rate exceeds available contacts for long enough. Browser and shared-host scheduling introduce additional jitter. Test the actual hardware and duty cycle before treating this configuration as a capacity estimate.

## Verification

Use the [staged environment](lunar-scenarios.md#reproduce-without-the-gui) and the same cameras and flight modules as the [original experiment](lunar-flight.md). The scenario service must reload the validator after an upgrade. The COSMOS tool loads the updated viewer from port 46882. No Houston flight service or plugin reinstall is needed for an existing 1.7.0 deployment.

Run the monitor once per trial with a fresh private temporary folder. Start the flight when the monitor prints **Agency ready**. Use **Save evidence** for the completed result. Pair each result, for example `trial.json`, with the corresponding `agency-wall.json` renamed to `trial-wall.json`. Keep raw browser traces local. The audit emits worker measurements without process IDs and panel interval summaries.

```bash
export T="$(mktemp -d)"
WALL_AGENCY=1 python3 -B crew/watch_wall.py
cp "$T/agency-wall.json" trial-wall.json
python3 -B crew/audit_agency.py trial.json > audited.json
```

Ubuntu WSL passed 78 tests and AlmaLinux passed 43 targeted tests. The service accepted an explicit 2,500 ms target and rejected both an out-of-range value and a cross-origin launch. The new regression tests cover receiver contention, elevation and occultation, return-path rejection, playback configuration and timestamped atomic publication.

New work is licensed under [Apache 2.0](../LICENSE). Existing software and fixtures retain their respective licenses.
