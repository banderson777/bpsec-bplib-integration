# SPDX-License-Identifier: Apache-2.0
"""Clock one simulated camera independently. Reuse short, keyframe-led work scenes."""

import json
import os
import resource
import socket
import struct
import sys
import time
from pathlib import Path

from crew.adaptive import all_uhd, atomic, bitrate_pair, camera_fps, camera_size, choose, fixture_names, source_ns, validate_ladder

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gst


def read_ivf(path, width=512, height=384, fps=20):
    """Read the trusted, bounded VP9 lab fixture."""
    with path.open("rb") as source:
        header = source.read(32)
        if (
            header[:4] != b"DKIF"
            or header[8:12] != b"VP90"
            or struct.unpack_from("<HHII", header, 12) != (width, height, fps, 1)
        ):
            raise ValueError("camera format")
        frames = []
        while prefix := source.read(12):
            length, _ = struct.unpack("<IQ", prefix)
            if not 0 < length < 200000 or len(frames) >= 600:
                raise ValueError("camera fixture size")
            frame = source.read(length)
            if len(frame) != length:
                raise ValueError("incomplete frame")
            frames.append(frame)
        if not frames:
            raise ValueError("missing work scene")
        return frames


def main():
    """Pace previously encoded frames and preserve a continuous RTP clock across loops."""
    i = int(sys.argv[1])
    root = Path(os.environ["T"])
    uhd = os.getenv("LUNAR_UHD") == "1"
    fps = camera_fps(i)
    triple = all_uhd()
    width, height = camera_size(i, uhd, triple)
    profile = os.getenv("LUNAR_BITRATE_PROFILE", "standard")
    if profile != "standard" and not triple:
        raise ValueError("shared profile requires three UHD cameras")
    slow, fast = bitrate_pair(profile)
    files = fixture_names(i, profile)
    frames = read_ivf(root / "cameras" / files[fast], width, height, fps)
    adaptive = (i == 1 or triple) and os.getenv("LUNAR_ADAPTIVE") == "1"
    if adaptive:
        high = frames
        low = read_ivf(root / "cameras" / files[slow], width, height, fps)
        validate_ladder(high, low, fps)
    decisions = []
    times = []
    Gst.init(None)
    local = os.getenv("LUNAR_LOCAL_RTP") == "1"
    sink = ("appsink name=link emit-signals=true max-buffers=2 sync=false async=false" if local
            else f"udpsink host=127.0.0.1 port={46720 + 2 * i} sync=false async=false")
    pipeline = Gst.parse_launch(
        f"appsrc name=cam is-live=true format=time block=true max-bytes=256000 "
        f"! rtpvp9pay pt=96 mtu=1200 seqnum-offset=64000 timestamp-offset=0 ssrc={1000 + i} "
        f"! identity sleep-time=180 ! {sink}"
    )
    if local:
        pair = socket.socket(fileno=os.dup(0))
        pair.settimeout(5)

        def send_packet(link):
            """Block on this suit's bounded queue instead of silently losing RTP."""
            buf = link.emit("pull-sample").get_buffer()
            packet = buf.extract_dup(0, buf.get_size())
            try:
                if pair.send(packet) == len(packet):
                    return Gst.FlowReturn.OK
            except OSError:
                pass
            return Gst.FlowReturn.ERROR

        pipeline.get_by_name("link").connect("new-sample", send_packet)
    cam = pipeline.get_by_name("cam")
    cam.set_property(
        "caps", Gst.Caps.from_string(f"video/x-vp9,width={width},height={height},framerate={fps}/1")
    )
    pipeline.set_state(Gst.State.PLAYING)
    start = time.monotonic()
    if int(os.getenv("LUNAR_PLAYOUT_MS", "0")):
        atomic(root / "pass" / f"origin{i}.json", start)
    n = 0
    # Cover each reserved relay even after a quick disconnect in single-path mode.
    minimum = 28 if os.getenv("LUNAR_ROUTING") and os.getenv("LUNAR_CONTINUOUS","1")=="1" else max(17, 4 * int(os.getenv("LUNAR_RELAYS", "3")) + 1)
    while n < int(os.environ["CREW_SECONDS"]) * fps:
        if n >= minimum * fps and (root / "close").exists():
            break
        time.sleep(max(0, start + n / fps - time.monotonic()))
        if adaptive and n % fps == 0:
            decision = choose(root / "pass", time.monotonic(), profile)
            frames = high if decision[2] == fast else low
            decisions.append(decision)
        buf = Gst.Buffer.new_wrapped(frames[n % len(frames)])
        buf.pts = buf.dts = source_ns(n, fps)
        buf.duration = source_ns(n + 1, fps) - buf.pts
        if uhd:
            times.append(time.monotonic())
        if cam.emit("push-buffer", buf) != Gst.FlowReturn.OK:
            raise RuntimeError("RTP input")
        n += 1
    cam.emit("end-of-stream")
    msg = pipeline.get_bus().timed_pop_filtered(
        3 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS
    )
    pipeline.set_state(Gst.State.NULL)
    if local:
        pair.close()
    if not msg or msg.type != Gst.MessageType.EOS:
        raise RuntimeError("camera EOS")
    if uhd:
        (root / f"capture{i}.json").write_text(json.dumps(dict(
            profile=profile, all_uhd=triple, fps=fps, start=start, times=times, decisions=decisions, cpu_s=time.process_time(),
            peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        )))
    (root / f"sent{i}").write_text(str(n))


if __name__ == "__main__":
    main()
