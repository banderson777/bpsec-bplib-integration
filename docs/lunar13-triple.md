# Three simultaneous 4K30 astronaut feeds across 13 lunar nodes

**Houston received and verified 16,200 frames per three-minute pass, with custody enabled and disabled.** Each of the three suits sent 5,400 frames at 3840×2160 and 30 fps. Each preview began within 2.41 seconds of release. The three views averaged 30.00 fps at publication in both matched runs. Houston published 1080p previews to the local files used by the COSMOS viewer. The experiment ran in isolation and did not measure browser playback.

**Use the shared profile on this guest.** With nominal targets of 2.4 and 1.6 Mbps per camera, aggregate goodput was 6.170 Mbps with custody and 7.524 Mbps without. Mean latency to preview was 2.302 and 2.256 seconds respectively. Both runs used the same six encodings and native modules. The controller selected the higher representation for 59 seconds with custody and 165 seconds without. This changes how much data the sources generate, so the difference in goodput cannot be assigned to custody overhead alone.

![Latency and longest preview interval in each second of the three completed runs](lunar13-triple.svg)

## What happened at the original rates

The standard 5.0 and 3.2 Mbps settings were designed for a single UHD stream. With all three suits sending UHD and custody enabled, feedback requested a downshift after 1.54 s. Rover depth peaked at 128 records. At the last sample, 20.46 s after release, the newest ready images were already 13.83–13.86 s old. A 4,096-entry contact switch output queue filled in `Switch.arrive`. The log identifies the enqueue operation but leaves the specific output unknown. This trial failed. It has no complete delivery, security or resource totals.

Without custody the standard trial delivered 9.504 Mbps, yet averaged just 28.5 fps per preview. The controller spent 177 of 180 seconds at its lowest setting. The mean preview delay reached 12.52 s, with 391 intervals over 100 ms. That result motivated the additional shared profile. It leaves resolution, cadence, timers, queue bounds and security checks unchanged. Visual quality at the lower bitrate was not scored.

## Where the time and resources went

**Two pauses occurred after decoding.** With custody, cameras 2 and 3 both paused at source time 53.667 s. Their publication intervals were 153.7 and 153.2 ms. The JPEGs became ready only 21.8 and 22.2 ms after their predecessors and more than 740 ms before their deadlines. This points to a delay in the Houston publisher or its scheduling. The trace cannot distinguish a late wakeup from a slow file write or rename. No media repeated. Without custody the longest publication interval was 77.6 ms across all three cameras.

**Ground forwarding caused separate bursts.** In both matched runs the later frame in every camera’s worst readiness gap traveled via Canberra. With custody, camera 1’s marker separation grew from 59 ms at orbiter output to 483 ms at station output. The preview buffer reduced that pair’s publication interval to 34 ms. Canberra p95 residence was 277 ms with custody and 129 ms without. The rover peaked at 81 and 26 outstanding records respectively. The custody pass saw 85 images ready after their original target. The other matched pass had none.

**Allow CPU for the receivers.** Across three minutes the receivers alone consumed about 1.6 CPU cores on average, alongside 0.53 or 0.37 cores for the 13 node processes. Their individual memory peaks sum to about 365 MiB in either run. HDTN peaked at 157 MiB without custody versus 72 MiB with custody, contributing to the higher node memory peak without custody. The four-vCPU AlmaLinux 10.3 guest ended the matched trials with one-minute load averages of 9.25 and 7.42. Each configuration ran once on a shared development host. Use repeated trials before sizing a deployment.

## Measurements

[Measurements](lunar13-triple.json) include per-node samples summarized as minimum, mean and maximum, link statistics, frame timing, decisions, module and fixture hashes, and the partial stress trial. The tables cover completed passes. On and off refer to BP custody. Every pass below used all three orbiters and all four ground stations.

