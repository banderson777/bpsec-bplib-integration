# Lunar video at 20 and 30 fps across 13 nodes

**Camera 2’s longest publication interval fell from 143.1 to 90.9 ms in the matched 20 fps custody scenario.** After fair admission, its worst interval across all four configurations was 91.3 ms. All 46,800 frames arrived and the Houston publisher kept every interval below 100 ms. No media repeated. Eight UHD images missed their original readiness deadlines at 20 fps with custody. The two 30 fps passes had no late arrivals.

[Measurements](lunar13-fps.json) include eight three-minute runs. The first four (`before_fifo`) use the new camera logic and Rust `c2cff0b`. The last four (`runs`) add the FIFO option using Rust `b9af18a`. The tables show the final runs unless labeled otherwise. On and off refer to BP custody. The fps label applies to camera 1. The other two cameras stay at 20 fps. Each run used all three orbiters and four ground stations.

![Three-camera publication gaps in the four revised runs](lunar13-fps.svg)

## What the measurements support

**30 fps is feasible on this host.** The receiver decoded and published 5,400 UHD frames per 180 s pass as 1080p previews, using the 30 fps source cadence. Increasing the frame count by 50% raised UHD receiver CPU time by approximately 34%, to 102.8–105.1 CPU seconds. Maximum occupancy rose from 17 to 27 of 32 preview slots. Reserve CPU and memory for the separate receiver in addition to the node totals. The 30 fps setting increases temporal resolution under the same 3.2 and 5 Mbps nominal bitrate choices. Per-frame image quality was not measured.

**Continuity trades some latency for protection against bursts.** At 20 fps with custody, camera 2 averaged 2.275 s from source to preview and reached 2.415 s at p95. Its 556 publications more than 50 ms past target were paced deliberately or delayed during catch-up. Every one of its images was ready by the target. With the final arrival traces, idealized fixed pacing could have kept camera 2 at 50 ms intervals in all four passes. The admission change reduced the need for elastic pacing. Use the reserve where interruptions are costly and account for its latency during healthy delivery.

**The queue improved fairness under contention.** Mean suit 2 transfer confirmation time decreased in all four conditions. The largest peak among suits dropped from 1,331 to 711 ms across configurations. In the 20 fps custody comparison, suit 2’s individual peak rose from 331 to 711 ms and aggregate goodput fell 3.6%. The controller selected 23 fewer high-rate seconds. The two camera 3 suit-to-rover repeats in the first 20 fps custody pass did not recur. No orbital repeats occurred in either build. Each comparison combines load variation and adaptive traffic changes.

**Remaining bottlenecks.** In the final 30 fps custody case the two markers around the worst camera 2 arrival were spaced 71 ms apart leaving the orbiter and 511 ms apart leaving Canberra. Without custody at 30 fps the worst pair reached the Houston queue 41 ms apart but completed RTP reception 536 ms apart. Both interruptions were absorbed before publication. The first build’s 30 fps node RSS peaks included HDTN rising to 128–154 MiB versus about 52 MiB at 20 fps. This did not recur in the final 30 fps pair, so the earlier peak cannot be attributed to UHD decoding.

