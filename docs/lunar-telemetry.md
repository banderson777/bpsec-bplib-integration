# Telemetry latency during 13-node lunar video

[Live Video operator guide](lunar-wall.md) · [Routing and topology](lunar-multipath.md) · [Finite pass measurements](lunar-telemetry.json) · [Firefox run 1](lunar-telemetry-live.json) · [Firefox run 2](lunar-telemetry-repeat.json)

## Where the time went

The [previous Firefox run](lunar-multipath-live.json) had mean telemetry latency of 16.389 s, p95 of 40.254 s and a 45.184 s maximum. The original service record showed mean auxiliary hop times of 4.345 s from suit 1 to rover, 4.450 s from rover to Moonbase and 5.244 s from White Sands to Houston. These include waiting to service arrivals and commit them. Several short links took seconds even though they have millisecond-scale modeled delays. Hop summaries describe different populations of bundles and cannot reconstruct the exact route of the single slowest record.

The 13 native auxiliary workers ran at a Linux nice increment of 10 behind the three UHD decoders and Firefox. The contact switch waited on one worker pair at a time, including native TCPCL exchanges and durable SQLite commits. One starved worker delayed unrelated links. The switch handled at most 16 returns and 16 arrivals before another unconditional 5 ms sleep. Custody copies stayed outstanding while release processing waited. The rover reached 256 credits and deferred admission 1,346 times. Increasing queue capacity alone had preserved data in that pass but left a long wait.

A fresh unmodified run reproduced the problem. The maximum reached 47.587 s, the rover queue reached 174 and 14 new telemetry samples and 20 reports were dropped. During a seven-second sample of the 13 workers, Linux task schedstat counters increased by a combined 262 ms of execution and 5,304 ms of runnable wait. A probe changing only the nice increment to 2 measured 451 ms of execution and 3,099 ms of runnable wait over seven seconds. These sums overlap across CPUs and exclude blocking on storage and sockets. They are diagnostic evidence, not elapsed end-to-end latency.

| Diagnostic run with Firefox | Telemetry mean / p95 / max, s | Peak rover queue | Telemetry dropped | End load, 1 min |
|---|---:|---:|---:|---:|
| Original code, repeat | 18.502 / 42.917 / 47.587 | 174 | 14 | 8.70 |
| Only change nice increment to 2 | 3.730 / 10.111 / 14.308 | 27 | 0 | 11.52 |
| Increment 2 and bounded pair pipeline | 1.481 / 3.598 / 6.472 | 8 | 0 | 12.49 |

The diagnostic passes completed on the service, but the browser driver failed its final report-row check. The last diagnostic had 929 reports already delivered and zero visible rows. The driver now explicitly activates the disclosure control and checks its open state before checking the rows. Only the subsequent, separately recorded browser passes count as complete UI verifications. Each setting ran under different contention on the shared four-vCPU guest. The three probes show a direction and do not isolate precise percentages for each mechanism.

## Changes and limits

* Both worker builds and the external station adapter share the same [native scheduling setup](../demo/lunar/crew/aux.c). `LUNAR_AUX_NICE` selects a positive nice increment from 1 to 19, default 2. Workers stay below the inherited priority. Invalid values fail startup.
* The [scheduler](../demo/lunar/crew/native.py) issues native operations for up to `LUNAR_AUX_PAIRS` independent pairs, default 4, range 1–8. Value 1 serializes the exchanges. The scheduler reads both replies in order before reusing either endpoint. A disjoint pair can run during another pair’s TCP or disk wait. There are no extra worker threads. Every service round keeps the 16 + 16 limits. The scheduler yields immediately for overdue work and retains the 5 ms idle wait. `scheduler_ms` records lateness at the start of arrival or CCS processing and the elapsed portion of each arrival round. That last measure includes waiting for preceding completions.
* Low-priority data starts only on an idle directed serializer. Video keeps its existing reservation policy. The worker retains the encrypted copy through authenticated custody acceptance. SQLite WAL with FULL synchronous writes, duplicate checks, AES-GCM verification, one-second auxiliary retry after transport confirmation, the existing six-second lunar video custody timeout, 256 auxiliary slots, 128 video custody slots and the 2,250 ms playback target remain unchanged.
* The live service calculates publication intervals after the pass ends. The browser checks independent panel progress, orbital motion, paths, telemetry, compressed records and disconnect. Browser draws are sampled previews. They can skip pictures when the viewer is busy. Publication statistics measure the server's 1080p previews of the three 4K30 streams.
## Results on AlmaLinux 10.3