| Cameras 1 / 2 / 3 | Shared · On | Shared · Off | Standard · Off |
|---|---:|---:|---:|
| Frames | 5400 / 5400 / 5400 | 5400 / 5400 / 5400 | 5400 / 5400 / 5400 |
| Output fps | 30.00 / 30.00 / 30.00 | 30.00 / 30.00 / 30.00 | 28.50 / 28.51 / 28.52 |
| Longest preview interval, ms | 90.3 / 153.7 / 153.2 | 76.5 / 77.6 / 63.1 | 255.0 / 296.5 / 251.8 |
| Intervals >100 ms | 0 / 1 / 1 | 0 / 0 / 0 | 143 / 118 / 130 |
| Peak ready interval, ms | 459.8 / 433.3 / 379.0 | 335.2 / 329.2 / 322.4 | 254.9 / 296.3 / 251.5 |
| Images ready after target | 27 / 28 / 30 | 0 / 0 / 0 | 5341 / 5342 / 5341 |
| Published >50 ms late | 1752 / 1578 / 1708 | 217 / 161 / 131 | 5380 / 5381 / 5380 |
| Min preview latency, s | 2.243 / 2.224 / 2.211 | 2.169 / 2.203 / 2.234 | 2.250 / 2.250 / 2.250 |
| Mean preview latency, s | 2.305 / 2.300 / 2.302 | 2.256 / 2.255 / 2.256 | 12.520 / 12.519 / 12.518 |
| p95 preview latency, s | 2.513 / 2.484 / 2.476 | 2.286 / 2.282 / 2.285 | 14.767 / 14.768 / 14.771 |
| Peak preview latency, s | 2.652 / 2.653 / 2.655 | 2.410 / 2.405 / 2.424 | 14.937 / 14.934 / 14.923 |
| Preview queue peak | 26 / 26 / 25 | 26 / 26 / 26 | 19 / 19 / 19 |
| Capture CPU seconds | 2.2 / 2.3 / 2.4 | 2.2 / 2.2 / 2.4 | 3.0 / 2.9 / 2.9 |
| Receiver CPU seconds | 99.2 / 92.6 / 95.3 | 100.3 / 93.2 / 95.2 | 108.2 / 102.2 / 103.3 |
| Receiver peak MiB | 123.1 / 119.8 / 122.7 | 124.0 / 119.0 / 122.3 | 115.3 / 114.5 / 116.8 |
| Fixed replay max gap, ms | 149.2 / 106.9 / 124.1 | 33.3 / 33.3 / 33.3 | 254.9 / 296.3 / 251.5 |

| Per camera, in suit order | Shared · On | Shared · Off | Standard · Off |
|---|---:|---:|---:|
| High target, seconds | 59 / 59 / 59 | 165 / 165 / 165 | 3 / 3 / 3 |
| Low target, seconds | 121 / 121 / 121 | 15 / 15 / 15 | 177 / 177 / 177 |
| Rate changes | 27 / 27 / 27 | 8 / 8 / 8 | 1 / 1 / 1 |
| Offered framed RTP, Mbps | 2.134 / 2.005 / 2.094 | 2.629 / 2.459 / 2.513 | 3.463 / 3.340 / 3.333 |
| First picture after release, s | 2.403 / 2.402 / 2.396 | 2.345 / 2.377 / 2.377 | 2.339 / 2.383 / 2.365 |
| Decoder p95 after marker, ms | 111.09 / 103.74 / 111.58 | 58.55 / 49.54 / 50.01 | 54.68 / 44.80 / 44.88 |
| JPEG prep p95, ms | 9.71 / 9.38 / 9.61 | 8.39 / 8.30 / 8.35 | 9.49 / 8.84 / 9.32 |
| Ready latency p95, ms | 1980.1 / 1971.8 / 1976.1 | 1681.3 / 1677.2 / 1673.5 | 14765.5 / 14767.2 / 14770.7 |
| Mean publisher wait, ms | 670.3 / 669.7 / 669.0 | 740.2 / 743.1 / 742.7 | 9.0 / 8.9 / 8.9 |
| Peak preview bytes | 237261 / 189718 / 274857 | 237261 / 184016 / 274857 | 232277 / 175294 / 264789 |
| Receiver CPU ms per frame | 18.36 / 17.14 / 17.64 | 18.57 / 17.26 / 17.62 | 20.03 / 18.92 / 19.12 |

