# Recovering a lunar video pass after loss of contact

SPDX-License-Identifier: Apache-2.0

**Spain sent 1,662 extra media bundles toward Houston in the control. The same C routing profile sent zero extras in each of two individual reruns and in the live browser test.** The Rust routing profile had zero and one in two individual reruns. Aggregate useful BP efficiency across all hops improved from 87.58% to 94.62–94.64% in those four finite trials. No retransmission timer was lengthened. The three-relay hybrids also had zero repeated media hops.

Use [Live Video](lunar-wall.md) to watch this experiment. The [standalone console](lunar-scenarios.md) is a separate workload for configuring real native workers, agencies and destinations. The comparisons here use the existing encrypted flight profile.

## Why the copies appeared

The original burst occurred downstream of the blackout. Moonbase stored a backlog. After rise the orbital leg and ground stations could refill the downstream queue much faster than Houston completed transfers. The switch confirmed incoming TCPCL transfers while enough work was still waiting to exceed the one-second local custody deadline. The Spain-to-Houston transfer ACK peaked at **4.177 s**. A 15 ms serializer budget alone reduced Spain repeats to 415, but the peak remained 3.661 s. Work had moved into the receiver queue.

The switch now limits outstanding local data across stations sharing Houston and independently at Moonbase. It reserves one of 48 credits before dispatch and returns it on a matching TCPCL transfer ACK. Control traffic bypasses the limit. Rotation of a local session preserves its unconfirmed offer for replay. The switch neither discards retransmissions nor fabricates a custody signal. The local timer remains one second and the existing long-RTT space profile remains six seconds. The orbiter checks lunar-limb clearance through the serialization margin after a diagnostic run caught a transmission ending in occultation.

The smaller tail had a different signature. In a diagnostic trace, one source's sequence 1402 preceded 1401 and another's 1379 preceded 1378. These were end records. Houston verifies every declared segment against durable receipts before accepting completion. An early end record can leave a hole in the returning custody report. One repeat arrived just 457 ms later. Lowering the window to 24 did not solve this. Waiting at Houston alone still gave two repeats. The final switch also orders possible end records on arrival at the terminating ground stations, before they originate onward transfers. It uses the visible source and creation sequence, encrypted record length and a bounded 4,096-sequence lookahead. Missing predecessors can defer a candidate for at most 250 ms before normal delivery and validation. The switch never reads the video plaintext.

## Results on AlmaLinux 10.3

[Finite evidence](lunar-recovery.json) includes the control, serializer-only, shared-window and Houston-only diagnostics, plus seven completed passes of the final switch. [Single-relay Firefox evidence](lunar-recovery-live.json) includes receiver publications and 81 observations on a signed-in COSMOS wall. In 44 observations the relay was unavailable, the beam disappeared and Moonbase queued traffic. By the final sample all three source indices had advanced to 598, 597 and 597. The run drained 3,517 records, 850 telemetry bundles and 333 compressed reports without a repeated media hop. Playback still paused for up to 8.86 seconds during actual coverage gaps. Average telemetry latency was 7.39 seconds, with a 27.18-second maximum.

* **Old** is the one-relay control. **C1**, **C2**, **Rust 1** and **Rust 2** are the individual 11-node passes with one orbital relay. Labels refer to the native route selector only. C2 is the separately scheduled `quiet` rerun. Rust 2 had a single residual Spain retry after 1.787 seconds. The evidence does not establish why that individual signal was late. There was no sustained repeat burst in these trials.
* **Stress** is `c-single-1-ordered2`. A concurrent COSMOS experiment ran during that measurement. The load reached 16.91 on four vCPUs. There were 103 extra rover-to-base transmissions and 43 each on orbiter-to-White Sands and White Sands-to-Houston. Each edge counts separately. The comparison excludes this accidental overlap from individual-run ranges and retains its results below. The concurrent browser test also missed the expected change in path width. The isolated rerun passed that assertion.
* The **hybrid** trials used 13 nodes, three relays and a direct route. Longest finite frame intervals were 62.08 ms for C and 96.62 ms for Rust. These adaptive passes delivered different byte counts in nearly identical elapsed times. A higher Mbps value can reflect more high-bitrate input.
* **Live** counts server publications including drain. The finite rows count verified frames. The last browser sample precedes drain. An extra media hop is a repeated source and creation identity on the same directed edge. A local TCPCL replay after losing a transfer ACK is counted separately in `events.tcpcl_replayed`. This happened once in Rust 1 and once in each hybrid. The results do not assert exactly-once network delivery.

