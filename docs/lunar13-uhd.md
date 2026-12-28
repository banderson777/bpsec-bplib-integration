# 4K video from the lunar surface to Houston

**The 13-node network delivered every frame at both custody settings.** Time to a live picture differed substantially. At a 5 Mbps encoder target the noncustodial preview stayed near 1.5 seconds. With custody the first and last ten-second means were 1.59 and 2.59 seconds. The slowest frame arrived after 3.49 seconds. During the custody run 33.6% of UHD frames missed a two-second deadline, versus 0.42% without custody.

**For this testbed, start with 3.2 Mbps if the live feed needs custody.** The reduced-rate UHD pass held near 1.53 seconds and delivered 98.4% of frames by two seconds. Picture cadence still varied. A higher-rate stream without custody had the fewest two-second deadline misses, with less protection against disruption.

![Preview delay and rover backlog by run](lunar13-uhd.svg)

## Three-minute measurements

One 3840×2160 stream plus two 512×384 background cameras ran at 20 fps. The UHD footage was upscaled from an existing lunar simulation. Houston decoded 4K and generated a 1080p monitoring preview. Timings end at preview publication on the guest, before a browser reads the image. Rates in column headings are VP9 encoder targets. [Measurements](lunar13-uhd.json) include per-camera and per-link results.

| UHD feed | 5 Mbps on | 5 Mbps off | 3.2 Mbps on |
|---|---:|---:|---:|
| Framed RTP offered, Mbps | 5.232 | 5.232 | 3.464 |
| Frames delivered | 3600 | 3600 | 3600 |
| First picture after release, s | 1.83 | 1.676 | 1.587 |
| Mean time to decoded 4K, s | 1.916 | 1.538 | 1.525 |
| Mean time to preview, s | 1.921 | 1.542 | 1.529 |
| Median, s | 1.717 | 1.500 | 1.494 |
| 95th percentile, s | 2.854 | 1.822 | 1.798 |
| Maximum, s | 3.488 | 2.173 | 2.441 |
| First / last 10 s mean, s | 1.586 / 2.586 | 1.485 / 1.487 | 1.488 / 1.481 |
| Frames later than 2 s / 3 s from schedule | 1208 / 88 | 15 / 0 | 59 / 0 |
| Published frames/s | 19.91 | 20.01 | 19.99 |
| Intervals over 100 / 250 / 500 ms | 312 / 22 / 3 | 285 / 23 / 1 | 278 / 19 / 0 |
| Longest publication gap, ms | 573.5 | 505.1 | 495.9 |
| Decode after final RTP packet, mean ms | 12.60 | 10.41 | 10.44 |
| Preview processing, mean ms | 4.49 | 4.36 | 4.52 |
| Largest preview record, bytes | 231647 | 231647 | 232431 |

| All three feeds | 5 Mbps on | 5 Mbps off | 3.2 Mbps on |
|---|---:|---:|---:|
| Application goodput, Mbps | 6.649 | 6.686 | 4.931 |
| Unique bytes | 151,897,596 | 151,897,596 | 112,106,886 |
| Original records including setup and EOF | 21517 | 21519 | 15997 |
| Reverse BP transmissions | 29290 | 0 | 22423 |
| Total BP traffic, MB | 796.56 | 792.42 | 588.102 |
| Peak pending at rover | 197 | 62 | 45 |
| Peak in flight | 344 | 227 | 300 |
| Last delivery / first drain, s | 182.765 / 183.521 | 181.761 / 181.983 | 181.877 / 183.245 |
| Node CPU, weighted % | 49.60 | 30.56 | 40.65 |
| Node CPU, min / mean / max % | 0.00 / 49.62 / 128.08 | 0.00 / 30.53 / 79.98 | 0.00 / 40.66 / 99.48 |
| Node RSS, min / mean / max MiB | 271.28 / 340.92 / 353.45 | 270.32 / 345.78 / 409.21 | 270.72 / 380.91 / 451.77 |
| UHD receiver CPU seconds | 78.62 | 78.67 | 71.15 |
| Peak UHD receiver RSS, MiB | 110.01 | 110.31 | 113.68 |
| SQLite files / workspace, MiB | 151.9 / 697.5 | 105.9 / 651.0 | 118.1 / 534.3 |
| VM load average at end, 1 / 5 / 15 min | 5.37 / 3.54 / 2.24 | 2.61 / 3.21 / 2.36 | 4.09 / 3.81 / 2.77 |

