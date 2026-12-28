# Lunar relay visibility and Houston playback

SPDX-License-Identifier: Apache-2.0

## Seeing an outage

In [COSMOS Live Video](lunar-wall.md), disconnect any existing pass, reload the tool and select **1** orbital relay and **One relay at a time**. Start the simulation. The spacecraft sets, the blue link disappears, **No line of sight** appears and Moonbase accumulates records. When the link returns, watch the backlog drain. Houston still gets data in flight. With **Parallel + direct to Earth**, the base can still send over the dashed teal path. A moving spacecraft alone does not indicate contact.

The old schedule searched forward for the next usable arc and joined successive reservations. It skipped the intervening outages. The new simulation advances from monotonic elapsed time, including empty ticks, using the same clock for routing and display. The 7,000 km radius circular equatorial orbits are evenly spaced, including opposite phases for two spacecraft. Relative motion includes lunar rotation. A near-side equatorial base faces Earth. The 3,600× default compresses an orbit relative to the surface to 14.93 s. Only geometry is accelerated. Link propagation, serialization, the video clock, custody timers and SQLite operations use elapsed seconds.

Each 100 ms tick reserves the highest one or two relays above 10° at Moonbase and the best of the four Earth stations above 10°. The check spans the tick and 30 ms of serializer margin. The switch paces offers, rechecks the ground site at relay forwarding and checks media and setup transmission elevation at both ends of serialization. A closed path refuses new Moonbase data and reconnects. Moonbase retains the durable records. The switch does not accumulate repeated offers in a holding queue. In-flight traffic and reverse custody transactions on accepted paths can finish after handover. Orbiter telemetry can reach Earth while below the Moonbase horizon when clear of the lunar limb.

One and two relays have genuine gaps. Three through six provide overlapping coverage at this altitude. Only two relays are selected at once in parallel mode. This is a spherical visibility model with a common Earth-facing geometry and schematic surface locations. It omits terrain, antenna slew, weather, pointing, detailed ephemerides and outages on the return leg. It does not predict coverage at a polar base.

## Results on AlmaLinux 10.3

The two live 13-node runs published **9,639 pictures**. None of the 9,633 intervals exceeded 100 ms. The longest was **73.11 ms**, compared with 157.9 ms in the earlier investigation. Camera 2 peaked at 61.51 and 60.89 ms. Mean telemetry latency fell from the previous 2.276 and 1.664 seconds to 1.224 and 1.095 seconds. Both new runs also improved the 95th percentile and maximum. All 2,724 telemetry bundles and 1,649 reports arrived with 10,688 auxiliary confirmations. In Firefox, 43 of 49 observations in each run showed three live feeds, following six acquisition samples. The three canvas draw counts were 705 / 706 / 697 and 696 / 693 / 682. This is evidence of improved server continuity under browser load. It does not measure every gap between browser paints.

Evidence includes [finite campaigns](lunar-visibility.json), [live run 1](lunar-visibility-live.json) and [live run 2](lunar-visibility-live-2.json). The two 40 s hybrid campaigns ran all 13 nodes concurrently without a browser. Each used three 4K30 feeds with 1,200 pictures each. C and Rust denote the Moonbase route selector. Both live runs used Rust. Each hybrid pass carried traffic through all four ground sites with zero repeated media on any hop. The C and Rust finite runs each used two relays and a direct path within 29 distinct 100 ms windows. Direct offers accounted for 32.4% and 32.1% of Moonbase BP bytes. All measured media and setup transmissions cleared 10°.

### Seven deployment measures

Goodput counts unique application bytes from the three feeds divided by release-to-delivery time. CPU and RSS are aggregates over native nodes. 100% is one vCPU. Sample triples are minimum / arithmetic mean / maximum. The weighted CPU column accounts for sampling intervals. Load is the final one-minute guest load on four shared vCPUs. Rx costs cover the three Houston receiver processes separately. Their summed peak RSS values are upper bounds on simultaneous RSS. The switch and database columns show CPU seconds and file footprint. Firefox, COSMOS services, filesystem cache and VM overhead are additional. Moonbase peak is pending records.

| Pass | Goodput Mbps | Delivery s | CPU % weighted | CPU % samples | RSS MiB | Load |
| --- | --- | --- | --- | --- | --- | --- |
| C hybrid | 7.189 | 41.65 | 58.01 | 0.00 / 57.34 / 117.93 | 334.59 / 381.04 / 391.89 | 8.7 |
| Rust hybrid | 7.101 | 41.698 | 57.02 | 0.00 / 55.95 / 132.64 | 335.09 / 380.35 / 390.91 | 7.35 |
| Live 1 | 6.231 | 55.147 | 53.84 | 0.00 / 52.61 / 116.47 | 335.12 / 382.08 / 397.29 | 10.2 |
| Live 2 | 6.446 | 55.306 | 54.9 | 0.00 / 54.13 / 116.85 | 334.90 / 382.18 / 396.46 | 12.08 |
| One relay | 4.705 | 49.039 | 39.1 | 0.00 / 37.93 / 119.27 | 276.45 / 314.09 / 320.89 | 6.21 |

