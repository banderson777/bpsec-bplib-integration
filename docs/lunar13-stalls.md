# Shortening 4K playback interruptions on the 13-node lunar route

**The longest UHD publication interval fell from 645.3 ms in the earlier experiment to 87.9 ms with custody and 85.2 ms without it.** No UHD image missed its 2.25 s readiness deadline in either final run. The largest remaining interruption across the three views was 143.1 ms on camera 2 with custody. These measurements stop at Houston’s 1080p preview publisher.

[Measurements](lunar13-stalls.json) include seven three-minute experiments and three shorter TCPCL traces. The tables compare a fresh instrumented control with the final pair on AlmaLinux. On and off refer to BP custody. Each run used the same three sets of camera inputs, with the UHD rate selected during transmission.

![Three-minute UHD readiness, rover depth and bitrate](lunar13-stalls.svg)

| UHD feed | Control on | Revised on | Revised off |
|---|---:|---:|---:|
| Seconds at 5 / 3.2 Mbps | 122 / 58 | 127 / 53 | 177 / 3 |
| Rate changes | 31 | 23 | 2 |
| Framed RTP offered, Mbps | 4.658 | 4.709 | 5.202 |
| Frames delivered | 3600 | 3600 | 3600 |
| First picture after release, s | 2.377 | 2.395 | 2.316 |
| Mean time to decoded 4K, s | 1.662 | 1.560 | 1.480 |
| Mean / p95 ready before pacing, s | 1.666 / 2.173 | 1.564 / 1.879 | 1.484 / 1.607 |
| Frames ready after target | 151 | 0 | 0 |
| Mean time to publication, s | 2.265 | 2.262 | 2.250 |
| Median, s | 2.250 | 2.250 | 2.250 |
| 95th percentile, s | 2.252 | 2.359 | 2.251 |
| Maximum, s | 3.051 | 2.609 | 2.287 |
| First / last 10 s mean, s | 2.250 / 2.250 | 2.250 / 2.251 | 2.250 / 2.250 |
| Published over 50 ms late | 152 | 279 | 0 |
| Peak queued JPEGs | 17 | 17 | 17 |
| Mean buffer to publication, ms | 598.21 | 698.0 | 766.21 |
| Unpaced gaps over 100 / 250 / 500 ms | 311 / 27 / 2 | 283 / 19 / 0 | 223 / 3 / 0 |
| Published frames/s | 20.0 | 20.0 | 20.0 |
| Intervals over 100 / 250 / 500 ms | 12 / 6 / 1 | 0 / 0 / 0 | 0 / 0 / 0 |
| Longest publication gap, ms | 548.4 | 87.9 | 85.2 |
| Decode after final RTP packet, mean ms | 11.40 | 10.77 | 10.56 |
| JPEG creation, mean ms | 4.31 | 4.34 | 4.26 |
| Largest preview record, bytes | 232431 | 232431 | 231647 |

| All three feeds | Control on | Revised on | Revised off |
|---|---:|---:|---:|
| Application goodput, Mbps | 6.115 | 6.166 | 6.656 |
| Unique bytes | 138,979,422 | 140,134,548 | 151,221,338 |
| Original records including setup and EOF | 19733 | 19888 | 21423 |
| Reverse BP transmissions | 27009 | 27331 | 0 |
| Total BP traffic, MB | 728.875 | 734.903 | 788.876 |
| Mean queue inspection, ms | 16.56 | 4.12 | 3.66 |
| Rover residence mean / p95, ms | 141.0 / 391.9 | 55.2 / 155.4 | 36.8 / 88.1 |
| Canberra residence mean / p95, ms | 197.3 / 634.2 | 75.5 / 242.5 | 44.9 / 109.5 |
| Peak pending at rover | 82 | 79 | 26 |
| Longest gap by camera, ms | 548.4 / 570.2 / 551.1 | 87.9 / 143.1 / 87.4 | 85.2 / 85.8 / 85.4 |
| Gaps above 100 ms by camera | 12 / 17 / 16 | 0 / 1 / 0 | 0 / 0 / 0 |
| Late arrivals by camera | 151 / 144 / 160 | 0 / 23 / 1 | 0 / 0 / 0 |
| Fixed pacing replay max gaps, ms | 548.9 / 570.2 / 551.7 | 50.0 / 425.8 / 57.6 | 50.0 / 50.0 / 50.0 |
| Peak in flight | 350 | 350 | 202 |
| Last delivery / first drain, s | 181.819 / 183.208 | 181.828 / 182.948 | 181.743 / 181.746 |
| Node CPU, weighted % | 48.36 | 47.51 | 30.33 |
| Node CPU, min / mean / max % | 0.00 / 48.36 / 114.83 | 0.00 / 47.48 / 126.09 | 0.00 / 30.31 / 94.32 |
| Node RSS, min / mean / max MiB | 271.00 / 338.86 / 351.73 | 270.82 / 340.18 / 352.00 | 270.41 / 321.65 / 331.70 |
| UHD receiver CPU seconds | 77.54 | 78.32 | 80.82 |
| Peak UHD receiver RSS, MiB | 118.14 | 117.74 | 118.37 |
| SQLite files / workspace, MiB | 140.0 / 649.9 | 140.9 / 661.7 | 104.6 / 666.8 |
| VM load average at end, 1 / 5 / 15 min | 4.18 / 2.60 / 1.79 | 4.96 / 4.44 / 3.57 | 3.10 / 3.86 / 3.51 |