The [13-node hybrid browser rerun](lunar-recovery-hybrid.json) followed 50 samples across four stations with both path widths. The three panels drew 735, 729 and 727 frames. This run delivered 6,244 records at 6.288 Mbps without an extra media hop. All 1,368 telemetry bundles and 828 reports arrived. Mean telemetry latency was 1.128 seconds. The longest server publication interval was 71.80 ms. The display uses 1080p previews of 4K30 input. Publication intervals do not measure time between browser paints.

### Seven deployment measures

The data files retain per-link counters, per-node CPU, threads, storage, queues, security checks and latency distributions. All finite views verified 1,200 frames. No finite or live single-relay auxiliary records were dropped. The recorded SELinux process type was `container_runtime_t`, not a dedicated flight domain. Interpret the timing differences in light of the shared guest load.

| Pass | Records | Extra media hops | Spain repeats | Peak Spain ACK ms | Orbital repeats | Peak in flight |
| --- | --- | --- | --- | --- | --- | --- |
| Old | 4102 | 1662 | 1662 | 4176.6 | 0 | 848 |
| C1 | 4100 | 0 | 0 | 322.4 | 0 | 852 |
| C2 | 4100 | 0 | 0 | 475.1 | 0 | 848 |
| Rust 1 | 4100 | 0 | 0 | 431.0 | 0 | 884 |
| Rust 2 | 4100 | 1 | 1 | 368.5 | 0 | 870 |
| Stress | 3977 | 189 | 0 | 1076.3 | 0 | 750 |
| C hybrid | 5065 | 0 | 0 | 221.2 | 0 | 394 |
| Rust hybrid | 4668 | 0 | 0 | 325.1 | 0 | 382 |
| Live | 3517 | 0 | 0 | 419.8 | 0 | — |
| Live hybrid | 6244 | 0 | 0 | 256.8 | 0 | — |

| Pass | Goodput Mbps | Delivery s | CPU % weighted | CPU % samples | RSS MiB | Load |
| --- | --- | --- | --- | --- | --- | --- |
| Old | 4.7 | 49.094 | 39.12 | 0.00 / 38.19 / 117.83 | 276.11 / 314.11 / 321.76 | 4.35 |
| C1 | 4.889 | 47.199 | 44.66 | 0.00 / 43.84 / 137.97 | 276.02 / 313.25 / 321.41 | 4.65 |
| C2 | 4.827 | 47.801 | 36.38 | 0.00 / 35.45 / 118.61 | 275.82 / 314.08 / 321.23 | 6.33 |
| Rust 1 | 4.736 | 48.715 | 37.36 | 0.00 / 36.40 / 117.46 | 276.08 / 313.80 / 320.24 | 3.86 |
| Rust 2 | 4.848 | 47.594 | 42.8 | 0.00 / 41.93 / 127.01 | 276.13 / 312.82 / 320.98 | 8.89 |
| Stress | 3.651 | 61.159 | 39.8 | 0.00 / 39.74 / 136.37 | 276.56 / 317.59 / 328.98 | 16.91 |
| C hybrid | 6.85 | 41.732 | 53.49 | 0.00 / 52.47 / 109.21 | 334.73 / 381.19 / 392.20 | 9.57 |
| Rust hybrid | 6.304 | 41.744 | 51.51 | 0.00 / 50.87 / 128.93 | 334.36 / 379.34 / 389.24 | 9.45 |
| Live | 4.456 | 44.398 | 40.35 | 0.00 / 39.80 / 126.16 | 276.88 / 312.94 / 320.38 | 6.11 |
| Live hybrid | 6.288 | 55.949 | 53.4 | 0.00 / 52.25 / 118.34 | 334.68 / 381.88 / 396.80 | 9.89 |