| Link means in ms · efficiency | 5 Mbps on | 5 Mbps off | 3.2 Mbps on |
|---|---:|---:|---:|
| Suits → rover | 0.080–0.101 · 94.76% | 0.069–0.074 · 95.86% | 0.073–0.089 · 94.72% |
| Rover → Moonbase | 0.583 · 95.57% | 0.659 · 95.85% | 0.675 · 95.54% |
| Moonbase → orbiters | 1.363–1.366 · 95.56% | 1.210–1.227 · 95.85% | 1.327–1.348 · 95.52% |
| Orbiters → ground | 1258.389–1262.054 · 95.35% | 1258.121–1261.970 · 95.85% | 1258.177–1261.902 · 95.31% |
| Ground → Houston | 8.352–95.731 · 95.49% | 8.300–95.656 · 95.80% | 8.404–95.697 · 95.47% |

## Why delay varied

At full rate the measured latency difference averaged 379 ms. The last-packet-to-publication stages accounted for only about 2.3 ms of that difference. Most of the added time had accumulated before the final packet reached the Houston decoder. Rover queue depth and same-second mean frame latency moved together (Pearson r = 0.79 with custody and 0.72 without, sampled roughly every five seconds). This supports investigating the shared forwarding path. Queueing elsewhere and changes in VM load could also contribute. The final one-minute guest load average was 5.37 for custody versus 2.61 without, on four vCPUs.

All three feeds saw the delay. The smaller cameras averaged 1.93–1.94 seconds with custody and 1.56 seconds without. At the rover the higher-rate tests offered roughly 120 records/s. A sustained backlog of 120 records at that service rate represents about one extra second of waiting. The ordinary 50 ms frame interval was frequently exceeded even when average output reached 20 fps. A viewer may see short freezes followed by rapid updates.

### Rate and image quality

The 3.2 Mbps trial kept the resolution, contact plan, timers and custody policy. It reduced the total record rate to about 89/s, cut peak rover backlog from 197 to 45 and had zero media repeats. The ten-second mean delay ended within 7 ms of where it started. Its 95th percentile fell by 1.06 seconds compared with full-rate custody. Even this run had 19 gaps longer than 250 ms. This is evidence of useful headroom at the lower rate on this platform, with no claim that it is a universal threshold.

On the encoding host I compared all 200 frames of each VP9 fixture against the same upscaled 20 fps reference using FFmpeg’s SSIM filter before preview scaling. Overall similarity was 0.9795 at 5 Mbps and 0.9726 at 3.2 Mbps. Luma similarity was 0.9709 and 0.9608. Higher means closer to this reference. These scores do not establish whether fine details needed for a crew task would survive at the lower bitrate. The source itself lacks native UHD detail.
## Where to improve next

* For a live-only display, evaluate noncustodial video with a short timestamp-aware playout buffer and a freshness limit. At the higher bitrate, a fixed 2.25-second deadline from the nominal camera clock covered every published noncustodial UHD frame in this trial. A two-second deadline missed 15 frames. A buffer trades delay for smoother playback. These are retrospective deadline counts, not a tested browser policy.
* For irreplaceable evidence, keep custody and a local full-quality archive. A separate lower-rate preview can adapt to the rover backlog. If higher-rate custody is required, instrument time from durable admission through handoff, downstream TCPCL confirmation and durable release. Evaluate bounded concurrent outstanding transfers and group commits with restart and loss tests. The current simulator sends one transfer at a time per local session and waits for confirmation.
* Before sizing flight hardware, repeat with a native UHD source, real-time encoding, simultaneous UHD cameras, loss and blackouts, and a measured display client. For full-resolution viewing, send compressed video directly to the player or retain a separate UHD playback path. The current JPEG preview can exceed the channel cap even when the DTN transfer succeeds.
## What changed in the lab