| Cameras 1 / 2 / 3 | 20 fps · On | 20 fps · Off | 30 fps · On | 30 fps · Off |
|---|---:|---:|---:|---:|
| Frames | 3600 / 3600 / 3600 | 3600 / 3600 / 3600 | 5400 / 3600 / 3600 | 5400 / 3600 / 3600 |
| Output fps | 20.02 / 20.00 / 20.00 | 20.00 / 20.00 / 20.00 | 30.00 / 20.00 / 20.00 | 30.00 / 20.00 / 20.00 |
| Longest preview interval, ms | 91.3 / 90.9 / 91.9 | 90.5 / 90.7 / 90.4 | 70.8 / 91.3 / 91.9 | 60.7 / 91.3 / 90.9 |
| Intervals >100 ms | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| Peak ready interval, ms | 438.3 / 426.7 / 382.5 | 260.6 / 426.5 / 301.0 | 349.0 / 412.2 / 519.2 | 558.9 / 535.4 / 590.1 |
| Images ready after target | 8 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| Published >50 ms late | 491 / 556 / 550 | 7 / 7 / 2 | 539 / 452 / 470 | 71 / 45 / 39 |
| Mean preview latency, s | 2.272 / 2.275 / 2.275 | 2.251 / 2.251 / 2.251 | 2.262 / 2.269 / 2.270 | 2.253 / 2.253 / 2.253 |
| p95 preview latency, s | 2.379 / 2.415 / 2.415 | 2.251 / 2.251 / 2.251 | 2.336 / 2.374 / 2.388 | 2.251 / 2.251 / 2.251 |
| Peak preview latency, s | 2.651 / 2.625 / 2.638 | 2.332 / 2.333 / 2.332 | 2.476 / 2.536 / 2.538 | 2.510 / 2.580 / 2.583 |
| Preview queue peak | 17 / 18 / 18 | 17 / 18 / 18 | 26 / 18 / 18 | 27 / 18 / 18 |
| Capture CPU seconds | 2.4 / 1.2 / 1.1 | 2.5 / 1.0 / 1.1 | 3.0 / 1.1 / 1.2 | 3.1 / 1.2 / 1.2 |
| Receiver CPU seconds | 76.5 / 7.6 / 7.4 | 78.6 / 7.4 / 7.3 | 102.8 / 7.6 / 7.4 | 105.1 / 7.7 / 7.4 |
| Receiver peak MiB | 121.7 / 44.6 / 44.6 | 116.7 / 44.8 / 44.8 | 125.2 / 44.5 / 44.5 | 125.4 / 44.6 / 44.6 |
| Fixed replay max gap, ms | 89.8 / 50.0 / 50.0 | 50.0 / 50.0 / 50.0 | 33.3 / 50.0 / 50.0 | 33.3 / 50.0 / 50.0 |
| Old pacing replay, camera 2 max ms | 85.0 | 85.0 | 85.0 | 85.0 |

| Admission comparison | 20 fps · On | 20 fps · Off | 30 fps · On | 30 fps · Off |
|---|---:|---:|---:|---:|
| Before FIFO · camera 2 max gap, ms | 91.3 | 91.2 | 99.3 | 349.4 |
| FIFO · camera 2 max gap, ms | 90.9 | 90.7 | 91.3 | 91.3 |
| Before FIFO · ACK peaks by suit, ms | 141.4 / 331.1 / 1031.4 | 276.7 / 733.5 / 330.6 | 173.1 / 533.5 / 631.9 | 236.1 / 1331.4 / 531.2 |
| FIFO · ACK peaks by suit, ms | 699.8 / 711.5 / 710.7 | 117.0 / 94.3 / 80.9 | 204.9 / 82.8 / 104.4 | 471.2 / 429.8 / 424.0 |
| Before FIFO · suit 2 mean ACK, ms | 7.19 | 7.59 | 13.91 | 14.14 |
| FIFO · suit 2 mean ACK, ms | 6.01 | 3.93 | 5.35 | 4.66 |
| Before FIFO · repeated media | 2 | 0 | 0 | 0 |
| FIFO · repeated media | 0 | 0 | 0 | 0 |
| Before FIFO · throughput, Mbps | 6.295 | 6.578 | 5.954 | 6.568 |
| FIFO · throughput, Mbps | 6.071 | 6.687 | 6.162 | 6.606 |
| Before FIFO · weighted CPU % | 48.28 | 29.87 | 46.48 | 29.51 |
| FIFO · weighted CPU % | 45.36 | 29.33 | 47.52 | 31.24 |
| Before FIFO · peak node MiB | 353.3 | 332.2 | 426.8 | 433.2 |
| FIFO · peak node MiB | 353.3 | 332.1 | 351.5 | 332.8 |