| Network and deployment | Shared · On | Shared · Off | Standard · Off |
|---|---:|---:|---:|
| Delivered goodput, Mbps | 6.17 | 7.524 | 9.504 |
| Application / BP traffic, MB | 140.2 / 735.4 | 171.0 / 892.1 | 228.1 / 1189.4 |
| BP records including setup and EOF | 19884 | 24201 | 32120 |
| Reverse BP transmissions | 27450 | 0 | 0 |
| Repeated media on all links | 0 | 0 | 0 |
| Accepted by orbiters / repeats | 19884 / 0 | — | — |
| Delivery / drain, s | 181.828 / 182.948 | 181.833 / 182.137 | 191.963 / 192.369 |
| Rover mean / p95 residence, ms | 57.1 / 154.8 | 40.0 / 102.3 | 55.7 / 127.1 |
| Canberra mean / p95 residence, ms | 93.2 / 276.5 | 56.5 / 129.2 | 86.7 / 204.3 |
| Rover queue peak / peak in flight | 81 / 393 | 26 / 253 | 56 / 371 |
| Three receivers, CPU seconds | 286.98 | 288.63 | 313.58 |
| Sum of receiver peaks, MiB | 365.47 | 365.24 | 346.66 |
| Node CPU, weighted % | 53.29 | 36.69 | 45.1 |
| Node CPU min / mean / max % | 0.00 / 53.24 / 125.27 | 0.00 / 36.65 / 109.34 | 0.00 / 45.05 / 117.99 |
| Node RSS min / mean / max MiB | 270.59 / 342.61 / 371.96 | 270.14 / 374.55 / 436.83 | 270.22 / 327.23 / 333.70 |
| SQLite / pass footprint, MiB | 142.4 / 659.3 | 121.4 / 740.9 | 168.2 / 977.0 |
| Guest load at end, 1 / 5 / 15 min | 9.25 / 6.75 / 3.27 | 7.42 / 7.24 / 4.12 | 6.47 / 3.82 / 1.70 |
| Distinct keys / storage / pending | True / ok / 0 | True / ok / 0 | True / ok / 0 |

| Link means, ms · efficiency | Shared · On | Shared · Off | Standard · Off |
|---|---:|---:|---:|
| Suits → rover | 0.16–0.17 · 94.75% | 0.11–0.12 · 95.87% | 0.15–0.16 · 95.89% |
| Rover → Moonbase | 0.57 · 95.57% | 0.58 · 95.86% | 0.50 · 95.88% |
| Moonbase → orbiters | 1.42–1.43 · 95.56% | 1.33–1.34 · 95.86% | 1.35–1.36 · 95.88% |
| Orbiters → Earth | 1258.18–1261.79 · 95.34% | 1258.04–1261.77 · 95.86% | 1258.03–1261.83 · 95.88% |
| HDTN UDP → Houston | 8.26 · 95.33% | 8.24 · 95.63% | 8.21 · 95.66% |
| µD3TN MTCP → Houston | 59.25 · 95.56% | 59.25 · 95.87% | 59.30 · 95.88% |
| C TCPCL → Houston | 54.50 · 95.57% | 54.49 · 95.87% | 54.50 · 95.88% |
| Rust TCPCL → Houston | 95.59 · 95.57% | 95.53 · 95.86% | 95.50 · 95.88% |

| Largest readiness gap per camera | Shared · On | Shared · Off | Standard · Off |
|---|---:|---:|---:|
| Source second | 99.83 / 4.00 / 99.87 | 100.27 / 100.27 / 100.30 | 149.03 / 24.00 / 14.00 |
| Capture interval, ms | 31.50 / 33.47 / 33.40 | 33.39 / 32.97 / 34.40 | 33.13 / 34.36 / 33.48 |
| Suit interval, ms | 77.19 / 48.85 / 44.27 | 75.23 / 50.25 / 28.59 | 75.38 / 54.59 / 99.74 |
| Rover interval, ms | 82.36 / 119.80 / 31.55 | 75.89 / 47.48 / 23.39 | 92.62 / 232.97 / 149.89 |
| Moonbase interval, ms | 63.30 / 115.42 / 22.21 | 51.89 / 48.57 / 24.92 | 91.36 / 251.07 / 146.23 |
| Orbiter interval, ms | 58.84 / 113.21 / 29.95 | 52.48 / 45.07 / 25.14 | 85.11 / 253.12 / 145.11 |
| Station interval, ms | 482.73 / 344.73 / 440.08 | 479.78 / 473.43 / 443.79 | 90.60 / 249.10 / 137.78 |
| Houston queue interval, ms | 482.85 / 343.49 / 439.86 | 479.59 / 473.28 / 443.18 | 90.57 / 248.89 / 137.07 |
| RTP complete interval, ms | 473.46 / 437.04 / 449.68 | 342.19 / 327.85 / 329.22 | 282.04 / 303.10 / 272.29 |
| Decoded interval, ms | 458.17 / 433.48 / 382.70 | 335.79 / 330.33 / 320.48 | 254.87 / 298.57 / 266.78 |
| JPEG ready interval, ms | 459.83 / 433.32 / 379.04 | 335.20 / 329.20 / 322.39 | 254.88 / 296.28 / 251.48 |
| Published interval, ms | 33.90 / 34.07 / 33.61 | 33.62 / 33.66 / 34.63 | 254.99 / 296.50 / 251.82 |