The initial 20-second custody trial used the previous 3 ms Rust worker pace, 15 ms RTP batching budget and full-size JPEG previews. The rover peaked at 950 pending records. Mean UHD delay jumped from 2.44 to 8.87 seconds between the first and last five seconds. In the initial 40-second trial without custody the rover still peaked at 926 pending. Mean delay rose from 2.54 to 7.69 seconds across the first and last ten seconds. Disabling custody alone did not keep up. Of 800 full-resolution preview records, 776 exceeded or equaled the channel’s 524,288-byte rejection threshold.

Two development passes stopped on the Houston local UDP sequence check. The first used custody with the original configuration for 40 seconds. A 20-second trial at 1 ms Rust pacing with a reduced preview also failed. The discontinuities were detected at the local receiver after the DTN endpoint. The checks stayed enabled. No failed run was included in the full-pass statistics.

For the full passes I changed only the private test setup.

* Allowed the Rust workers at the rover and Canberra to proceed without the configured 3 ms delay. Existing retry timers were unchanged.
* Raised the RTP assembly time budget from 15 to 100 ms while keeping the 7,580-byte payload bound. Full batches still leave immediately. This reduces per-record work at the expense of a longer potential wait for small frames. The successful 20-second pilot used 2,399 records versus 2,942 for the same payload in the initial custody run, an 18.5% reduction.
* Requested a 212,992-byte UDP receive buffer per view and increased the UHD decoder input queue threshold from 256 KiB to 2 MiB. After full 4K decoding, Houston scaled only the preview to 1920×1080 before JPEG encoding. The existing viewer size limit stayed intact.

The changes were evaluated together. The runs locate a forwarding backlog and a separate display-size constraint. They do not isolate the effect of each tuning parameter or identify a single SQLite, network or scheduler operation as the cause.
## Security, reliability and deployment

The full-rate passes delivered the same 151,897,596 bytes across three independently keyed streams, including 99,882 UHD RTP packets. Their SHA-256 values match. Deadline-based packing produced a two-record difference in the background streams. The contact controller saw 46 contact slots in each pass, including the final drain. All four stations and three orbiters handled traffic.

* The guest reported FIPS mode 1 and SELinux Enforcing. Node processes ran under `container_runtime_t` in an isolated network. Session setup used the experimental ML-DSA-65 and ML-KEM-768 profile with endpoint AES-256-GCM protection. The driver checked separate keys and pins, endpoint setup, original bytes, RTP continuity, unique streams, frame counts, SQLite integrity and queue drain. This is functional evidence in a shared lab account. It does not establish FIPS certification or independent signatures on the loopback custody reports.
* Custody was required on supported paths when enabled. All 21,517 orbital offers were accepted with no orbital repeats. First positive reports averaged 158 ms and peaked at 359 ms. Two media repeats appeared between Madrid and Houston. There were no suit-to-rover repeats. Custody off forbade custody blocks and reverse control messages. No local transfers remained unconfirmed. The native logs include connection resets and end-of-stream messages across link turnover and shutdown. Payload and storage checks passed.
* BP traffic differed by only 0.52% between modes. Removing custody reduced measured node CPU by 38.4% and SQLite file size by about 30%. Peak node RSS actually rose without custody. The HDTN station accounted for much of that difference, reaching 131 MiB versus 53 MiB. A single run per setting on a shared machine cannot establish a stable memory difference.
* TCPCLv4 carried the C and Rust paths. The external White Sands UDP and Weilheim MTCP bridges added roughly 0.5–0.6 ms apiece on average in the full-rate runs. At the Houston leg their BP efficiencies were 95.34% and 95.56% with custody, 95.63% and 95.86% without. The measured ~1.26 s Earth leg remains the largest unavoidable modeled delay.
## Test design

Three C suit sources sent independent, live-paced VP9/RTP streams on the same simulated lunar network. Suit 1 sent 3840×2160 at 20 fps. The two background cameras remained at 512×384 and 20 fps. A Rust rover, C Moonbase, three C orbiters, White Sands (HDTN), Weilheim (µD3TN), Madrid (C), Canberra (Rust) and Houston (C) ran concurrently. Each bundle traversed five forwarding stages. The contact simulator used four-second slots, accelerated orbital handovers and modeled Earth propagation. No deliberate outage or RF loss was added.