| Pass | Frames or previews | Longest intervals by camera, ms | Rx CPU s | Rx peaks MiB | Switch CPU s | DB MiB main + aux |
| --- | --- | --- | --- | --- | --- | --- |
| Old | 3600 | 9145.70 / 9162.79 / 9121.14 | 62.01 | 345.0 | 11.5 | 70.4 + 36.9 |
| C1 | 3600 | 9186.65 / 9184.90 / 9172.85 | 63.21 | 347.8 | 11.24 | 69.6 + 36.7 |
| C2 | 3600 | 9135.82 / 9144.51 / 9140.23 | 61.83 | 345.8 | 11.19 | 70.5 + 36.7 |
| Rust 1 | 3600 | 8983.05 / 8999.09 / 9012.63 | 61.82 | 348.1 | 11.41 | 64.2 + 35.9 |
| Rust 2 | 3600 | 8810.25 / 8836.80 / 8788.30 | 60.84 | 345.6 | 10.61 | 68.8 + 35.5 |
| Stress | 3600 | 9156.67 / 9297.87 / 9272.66 | 60.71 | 353.1 | 11.66 | 71.5 + 38.1 |
| C hybrid | 3600 | 62.08 / 61.22 / 61.28 | 62.66 | 355.8 | 11.19 | 64.7 + 44.8 |
| Rust hybrid | 3600 | 62.07 / 63.44 / 96.62 | 62.39 | 357.3 | 10.66 | 61.5 + 44.7 |
| Live | 3055 | 8861.09 / 8845.38 / 8500.97 | 53.86 | 347.0 | 9.49 | 61.0 + 34.6 |
| Live hybrid | 4870 | 62.92 / 62.44 / 71.80 | 88.4 | 361.7 | 14.43 | 70.2 + 46.4 |

| Pass | Telemetry count | Mean / p95 / max s | Reports | Mean / p95 / max s | Aux ACKs | Moonbase peak |
| --- | --- | --- | --- | --- | --- | --- |
| Old | 960 | 6.20 / 18.34 / 22.45 | 387 | 10.86 / 20.35 / 22.42 | 3979 | 1097 |
| C1 | 920 | 6.81 / 21.67 / 25.50 | 392 | 11.92 / 23.28 / 25.49 | 3873 | 1109 |
| C2 | 920 | 6.46 / 19.47 / 22.83 | 381 | 11.43 / 20.59 / 22.83 | 3839 | 1098 |
| Rust 1 | 930 | 5.56 / 16.96 / 20.72 | 384 | 9.62 / 18.41 / 20.24 | 3872 | 1094 |
| Rust 2 | 910 | 6.68 / 20.21 / 23.05 | 388 | 11.74 / 21.15 / 23.01 | 3830 | 1054 |
| Stress | 1190 | 8.31 / 25.70 / 30.46 | 396 | 14.90 / 28.35 / 30.11 | 4616 | 1467 |
| C hybrid | 1044 | 1.12 / 1.84 / 3.04 | 627 | 1.13 / 1.77 / 2.09 | 4083 | 165 |
| Rust hybrid | 1008 | 1.14 / 1.96 / 2.96 | 605 | 1.14 / 1.85 / 2.12 | 3945 | 163 |
| Live | 850 | 7.39 / 24.11 / 27.18 | 333 | 13.57 / 25.96 / 27.12 | 3480 | 1079 |
| Live hybrid | 1368 | 1.13 / 1.90 / 2.89 | 828 | 1.13 / 1.81 / 2.17 | 5371 | 182 |

Adjacent-hop cells give mean milliseconds / useful-byte percentage. The selected space legs are examples. The evidence files include every measured edge, minimum, mean and maximum delays, acknowledgement times and rates.