All cases used the same three suit sources, Rust rover, C Moonbase, three C BPNode spacecraft, four ground stations and Houston. They used two reserved spacecraft paths plus direct Earth, four-second windows, 20 Mbps directed serializers, three adaptive 3840×2160 VP9 inputs at 30 fps, endpoint encryption, persistent custody and native lower-priority reports and telemetry. The two updated live runs and the control used the Rust selector in the same signed-in COSMOS service. The three finite runs exercised both selectors without the browser.

| Test | Telemetry mean / p95 / max (s) | Video Mbps | Node CPU % | Peak RSS MiB | BP efficiency % | Longest preview interval ms |
|---|---:|---:|---:|---:|---:|---:|
| [Original scheduler control](lunar-telemetry-control.json) | 15.912 / 38.321 / 43.782 | 5.773 | 48.74 | 392.38 | 94.53 | 114.9 |
| Firefox 1 | 2.276 / 5.996 / 7.829 | 5.497 | 50.29 | 389.84 | 94.44 | 157.9 |
| Firefox 2 | 1.664 / 4.430 / 7.343 | 5.668 | 49.05 | 390.45 | 94.47 | 134.3 |
| Finite Rust | 1.312 / 3.258 / 5.670 | 6.993 | 56.10 | 389.83 | 94.61 | 72 |
| Finite C | 1.261 / 3.197 / 5.697 | 6.157 | 51.90 | 389.75 | 94.55 | 63 |
| Finite C repeat | 1.307 / 3.263 / 5.593 | 6.671 | 53.64 | 389.27 | 94.57 | 62 |

Across both signed-in runs, Houston published all 9,695 pictures, received all 2,688 telemetry samples and 2,052 compressed reports, and recorded 11,198 auxiliary custody confirmations with no drops, retries or final holds. The rover queue peaked at 16 and 10 versus 159 in the earlier 45.18 s run. Suit 1 to rover auxiliary mean latency fell to 134 and 84 ms. Rover to Moonbase averaged 131 and 70 ms. White Sands to Houston averaged 159 and 56 ms. Both runs used the actual service on AlmaLinux. All browser samples after acquisition showed three live views and all four sites were exercised.

The longest telemetry waits decreased by 82.7% and 83.7% relative to 45.184 s. The first run showed one server publication interval above 100 ms (157.9 ms on camera 2). The second showed five (two on camera 2 and three on camera 3). All cameras averaged about 33.33 ms per publication. One video reservation in run 2 encountered 0.018 ms of low-priority serialization, and none did in run 1. These figures separate modeled link interference from host playback timing. The runs do not establish uninterrupted playback under every load.

For the matched control we temporarily restored the unmodified native worker binaries and scheduler from `6129acb`, retaining the new post-run timing calculation and identical browser driver. It published 4,811 frames, with two intervals above 100 ms. It dropped seven generated telemetry samples and 13 reports. The updated runs had 1.8–4.8% lower adaptive video goodput, with all frames published. End-of-run one-minute guest load was 10.55 for the control and 12.77 and 10.49 for the two updated trials. Browser draw counts per camera were 813–818 for the control and 816–847 for the updated service. Runs have slightly different capture durations because the browser triggers shutdown. The larger maximum interval deserves attention. This sample cannot distinguish host jitter from a small regression. The updated binaries and Python scheduler were restored and compared with the tested files.

The three finite runs produced 10,800 verified pictures, all with server publication intervals below 100 ms. Mean source-to-preview latency by camera ranged from 2.256 to 2.279 s. A 325-byte suit 3 offer went through Spain in the first C run after a 6.020 s Moonbase retry. All cameras finished publishing normally, but delivery took 47.620 s versus 41.798 s on the repeat with no retry. The evidence does not establish why the initial offer went unconfirmed. Both cases are included. Adaptive rates, shared VM scheduling and this extra tail preclude a speed ranking.

### Seven deployment measures