## How to read the seven metrics

* **CPU.** 100% represents one vCPU. The weighted node figure divides accumulated process CPU time by elapsed observation time. The three receivers perform VP9 decoding, scaling, JPEG preparation and preview publication separately. The node total excludes them, the camera processes, adapters, simulator and browser. Node CPU and RSS ranges use samples taken throughout the pass, including acquisition and drain.
* **Adjacent latency.** Three independent C BPNode sources (1, 12, 13) send to Rust rover 2, C Moonbase 3, one of C orbiters 4–6, one of stations 7–10 and C Houston 11. Contact selection changes every four seconds on an accelerated orbital clock. Observed one-way latency runs from dispatch to the next simulated queue, including about 1.26 s of space propagation. Ranges span the means of active neighbors. Relay residence is separate. For each camera the last table tracks the pair of consecutive frames with the largest gap in JPEG readiness. The rows show the spacing between those frames at successive points, which can widen or narrow.
* **Bandwidth.** Goodput uses unique length-framed RTP bytes across all feeds divided by elapsed time to delivery. The link table divides useful bytes by forward and reverse BP bytes on each link group. The JSON includes per-link minimum, mean and maximum BP Mbps for complete seconds including idle time. Native roles use TCPCLv4. White Sands uses HDTN UDP, Germany uses µD3TN MTCP, Spain uses C TCPCL and Canberra uses Rust TCPCL. Station labels describe the local adapters. These figures exclude transport framing and physical link overhead.
* **Memory.** Summed resident memory may double-count shared pages. The receiver peak sum combines individual maxima, which can occur at different times. Each playout queue has 32 slots for records below 512 KiB, up to 16 MiB per feed, in addition to the decoder, pipeline and active frames. The UHD appsrc queue threshold is 2 MiB per feed.
* **Bottlenecks.** The frame clock runs at 90 kHz with 3,000 ticks between frames. Preview latency starts at submission of a pre-encoded frame and ends at publication in Houston. The original target is 2.25 s, with a 550 ms reserve and up to 400 ms deliberate stretch. A readiness miss measures the image becoming available after the target. A publication can also be late due to pacing. Fixed pacing is an offline replay assuming zero publisher cost.
* **Security.** Each suit uses a distinct ML-DSA-65 signed ML-KEM-768 setup and AES-256-GCM protection through Houston. The verifier reconciles each received VP9 frame with the selected encoding and checks the source, RTP timestamp, five-hop route, custody mode, durable queue drain and SQLite integrity. Custody off retains local persistence and transport acknowledgments. Lab custody replies lack separate signatures. The guest used FIPS mode with enforcing SELinux under `container_runtime_t`. The tests establish functional behavior on this guest and carry no cryptographic certification.
* **Deployment.** The fixture generator crops 960×540 views and scales them to 3840×2160. The first two use different offsets and crops of the same clip, looping every ten seconds. The third loops seven seconds of a second clip. Houston decodes full UHD and produces 1920×1080 JPEGs for COSMOS. Optical detail, live encoding cost, browser rendering, RF loss and prolonged outages were outside this test. Real deployment requires clock alignment, authenticated feedback and allowance for its return delay. Lab feedback uses local files. SQLite and total pass footprints include retained data from the test. Histories and receipts grow with duration.

## Verification