| Edge and endpoint | Old | C1 | C2 | Rust 1 | Rust 2 | Stress | C hybrid | Rust hybrid | Live | Live hybrid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1-2 suit to rover | 3.71 / 94.47 | 3.78 / 94.49 | 3.85 / 94.49 | 3.85 / 94.49 | 3.75 / 94.49 | 3.98 / 94.39 | 3.70 / 94.56 | 3.79 / 94.55 | 4.10 / 94.46 | 3.95 / 94.55 |
| 2-3 rover to base | 7.09 / 94.98 | 6.29 / 95.00 | 6.22 / 95.00 | 6.28 / 95.00 | 6.25 / 95.00 | 6.14 / 92.48 | 6.74 / 95.13 | 6.44 / 95.10 | 6.30 / 94.96 | 6.12 / 95.09 |
| 3-4 base to relay 1 | 31.58 / 94.80 | 31.83 / 94.82 | 31.86 / 94.83 | 31.55 / 94.83 | 31.82 / 94.83 | 31.09 / 94.67 | 23.15 / 95.00 | 23.33 / 94.99 | 31.74 / 94.79 | 23.43 / 94.98 |
| 4-7 relay 1 to HDTN | 1260.62 / 94.32 | 1267.62 / 94.45 | 1268.59 / 94.66 | 1268.54 / 94.11 | 1269.58 / 94.78 | 1269.17 / 91.98 | 1254.03 / 94.53 | 1253.95 / 94.52 | 1271.74 / 94.93 | 1255.05 / 94.40 |
| 3-7 direct to HDTN | — | — | — | — | — | — | 1264.83 / 94.63 | 1265.18 / 94.60 | — | 1265.30 / 94.57 |
| 7-11 White Sands to Houston | 15.19 / 93.56 | 11.93 / 93.81 | 12.16 / 94.04 | 12.13 / 93.41 | 12.42 / 94.15 | 11.94 / 91.40 | 13.07 / 94.13 | 13.01 / 94.07 | 13.02 / 94.31 | 13.24 / 94.09 |
| 8-11 Germany to Houston | 69.39 / 94.64 | 62.35 / 94.59 | 62.40 / 94.63 | 62.33 / 94.83 | 62.29 / 94.96 | 63.54 / 94.19 | 63.69 / 94.11 | 64.26 / 94.24 | 62.82 / 94.82 | 64.25 / 93.80 |
| 9-11 Spain to Houston | 670.20 / 43.51 | 58.28 / 94.20 | 58.24 / 94.23 | 58.60 / 94.08 | 58.51 / 93.93 | 59.94 / 93.62 | 59.32 / 94.10 | 59.56 / 93.86 | 58.19 / 93.18 | 59.76 / 94.28 |
| 10-11 Canberra to Houston | 109.04 / 94.58 | 98.74 / 94.71 | 98.55 / 94.48 | 98.71 / 94.81 | 98.49 / 94.52 | 99.29 / 94.21 | 101.54 / 94.41 | 101.33 / 94.31 | 99.72 / 94.67 | 101.15 / 94.21 |
| All-hop efficiency | 87.58% | 94.62% | 94.63% | 94.62% | 94.64% | 93.63% | 94.63% | 94.59% | 94.58% | 94.60% |


## Interpretation and reproduction

1. **CPU** counts native nodes together. One vCPU is 100%. Weighted usage accounts for elapsed sampling time. Sample triples are minimum / arithmetic mean / maximum. The one-minute load is guest-wide. Three Houston decoders and the switch are listed separately. Firefox, COSMOS and the hypervisor consume additional resources.
2. **Latency** on an edge measures dispatch to scheduled arrival including serializer and scheduling delays. Transfer ACK time includes waiting at the receiver. The finite JSON includes per-camera end-to-end delay distributions. Telemetry and compressed reports use generation-to-delivery times and include blackout waits.
3. **Goodput and efficiency** use distinct application bytes. Goodput divides combined delivered camera bytes by release-to-delivery seconds. The 20 Mbps cap applies per modeled direction. Efficiency counts useful bytes on each hop against BP-level data, signals and auxiliary traffic for that hop. UDP at HDTN White Sands and MTCP at µD3TN Germany are actual external forwarding paths. Other local data paths and auxiliary workers use TCPCLv4. The model excludes IP, Ethernet and transport framing. Routing mix and adaptive input sizes vary. The measurements do not establish an implementation speed ranking.
4. **Memory** is sampled native RSS. The receiver figure adds separate high-water marks and can exceed simultaneous use. Database sizes include SQLite side files. Memory used by page cache and GPU display is outside the samples.
5. **Bottlenecks** include blackout backlog, reopening bursts, persistent admission, decoder scheduling and approximately 1.25 seconds of one-way lunar propagation. Loss of contact still interrupts playback. Delivery verification covers frames that arrive late.
6. **Security** checks cover independent sessions and keys, protected media, end-to-end byte verification, fully drained custody stores, matched reverse signals and auxiliary SQLite audits. FIPS mode and SELinux enforcing were enabled on the guest. Inspect `selinux_types` for observed labels. Host settings alone do not establish application confinement or cryptographic certification. Session keys, private stores, videos and credentials are excluded from the export.
7. **Deployment** on a small relay requires sizing storage for maximum blackout duration and aggregate source rate. At 7.2 Mbps a ten-second gap alone requires about 9 MB of payload buffering before metadata and durable-write overhead. On a shared ground host, reserve cores and I/O for receivers and test competing workloads separately. The accelerated orbit is a visibility model with 3,600× geometry. Packet delays and timers use wall time. This is a four-vCPU loopback test.