| UHD stream | 20 fps · On | 20 fps · Off | 30 fps · On | 30 fps · Off |
|---|---:|---:|---:|---:|
| 5 / 3.2 Mbps target, seconds | 117 / 63 | 180 / 0 | 131 / 49 | 176 / 4 |
| Rate changes | 26 | 0 | 22 | 2 |
| Other views alone above threshold, samples | 9 | 0 | 5 | 0 |
| Offered framed RTP, Mbps | 4.612 | 5.232 | 4.71 | 5.154 |
| First picture after release, s | 2.534 | 2.341 | 2.378 | 2.392 |
| Decoder mean / p95 ms | 10.57 / 16.35 | 10.10 / 15.33 | 10.97 / 21.92 | 10.01 / 17.88 |
| JPEG prep mean / p95 ms | 4.27 / 5.13 | 4.13 / 4.82 | 4.29 / 5.23 | 4.21 / 5.07 |
| Ready latency mean / p95 ms | 1562.8 / 1850.4 | 1475.3 / 1578.9 | 1532.3 / 1771.3 | 1463.3 / 1557.8 |
| Mean publisher wait, ms | 709.3 | 775.4 | 729.8 | 789.5 |
| Peak preview bytes | 232431 | 231647 | 232277 | 232277 |
| Receiver CPU ms per frame | 21.24 | 21.83 | 19.03 | 19.47 |

| Network and deployment | 20 fps · On | 20 fps · Off | 30 fps · On | 30 fps · Off |
|---|---:|---:|---:|---:|
| Delivered goodput, Mbps | 6.071 | 6.687 | 6.162 | 6.606 |
| Application / BP traffic, MB | 137.9 / 723.5 | 151.9 / 792.4 | 140.1 / 735.1 | 150.1 / 783.3 |
| BP records including setup and EOF | 19587 | 21511 | 19951 | 21330 |
| Reverse BP transmissions | 27001 | 0 | 27586 | 0 |
| Repeated media on all links | 0 | 0 | 0 | 0 |
| Accepted by orbiters / repeats | 19587 / 0 | — | 19951 / 0 | — |
| Delivery / drain, s | 181.771 / 182.890 | 181.720 / 181.723 | 181.938 / 182.956 | 181.821 / 181.924 |
| Rover mean / p95 residence, ms | 45.6 / 118.2 | 31.0 / 65.7 | 42.9 / 107.6 | 30.9 / 63.8 |
| Canberra mean / p95 residence, ms | 84.0 / 289.4 | 41.2 / 89.7 | 69.3 / 220.6 | 42.5 / 77.0 |
| Rover queue peak / peak in flight | 62 / 360 | 21 / 195 | 61 / 350 | 21 / 204 |
| Node CPU, weighted % | 45.36 | 29.33 | 47.52 | 31.24 |
| Node CPU min / mean / max % | 0.00 / 45.32 / 118.55 | 0.00 / 29.32 / 109.27 | 0.00 / 47.50 / 118.91 | 0.00 / 31.22 / 98.61 |
| Node RSS min / mean / max MiB | 270.20 / 339.90 / 353.28 | 270.66 / 322.27 / 332.11 | 270.27 / 339.59 / 351.47 | 270.92 / 321.86 / 332.79 |
| SQLite / pass footprint, MiB | 139.2 / 661.2 | 104.5 / 656.6 | 138.9 / 654.2 | 102.9 / 650.5 |
| Guest load at end, 1 / 5 / 15 min | 4.08 / 3.88 / 3.56 | 3.30 / 3.73 / 3.44 | 4.56 / 3.98 / 3.44 | 3.75 / 3.10 / 3.08 |
| Distinct keys / storage / pending | True / ok / 0 | True / ok / 0 | True / ok / 0 | True / ok / 0 |