| Pass | Published | Longest intervals by camera, ms | Rx CPU s | Rx peaks MiB | Switch CPU s | DB MiB main + aux |
| --- | --- | --- | --- | --- | --- | --- |
| C hybrid | 3600 | 61.72 / 62.36 / 61.00 | 64.49 | 355.5 | 11.46 | 67.1 + 44.7 |
| Rust hybrid | 3600 | 61.43 / 63.25 / 61.43 | 64.19 | 356.5 | 11.3 | 65.3 + 44.4 |
| Live 1 | 4814 | 70.12 / 61.51 / 62.32 | 88.4 | 355.9 | 13.75 | 68.0 + 46.3 |
| Live 2 | 4825 | 61.40 / 60.89 / 73.11 | 88.24 | 356.8 | 14.1 | 69.3 + 46.4 |
| One relay | 3600 | 8967.96 / 8975.51 / 8980.56 | 62.84 | 348.3 | 11.06 | 71.5 + 36.3 |

| Pass | Telemetry count | Mean / p95 / max s | Reports | Mean / p95 / max s | Aux ACKs | Moonbase peak |
| --- | --- | --- | --- | --- | --- | --- |
| C hybrid | 1020 | 1.11 / 1.81 / 2.74 | 607 | 1.12 / 1.75 / 1.85 | 3987 | 164 |
| Rust hybrid | 996 | 1.10 / 1.84 / 2.76 | 602 | 1.12 / 1.78 / 2.33 | 3912 | 158 |
| Live 1 | 1356 | 1.22 / 2.75 / 5.13 | 819 | 1.26 / 3.00 / 4.79 | 5315 | 146 |
| Live 2 | 1368 | 1.10 / 1.85 / 2.89 | 830 | 1.11 / 1.78 / 2.17 | 5373 | 147 |
| One relay | 970 | 6.49 / 19.37 / 22.97 | 401 | 11.24 / 20.75 / 22.95 | 4043 | 1082 |

Adjacent-hop cells give mean milliseconds / useful-byte percentage. The selected space legs are examples. The evidence files include every measured edge, minimum, mean and maximum delays, acknowledgement times and rates.

| Edge and endpoint | C hybrid | Rust hybrid | Live 1 | Live 2 | One relay |
| --- | --- | --- | --- | --- | --- |
| 1-2 suit to rover | 3.77 / 94.58 | 3.77 / 94.58 | 3.93 / 94.55 | 3.94 / 94.56 | 3.72 / 94.47 |
| 2-3 rover to base | 7.01 / 95.16 | 6.81 / 95.16 | 6.73 / 95.09 | 6.73 / 95.10 | 6.92 / 94.97 |
| 3-4 base to relay 1 | 23.28 / 95.03 | 23.19 / 95.03 | 23.22 / 94.96 | 23.54 / 94.99 | 31.69 / 94.79 |
| 4-7 relay 1 to HDTN | 1253.69 / 94.58 | 1254.12 / 94.58 | 1254.81 / 94.50 | 1255.47 / 94.58 | 1258.90 / 93.62 |
| 3-7 direct to HDTN | 1264.90 / 94.73 | 1264.99 / 94.67 | 1265.36 / 94.58 | 1265.37 / 94.66 | — |
| 7-11 White Sands to Houston | 14.07 / 94.23 | 13.37 / 94.18 | 13.87 / 94.11 | 14.41 / 94.23 | 13.28 / 92.76 |
| 8-11 Germany to Houston | 64.45 / 94.26 | 64.55 / 94.24 | 64.49 / 93.82 | 64.78 / 93.65 | 66.54 / 94.72 |
| 9-11 Spain to Houston | 59.55 / 94.14 | 59.42 / 93.78 | 60.57 / 94.37 | 59.53 / 94.11 | 1227.46 / 31.56 |
| 10-11 Canberra to Houston | 101.61 / 94.49 | 102.07 / 94.62 | 101.72 / 94.04 | 101.67 / 94.24 | 108.24 / 94.90 |
| All-hop efficiency | 94.68% | 94.68% | 94.59% | 94.61% | 83.37% |