### Run again

Start with the [provisioned crew runtime](lunar-wall.md) and its Python dependencies. Run one viewer or campaign at a time. C and Rust select the Moonbase routing policy. Both campaigns retain C suits, a Rust rover, C Moonbase and orbiters, four mixed ground stations and Houston. Each finite source sends 1,200 frames per camera over 40 seconds. Use fresh directories for every run including retries. Work directories contain secrets.

```bash
set -euo pipefail
umask 077
V="$HOME/dtn-moc/live-video13"
T=$(mktemp -d /var/tmp/recovery.XXXXXXXX)
export T PYTHONPATH="$V:$V/runtime/src/demo:$V/runtime/src/scripts:$V/runtime/pylib:${PYTHONPATH:-}"
while read -r settings; do export $settings; done < <(sed -n 's/^Environment=//p' "$V/crew/lunar-video.service")
export CREW_SECONDS=40 LUNAR_AUX_SLOTS=256 LUNAR_LOCAL_WINDOW=48 LUNAR_LOCAL_QUEUE_MS=15
cases=(c-single-1-a rust-single-1-a c-single-1-b rust-single-1-b c-hybrid-3-a rust-hybrid-3-a)
for name in "${cases[@]}"; do
    IFS=- read -r engine mode count tag <<<"$name"
    mkdir -p "$T/$name/both_1"
    LUNAR_ENGINE="$engine" LUNAR_ROUTING="$mode" LUNAR_RELAYS="$count" \
      bash "$V/crew/pass.sh" "$T/$name/both_1" >"$T/$name.log" 2>&1
done
python3 -B "$V/crew/compare_routes.py" "${cases[@]/#/$T/}" >"$T/finite.json"
WALL_BLACKOUT=1 WALL_CHECK_SECONDS=35 python3 -B "$V/crew/watch_wall.py"
```

For the live check, wait for the service to finish and compare `network.pass_id` from `$XDG_RUNTIME_DIR/lunar-crew/last.json` against the viewer samples in `$T/wall-check.json`. Require positive frame counts for each suit, no beam during the blackout, a growing Moonbase backlog and a subsequent visible relay. For the hybrid browser test repeat without WALL_BLACKOUT and set WALL_CHECK_SECONDS=54. The service raises the sparse-profile auxiliary bound to 512 slots. To compare the original behavior use revision `e9ffee0` and the original switch with the same settings. The two new settings accept 1–512 outstanding transfers per input and 1–250 ms of local serializer backlog.

The Ubuntu suite passed 70 tests. AlmaLinux passed 33 routing, native, scenario and adaptive tests. From `demo/lunar` run `python3 -B -m unittest crew.test_routes crew.test_native crew.test_scenario crew.test_adaptive` with `demo` and `scripts` on the import path. Set `RUST_REPO` and `CLA_ROOT` to the companion source trees when needed. Coverage includes invalid ciphertext, invalid custody signals, source selection, a shared credit across stations, out-of-order records and bounded release on a genuinely missing predecessor.

New work is available under [Apache 2.0](../LICENSE). Third-party software and media retain their original licenses.
