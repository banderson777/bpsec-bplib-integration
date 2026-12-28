# Live RTP video from the lunar suit to Houston

AlmaLinux 10.3 · 28 December 2026 (guest clock) · [Measurements](lunar-live.json) · [Topology and custody model](lunar11.md)

The full 11-node lab delivered a 30-second video at playback speed. In the installed qualification run Firefox started at **3.963 s**, finished at **33.929 s** and reported **900 frames, zero dropped frames and zero rebuffer events**. The first complete RTP frame reached Houston at 1.481 s. The browser stayed 3.926–3.967 s behind the source clock, averaging 3.946 s. This is delayed live viewing of paced media, including startup buffering. The sender used an existing clip in place of a camera. Sensor capture and a real-time encoder would add latency.

## Watch a pass on the VM

1. Log into [COSMOS](http://127.0.0.1:2900/) on the guest. Refresh the menu with Ctrl+Shift+R and open **Lunar Live**. Leave the tab visible.
2. In a guest terminal run `~/dtn-moc/lunar-live/pass.sh`. It prints a prompt when ready. Use an idle lab. The experiment temporarily replaces the normal BPNode monitor and restores it after the pass.
3. Within one minute click **Watch live**. Leave the terminal open until it reports completion. The source starts after the browser connects, the nodes boot and the telemetry probe succeeds.
4. **Replay last pass** plays the archived first successful qualification stream. This static copy stays fixed across manual runs. The [direct tool](http://127.0.0.1:2900/tools/staticlunarlive/index.html) also works inside the guest. The installed verification run is saved in `~/Videos/Houston-RTP.webm`. **Lunar Video** still provides the original file replay.

The HTTP listener runs only for a test, binds to guest loopback and checks the COSMOS origin. The public test clip in the static tools bucket is readable locally without login. The media endpoints and the host are trusted lab components. Keep them isolated. Operational imagery requires authenticated access and protection of local media paths.

## What changed

* **Source.** FFmpeg prepared a silent 960 × 960, 30 fps VP9 rendition targeting 3 Mbps. The guest's GStreamer pipeline reads it at source speed and sends actual RTP/UDP datagrams on loopback port 46720. The installed browser supports VP9/WebM. H.264 and H.265 were not qualified. The source file's original average rate was 19.67 Mbps including audio. This experiment did not achieve that rate.
* **Bundle creation.** A standalone [Rust adapter](../demo/lunar/rtp_input.rs) groups complete RTP datagrams, with two-byte lengths, into at most 7,580 bytes or a nominal 60 ms batch. A 5 ms receive poll bounds idle flush checks. It verifies one fixed-profile RTP v2 stream with payload type 96, stable peer/SSRC and consecutive sequence numbers including rollover. It publishes numbered BPD1 records by rename to C BPNode's existing streaming input. EOF follows sender completion. This profile fails on local packet gaps, without concealment or forward error correction.
* **Rover.** The live launcher allows 128 outstanding TCPCL custody offers at each Rust relay. The existing file profile defaults to 32. The larger bound lets forwarding progress while earlier reports are aggregated. It does not extend custody timers or release records early.
* **Houston.** The old file case accumulated 9,605 parts in one segment. The C publication path repeatedly checked the prefix of the receipt set and needed the last part to publish. Each streaming bundle is an independently authenticated single-part segment. The [C output adapter](../demo/lunar/rtp_output.c) reads the next atomically published segment only, checks RTP framing and sequence, and emits ordered UDP packets on loopback port 46721. Final file validation and durable receipt barriers remain enabled. Media playback can begin before the final archive check.
* **Player.** GStreamer depayloads and remuxes VP9 to a growing WebM, using the 90 kHz RTP timestamps. A [loopback bridge](../demo/lunar/hub.py) sends it to the COSMOS iframe over HTTP on port 46880 after the configured media preroll. This follows the streaming pattern of HDTN's source and receiver. These new adapters are lab processes outside the BPNode binaries. HDTN participated as a ground forwarder.

## Throughput and processing

Single 16 MiB controls used the original multipart file driver, three-second contact slots and encrypted persistent custody. The shared guest and changing ground routes introduce variation. These controls diagnose constraints, with no statistical claim of a fixed speedup.

| Control | File Mbps | Delivery s | Rover egress span s | Peak rover records |
|---|---:|---:|---:|---:|
| Baseline, 32 slots | 5.606 | 23.94 | 22.32 | 954 |
| Rust handoff batching | 5.040 | 26.63 | 19.11 | 1,387 |
| 2 ms queue rescan while slots free | 5.531 | 24.26 | 22.67 | 942 |
| 128 slots, original rescan | 7.062 | 19.01 | 17.08 | 53 |

In the traced 32-slot rescan trial the rover spent 11.043 s in 452 full-window waits. The 128-slot trace showed none. The larger window improved observed file goodput by 26% over baseline. The unsuccessful batching and polling variants were left out of the deployed build. The media rate was chosen below sustainable forwarding throughput, with space for keyframe bursts and retransmissions. In the installed live run the rover forwarded at source cadence and peaked at 21 pending records.

## Playback and delivery evidence

| Run | Preroll s | First browser sample s | End s | Browser drops / 900 | Rebuffers |
|---|---:|---:|---:|---:|---:|
| First full live pass | 2.5 | 3.996 | 33.993 | 0 | 0 |
| Short-buffer diagnostic | 0.8 | 2.696 | 32.715 | 33 | 0 |
| Installed verification | 2.5 | 3.963 | 33.929 | 0 | 0 |
| Manual launcher smoke pass | 2.5 | 4.001 | 33.937 | 1 | 0 |

Firefox was driven in a temporary headless session inside the signed-in tool. The browser was sampled about every 100 ms. First playback is the first observation with advancing media time and a decoded frame. Rebuffers count waiting events after playback begins. The manual path was exercised with a separate browser driver. It passed transport and telemetry checks but missed the automated zero-drop criterion by one frame. Complete RTP delivery does not guarantee frame-perfect display on a shared VM. The short-buffer diagnostic also missed the BPNode telemetry gate because the packaged launcher omitted the live monitor setting. This was corrected before installed verification. Earlier pilots caught an empty payload assembly error, burst loss on UDP, a port readiness timeout and a mux startup ordering error. These pilots were excluded from successful measurements.

The installed run sent 10,069 RTP packets in 1,646 media segments plus setup and EOF. Transmission ended at 30.029 s. The last RTP frame arrived at 31.465 s, durable completion was observed at 31.561 s, and all custody stores drained by 33.094 s. Browser playback overlapped reception. End-to-end goodput including two-byte packet lengths was 2.926 Mbps measured from release to durable completion. The 30 s source was paced, so this figure is not a capacity measurement.

The same 11 processes ran concurrently for all eight scheduled contacts. The orbital and ground pairs were 4→7, 6→10, 5→8, 6→9, 4→7, 6→10, 4→8 and 5→9. Each change had packets in flight. The [visibility model](lunar11.md) compresses gaps between passes to four-second reservations, while propagation uses real wall time. Timers stayed at six seconds on orbiters and one second elsewhere. HDTN and µD3TN forwarded media with custody retained at the orbiter until Houston's report. The other stations took custody. A long actual blackout exceeding buffered media will interrupt playback.

## Seven deployment measures

**CPU and memory.** 345 sampled intervals cover the installed run including drain. Process CPU is elapsed-time weighted, with one core equal to 100%. The 11 processes averaged 28.13% of one core together. Combined initial RSS was 220.89 MiB and mean RSS was 253.94 MiB, counting shared mappings per process. These numbers exclude the switch, adapters, media tools, COSMOS and browser. The JSON includes min/mean/max process samples, threads, pending records, host load and all directed links.

| Node | Mean CPU % | Peak CPU % | Initial RSS MiB | Peak RSS MiB | Peak threads | Peak pending |
|---|---:|---:|---:|---:|---:|---:|
| 1 Suit, C | 5.55 | 27.47 | 24.50 | 30.62 | 25 | 17 |
| 2 Rover, Rust | 4.41 | 27.47 | 11.86 | 18.21 | 18 | 21 |
| 3 Moonbase, C | 3.62 | 19.89 | 24.67 | 26.04 | 26 | 63 |
| 4 Orbiter, C | 2.36 | 19.90 | 24.87 | 27.28 | 26 | 172 |
| 5 Orbiter, C | 1.88 | 19.79 | 24.65 | 27.03 | 26 | 144 |
| 6 Orbiter, C | 2.62 | 19.40 | 24.73 | 26.98 | 26 | 147 |
| 7 White Sands, HDTN | 0.31 | 9.96 | 21.97 | 31.15 | 22 | — |
| 8 Weilheim, µD3TN | 0.11 | 9.94 | 2.52 | 2.52 | 11 | — |
| 9 Madrid, C | 1.77 | 19.88 | 24.91 | 25.93 | 26 | 24 |
| 10 Canberra, Rust | 1.48 | 19.83 | 11.70 | 12.95 | 18 | 33 |
| 11 Houston, C | 4.01 | 29.84 | 24.52 | 30.30 | 26 | 0 |

**Adjacent latency and bandwidth.** The observed flight delay includes switch timer jitter. ACK measures the time to local receiving TCPCL confirmation including queueing. The external station turnaround for native HDTN UDP was 0.239 / 0.450 / 8.547 ms and for µD3TN MTCP was 0.249 / 0.466 / 2.856 ms (min / mean / max). The actual RTP frame delay from nominal source PTS to Houston depayload input was 1.351 / 1.456 / 1.713 s.

| Leg | Records | Model ms | Observed ms | Mean ACK ms | Efficiency % | Forward BP Mbps min / mean / max |
|---|---:|---:|---:|---:|---:|---:|
| 1 → 2 | 1,648 | 0.003 | 0.061 | 2.87 | 94.70 | 0.020 / 3.117 / 3.717 |
| 2 → 3 | 1,648 | 0.060 | 0.816 | 10.93 | 95.50 | 0.143 / 3.118 / 3.778 |
| 3 → 4 | 693 | 1.001 | 1.256 | 8.43 | 92.35 | 0.000 / 1.317 / 3.914 |
| 3 → 5 | 340 | 1.001 | 1.282 | 15.31 | 91.51 | 0.000 / 0.640 / 3.605 |
| 3 → 6 | 678 | 1.001 | 1.283 | 11.45 | 93.21 | 0.000 / 1.277 / 3.722 |
| 4 → 7 | 438 | 1257.560 | 1258.101 | — | 95.41 | 0.000 / 0.831 / 3.533 |
| 4 → 8 | 232 | 1261.189 | 1261.743 | — | 95.56 | 0.000 / 0.443 / 3.592 |
| 5 → 8 | 214 | 1261.177 | 1261.710 | — | 95.53 | 0.000 / 0.405 / 3.359 |
| 5 → 9 | 111 | 1259.370 | 1259.956 | 1265.31 | 95.48 | 0.000 / 0.208 / 3.191 |
| 6 → 9 | 215 | 1259.265 | 1259.830 | 1267.54 | 95.50 | 0.000 / 0.406 / 3.473 |
| 6 → 10 | 446 | 1258.556 | 1259.066 | 1262.36 | 94.67 | 0.000 / 0.840 / 3.776 |
| 7 → 11 | 438 | 7.733 | 8.253 | 20.80 | 95.21 | 0.000 / 0.832 / 3.614 |
| 8 → 11 | 446 | 58.740 | 59.281 | 74.07 | 95.55 | 0.000 / 0.848 / 3.721 |
| 9 → 11 | 326 | 53.986 | 54.528 | 74.65 | 95.51 | 0.000 / 0.583 / 3.384 |
| 10 → 11 | 446 | 95.000 | 95.534 | 108.42 | 95.50 | 0.000 / 0.840 / 4.012 |

The five legs carried 61,142,736 BP bytes including 162,127 reverse bytes. Five times the unique 11,523,710 RTP bytes divided by that total gives 94.24% network BP efficiency. Per-link efficiency credits distinct framed application bytes per link. Forward rates include idle seconds. These exclude CLA framing and lower-layer headers. The native UDP/MTCP adapters are attached to a TCPCLv4 switch. The data cannot be used as comparative physical CLA line rates.

**Bottlenecks and resources.** See the controlled runs above. The installed run peaked at 172 messages in simulated flight. The temporary run used 127 MiB after shutdown, including 38,248,968 apparent bytes of database files and sidecars. The compact runtime is about 39 MiB in addition to shared dependencies. A connectivity outage can grow disk queues. Bound the window and media rate to the platform. The lab collects per-packet data and has a 100,000-segment limit. It has no indefinite storage rotation. HDTN logged a UDP shutdown error and µD3TN logged an MTCP termination error after delivery. The switch counted two rover and seven Canberra session closes.

**Security and verification.** The FIPS flag was 1 and SELinux was Enforcing. The inherited combined profile uses ML-KEM-768, ML-DSA-65, AES-256-GCM and HMAC-SHA-512. Only endpoints hold private media material. The installed run passed all 12 signed-package rejection checks, receipt comparison, endpoint package equality, eleven SQLite integrity checks and fresh COSMOS housekeeping before and after transmission and after service restoration. The received framed UDP SHA-256 matched every ordered BPD1 payload concatenated at the source,
`76cea759983ed85a43c4fd2554c61376e70fa02dca4f021e06b6cefd85732e94`.
Post-run comparison is separate from BP verification at Houston. No claim of flight certification, individual SELinux domain confinement or authenticated RTP on untrusted local networks is made.

## Reproduce

Use the disposable source exports, guest libraries and rootless MOC installation in [the eleven-node instructions](lunar11.md). The experiment used integration d7eea7a with its pinned submodules, Rust aa7f850, µD3TN 4805f05 and the same HDTN binary. The executable HDTN tree must remain available under HDTN_ROOT. Install GStreamer with matroskademux, vp9parse, rtpvp9pay, rtpvp9depay, webmmux and UDP support, Python GObject bindings and Firefox. Use an idle development guest. The automated viewer needs its existing local COSMOS operator credential.

Encode on the host and copy only the prepared WebM to the fresh guest build directory as `$T/suit.webm`. The tested rendition contained 11,400,621 bytes with SHA-256 `98e025fab7111001e202481dd3e98e76cced8bf97264936e31d1d7a825732025`. GStreamer paces playback. Its short per-packet yield reduces UDP bursts on this VM.

```bash
ffmpeg -nostdin -xerror -i client-test/moon-30s.mp4 -an -c:v libvpx-vp9 \
  -deadline realtime -cpu-used 5 -row-mt 1 -threads 4 -g 30 -lag-in-frames 0 \
  -b:v 3000k -minrate 3000k -maxrate 3000k -bufsize 1500k suit.webm
```

On a fresh guest, from the checkout containing the new kit, with T exported, use

```bash
bash demo/lunar/run.sh --live
bash demo/lunar/liveplayer/install.sh
~/dtn-moc/lunar-live/pass.sh --verify
```

The install step creates a new runtime directory and does not replace an existing installation. The player installer without an argument installs only the live view. Its optional argument is the completed archived qualification work directory with the pinned replay digest. The media is excluded from Git. The full build and launch commands were exercised in stages. The new combined build wrapper was syntax checked. The installed launcher was exercised through both entry points. The automated run also validates a real Firefox session. The console prints a private workspace containing the metrics, packet and playout summaries, video, credentials generated for the test and browser observations. Retire this directory after saving reviewed evidence. The default manual invocation automatically retires its directory on exit.

The launcher controls the Rust window with `LUNAR_CUSTODY_WINDOW` (128), source grouping with `RTP_BATCH_MS` (60), playback with `PREROLL_S` (2.5) and the base contact port with `CONTACT_BASE`. The two UDP ports and HTTP listener are fixed for a single lab. The live checks require the specific 900-frame profile. No continuous physical camera, microphone or H.26x encoder was tested. For camera integration, supply an equivalent paced RTP source and revise the finite-frame termination checks. An H.264/H.265 path also needs matching depayload, packaging and browser decoder support.

New code and documentation are available under [Apache 2.0](../LICENSE). Third-party software and media retain their own terms.