The available 960×960 simulation footage was center cropped to 960×540, scaled to UHD and encoded once with VP9 at a 5 Mbps target. A ten-second, 200-frame fixture looped continuously on a monotonic clock. FFprobe and the decoder output caps independently verified the resolution. The smaller feeds used the previous fixtures. The experiment measures a specific encoded workload. It leaves live camera capture, encoding load, native UHD detail, more demanding codecs and three simultaneous 4K feeds untested.

The isolated guest runs used the installed crew binaries from the previous campaign, integration base `90fd577`, on AlmaLinux 10.3 with four shared vCPUs. Both runs used the same source bytes, persistent local queues, signed setup, endpoint encryption and transport acknowledgments. BP custody added durable acceptance and reverse control messages where supported. The external HDTN and µD3TN paths remain data bridges. Local custody timers stayed at one second and the Earth-facing orbiter retry stayed at six seconds. No change was made to the installed COSMOS service.

### What the clocks measure

* Time starts just before submitting each pre-encoded frame to the camera pipeline. Houston timestamps the last RTP packet, decoded VP9 frame and atomic publication of the JPEG preview. The same VM monotonic clock covers all processes. The reducer checks equal frame counts, decoded dimensions and stage order. Intervals include bursty arrival, catch-up and the effect of handovers. Nearest-rank p95 uses all 3,600 UHD frames per full pass.
* Preview publication is the last measured point. COSMOS HTTP delivery, browser paint, live encoding and operator display latency are outside this interval. The local server samples the latest image and can skip intermediate images. Preview throughput therefore represents an upper bound for this display path.
* Goodput counts unique length-framed RTP bytes divided by elapsed time from mission release to final delivery. Offered rates divide by the camera duration. Efficiency uses those unique bytes over the stage's BP bytes including reverse traffic. Wire headers below BP are excluded. Adjacent link times measure simulator dispatch to arrival at the next queue. They exclude waiting for forwarding, reassembly and processing inside nodes.
* CPU is elapsed-time weighted with 100% equal to one vCPU. Node figures cover the 13 node processes, sampled roughly every 100 ms. Media CPU is separately measured process time and includes startup. Simulation, adapters, browser and COSMOS service costs are excluded. RSS can double-count shared pages. Workspace size includes retained evidence and video copies.
## Reproduction

Follow the 13-node build instructions in `docs/lunar13.md`. Stage a private runtime from the corresponding crew build, using the updated camera and receiver modules in this checkout. Generate the fixture on the encoding host and copy it to the guest as `main.ivf`. The reference encoding used Ubuntu FFmpeg 4.4.2. Check the fixture hashes in the JSON before comparing results from different encoder builds.

```bash
bash demo/lunar/crew/encode_uhd.sh main.ivf
ffprobe -v error -show_entries stream=width,height,r_frame_rate main.ivf
```

On AlmaLinux, use a private directory with a fresh copy of the staged runtime in `stage`. Use unique pass directories to avoid overwriting any live data.

```bash
set -eu
umask 077
cp main.ivf stage/cameras/1.ivf
export LUNAR_UHD=1 LUNAR_PREVIEW_HD=1 CREW_SECONDS=180
export LUNAR_RUST_PACE_MS=0 RTP_BATCH_MS=100
run_uhd() {
    mkdir "$1"
    LUNAR_CUSTODY="$2" bash stage/crew/pass.sh "$PWD/$1" >"$1.log" 2>&1
    python3 uhd_results.py "$1" >"$1.json"
}
run_uhd with_ct 1
run_uhd no_ct 0
```

For the lower-rate custody run, generate `bash demo/lunar/crew/encode_uhd.sh low.ivf 3200` on the encoding host. Copy it over the private `stage/cameras/1.ivf` only after the other runs finish and call `run_uhd lower_rate 1` with the same exports.

Use `demo/lunar/crew/uhd_results.py` from the source checkout. Compare the top-level hashes, pending counts, number of distinct views and per-view measurements. Keep raw run directories private as they contain transient credentials and clear video. The JSON includes the reduced timing, link and node data, fixture hashes and allocated workspace bytes. The lab scripts are available under Apache-2.0. Existing licenses apply to third-party components and source media.