| Link means, ms · efficiency | 20 fps · On | 20 fps · Off | 30 fps · On | 30 fps · Off |
|---|---:|---:|---:|---:|
| Suits → rover | 0.07–0.08 · 94.75% | 0.06–0.06 · 95.87% | 0.08–0.08 · 94.73% | 0.07–0.07 · 95.85% |
| Rover → Moonbase | 0.60 · 95.57% | 0.66 · 95.86% | 0.58 · 95.56% | 0.64 · 95.85% |
| Moonbase → orbiters | 1.32–1.33 · 95.55% | 1.20–1.20 · 95.86% | 1.32–1.34 · 95.54% | 1.22–1.23 · 95.85% |
| Orbiters → Earth | 1257.95–1261.71 · 95.34% | 1257.95–1261.72 · 95.86% | 1258.05–1261.70 · 95.32% | 1257.96–1261.69 · 95.85% |
| HDTN UDP → Houston | 8.15 · 95.33% | 8.19 · 95.63% | 8.16 · 95.32% | 8.19 · 95.62% |
| µD3TN MTCP → Houston | 59.19 · 95.54% | 59.20 · 95.86% | 59.21 · 95.53% | 59.20 · 95.85% |
| C TCPCL → Houston | 54.40 · 95.57% | 54.44 · 95.87% | 54.40 · 95.56% | 54.46 · 95.85% |
| Rust TCPCL → Houston | 95.51 · 95.56% | 95.45 · 95.86% | 95.42 · 95.55% | 95.45 · 95.85% |

| Camera 2 worst ready gap | 20 fps · On | 20 fps · Off | 30 fps · On | 30 fps · Off |
|---|---:|---:|---:|---:|
| Source second | 30.6 | 113.9 | 68.7 | 166.05 |
| Ground stations, earlier / later | 9 / 9 | 10 / 10 | 10 / 10 | 10 / 10 |
| Capture interval, ms | 49.21 | 50.05 | 50.47 | 49.88 |
| Suit interval, ms | 98.4 | 150.61 | 50.89 | 50.23 |
| Rover interval, ms | 95.96 | 185.59 | 34.95 | 46.13 |
| Moonbase interval, ms | 82.89 | 184.83 | 48.03 | 68.22 |
| Orbiter interval, ms | 64.83 | 184.57 | 71.2 | 72.02 |
| Station interval, ms | 69.93 | 417.84 | 511.48 | 40.46 |
| Houston queue interval, ms | 69.9 | 418.18 | 510.57 | 41.42 |
| RTP complete interval, ms | 426.6 | 428.34 | 412.76 | 535.95 |
| Decoded interval, ms | 426.55 | 426.45 | 412.15 | 535.36 |
| JPEG ready interval, ms | 426.7 | 426.47 | 412.21 | 535.38 |
| Published interval, ms | 50.29 | 41.23 | 50.26 | 50.28 |

## What caused camera 2 to pause

The [prior experiment](lunar13-stalls.md) recorded a 143.1 ms publication interval on the second camera. Its worst gap between complete JPEGs was 962.1 ms. At the extremes, the RTP marker arrived 2,623 ms after capture, the decoded JPEG became ready after 2,626 ms, and the longest decode following a marker took 10 ms. Without pacing adjustments the maximum publication gap on those arrivals would have been about 426 ms. The archived summary contains separate maxima. It does not preserve the old marker pair, so it cannot establish which hop or exact transaction caused that particular interval.

Two control decisions left the smaller views exposed. Only suit 1 could report downstream age. A quiet rover and a healthy UHD stream could therefore permit higher traffic even when another feed was starved. Also, the old publisher began stretching below eight pending images. At 20 fps eight 85 ms intervals can add only 280 ms over normal spacing, even though the configured limit allows 400 ms. In a deterministic stress case combining a 962 ms delivery gap and a 376 ms readiness miss, the previous scheduler left a 146 ms interruption. The new one left 106 ms. This is a constructed test of the control rule. The live tests are measured separately.