The switch charged native BP bytes and auxiliary traffic in both directions against 20 Mbps per modeled link. Efficiency uses unique payload bytes on each hop divided by those charges. It excludes IP, Ethernet and transport framing. The main path uses TCPCL with UDP at HDTN White Sands and MTCP at µD3TN Germany. Spain and Canberra use local TCPCL as do the native auxiliary workers. Space and terrestrial delays are simulated. The VM uses private loopback interfaces. Differences in route mix, adaptive input rate, queueing and host load preclude a speed ranking.

The hybrid bottlenecks are the roughly 1.25 s space leg, preview processing and occasional host scheduling delays. The mean source-to-preview times in the finite hybrids were 2.261–2.267 s. The first browser trial's native scheduler recorded arrival lag as high as 707 ms, even though playback stayed smooth at the publisher. Keep telemetry and compressed reports lower priority, reserve CPU and RAM for displays at the MOC, and size custody storage separately at the relays.

The **one-relay** row is a separate 11-node transport diagnostic with the new geometry and 512 auxiliary slots, before the final playback and reconnect changes. It had no relay for 383 of 598 observed ticks, including drain. All 4,100 setup and media records were accepted, but the longest publication interval was 8.98 s and telemetry peaked at 22.97 s. The Spain to Houston hop sent 2,802 duplicate media offers during burst recovery. Modeled serialization and delayed confirmations pushed mean hop time to 1.23 s and efficiency to 31.56%. A 256-slot pilot lost 14 telemetry samples and 11 reports. The larger queue avoided drops in the finite test. A display buffer cannot supply new video through a prolonged loss of coverage. Use overlapping relays or the direct path for continuous viewing.

At the default acceleration the longest continuous single-relay outages are about 9.6 seconds. The [signed-in single-relay test](lunar-visibility-blackout.json) exercised the final deployed build. Firefox observed contact, loss, reacquisition, a second loss and another reacquisition. All 45 samples labelled **No line of sight** had zero active beams. Moonbase peaked at 1,053 queued records. All 3,505 setup and media records, 3,043 pictures, 850 telemetry samples and 311 reports were verified or delivered. The longest publication intervals by camera reached 10.25, 10.04 and 10.52 seconds. Telemetry peaked at 24.58 seconds. The rover to Moonbase link repeated 119 media offers and Spain to Houston repeated 1,654. These are unresolved costs of releasing a backlog into the next contact. There were zero additional Moonbase orbital offers.

### Integrity and security checks

The guest reported FIPS enabled and SELinux Enforcing. The observed process domain was `container_runtime_t`. This does not qualify dedicated BPNode confinement or certify every cryptographic provider. Each suit used a separate signed key setup and encrypted payloads. The same endpoint byte, digest, frame, custody and SQLite checks ran for both selectors. Both finite hybrids audited 13 auxiliary databases, with 5,614 and 5,510 protected copies, immutable payloads and 3,987 and 3,912 verified acceptances respectively. The live reducer checks pass identity, media counts, matching hashes and released records. Finite passes additionally audit the retained databases. All four hybrid passes ended with no pending custody or missing reports.

## Investigating the 157.9 ms interval

The [previous report](lunar-telemetry.md) measured successive **Houston file publications**, before browser delivery. It did not record enough timing detail to assign that exact historical frame to a cause. On the same guest, the old service with tracing reproduced a 205.8 ms interval on camera 2 even though the next JPEG was ready 636 ms before the preceding publication. In the scheduler trace, a 172.5 ms interval coincided with about 139.7 ms of runnable wait, 139.7 ms of wake lateness and a 0.37 ms write. The dominant delay for that frame was CPU scheduling at Houston.

[Diagnostic trials](lunar-visibility-probes.json) include the old scheduler, the scheduler trace and rejected experiments. The new contact clock alone still showed a 194.3 ms gap. Separating one clock CPU from decoder CPUs left a 163.4 ms gap. Restricting all mission tasks to three vCPUs caused receiver timeouts, including a trial where Firefox still reported three connected feeds despite frozen frame counters. Those trials failed. In a larger-buffer trial one frame waited 5.06 s because the packets themselves were late. An unconfirmed local Canberra transfer coincided with that delay. The switch had already removed the offer from its queue when the Rust induct rotated the session. It now retains one outstanding transfer per Canberra peer and sends the same bytes first on reconnect. Only a matching TCPCL ACK releases that slot. BP custody confirmation remains separate. The regression test closes the connection before the ACK and checks FIFO recovery. No custody timer was extended.

One clock per pinned decoder still had intervals up to 207.5 ms. The installed profile uses three sleeping workers per camera with the same absolute deadline. Whichever wakes first holds the publication lock and advances the shared queue exactly once. A late worker checks object identity and cannot republish a stale frame. Worker counts in the live JSON sum to published frames. The per-frame scheduler statistic covers the winning worker's timed wait and write in this version. It excludes the losing workers. Wake lateness can also include late data. The older single-worker trace sampled between writes.