| Link means in ms · efficiency | Control on | Revised on | Revised off |
|---|---:|---:|---:|
| Suits → rover | 0.084–0.106 · 94.75% | 0.079–0.082 · 94.75% | 0.063–0.069 · 95.86% |
| Rover → Moonbase | 0.613 · 95.56% | 0.587 · 95.57% | 0.649 · 95.86% |
| Moonbase → orbiters | 1.359–1.377 · 95.55% | 1.318–1.337 · 95.56% | 1.205–1.209 · 95.86% |
| Orbiters → ground | 1258.379–1261.949 · 95.34% | 1258.016–1261.701 · 95.34% | 1257.959–1261.699 · 95.86% |
| Ground → Houston | 8.353–95.695 · 95.49% | 8.161–95.420 · 95.50% | 8.187–95.443 · 95.80% |

## What improved and what remains

**Forwarding accounted for most of the UHD improvement.** With custody, mean rover residence fell from 141.0 to 55.2 ms and mean Canberra residence from 197.3 to 75.5 ms against the new control. The slowest UHD image took 2.230 s, leaving just 20 ms to spare. The largest unpaced UHD gap was still 498.8 ms. Canberra still had 14 output gaps above 100 ms for closely spaced inputs, the longest 414 ms. The experiment demonstrated enough buffering for these UHD arrivals under this load, with little margin at the worst point.

**The intermediate results varied.** The live read and receiver guard changes alone produced a 324.2 ms maximum UHD gap with custody and 60.4 ms without. Adding bounded admission retries gave 477.2 and 52.8 ms respectively. Even though retries eliminated the specific trace stalls described below, the shared workload could still overwhelm the single-item forwarding path. The final pair enabled bounded Rust handoff batching and elastic publication together.

**Pacing has a cost.** Replaying the final arrivals with fixed pacing would have produced a 50 ms maximum on the UHD camera in both modes, and 425.8 ms on camera 2 with custody. Elastic pacing reduced that camera’s worst gap to 143.1 ms. On UHD, the extra protection raised p95 publication latency with custody to 2.359 s from the control’s 2.252 s. It also put 279 publications more than 50 ms behind target even though every image was ready on time. Use fixed pacing on a path with ample margin. Keep bounded stretch available on bursty paths. The 400 ms setting cannot guarantee uninterrupted video.

**The queue inspection cost was independent of playback.** In the control, live monitoring took 5.82 ms on average in the first 30 s and 25.55 ms in the last 30 s. The revised custody run took 4.12 and 3.71 ms respectively. In 30 alternating warm read pairs on the same two drained databases, the original query averaged 20.41 ms and the indexed query 2.03 ms. SQLite reported the pending index on both stores. The last timing isolates the query change from threading and live write pressure.

