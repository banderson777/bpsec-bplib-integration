# Native lunar reporting and telemetry

The current service runs [TCPCLv4, BPSec and persistent custody](lunar-secure.md). This page describes the earlier private-channel experiment at commit `5e8f5d1`. Use that revision to reproduce the measurements below.

The live AlmaLinux wall now uses native C and Rust workers. In [Live Video](http://127.0.0.1:2900/tools/staticlivevideo/index.html) on the guest, choose **Start simulation**. Pink marks compressed reception reports. Yellow marks telemetry. Green shows video and setup, amber shows custody responses and blue shows the scheduled connection. Use **Delivered to Houston** to distinguish remote delivery from the local observer. The [wall guide](lunar-wall.md) explains the controls.

## Result

All four runs delivered every camera frame with persistent video custody. Houston verified 14,400 frames across three concurrent 3840 × 2160 VP9 streams at 30 fps, 1,200 frames per camera per pass. The service publishes 1080p previews. Each preview averaged 30.00 fps to two decimals. No publication interval exceeded 100 ms and no frame was ready late. All station paths were exercised.

| Run order | Auxiliary traffic | Video Mbps | High tier s per camera | Node CPU % | Mean / peak RSS MiB | Shared efficiency | Largest preview interval ms | SQLite bytes |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | Both | 6.306 | 19 | 51.95 | 366.35 / 373.59 | 95.044% | 63 | 64,727,624 |
| 2 | Off | 6.586 | 24 | 51.52 | 328.27 / 334.52 | 95.312% | 64 | 63,404,112 |
| 3 | Off | 6.470 | 22 | 53.92 | 328.65 / 335.01 | 95.314% | 65 | 60,864,440 |
| 4 | Both | 6.698 | 26 | 53.25 | 366.27 / 372.79 | 95.065% | 62 | 64,084,712 |

The mean aggregate video rate was 6.502 Mbps with both classes and 6.528 Mbps without them, a difference of about −0.4%. The mixed results bracketed the controls. The adaptive encoder selected different amounts of high-tier footage and the guest shared the development host. Two runs per condition cannot establish a causal speed change. The most consistent additional cost was about 38 MiB of summed node RSS.

[Reduced measurements](lunar-native.json) include each node, camera, directed link, contact, class and source. A pass sends 40 seconds of footage over four-second contact slots. The guest uses four vCPUs, a 20 Mbps budget per directed link, 128 low-priority FIFO slots per sender, one-second video custody timers and the shared adaptive profile. The controls retain the local observer and the same link shaping with no native auxiliary workers.

## What runs at each node

The 11 cFE hosts load a second library in the BPNode process. C implements record generation for the suits, Moonbase, orbiters, Spain and Houston. Rust implements the rover and Australia encoders. The two external stations run the C companion beside HDTN and µD3TN with separate reporting identities 70 and 80. This experiment does not add code to those two products or change the general BPNode flight build.

The switch supplies observed media identifiers at modeled arrival and process counters from Linux about twice per second. These are switch reception observations, not proof of application acceptance. Each native encoder sorts and deduplicates the three zero-time suit streams, emits a type 14 compressed reception record with alternating received and missing run lengths, or encodes node, elapsed ms, CPU ms, RSS bytes, threads and pending custody count (null when unavailable). Windows over 512 observations split into several reports. Houston keeps its own observations local. No report is requested on a report.

A common C worker builds BPv7 primary and payload blocks, authenticates the frame, owns a bounded memory FIFO, forwards accepted frames unchanged and confirms Houston delivery. Reports target ipn:50.0 and telemetry targets ipn:50.2. The Python switch keeps scheduling tickets, models propagation and transfers the bytes between private Unix sequenced-packet sockets. The native path shares the modeled serializers with video. It is a lab transport separate from the video TCPCLv4 sessions. It does not demonstrate native TCPCL interoperability for the auxiliary classes. Use the [previous simulator study](lunar-downlink.md) for the Python-only comparison.

Workers use a Linux nice increment of 10. Every 10 ms the switch can pull at most one frame per nonempty sender with an active route and idle serializer. Video, setup and custody reserve immediately. A low-priority frame already serializing can finish. Both low classes share FIFO order. Full queues drop new low traffic and increment the appropriate counter. Inactive orbiters retain their queues. The supervisor bounds in-flight auxiliary frames at 4,096 and fails the run on a broken worker channel. Synchronous local requests can still delay the event loop if a worker stalls.

## Delivery and limits

| Mixed pass | Class | Generated | Houston | Queued | In flight | Dropped | Mean / p95 / maximum seconds |
|---|---|---:|---:|---:|---:|---:|---|
| 1 | Reports | 487 | 485 | 1 | 1 | 0 | 1.312 / 1.591 / 16.982 |
| 1 | Telemetry | 972 | 947 | 5 | 20 | 0 | 1.707 / 7.060 / 16.998 |
| 2 | Reports | 487 | 485 | 1 | 1 | 0 | 1.321 / 1.682 / 16.947 |
| 2 | Telemetry | 972 | 947 | 5 | 20 | 0 | 1.732 / 7.290 / 17.416 |

Houston received telemetry from all twelve remote nodes and reports from all nine intermediate receivers in each mixed pass. At the finite video drain cutoff each pass had 27 undelivered low-priority frames. Auxiliary queues are volatile and do not have custody. Their remaining contents expire with the pass. Long waits for the next reserved orbiter contact dominate the tail. The highest backlog was 32 slots on orbiter 5. No reservation encountered a low-priority transmission still serializing.

## Seven deployment measurements

1. **CPU.** Node CPU sums process time divided by elapsed time, with 100% equal to one core. It includes external companions. Worker thread CPU totaled 332 and 330 ms per mixed pass, already included in node samples. The JSON field `codec_cpu_ms` includes native queue and authentication work. The separate switch used 8.28 and 8.44 CPU seconds. The three preview receivers together used 63.30 and 62.94 CPU seconds. Sampled aggregate CPU peaked at 119.32% across the four runs.
2. **Latency.** The table below groups the two mixed passes by path. Ranges cover the two-run means per active edge. The JSON keeps per-run minimum, mean and maximum observed delay and acknowledgment timing. Auxiliary hop times include scheduler polling. End-to-end preview means were 2.269–2.305 s with both classes, including the 2.25 s playout target.
3. **Bandwidth.** Mbps uses the three source streams combined, divided by elapsed release-to-delivery time at Houston. Shared efficiency divides unique useful hop bytes by all BP bytes in both directions plus charged auxiliary frames. The two mixed runs added 478,981 and 479,367 link bytes, about 0.27% of video-path BP traffic. Each auxiliary frame includes 20 metadata bytes and a 32-byte tag. TCP, IP, Ethernet and local socket headers are excluded. This is one modeled TCPCLv4 video route with a separate framed channel, not a line-rate measurement or a CLA sweep.
4. **Memory.** Node RSS is a sum and may count shared pages more than once. Mixed passes peaked below 374 MiB across all nodes. Preview receivers, switch and COSMOS require separate capacity. Review per-node RSS and task counts before setting small-platform limits.
5. **Bottlenecks.** Lunar propagation dominates video transit. Orbital availability dominates delayed telemetry. No repeated video media or orbital custody retransmissions were observed. Video custody drained about 1.1–1.5 s after delivery. Camera adaptation and guest load varied more than the mean goodput difference.
6. **Security.** AlmaLinux 10.3 reported FIPS mode 1 and SELinux Enforcing. Node processes ran in `container_runtime_t`. This does not establish dedicated BPNode SELinux confinement or cryptographic module certification. The existing signed post-quantum setup, independent encrypted video sessions, custody validation, storage checks and source frame verification passed. Auxiliary frame verification compares a canonical reconstruction including both CRC-16 values and an OpenSSL HMAC-SHA-256 under one random per-pass group key. This provides lab integrity only. It does not provide confidentiality, individual sender authentication, replay protection or a standard BPSec security block. Keep this channel inside the isolated lab.
7. **Deployment.** The one-minute guest load at the ends of passes ranged from 4.17 to 8.34. SQLite files totaled 60.86–64.73 MB per run. The tested C library, Rust library and station companion occupied 17,040, 5,374,120 and 17,744 file bytes. Small spacecraft and rovers can reduce slots or select one class. Size queues for outage duration and budget for native threads, OpenSSL and the scheduler. Moonbase and ground relays need additional custody storage. At the MOC or in the cloud budget separately for GStreamer decoding and previews. These are shared-VM observations, not flight sizing guarantees.

| Forward segment | Mixed video mean hop ms | Mixed shared efficiency |
|---|---:|---:|
| Suits → rover | 3.83–3.93 | 94.64–94.66% |
| Rover → Moonbase | 4.74 | 95.37% |
| Moonbase → orbiters | 6.20–6.43 | 95.26–95.33% |
| Orbiters → Earth | 1,263.75–1,266.72 | 94.44–95.22% |
| White Sands → Houston | 12.75 | 94.80% |
| Germany → Houston | 63.14 | 95.05% |
| Spain → Houston | 60.01 | 95.00% |
| Australia → Houston | 100.09 | 95.18% |

## Reproduce

Use the [installed three-camera runtime](live-video.md). The staging script builds both libraries and the station adapter with a C11 compiler, OpenSSL development headers and Rust 2021. The normal unit enables `LUNAR_NATIVE_AUX=1`. To repeat on an existing matching runtime without modifying the live service, run from the integration repository on the guest with Rust on PATH.

```bash
set -euo pipefail
umask 077
lab=$(mktemp -d /var/tmp/lunar-check.XXXXXXXX)
root="$lab/experiment"
cp -a "$HOME/dtn-moc/live-video13" "$root"
cp demo/lunar/{mission,contact,routing}.py "$root/"
cp demo/lunar/crew/{aux.c,aux.rs,build_aux.sh,native.py,tracker.py,downlink.py,compare_downlink.py,lunar-video.service,test_native.py} "$root/crew/"
bash "$root/crew/build_aux.sh" "$root"
cd "$lab"
while read -r line; do export $line; done < <(sed -n 's/^Environment=//p' "$root/crew/lunar-video.service")
export CREW_SECONDS=40 LUNAR_NATIVE_AUX=1
for n in both_1 off_1 off_2 both_2; do
    mkdir "$n"
    LUNAR_AUX=${n%_*} bash "$root/crew/pass.sh" "$PWD/$n" >"$n.log" 2>&1
done
PYTHONPATH="$root" python3 -B "$root/crew/compare_downlink.py" >lunar-native.json
```

Use `LUNAR_AUX=report`, `telemetry`, `both` or `off`. The reducer expects the four named runs, 20 Mbps, 40 seconds and both classes for mixed passes. The Python-only transport remains available with `LUNAR_NATIVE_AUX=0`. Keep run directories private and remove them after validating and exporting only the reduced results.

From `demo/lunar` on the development host, run the following with cbor2 and the mission prerequisites available.

```bash
PYTHONPATH=../../scripts:.. python3 -B -m unittest test_lunar test_rollover crew.test_tracker crew.test_downlink crew.test_adaptive crew.test_fps crew.test_results crew.test_native
```

All 53 local tests passed. The native tests cover both encoders, duplicate and missing numbers, full queues, mixed forwarding, bad initialization, malformed input, wrong keys, altered CRCs and modified tags. The initialization cleanup test was added after the timed passes. The live endpoint check used the local wall stream with a COSMOS origin and verified three JPEG channels, both receipt counters and twelve telemetry identities. The check did not exercise browser rendering. Source and documentation use [Apache 2.0](../LICENSE).