In the first revised 20 fps custody pass, before FIFO, the worst camera 2 readiness gap occurred at source second 159. The two corresponding markers left suit 2 128 ms apart. Their separation grew to 596 ms at rover output, 604 ms at Houston's arrival queue and 803 ms just before decode. They both passed through orbiter 4 and station 9. This localizes most of the additional separation to the rover path and the Houston delivery path. Decoder and JPEG processing added less than 1 ms to this gap. Publications remained 50.25 ms apart. The last table follows the corresponding worst intervals from the final FIFO passes. Each column follows one pair of frames. The rows give inter-frame spacing at successive observation points.

## The second delay in the 30 fps test

The first four runs used the new camera controls with the earlier Rust rover. Both 20 Hz cases and 30 Hz with custody stayed under 100 ms on all three views. The fourth pass exposed a separate admission delay. At source second 83.2, camera 2's consecutive marker packets took paths through White Sands and Canberra. The 100.83 ms interval at suit output widened to 1,453.81 ms at rover output and 1,619 ms at Houston's queue. It was 1,577.35 ms at JPEG readiness. The frame arrived about 699 ms after its target. Even the full 400 ms deliberate stretch left a 349.43 ms publication gap. Fixed pacing would have left 749.3 ms. The earlier elastic rule would have left about 469.3 ms on these same arrivals.

**Rover contention.** Suit 2's maximum time to TCPCL confirmation was 1,331 ms while both other sources continued to advance. The next frames queued behind the outstanding transfer. Independent ingress threads and handoff retirement can all try to write the same SQLite inbox. SQLite writer waits alone give no cross-session ordering. Timing localizes the pause to that admission path, without identifying every SQLite lock holder or excluding VM scheduling delays. Raising the playback target would impose extra latency on all three cameras.

**Native change.** The Rust rover can now reuse the FIFO writer queue already used for protected packet transport. Keyless TCPCL transit workers take a turn before reading the validation clock and admitting a complete frame. Handoff retirement joins that same queue only after the outbox copy commits. No turn waits for a socket. No transfer gets early acknowledgment. The queue stores thread identities, bounds waiting and removes timed-out contenders. Processing remains concurrent across connections outside that critical section. `LUNAR_FAIR_INBOX=1` sets `RUST_BPNODE_TCPCL_FAIR_INBOX=1` on the rover alone. The default is off. The algorithm adds no frame copies.

**Comparison limits.** Each build ran once per combination, sequentially, on a shared host. No capacity limit or intentional outage was added. Rates, queue lengths and host load varied. The original 143 ms incident, the stress test, the four runs before FIFO and the final four runs are different observations. In particular, an 85 ms old-pacing replay on a run that remained healthy means earlier slowing can cost smoothness. Treat the repeated live tests as deployment evidence under the observed load.

## Scheduling and clock changes

* With `LUNAR_ALL_VIEWS=1` each camera publishes its last complete source timestamp at about 10 Hz. The controller takes the maximum pressure when sampling approximately every half second. A stale view can request a lower UHD rate independently of rover depth. A 1.85 s age or 56 outstanding rover records requests 3.2 Mbps. Recovery to 5 Mbps needs all ages below 1.75 s and depth at most 32 for two seconds. Only one-second VP9 keyframes switch representations. The two smaller feeds retain their original bitstreams.
* `LUNAR_RESERVE_MS=550` selects a time-based low-water mark of 11 images at 20 fps or 17 at 30 fps. If fewer remain and no frame has arrived for 100 ms, pace at 1.8 times the frame period. Below 350 ms of media the same protection applies even to a fresh stream. The maximum requested intervals are 90 and 60 ms respectively. Coast at the nominal period until 13 or 20 images are queued, then recover toward the source clock at up to double speed. The 400 ms intentional stretch limit, 2,250 ms target, 32 slots, 512 KiB record bound and ordered delivery remain in force. Queue starvation or scheduler delays can exceed the requested interval. No images are discarded, synthesized or counted twice.
* `LUNAR_UHD_FPS=30` selects 30 Hz only for camera 1. The other streams stay at 20 Hz. Sender nanoseconds round up before conversion to RTP. Receiver nanoseconds round down from exact 90 kHz ticks. This avoids cumulative drift from repeatedly adding a rounded 33.333 ms. The receiver checks each RTP timestamp and the offline verifier depayloads every authenticated UHD packet to compare each VP9 frame byte-for-byte against the selected fixture. Legacy 20 fps paths remain available with the new options unset.

