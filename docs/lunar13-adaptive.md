# Adaptive 4K lunar video and timestamp-based playback

**Houston delivered and published every frame in both three-minute passes.** All three feeds averaged 20 fps. With custody, pacing reduced the UHD gaps longer than 100 ms from 321 before buffering to 23 at publication. Without custody the count fell from 327 to 2. Mean time from submitting a pre-encoded frame to publishing its preview was 2.275 s and 2.251 s respectively.

**The tradeoff is extra viewing delay.** The buffer added about 548 ms with custody and 692 ms without it. Two custody stalls still exceeded half a second. Treat this setting as a candidate for steady monitoring. A time-critical operator may prefer a shorter delay and more jitter.

![Adaptive preview readiness, pending rover records and bitrate choices](lunar13-adaptive.svg)

## Full runs on AlmaLinux 10.3

[Measurements](lunar13-adaptive.json) include the pilot, both runs, link and node statistics and timing histories. The table starts with suit 1. The application and network rows include the two concurrent background cameras. The two settings are separate passes under varying host load.

| UHD feed | Custody on | Custody off |
|---|---:|---:|---:|
| Seconds at 5 / 3.2 Mbps | 101 / 79 | 174 / 6 |
| Rate changes | 32 | 4 |
| Framed RTP offered, Mbps | 4.454 | 5.172 |
| Frames delivered | 3600 | 3600 |
| First picture after release, s | 2.376 | 2.346 |
| Mean time to decoded 4K, s | 1.723 | 1.555 |
| Mean / p95 ready before pacing, s | 1.727 / 2.345 | 1.559 / 1.826 |
| Frames ready after target | 254 | 12 |
| Mean time to publication, s | 2.275 | 2.251 |
| Median, s | 2.250 | 2.250 |
| 95th percentile, s | 2.380 | 2.251 |
| Maximum, s | 3.367 | 2.503 |
| First / last 10 s mean, s | 2.251 / 2.250 | 2.250 / 2.250 |
| Published over 50 ms late | 231 | 13 |
| Peak queued JPEGs | 17 | 17 |
| Mean buffer to publication, ms | 547.87 | 691.56 |
| Unpaced gaps over 100 / 250 / 500 ms | 321 / 27 / 2 | 327 / 17 / 1 |
| Published frames/s | 20.0 | 20.0 |
| Intervals over 100 / 250 / 500 ms | 23 / 6 / 2 | 2 / 0 / 0 |
| Longest publication gap, ms | 645.3 | 220.9 |
| Decode after final RTP packet, mean ms | 12.02 | 10.78 |
| JPEG creation, mean ms | 4.28 | 4.15 |
| Largest preview record, bytes | 232431 | 231647 |

| All three feeds | Custody on | Custody off |
|---|---:|---:|---:|
| Application goodput, Mbps | 5.912 | 6.625 |
| Unique bytes | 134,380,930 | 150,545,711 |
| Original records including setup and EOF | 19101 | 21334 |
| Reverse BP transmissions | 26361 | 0 |
| Total BP traffic, MB | 704.816 | 785.381 |
| Peak pending at rover | 128 | 68 |
| Peak in flight | 340 | 230 |
| Last delivery / first drain, s | 181.853 / 183.042 | 181.798 / 182.224 |
| Node CPU, weighted % | 46.32 | 30.48 |
| Node CPU, min / mean / max % | 0.00 / 46.34 / 119.26 | 0.00 / 30.48 / 138.37 |
| Node RSS, min / mean / max MiB | 270.53 / 339.16 / 351.20 | 270.21 / 321.64 / 331.04 |
| UHD receiver CPU seconds | 76.43 | 78.17 |
| Peak UHD receiver RSS, MiB | 119.94 | 119.89 |
| SQLite files / workspace, MiB | 138.5 / 627.3 | 105.8 / 656.0 |
| VM load average at end, 1 / 5 / 15 min | 8.37 / 3.50 / 1.54 | 3.37 / 3.62 / 1.98 |

| Link means in ms · efficiency | Custody on | Custody off |
|---|---:|---:|---:|
| Suits → rover | 0.090–0.097 · 94.74% | 0.074–0.080 · 95.86% |
| Rover → Moonbase | 0.613 · 95.56% | 0.665 · 95.85% |
| Moonbase → orbiters | 1.334–1.373 · 95.54% | 1.220–1.242 · 95.85% |
| Orbiters → ground | 1258.152–1262.099 · 95.33% | 1258.197–1262.092 · 95.85% |
| Ground → Houston | 8.354–95.797 · 95.49% | 8.359–95.654 · 95.79% |

## What improved and what remains

**With custody**, 92.9% of UHD frames were ready by the 2.25-second target. The [fixed 5 Mbps run](lunar13-uhd.md) previously had 958 frames miss that deadline versus 254 here. The earlier timestamps included the final file replacement, and these readiness timestamps precede that write. The adaptive pass also reduced peak rover backlog from 197 to 128. The fixed 3.2 Mbps trial had only 16 misses at this deadline. Adaptive selection retains more high-rate footage when the queue permits it.