**Delivery and verification.** Both final passes delivered all 10,800 frames, with no repeated media on any link. With custody all 19,888 orbital records were accepted with zero repeats. Without custody reverse BP traffic was zero. The two background feeds matched across all seven runs and each UHD output matched its selected representation. The controller chose 50 more seconds of high rate without custody. The resulting 6.166 versus 6.656 Mbps is delivered application traffic under adaptive load. It cannot measure the capacity penalty for custody at a constant offered load.

**Protocol and platform costs.** Useful-byte efficiency including reverse BP traffic on the last link with / without custody was 95.33 / 95.63% via HDTN, 95.55 / 95.86% via µD3TN, 95.57 / 95.86% via the C station and 95.56 / 95.86% via Rust. Sizes are measured at the BP boundary. An actual station would also pay for transport framing and network headers. On a constrained target budget separately for the receiver process, per-view JPEG slots and durable stores. Each 32-slot preview queue alone can hold nearly 16 MiB of record bytes. The private lab copies include evidence that a deployed relay would not retain.

## Where playback stalled

The [previous adaptive experiment](lunar13-adaptive.md) recorded a 645.27 ms gap between complete UHD JPEGs and 645.30 ms between publications. The sender’s largest scheduling slip in that run was 3.18 ms. All three feeds slowed near the same time. At 103 s, 114 s and 166 s they were sending through Canberra. The original controller used the depth of the Rust rover’s databases alone. For example, it returned to 5 Mbps at second 113 after shallow queue samples even though preview delay had already climbed toward two seconds. The original summary lacks the per-bundle timestamps needed to attribute an individual old gap to a specific thread or transaction.

**Control reproduction.** I repeated the earlier custody settings with additional timing at each forwarding stage. The largest publication gap was 548.38 ms at UHD source second 131.0. Houston completed consecutive RTP frames 545.09 ms apart, followed by decoded frames 552.03 ms apart. The same symptom was present before publication. The playout buffer had exhausted its time margin. Waiting longer in Houston would impose extra latency on the entire run.

**Shared forwarding path.** For all media first dispatched during mission second 130 the mean time between simulator arrival and onward transmission was 250 ms at the rover, 12 ms at Moonbase, 16 ms at the orbiter and 996 ms at the station. Canberra's worst single observation was 1,234 ms. During that queue buildup two bundles arriving roughly 10 ms apart emerged 455 ms apart. The control's other three stations had mean residence below 15 ms. Residence here includes waiting in local TCPCL delivery queues as well as node work. This identifies an overloaded forwarding stage. It cannot isolate a single call inside the native implementation.

## Changes tested

