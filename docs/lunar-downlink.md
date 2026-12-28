# Downlink traffic on the COSMOS lunar wall

The current service uses [native TCPCL and BPSec workers](lunar-secure.md). This page records the earlier Python simulator study. Set `LUNAR_NATIVE_AUX=0` after reading the service settings to repeat that study.

Open [Live Video](http://127.0.0.1:2900/tools/staticlivevideo/index.html) inside the AlmaLinux guest. Refresh with Ctrl+Shift+R and choose **Start simulation**. The [operator guide](lunar-wall.md) covers orbit display and viewer controls. Version 1.3.0 adds two lower-priority classes to the shared contact simulator.

| Color | What moves | How to inspect |
|---|---|---|
| Green | Video and key setup | Three 1080p previews and frame clocks |
| Amber | Reverse custody signals | Native custody checks and drain totals |
| Pink | Type 14 compressed reception reports | Compressed bundle reports → Delivered to Houston, or Observed at each hop |
| Yellow | CPU time, resident memory, threads and queued records | Node telemetry at Houston |
| Blue | Current scheduled connection | Connected and Released labels |

The colored lines represent arrivals during a sampling window. The same line can carry several bundles. Late packets from a released space contact remain in the counters and reports. The Houston counters cover the entire current pass. The browser can skip intermediate snapshots.

## What the comparison measures

Three independent encrypted 4K30 feeds crossed the normal 13 native node processes, with signed key setup and persistent custody. A second path inside the simulator creates actual CBOR-encoded BPv7 bundles, checks both block CRCs at each hop, and forwards the bytes through model queues using the same directed bandwidth budgets as the native traffic. Each report carries the type 14 record assembled at the observing node. Reports created at Houston stay local. Each of the other 12 nodes contributes telemetry about twice per second. Synthetic station EIDs 70 and 80 distinguish the two external adapters. Native security, delivery and custody checks only apply to the original video path.

The auxiliary bundles stay in the simulator process. They have CRC protection only and never enter the native BPNode, HDTN or µD3TN stores or their network endpoints. The simulation measures shared bandwidth, propagation, queueing, simulator CPU and changes in native video performance. It cannot measure the added native forwarding, storage, cryptography or custody work that a flight deployment of those classes would incur. The live origin checks and private simulation network remain in force. Use only test data.

Video, setup and custody immediately reserve link time. A lower-priority transmission starts only when that directed link is idle. A transmission already started can finish. Reporting and telemetry share a FIFO per node with 128 slots. Excess work is counted as dropped. The lower-priority worker checks service every 10 ms, with a 4,096-bundle in-flight limit. Inactive orbiters wait for a reserved contact. The model applies propagation delay on every hop. The finite test stops generating auxiliary traffic at video completion and records any backlog when native custody finishes. No pending auxiliary bundle is counted as delivered.

## Results

[Reduced measurements](lunar-downlink.json) cover two trials per condition on the shared four-vCPU AlmaLinux 10.3 guest, with FIPS mode on and SELinux enforcing. The same 20 Mbps directed link budget, one-second local and six-second space custody settings, 40 s source duration, adaptive encodings and native build applied throughout. Each run had 3,600 verified UHD frames. The comparison ran without a browser. The signed-in check was separate.

| Run order | Video goodput Mbps | Mean preview latency ms | Longest interval ms | Weighted node CPU % | Peak node RSS MiB | Simulator CPU s |
|---|---:|---:|---:|---:|---:|---:|
| Both 1 | 6.729 | 2282.8 | 65.7 | 50.63 | 335.07 | 8.197 |
| Video 1 | 7.107 | 2269.7 | 62.9 | 53.54 | 334.96 | 8.170 |
| Video 2 | 6.558 | 2274.6 | 62.5 | 51.06 | 334.90 | 7.725 |
| Both 2 | 6.495 | 2289.8 | 63.1 | 50.26 | 334.76 | 8.102 |

Mean preview latency rose about 14 ms and mean goodput fell 3.2% with the two extra classes. No preview interval exceeded 100 ms, no media repeated and no frame missed its readiness target. Native CPU averaged 50.45% with both classes and 52.30% for the video baseline, where 100% is one core. Simulator CPU increased by 0.20 seconds per run on average. Its per-node codec totals include encoding and verification and are separate from the native CPU statistics. The two traffic classes added about 277 kB across all hops per run, about 0.15% of native BP bytes. No native reservation encountered an already-serializing low-priority bundle in these trials. The measured difference includes guest contention and different adaptive decisions. The mixed runs spent 26 and 22 seconds per camera at the higher bitrate compared with 33 and 23 for video only. Two trials cannot establish a causal throughput penalty.

| Mixed traffic | Generated | Delivered | Queued | In flight | Dropped | Mean arrival s | p95 arrival s |
|---|---:|---:|---:|---:|---:|---:|---:|
| Reports 1 | 494 | 492 | 1 | 1 | 0 | 1.327 | 1.647 |
| Reports 2 | 493 | 490 | 1 | 2 | 0 | 1.338 | 1.653 |
| Telemetry 1 | 972 | 949 | 4 | 19 | 0 | 1.697 | 7.078 |
| Telemetry 2 | 972 | 949 | 4 | 19 | 0 | 1.707 | 7.212 |

The largest auxiliary backlog was 33 of 128 items at orbiter 2. A telemetry sample can be nearly 17.5 seconds old on arrival because an inactive relay must wait for a ground contact. Check sample age before interpreting a node reading. The JSON includes link latency and efficiency for the native streams, per-class serialized byte counts, per-node resource use, video latency distributions and counts at the end of each run.

## Live viewer verification

The separate [72-second signed-in Firefox check](lunar-orbit.json) measured a 6.01°/s rotation in slow mode, verified the 103-unit radius and 120° spacing, and followed seven scheduled pairs using every Earth station. It checked that the selected orbit and ground markers anchored the beam, that the old link was released, and that switching to model position restored the contact geometry. Both low-priority colors moved while all three feeds were visible. All 12 remote nodes appeared at Houston. The check switched between delivered and local type 14 records and verified the rover filter and CBOR download link. Disconnect cleared the beam.

The live pass verified 6,492 UHD publications and drained all native custody queues. At shutdown Houston had received 866 of 867 simulated reports and 1,699 of 1,704 telemetry bundles. The six remaining items were still queued at the cutoff. There were no queue overflow drops. These auxiliary queues are simulation state and do not persist across renewals. The 49 offline regression tests passed, including priority, overflow, corruption, contact hold and delivery checks. The deployed page matched the 1.3.0 package.

## Reproduce

Use an idle matching guest with the [4K30 wall installed](live-video.md). Start in a fresh private directory on the guest. The following loads the tested service preferences. It leaves the actual live service running independently. The reducer needs the same Python and GStreamer dependencies as the camera pipeline.

```bash
set -euo pipefail
umask 077
root="$HOME/dtn-moc/live-video13"
while read -r line; do export $line; done < <(sed -n 's/^Environment=//p' "$root/crew/lunar-video.service")
export CREW_SECONDS=40 LUNAR_LINK_MBPS=20 LUNAR_AUX_SLOTS=128
for n in both_1 off_1 off_2 both_2; do
    mkdir "$n"
    LUNAR_AUX=${n%_*} bash "$root/crew/pass.sh" "$PWD/$n" >"$n.log" 2>&1
done
PYTHONPATH="$root" python3 -B "$root/crew/compare_downlink.py" >lunar-downlink.json
```

Other single-pass settings for `LUNAR_AUX` are `report` or `telemetry`. Leave `LUNAR_TRACKER=1` and a positive link limit set for comparisons. Unsetting the limit restores the older unshaped experiment. The tests use the camera feed and monitor clock on this guest. Never publish pass directories, raw keys, clear media or credential files. The new code and guide use [Apache 2.0](../LICENSE).