The longest custody publication gap grew from 574 ms in the earlier fixed-rate run to 645 ms here. All 23 publication gaps over 100 ms occurred after the first 100 seconds. During seconds 110–119, 93 of 200 frames missed the target, even though the camera spent eight seconds at the lower rate. These delays built up before decoding finished. Decode after the last packet and JPEG creation took about 16 ms combined on average. Reducing the bitrate cannot immediately clear old work. The final one-minute load was 8.37 on four vCPUs, compared with 3.37 without custody. Queue depth alone cannot distinguish a local processing stall from a downstream delay.

**Without custody**, 99.7% of frames were ready on time. The controller kept the higher rate for 96.7% of the run. The 12 late frames were a small regression from zero in the previous fixed-rate pass without custody. The longest gap fell from 505 to 221 ms. The application goodput difference between modes also reflects the camera choosing a lower bitrate more often when custody was enabled.

**Network and resource checks.** Both passes crossed 46 contact slots, including drain. No repeated media was observed on any measured link. All 19,101 custody offers to the orbiters were accepted. First positive reports averaged 158 ms and peaked at 346 ms. The HDTN and µD3TN ground bridges averaged 0.63 and 0.64 ms with custody and about 0.54 ms each without. Houston-leg BP efficiencies for those two bridges were 95.32% and 95.53% with custody and 95.63% and 95.86% without. The rover averaged 8.96% and 8.20% CPU, and Houston's node averaged 6.89% and 7.17%. Receiver peak RSS increased from roughly 110 MiB in the fixed-rate test to 120 MiB here.

**Next improvement.** Test queue age and downstream delay as additional feedback and require a longer recovery dwell before increasing the rate during overload. For high-priority monitoring, consider an explicit freshness limit on the display while retaining the complete verified recording. Measure actual browser presentation times before relying on these figures for operator displays.
## What the experiment measures

The 13 nodes ran concurrently on one shared four-vCPU AlmaLinux 10.3 VM. A C suit transmitted 3840×2160 VP9 at 20 fps over a five-hop path via the Rust rover, C Moonbase, one of three C orbiters, one of four ground stations and C Houston. Two other C suits continued at 512×384. The 960×960 source footage was cropped, upscaled and encoded in advance. Both ten-second UHD loops have the same frame timing and a keyframe each second. The experiment measures representation switching, transport and decoding. Live encoding cost and native 4K detail remain untested.

### Queue feedback and rate selection

* The existing storage monitor samples the rover’s outstanding SQLite records and report handoffs in its inbox and outbox roughly every half-second. The count can include multiple entries for one bundle. The monitor atomically publishes its decision inside the private pass directory.
* At 56 or more records the controller requests 3.2 Mbps. It returns to 5 Mbps after two seconds continuously at or below 32. The camera reads that preference once per second at matching keyframes. Missing or stale feedback over two seconds old selects the lower rate. The logged threshold crossing and actual switch can be up to one keyframe interval apart.
* A 20-second pilot used default thresholds of 24 and 48 with a three-second recovery dwell. It spent 6 seconds at the higher rate. I allowed faster recovery and slightly more queueing in the full tests to retain more detail. Both full runs used identical parameters. They could choose different video bytes, so differences in throughput reflect the offered load too.
* The rover signal is lab feedback through a shared directory. The experiment does not measure the cost of a returned telemetry message. A distributed implementation needs authenticated, freshness-checked telemetry and a way to map sender time to the receiver clock.

### Timing and bounds

Houston checks RTP sequence and camera identity, decodes at the source resolution and creates a 1080p JPEG preview for the UHD channel. **Ready** means the image exists in memory. **Published** means an atomic replacement has made the image available to COSMOS. A separate thread per camera schedules that replacement against the sender's monotonic start plus media presentation timestamp plus 2,250 ms. The timestamps are checked against the 90 kHz RTP stream and the 20 fps cadence. The private guest shares one clock. No browser, live camera, or installed COSMOS service was part of the timed path.

The publisher can catch up at up to twice normal speed, spacing late pictures at least 25 ms apart. It keeps the original deadlines. The default 32 queued records per camera, each under 512 KiB, allow less than 16 MiB of queued JPEG payload per feed, excluding the active writer, decoder and measurement arrays. Invalid timestamps, overflow, oversized previews and writer failures fail the pass. The separate UHD decoder input queue retains the 2 MiB threshold. The lab runs are finite and the diagnostic arrays grow with duration. Unset `LUNAR_ADAPTIVE` to use the fixed stream and unset `LUNAR_PLAYOUT_MS` for immediate publication.
## Interpreting the seven deployment measurements