1. **CPU.** Node CPU sums the time-weighted utilization of the DTN processes through drain, with 100% representing one vCPU. The archives retain per-node and aggregate sample ranges. Separate switch CPU time was 10.51–11.31 CPU seconds per finite run. Firefox, COSMOS and UHD preview generation require additional host capacity.
2. **Adjacent latency.** Mean video timing in the finite runs on representative links was 3.8 ms suit 1 to rover, 6.7–7.1 ms rover to Moonbase, 24.7 ms Moonbase to orbiter 1, 1,259.7–1,259.8 ms orbiter 1 to White Sands and 1,265.2–1,265.4 ms direct to White Sands. White Sands, Germany, Spain and Canberra to Houston averaged 13.5–13.8, 63.6–63.8, 59.9–60.2 and 101.5–101.9 ms. Auxiliary hop times include native exchanges and admission delays.
3. **Bandwidth.** Video goodput counts distinct source bytes over elapsed delivery time. BP efficiency sums useful video bytes over all hops and divides by charged BP traffic including return signals and lower-priority bundles. On the four final station paths, measured finite shared efficiency was 93.98–94.06% via HDTN UDP, 93.72–93.81% via µD3TN MTCP, 94.05–94.28% via C TCPCL and 94.26–94.32% via Rust TCPCL. Auxiliary traffic uses TCPCLv4. These are BP-level measurements and exclude link framing. Per-link timing and rate arrays use minimum, average and maximum.
4. **Memory.** Aggregated node RSS averaged 378.8–380.4 MiB in the finite runs. Shared pages may count more than once. The files include per-node initial RSS, thread count, peak queue depth and finite receiver peak KiB.
5. **Bottlenecks.** In the finite runs the arrival processing round began on average 15–18 ms after the scheduled arrival. The first live run averaged 123 ms and reached 924 ms. Orbital telemetry still waits for the next scheduled contact and then crosses the Earth leg. Bounded service prevents the scheduler monopolizing the event loop but cannot guarantee a deadline under arbitrary CPU or disk contention.
6. **Security.** FIPS was enabled and SELinux enforcing with node type `container_runtime_t`. All three finite runs passed frame-by-frame VP9 comparisons, separate source key checks, final storage checks and independent cryptographic audits across 39 node databases. The audits verified 19,062 protected copies, 13,401 authenticated releases and 5,661 unique auxiliary deliveries. Live verification uses the service's final counters and session checks because it removes temporary keys and databases at shutdown. Neither the policy nor the cryptographic checks were relaxed.
7. **Platform sizing.** Finite video stores were 61.5–64.0 MB and auxiliary stores 47.1–47.7 MB including SQLite side files. These are short runs with retained receipts. Satellites and rovers can reduce the pair limit and should measure CPU wake-up latency and persistent write cost alongside contact gaps. Budget at Moonbase for simultaneous radios, link scheduling and return signals. Reserve CPU separately for ground and MOC decoding or cloud viewers. Size queues against measured outage and contention. No energy or storage endurance test was performed.

## Reproduce

Use the [prepared guest and run procedure](lunar-multipath.md#reproduce-on-a-provisioned-almalinux-guest). Rebuild both native libraries and the station adapter from this revision with `crew/build_aux.sh` during staging. Install the matching Python scripts and restart the idle service. Keep the 1.4.0 display. The new defaults are in code. Optional overrides belong in the service environment. For finite comparisons set `LUNAR_AUX_SLOTS=256`, use `cases=(rust-hybrid-3 c-hybrid-3 c-hybrid-3-repeat)` and reduce them with `compare_routes.py`. The three runs are serial. The [probe data](lunar-telemetry-probes.json) are separate from the two UI passes.

From the integration checkout in the guest, start each browser verification with all other viewers disconnected. Use a fresh private output directory each time. The reducer checks the last observed pass ID against the completed run.

```bash
set -euo pipefail
umask 077
export T=$(mktemp -d)
latest="$XDG_RUNTIME_DIR/lunar-crew/last.json"
touch "$T/start"
WALL_SCREENSHOT=1 WALL_CHECK_SECONDS=54 python3 -B demo/lunar/crew/watch_wall.py
for i in {1..75}; do
    if test "$latest" -nt "$T/start"; then break; fi
    sleep 1
done
test "$latest" -nt "$T/start"
python3 -B demo/lunar/crew/compare_telemetry.py "$latest" "$T/wall-check.json" >"$T/live.json"
```

The Ubuntu suite passed 63 tests. The AlmaLinux guest passed 14 routing and native tests, including real C and Rust exchanges, separate and conflicting pairs, bounds, interrupted custody recovery, invalid ciphertext and forged signals. Retain only reviewed aggregate evidence. Keep keys, raw captures and screen images private. Changes are licensed under [Apache 2.0](../LICENSE). Existing dependencies and media retain their own licenses.
