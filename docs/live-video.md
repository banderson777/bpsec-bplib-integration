# Three simultaneous helmet cameras in COSMOS

Open **Live Video** in the left menu of [COSMOS on AlmaLinux](http://127.0.0.1:2900/).
Choose **Start simulation**. If the menu or page still shows the old version, press Ctrl+Shift+R.
The [direct channel](http://127.0.0.1:2900/tools/staticlivevideo/index.html) also runs in guest Firefox.
See the [4K30 operator guide](lunar-wall.md) for the three 1080p panels, live path display,
compressed reports, verification and limitations.

## Historical 20 fps implementation

Three independent simulated camera processes send distinct, repeating scenes from the supplied 30 s and 8 s clips at 20 fps, 512 × 384, VP9 video only.
They show the habitat approach, surface sampling and rover operations. These are looped work scenes, not physical cameras.
The Rust ingest and C Houston publisher run in three-source mode, with separate RTP SSRCs 1001–1003 and wrap-aware sequence checks.
The [13-node channel](lunar13.md) gives each camera its own C BPNode, encryption keys, persistent custody,
transport connection and output queue. The three routes share the rover and downstream network.
Houston checks the source, session and camera identity before releasing each view.

The Rust adapter groups complete RTP datagrams for up to 15 ms nominally or 7,580 bytes.
The Houston endpoint authenticates and persists each segment before the C adapter forwards its packets.
Each decoder publishes a JPEG as soon as a complete frame can be decoded. There is no file-completion gate or 2.5 s preroll.
JPEG is only used between Houston and the local browser. The surface transport remains compressed VP9/RTP.
The browser retains the newest waiting frame and can skip intermediate frames when busy. It never plays a backlog from the beginning.
A first picture requires enough packets to decode the first keyframe. Cold start includes node startup and a new post-quantum setup.

## Verification on AlmaLinux 10.3

The [earlier measurements](lunar13-comparison.md) cover the independent sources, 180 seconds of video and a separate COSMOS browser run.

### Historical eleven-node test with one shared C source

[Recorded metrics](live-video.json) cover the first signed-in browser test on 28 December 2026, including all eleven processes, directed links, route changes and queue occupancy.
First draw is a Firefox canvas update measured relative to the start of transmission. It excludes browser login and node initialization.
Timing is approximate, using the guest's wall-to-monotonic offset.

| Camera | First RTP at Houston | First decoded frame | First browser draw | RTP packets | Decoded frames |
|---|---:|---:|---:|---:|---:|
| 01 Habitat | 1.432 s | 1.456 s | 1.462 s | 3,298 | 723 |
| 02 Sampling | 1.426 s | 1.447 s | 1.455 s | 3,296 | 724 |
| 03 Rover | 1.451 s | 1.512 s | 1.527 s | 3,164 | 723 |

The senders ran for 36.257 s. Delivery completed at 37.682 s and persistent custody drained at 39.725 s.
The framed RTP digest matched on both ends. All three streams passed the source/decoder count check.
Firefox painted 632–636 frames per view by the time the live frame numbers reached 649–650 before disconnect.
The receiver is optimized for freshness, so browser paint counts can be lower than decoded frame counts.
In a separate join test, the first viewer was at frames 211–212. After 1.5 s a second viewer was already at frame 242 on all cameras.
Selecting Astronaut 02 moved it to the primary panel without restarting any stream.
An accelerated renewal test with a 26 s campaign setting observed two distinct pass IDs on every camera and maximum inter-picture gaps of 255, 287 and 295 ms at the HTTP client.
The final installed build then decoded all 725 frames from each of the three cameras. Its first browser draws were 1.569, 1.520 and 1.512 s after release. The sender stopped at 36.389 s and custody drained at 39.365 s.
Shared VM load can change these figures.

## Operation and reproduction

The user service `lunar-video.service` listens on guest loopback port 46881 and checks the COSMOS origin.
It shares one running campaign between up to four viewers. It starts an overlapping replacement before the 180 s campaign ends,
switches when all replacement feeds have pictures and allows the previous custody queues to drain.
Up to two isolated thirteen-node networks can run during this interval. Budget extra disk space and CPU accordingly.
When viewers leave, the current source winds down after at least 17 s of capture for route coverage.
Private temporary folders are retired after each run. The latest completed metrics are in
`$XDG_RUNTIME_DIR/lunar-crew/last.json`. An interrupted service or a crash can leave private working data under `/var/tmp/crew-live-*`.
The regular MOC service stays active. The separate telemetry takeover probe is disabled on this path, recorded as `cosmos: false` in the base mission data.
The dedicated live channel was verified separately in the signed-in interface.
Use synthetic, non-sensitive imagery on this trusted VM. The local HTTP origin check is not viewer authentication.

To install on a fresh matching guest, provision the [single-camera runtime](lunar-live.md) first.
Build the [independent crew profile](lunar13.md) with --crew and keep T exported for the installer. It reuses the single-camera dependencies and copies the rebuilt C and Rust applications. It also needs GStreamer RTP packetization and VP9 decoding,
JPEG encoding, Python GObject bindings, rootless Podman and the existing HDTN build.
Generate the simulated sources on a host with FFmpeg and libvpx, from the repository root.

```bash
bash demo/lunar/crew/encode.sh demo/lunar/cameras
for i in 1 2 3; do
    for rate in 1600 2400; do
        bash demo/lunar/crew/encode_uhd.sh "demo/lunar/cameras/$i-$rate.ivf" "$rate" 30 "$i"
    done
done
```

Copy the resulting camera directory and the demo/lunar source directory to the guest, preserving that layout.
From the guest checkout, in an idle lab, run the installer once.

```bash
bash demo/lunar/crew/install.sh
systemctl --user status lunar-video.service
```

The standalone adapter tests use local UDP ports in their own lab network. Build both executables next to the tests and run without setting LUNAR_CREW.

```bash
cd demo/lunar
rustc --edition=2021 -O -D warnings rtp_input.rs
cc -Wall -Wextra -Werror -std=c11 -O2 rtp_output.c -o rtp_output
python3 test_media.py
```

The seven tests include per-suit port and SSRC binding, single-stream compatibility, interleaving, sequence rollover, invalid source IDs, gaps, malformed records and local datagram backpressure.
New code is under [Apache 2.0](../LICENSE). The original footage and dependencies retain their own terms.