* **CPU.** 100% is one vCPU. Weighted CPU uses process time over elapsed time. Min, mean and max use samples taken roughly every 100 ms. The totals cover the 13 node processes. Camera and receiver process CPU seconds are separate. The network simulator, RTP adapters, browser and COSMOS services are outside the node total.
* **Adjacent latency.** Link entries give the range of mean measured delays from simulated dispatch to arrival at the next queue. They exclude node processing. The modeled space leg takes about 1.26 seconds. The JSON also contains per-link delay distributions and confirmation measurements.
* **Bandwidth.** Goodput counts unique length-prefixed RTP bytes over time to final delivery. Offered rates use 180 seconds. Stage efficiency divides unique bytes by total BP traffic including reverse control bytes, excluding lower-layer headers. C and Rust use TCPCLv4, with HDTN UDP and µD3TN MTCP data bridges in the station paths.
* **Memory.** RSS includes shared pages counted by each process. The receiver process figure includes the decoder, JPEG conversion and bounded publisher. Adaptive mode loads both encoded fixtures at the source. Live hardware should budget for an encoder and actual decoder working sets.
* **Processing.** Rate selection, first availability and playout are separate. The table compares gaps between ready JPEG records with gaps between their atomic publications in the same run. A gap over 100 ms spans two nominal frame periods. A ready frame missed its target if preparation ended after the source timestamp plus 2.25 seconds. Percentiles use nearest rank.
* **Security.** The guest ran with FIPS mode enabled and SELinux enforcing. All node processes used `container_runtime_t` in the isolated lab. They share one account. Three independently keyed streams used the experimental signed ML-DSA-65 and ML-KEM-768 setup with endpoint AES-256-GCM. BPSec, key separation, camera identities, sequence continuity and original ADUs were checked. Every store checked by the harness passed SQLite quick_check and had zero final pending work. The profile has no FIPS certification claim. Loopback custody replies lack independent signatures.
* **Deployment.** The local retry interval remained one second and the orbiter Earth retry six seconds. The workload has four-second simulated contact slots and realistic propagation, with no injected loss. Disabling BP custody retains transport acknowledgments and persistent queues. HDTN and µD3TN are data bridges. The experiment did not test disconnect recovery. Workspace sizes include retained video and evidence. The shared host and one run per setting limit conclusions about repeatability.

## Verification

After the network runs, the reducer replayed the monitor samples, reconciled the camera decisions and independently depayloaded the UHD RTP stream from Houston. It checked the RTP timestamp of every packet and compared every encoded VP9 frame with the selected representation at that point in the loop. The two background streams retain identical hashes between modes. The telemetry includes raw per-link counts, CPU and RSS by node, switch times to one-second resolution, playback distributions and the pilot. No keys or video receipts are included.
## Reproduction

Use the same 13-node binaries as [the fixed-rate experiment](lunar13-uhd.md), staged in a fresh, private directory on the AlmaLinux guest. Include this checkout’s `mission.py`, `crew/pass.sh` and Python modules. Leave the live COSMOS runtime alone. Encode on the Ubuntu host with FFmpeg 4.4.2 from the integration root.

```bash
bash demo/lunar/crew/encode_uhd.sh 1.ivf 5000
bash demo/lunar/crew/encode_uhd.sh 3200.ivf 3200
```

Place the two IVF files in the private `stage/cameras` directory alongside the standard `2.ivf` and `3.ivf`. The guest needs Python 3.12 and GStreamer with VP9 and JPEG support. Keep each run in a separate directory. Run the following from the private parent directory.

```bash
set -eu
umask 077
export PYTHONPATH="$PWD/stage"
export LUNAR_UHD=1 LUNAR_PREVIEW_HD=1 LUNAR_ADAPTIVE=1
export LUNAR_RUST_PACE_MS=0 RTP_BATCH_MS=100
export LUNAR_PLAYOUT_MS=2250 LUNAR_BUFFER_SLOTS=32
run_adaptive() {
    mkdir "$1"
    LUNAR_CUSTODY="$2" CREW_SECONDS="$3" bash stage/crew/pass.sh "$PWD/$1" >"$1.log" 2>&1
}
python3 -B -m unittest crew.test_adaptive
export LUNAR_QUEUE_LOW=24 LUNAR_QUEUE_HIGH=48 LUNAR_RECOVERY_S=3
run_adaptive pilot 1 20
export LUNAR_QUEUE_LOW=32 LUNAR_QUEUE_HIGH=56 LUNAR_RECOVERY_S=2
run_adaptive with_ct 1 180
run_adaptive no_ct 0 180
python3 -B -m crew.compare_adaptive >lunar13-adaptive.json
```

The comparison script is specific to the three configurations above. For one run or a custom duration, use `python3 -B -m crew.uhd_results with_ct` from the same directory. Preserve the selected fixtures until verification completes. After copying the reduced measurements to `docs`, run `python3 -B demo/lunar/crew/test_results.py` in the source checkout. Keep the raw pass trees private. They contain temporary keys, plaintext receipts and database files. Source additions use Apache-2.0. The media and dependencies retain their existing licenses.