## Regression coverage

The release Rust cFS example with software crypto, PQ, TCPCL and handoff batching passed 75 tests on AlmaLinux with FIFO enabled. Two driver-only tests were ignored. The new test holds a FIFO turn while an incoming native transit worker waits, releases it and verifies that handoff retirement uses the same queue and drains correctly. Existing ordering tests check recursive refusal and timeout removal. On Ubuntu, the combined TCPCL, EPP and LTP example passed 92 tests with three ignored. Standalone TCPCL passed 75 with two ignored, EPP 26 with one ignored and LTP 20 with none ignored. The five guest media adapter tests and all 28 Python controller, clock and evidence tests passed. The transferred report matched the guest SHA-256. The complete first set of frame measurements, timing traces, modules and link results matched a second offline reduction.

## How to interpret the seven metrics

* **CPU.** 100% equals one vCPU. Node totals cover 13 simulated node processes. Weighted CPU divides accumulated CPU time by elapsed observation time. Separate receiver totals cover decoding, JPEG production and publication. Simulator, adapters and browser costs are outside node totals.
* **Adjacent latency.** The link table gives observed mean one-way times from dispatch into the simulator to the next queue, with ranges across active neighbors. The five-stage joins use source and BP creation identity, taking first observations and retaining repeat counts. Marker records use the lab's one-based media sequence and zero-based segment convention. The audit checks the source, RTP clock, number of markers, complete routes and observation order at the endpoints.
* **Bandwidth.** Goodput divides unique length-framed RTP bytes by time to delivery. Efficiency divides useful bytes by BP bytes including reverse traffic on the reported links. This excludes underlying transport headers. The station rows identify the local station CLA. They include the modeled ground path. Different decisions at the same nominal targets produce different offered byte counts. The tests measure adaptive streaming under the supplied load.
* **Memory.** RSS sums may count shared pages repeatedly. Preview queues are bounded separately for each camera, with up to 16 MiB of JPEG records per queue plus active images, pipeline memory and metadata. Offline timing histories and retained receipts scale with duration.
* **Bottlenecks.** A gap is the interval between successive publications. A late arrival means a JPEG missed its original scheduled readiness deadline. Pacing can delay publication deliberately. Replays hold observed readiness times fixed and assume zero publication overhead. Old pacing replay uses the 20 fps rule and approximates EOS at the last ready image. Differences between runs include host contention, contact timing, adaptive decisions and encoding.
* **Security.** Separate ML-DSA-65 signed setups and ML-KEM-768 exchanges, AES-256-GCM endpoint encryption, record and sequence verification, three distinct camera digests, durable queue drain and SQLite checks remain active. Disabling BP custody retains transport acknowledgments and local persistence. Loopback custody replies have no separate signature. The four-vCPU AlmaLinux 10.3 lab used FIPS mode and enforcing SELinux under `container_runtime_t`. This does not certify any algorithm or flight deployment.
* **Deployment.** Three C sources share the Rust rover, C Moonbase, three C orbiters, four mixed ground stations and C Houston. The accelerated four-second handovers include about 1.26 s space propagation. A shared monotonic clock and private feedback files are lab conveniences. A deployed system would need authenticated telemetry, clock alignment and allowance for feedback propagation. The source is a looping ten-second VP9 encoding of a 960×540 crop upscaled to 3840×2160. Houston decodes UHD and publishes a 1920×1080 preview for camera 1. Cameras 2 and 3 are 512×384. Live encoding, browser paints, RF loss and prolonged outages are outside this experiment.

## Reproduction