* **Keep database reads off the transfer loop.** The previous monitor scanned all historical Rust records with `COUNT(frame)`. It now counts rows with non-null frames using the existing partial index, adds pending handoffs in the same query, and runs the live read on a worker thread. The original check for zero pending work and final integrity checks still gate completion. A failed query cannot count as a successful drain.
* **Protect playback during downstream queueing.** The UHD receiver publishes the source timestamp of its latest ready frame every two frames, before playout. The controller measures how old that information has become, so a stalled receiver keeps aging. With a 400 ms reserve and a 2,250 ms target, age at least 1,850 ms requests the low rate. Recovery requires age below 1,750 ms and rover depth at most 32 for two seconds. Depth at least 56 independently requests the low rate. Changes apply only on aligned one-second keyframes. The two rates remain 5 and 3.2 Mbps.
* **Keep the safety limits.** Preview queues retain 32 slots, the 512 KiB channel limit, ordered frames, 25 ms minimum catch-up spacing and the same playout target. No intentional dropping or interpolation was added. The local custody retry is one second and the space-facing retry remains six seconds. Set `LUNAR_HEADROOM_MS=0` or omit it to select the old depth-only controller. The indexed asynchronous inspection applies in either mode.
* **Keep the rolling TCPCL session open through short writer conflicts.** Rust commit [c2cff0b](https://github.com/banderson777/bpsec-bplib-rust/commit/c2cff0b) gives the unarmed transit subject up to two further attempts on the same static relay connection. Each writer wait retains its 25 ms ceiling when offers are outstanding. It services readable reverse traffic and rechecks the pending subject, contact and custody state. The durable binding must commit before any transmission. No retry or session timer was increased.
* **Move ready handoffs in bounded groups.** The final Rust build enables the existing `handoff-batching` option. It takes an available FIFO prefix under the configured memory limit, with a 64 KiB ceiling on the extra copies. It never waits for a batch to fill.
* **Pace against low water.** With `LUNAR_STRETCH_MS=400`, a publisher with fewer than eight queued images schedules the next interval at up to 85 ms, coasts at 50 ms with eight or nine and catches up with at least 25 ms spacing when ten are ready. The first deadline, recorded source clock and latency accounting stay fixed. Intentional stretch is capped at 400 ms beyond the target. A true starvation can exceed that cap. End of stream cancels further stretching. Zero (default) disables it. Valid nonzero values are 1–500 ms and require at least 12 slots.

## Isolating the Rust delay

An independent 44 s Canberra trace saw no busy arms among 1,341 offers. A 120 s trace captured five failed admissions among 3,526 offers. Each forced a new connection. In the 391.321 ms worst gap between offers, the failed database arm took 25.9 ms and waiting for outstanding custody signals consumed 353.5 ms. The database conflict triggered a much longer wait for the peer. The other four gaps were 243–368 ms. In 60 s on the revised code, five conflicts among 1,769 offers had surrounding gaps of 29–109 ms with no redial. Trace lengths differ and the VM is shared.

The Rust regression holds a real SQLite writer during the first transfer acknowledgment and requires a second durable offer before the peer returns custody acceptance. It timed out on the previous code and passed five repeat runs on the fix. The cFS example suite passed 74 tests with two driver-only tests ignored both on Ubuntu with software TCPCL and on AlmaLinux with the release features `software,pq,tcpcl,handoff-batching`. All five media adapter checks on the guest, twelve controller and timing tests, and six offline evidence checks passed. The baseline, intermediate and final configurations are kept separately in the evidence. Changes in the final pair were combined, so the runs cannot apportion the final gain between handoff batching, pacing and host load.

## Test scope and seven deployment metrics

The workload ran in a private network on a shared four-vCPU AlmaLinux 10.3 guest. All 13 nodes operated concurrently. Suit 1 looped the same upscaled 3840×2160 VP9 footage as the earlier study. Two other suits transmitted independent 512×384 views at 20 fps. The C suits, Rust rover, C Moonbase, three C orbiters, four ground stations and C Houston endpoint used the same accelerated four-second contact plan and approximately 1.26 s modeled space propagation. There was no deliberate blackout or RF loss.

* **CPU.** The 13 node processes are sampled about every 100 ms. 100% represents one vCPU. Weighted utilization uses process time over elapsed time. Separate receiver CPU seconds include decoding, JPEG preparation and publication. Simulator, browser, adapters and service overhead are outside the node total.
* **Adjacent latency.** Link ranges are means per active path from dispatch to arrival at the next queue. Residence joins observed bundle source and creation identifiers across the five stages. It excludes modeled propagation. For each station the evidence also counts outgoing gaps over 100 ms between packets whose incoming observations were ordered and no more than 50 ms apart.
* **Bandwidth.** Goodput counts unique length-framed RTP bytes through delivery completion. Offered rate uses camera duration. Stage efficiency divides unique bytes by BP traffic including reverse traffic. Lower-layer headers are excluded. C and Rust use TCPCLv4, with HDTN UDP and µD3TN MTCP ground bridges.
* **Memory.** Summed RSS can count shared pages more than once. Queue counts exclude the active writer and decoder. Timing history and offline analysis memory grow with the test duration.
* **Bottlenecks.** An interruption is the interval between successive publications. Availability is measured before pacing. A deadline miss means the image was unavailable 2.25 s after its scheduled source time. The receiver decoded 4K and published a 1080p preview. The fixed pacing replay uses the measured ready times, the same original deadlines and a 25 ms minimum interval. It assumes zero publication work and scheduling delay. This estimates how the old publisher would have handled identical arrivals. Browser paint and live camera encoding remain unmeasured.
* **Security.** FIPS mode was enabled with SELinux enforcing. Nodes ran under `container_runtime_t` in one lab account. The experiment retained separate signed ML-DSA-65 and ML-KEM-768 setups, AES-256-GCM endpoint protection, sequence and digest checks, SQLite integrity and queue drain. No FIPS certification is inferred. Loopback custody replies have no independent signature. Disabling BP custody preserves TCPCL acknowledgments and persistent local queues.
* **Deployment.** Feedback uses a shared monotonic clock and private files. A distributed deployment needs authenticated telemetry and clock mapping. The 400 ms reserve was tested only with local feedback. The load averages and different selected streams limit conclusions from a single pass per mode. Storage includes retained evidence, video copies and database sidecars.

## Reproduction

Follow the [adaptive setup](lunar13-adaptive.md) to create private guest runtimes with the same native binaries and 4K camera fixtures. The control ran code from `a8b7531` plus the monitor and stage timing probes. To reproduce its original blocking query in a **disposable copy** of the revised driver, change the live `await aio.to_thread(held, work, nodes)` back to `held(work, nodes)` and replace the two Rust SQL string fragments with `"SELECT COUNT(frame)+(SELECT count(*) FROM report_handoff) FROM records"`. Keep `LUNAR_HEADROOM_MS` unset for that control. Store this copy as `original` alongside the unchanged `stage` directory. Each runtime needs the same three camera fixtures and the lower-rate variant.

Use the Rust repository at `aa7f850` in `stage` and `original`. Export `c2cff0b` under a fresh `rust/` in a private build area. From its parent, apply `demo/lunar/lab.patch` then `demo/lunar/crew/independent.patch` with `git apply --include='rust/*'`. Use the cFE flags and native Rust make invocation from `demo/lunar/run.sh` on this export. Copy `stage` to `rebuilt` and replace only `runtime/mission/target/rust_bpnode_app.so` there with the release output. Repeat as `steady` with the make override `BPNODE_FEATURES="--no-default-features --features software,pq,tcpcl,handoff-batching"`. Use fresh run directories and leave the installed COSMOS service untouched.

```bash
set -eu
umask 077
export LUNAR_UHD=1 LUNAR_PREVIEW_HD=1 LUNAR_ADAPTIVE=1
export LUNAR_QUEUE_LOW=32 LUNAR_QUEUE_HIGH=56 LUNAR_RECOVERY_S=2
export LUNAR_PLAYOUT_MS=2250 LUNAR_BUFFER_SLOTS=32
export LUNAR_RUST_PACE_MS=0 RTP_BATCH_MS=100 CREW_SECONDS=180
run_pass() {
    mkdir "$1"
    LUNAR_CUSTODY="$2" bash "$3/crew/pass.sh" "$PWD/$1" >"$1.log" 2>&1
}
unset LUNAR_HEADROOM_MS LUNAR_STRETCH_MS RUST_BPNODE_TCPCL_TRACE
run_pass control 1 original
export LUNAR_HEADROOM_MS=400
run_pass with_ct 1 stage
run_pass no_ct 0 stage
RUST_BPNODE_TCPCL_TRACE=1 CREW_SECONDS=44 run_pass trace 1 stage
RUST_BPNODE_TCPCL_TRACE=1 CREW_SECONDS=120 run_pass trace120 1 stage
run_pass final_on 1 rebuilt
run_pass final_off 0 rebuilt
RUST_BPNODE_TCPCL_TRACE=1 CREW_SECONDS=60 run_pass tracefix 1 rebuilt
export LUNAR_STRETCH_MS=400
run_pass steady_on 1 steady
run_pass steady_off 0 steady
```

Run the reducer outside timed periods, before discarding the camera fixtures or Houston receipts. It enforces both background hashes, repeats each feedback decision, validates the selected VP9 bytes, times both read-only SQL queries on the same control stores and checks that every original media identity traversed five stages.

```bash
export PYTHONPATH="$PWD/stage"
python3 -B -m unittest crew.test_adaptive
python3 -B -m crew.compare_stalls >lunar13-stalls.json
```

The reducer maps the directories `with_ct` and `no_ct` to `guard_on` and `guard_off`, `final_on` and `final_off` to `retry_on` and `retry_off`, and `steady_on` and `steady_off` to the reported `with_ct` and `no_ct`. Run `python3 -B demo/lunar/crew/test_results.py` from the integration root after updating the evidence under `docs/`. Raw workspaces include clear video and temporary keys. Only reduced evidence belongs in the repository. These lab tools use Apache-2.0. Media and third-party components retain their own terms.