On this four-vCPU guest `LUNAR_BIND_VIEWS=1` assigns each decoder to one of three CPUs and spreads its clocks over all three. DTN processes retain the full CPU mask. One VP9 decoder thread per feed and nearest-neighbor 2:1 preview scaling reduce work at some cost to preview quality. Each 48-slot queue permits at most one second of backpressure on a full queue before failing the pass. The buffer bound does not increase the target latency. Smaller installations can turn binding off, choose 1–3 workers and select 1–8 decoder threads. `LUNAR_VIEWER_FPS=18` limits browser preview sends per camera (range 1–30). The browser can skip stale previews. Viewer counts measure canvas draws, not 30 fps display or optical glass-to-glass latency.

## Reproduce on the provisioned AlmaLinux guest

Use the [multipath staging instructions](lunar-multipath.md#reproduce-on-a-provisioned-almalinux-guest) and the [Live Video 1.5.0 installation](lunar-wall.md). Keep the matching native C and Rust modules, peer libraries, camera fixtures, private namespaces and user unit. The three suit sources are C BPNode, the rover runs Rust, and Moonbase and all three orbiters run C. Switch the native **route selector** only. Labels C and Rust below do not refer to replacing the entire network.

Run one campaign at a time with no other viewers. In the guest integration checkout use the Python environment from the staging guide. The scratch directories contain session secrets and media. Keep them private.

```bash
set -euo pipefail
umask 077
V="$HOME/dtn-moc/live-video13"
T=$(mktemp -d /var/tmp/visibility.XXXXXXXX)
export T PYTHONPATH="$V:$V/runtime/src/demo:$V/runtime/src/scripts:$V/runtime/pylib:${PYTHONPATH:-}"
while read -r settings; do export $settings; done < <(sed -n 's/^Environment=//p' "$V/crew/lunar-video.service")
export CREW_SECONDS=40
cases=(c-single-1-reserve c-hybrid-3 rust-hybrid-3)
for name in "${cases[@]}"; do
    IFS=- read -r engine mode count tag <<<"$name"
    mkdir -p "$T/$name/both_1"
    LUNAR_ENGINE="$engine" LUNAR_ROUTING="$mode" LUNAR_RELAYS="$count" \
      bash "$V/crew/pass.sh" "$T/$name/both_1" >"$T/$name.log" 2>&1
done
python3 -B demo/lunar/crew/compare_routes.py "${cases[@]/#/$T/}" >"$T/finite.json"
```

Use the [live Firefox procedure](lunar-telemetry.md#reproduce) with a fresh directory per pass. This selects Rust, 3 relays, hybrid and an approximately 54 s viewing interval. Require the current pass ID to match the viewer, verify every frame count and inspect cadence separately from the browser's connected status. In the default service, three independent pre-encoded VP9 inputs run at 3840×2160 and 30 fps. Houston decodes every picture, then produces 1920×1080 JPEGs for the local wall. Presentation timestamps, the 2.25 s target, 550 ms reserve, adaptive bitrate ladder and custody timers are unchanged.

The user unit sets `LUNAR_CONTINUOUS=1`. Use `0` to reproduce the older reserved-arc experiments. `LUNAR_TIME_SCALE` accepts 1–5400. Longer outages at slower scales may exceed finite run deadlines or storage limits. `LUNAR_OUTAGE_SLOTS=512` replaces the 256 auxiliary slots per queue only for relay-only profiles with at most two spacecraft. Tune queue bounds and SSD space for the longest blackout. The 40 s sparse run is evidence for the accelerated profile only.

To verify the one-relay display separately, set `WALL_BLACKOUT=1 WALL_CHECK_SECONDS=35` for `watch_wall.py`, wait for a new service result, match the pass ID against the last sample and inspect the route, media and custody totals. The 13-node hybrid reducer deliberately rejects the 11-node topology. To reproduce older published scheduler diagnostics use their original revisions. The previous telemetry tests used the reserved-arc schedule.

The Ubuntu regression suite passed 66 tests. On AlmaLinux 29 routing, native and adaptive tests passed after staging the companion Rust TCPCL and memory sources and the integration headers. Set `RUST_REPO` and `CLA_ROOT` when these do not reside at the relative build defaults. From `demo/lunar` run `python3 -B -m unittest crew.test_routes crew.test_native crew.test_adaptive` with the demo and scripts directories on the Python path. These include all 18 combinations of relay count and policy, early shutdown, invalid ciphertext and custody signals, concurrent publishers and session rollover. The scripts and user unit were compared against the deployed files.

New work is licensed under [Apache 2.0](../LICENSE). Third-party implementations and media retain their own licenses.