Use the private AlmaLinux `steady` build from the [prior experiment](lunar13-stalls.md) with Rust `c2cff0b` and `b9af18a` in separate exports, the two lab patches and `software,pq,tcpcl,handoff-batching`. The native C binaries and the four station implementations are unchanged. Stage a fresh copy called `stage` with this revision’s `mission.py`, Python modules, crew driver and the original second and third camera files. Use the `c2cff0b` module in `stage`. Preserve the revised Rust module at `fifo/rust_bpnode_app.so` in the parent directory. These are applied to both Rust roles, with FIFO turned on only for node 2. Leave the installed COSMOS service alone. Encode the UHD fixtures in the Ubuntu integration checkout with the existing 30 fps source. The default remains 20 fps.

```bash
set -eu
umask 077
for hz in 20 30; do
    mkdir "clip$hz"
    bash demo/lunar/crew/encode_uhd.sh "clip$hz/1.ivf" 5000 "$hz"
    bash demo/lunar/crew/encode_uhd.sh "clip$hz/3200.ivf" 3200 "$hz"
done
(cd demo/lunar && python3 -B -m unittest crew.test_adaptive crew.test_fps crew.test_results)
```

Copy both fixture directories to the private guest parent directory containing `stage`. Run the pairs sequentially. Keep each runtime intact until offline verification because the evidence uses their original fixture paths. The local and space custody retries stay at one and six seconds respectively, with the rolling TCPCL window at 128 offers. The default 32-slot queue is sufficient for the tested 550 ms reserve. Reserve values span 0–1,000 ms. Zero restores the earlier policy. Nonzero reserve needs enough slots for the refill threshold plus two. `LUNAR_STRETCH_MS=0` disables deliberate slowing.

```bash
set -eu
umask 077
export LUNAR_HEADROOM_MS=400 LUNAR_STRETCH_MS=400 LUNAR_QUEUE_LOW=32 LUNAR_QUEUE_HIGH=56 LUNAR_RECOVERY_S=2
export LUNAR_ADAPTIVE=1 LUNAR_PLAYOUT_MS=2250 LUNAR_UHD=1 LUNAR_RUST_PACE_MS=0 LUNAR_PREVIEW_HD=1 RTP_BATCH_MS=100
export LUNAR_ALL_VIEWS=1 LUNAR_RESERVE_MS=550 LUNAR_BUFFER_SLOTS=32 CREW_SECONDS=180
export LUNAR_FAIR_INBOX=0
for hz in 20 30; do
    export LUNAR_UHD_FPS="$hz"
    cp -a stage "run$hz"
    cp "clip$hz/"*.ivf "run$hz/cameras/"
    for mode in on off; do
        name="hz${hz}_$mode"
        mkdir "$name"
        custody=1
        if [ "$mode" = off ]; then custody=0; fi
        LUNAR_CUSTODY="$custody" bash "run$hz/crew/pass.sh" "$PWD/$name" >"$name.log" 2>&1
    done
done
export LUNAR_FAIR_INBOX=1
for hz in 30 20; do
    export LUNAR_UHD_FPS="$hz"
    cp -a "run$hz" "fair$hz"
    cp fifo/rust_bpnode_app.so "fair$hz/runtime/mission/target/"
    for mode in off on; do
        name="fair${hz}_$mode"
        mkdir "$name"
        custody=0
        if [ "$mode" = on ]; then custody=1; fi
        LUNAR_CUSTODY="$custody" bash "fair$hz/crew/pass.sh" "$PWD/$name" >"$name.log" 2>&1
    done
done
PYTHONPATH=stage python3 -B -m crew.compare_fps >lunar13-fps.json
```

Only retain the reduced report in the repository. Temporary test trees hold keys and clear media. The report includes per-node and per-link measurements, fixture and module hashes, frame and route diagnostics, security outcomes and controller history. Each case has one measured run per build on a shared guest. Use additional trials for capacity sizing. These test tools and documentation use Apache-2.0. Third-party software and media retain their own terms.