All 31 Ubuntu clock, controller and evidence tests and five AlmaLinux media adapter tests passed. The guest verifier rejected a deliberate substitution of camera 1 fixtures for camera 2 on frame zero. Across the three completed passes, 48,600 frames matched the selected VP9 bytes. Repeating the offline analysis produced identical JSON, and the transferred SHA-256 matched the guest.

## Rate control

`LUNAR_ALL_UHD=1` extends the selected UHD clock, validation and adaptive encoding to all suits. The existing single-UHD behavior remains the default. With all-view feedback enabled, any camera age at or above 1.85 s or rover depth of at least 56 records requests the lower representation. Recovery requires all ages below 1.75 s and depth at most 32 for two seconds. Each camera selects at one-second keyframes. Missing or stale feedback selects the lower rate. The high and low settings are encoder targets, so actual offered rates also reflect compression and framing. Both profiles keep FIFO rover admission, a 128-offer TCPCL window and custody retry settings of one second locally and six seconds across space.

## Reproduction

Start with a fresh, private copy of the [previous AlmaLinux test runtime](lunar13-fps.md) named `stage` with the release Rust module from `b9af18a` built with the two lab patches and `software,pq,tcpcl,handoff-batching`. Use this revision’s `demo/lunar/mission.py`, `crew` drivers and Python modules. Keep the existing native C build, RTP adapters and stations. Leave the installed COSMOS service alone. In the Ubuntu integration checkout, use the two existing Moon clips and FFmpeg with libvpx to generate the fixture directory.

```bash
set -eu
umask 077
mkdir clips
for i in 1 2 3; do
    low="$i-3200.ivf"
    if [ "$i" = 1 ]; then low=3200.ivf; fi
    bash demo/lunar/crew/encode_uhd.sh "clips/$i.ivf" 5000 30 "$i"
    bash demo/lunar/crew/encode_uhd.sh "clips/$low" 3200 30 "$i"
    for rate in 2400 1600; do
        bash demo/lunar/crew/encode_uhd.sh "clips/$i-$rate.ivf" "$rate" 30 "$i"
    done
done
(cd demo/lunar && python3 -B -m unittest crew.test_adaptive crew.test_fps crew.test_results)
```

Copy `clips` next to `stage` in the guest. Run each pass sequentially in a fresh directory. The first loop is optional and reproduces the higher rate stress tests. The reducer accepts a logged queue overflow as a failed trial only in that loop. Any other error stops the comparison. Retain the original fixtures and links through verification. The capture and receiver use the same monotonic clock.

```bash
set -eu
umask 077
cp clips/*.ivf stage/cameras/
export LUNAR_HEADROOM_MS=400 LUNAR_STRETCH_MS=400 LUNAR_QUEUE_LOW=32 LUNAR_QUEUE_HIGH=56 LUNAR_RECOVERY_S=2
export LUNAR_ADAPTIVE=1 LUNAR_PLAYOUT_MS=2250 LUNAR_UHD=1 LUNAR_RUST_PACE_MS=0 LUNAR_PREVIEW_HD=1 RTP_BATCH_MS=100
export LUNAR_ALL_VIEWS=1 LUNAR_RESERVE_MS=550 LUNAR_BUFFER_SLOTS=32 CREW_SECONDS=180
export LUNAR_ALL_UHD=1 LUNAR_UHD_FPS=30 LUNAR_FAIR_INBOX=1
export LUNAR_BITRATE_PROFILE=standard
for mode in on off; do
    n="triple_$mode"
    mkdir "$n"
    ct=1
    if [ "$mode" = off ]; then ct=0; fi
    if ! LUNAR_CUSTODY="$ct" bash stage/crew/pass.sh "$PWD/$n" >"$n.log" 2>&1; then
        grep -F 'asyncio.queues.QueueFull' "$n.log" || exit 1
    fi
done
export LUNAR_BITRATE_PROFILE=shared
for mode in on off; do
    n="shared_$mode"
    mkdir "$n"
    ct=1
    if [ "$mode" = off ]; then ct=0; fi
    LUNAR_CUSTODY="$ct" bash stage/crew/pass.sh "$PWD/$n" >"$n.log" 2>&1
done
PYTHONPATH=stage python3 -B -m crew.compare_triple >lunar13-triple.json
```

Store only reduced evidence in Git. Private pass directories contain keys and decrypted video. The new drivers and documentation use Apache-2.0. Third-party software and source media retain their own terms.
