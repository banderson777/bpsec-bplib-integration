# SPDX-License-Identifier: Apache-2.0
"""Decode ordered Houston RTP and publish the most recent picture per camera."""

from contextlib import ExitStack
import hashlib
import json
import os
import resource
import socket
import struct
import subprocess
import time
from pathlib import Path

from crew.adaptive import Playout, all_uhd, atomic, camera_fps, camera_size

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gst


class View:
    """One decoder per SSRC. Slow displays never queue pictures at the receiver."""

    def __init__(self, i, work, t0):
        """Set up a low-latency decoder with no sink preroll."""
        self.i, self.work, self.t0 = i, work, t0
        self.frames = self.packets = 0
        self.first_packet = self.first_picture = None
        self.trace = os.getenv("LUNAR_UHD") == "1"
        self.ends, self.decoded, self.published = [], [], []
        self.ready = []
        self.write_ms = []
        self.origin = None
        self.failure = None
        self.fps = camera_fps(i)
        self.expected = camera_size(i, self.trace, all_uhd())
        self.feedback = (
            (i == 1 or os.getenv("LUNAR_ALL_VIEWS") == "1") and os.getenv("LUNAR_ADAPTIVE") == "1"
            and int(os.getenv("LUNAR_HEADROOM_MS", "0")) > 0
        )
        self.buffer = None
        delay = int(os.getenv("LUNAR_PLAYOUT_MS", "0"))
        if delay:
            self.buffer = Playout(
                self.publish, delay, int(os.getenv("LUNAR_BUFFER_SLOTS", "32")),
                int(os.getenv("LUNAR_STRETCH_MS", "0")), self.fps,
                int(os.getenv("LUNAR_RESERVE_MS", "0")),
            )
        if os.getenv("LUNAR_BIND_VIEWS") == "1" and hasattr(os, "sched_getaffinity"):
            allowed = sorted(os.sched_getaffinity(0))
            if len(allowed) >= 4:
                # Spread decoders across cores and give the clocks independent wakeups.
                if self.buffer:
                    for offset, worker in enumerate(self.buffer.workers):
                        os.sched_setaffinity(worker.native_id, {allowed[(i-1+offset) % 3]})
                os.sched_setaffinity(0, {allowed[i-1]})
        self.sizes = set()
        self.jpeg_bytes = []
        preview = ""
        if self.expected == (3840, 2160) and os.getenv("LUNAR_PREVIEW_HD") == "1":
            preview = "videoscale method=nearest-neighbour ! video/x-raw,width=1920,height=1080 ! "
        queue = 2097152 if self.expected == (3840, 2160) else 262144
        threads = int(os.getenv("LUNAR_VP9_THREADS","2"))
        if not 1 <= threads <= 8:
            raise ValueError("invalid decoder thread count")
        self.pipe = Gst.parse_launch(
            f"appsrc name=inlet is-live=true format=time block=true max-bytes={queue} ! rtpvp9depay ! vp9dec name=decoder threads={threads} !"
            f" {preview}videoconvert ! jpegenc quality=82 ! appsink name=screen emit-signals=true sync=false async=false max-buffers=2"
        )
        if self.trace:
            pad = self.pipe.get_by_name("decoder").get_static_pad("src")
            pad.add_probe(Gst.PadProbeType.BUFFER, self.raw)
        self.src = self.pipe.get_by_name("inlet")
        self.src.set_property(
            "caps",
            Gst.Caps.from_string(
                "application/x-rtp,media=video,encoding-name=VP9,clock-rate=90000,payload=96"
            ),
        )
        self.pipe.get_by_name("screen").connect("new-sample", self.display)
        if self.pipe.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("decoder")

    def raw(self, pad, info):
        """Timestamp each decoded frame before the preview conversion."""
        self.decoded.append(time.monotonic())
        caps = pad.get_current_caps().get_structure(0)
        self.sizes.add((caps.get_value("width"), caps.get_value("height")))
        return Gst.PadProbeReturn.OK

    def push(self, pkt, seq, ts):
        """Detect gaps at the local UDP boundary."""
        if seq != (64000 + self.packets) % 65536:
            raise ValueError("Houston sequence")
        if not self.packets:
            self.first_packet = time.monotonic() - self.t0
        if self.trace and ts != len(self.ends) * (90000 // self.fps):
            raise ValueError("Houston RTP clock")
        if self.trace and pkt[1] & 128:
            self.ends.append(time.monotonic())
        buf = Gst.Buffer.new_wrapped(pkt)
        buf.pts = buf.dts = ts * Gst.SECOND // 90000
        if self.src.emit("push-buffer", buf) != Gst.FlowReturn.OK:
            raise ValueError("bad RTP") from self.failure
        self.packets += 1

    def display(self, sink):
        """Publish one complete decoded frame by atomic replacement."""
        buf = sink.emit("pull-sample").get_buffer()
        try:
            self.frames += 1
            record = (
                struct.pack("!BII", self.i, self.frames, round(self.t0 * 1000) % 2**32)
                + buf.extract_dup(0, buf.get_size())
            )
            if self.trace:
                self.ready.append(time.monotonic())
                self.jpeg_bytes.append(len(record))
            if self.buffer:
                if self.origin is None:
                    self.origin = json.loads((self.work / f"origin{self.i}.json").read_text())
                self.buffer.submit(self.origin, buf.pts, record)
                if self.feedback and self.frames % (self.fps // 10) == 1:
                    name = "latest.json" if self.i == 1 else f"latest{self.i}.json"
                    atomic(self.work / name, self.origin + buf.pts / 1e9)
            else:
                self.publish(record)
            return Gst.FlowReturn.OK
        except Exception as exc:
            self.failure = exc
            print(f"camera {self.i} preview failure {exc!r}", flush=True)
            return Gst.FlowReturn.ERROR

    def publish(self, record):
        """Expose a single whole preview to all viewers."""
        before = time.monotonic()
        tmp = self.work / f"view{self.i}.tmp"
        tmp.write_bytes(record)
        tmp.replace(self.work / f"view{self.i}")
        now = time.monotonic()
        if self.first_picture is None:
            self.first_picture = now - self.t0
        if self.trace:
            self.published.append(now)
            self.write_ms.append(1000*(now-before))

    def finish(self):
        """Flush the decoder and summarize independently observed frames."""
        self.src.emit("end-of-stream")
        msg = self.pipe.get_bus().timed_pop_filtered(
            4 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS
        )
        self.pipe.set_state(Gst.State.NULL)
        if not msg or msg.type != Gst.MessageType.EOS:
            raise ValueError("decoder EOS") from self.failure
        if self.buffer:
            self.buffer.finish()
        if self.trace:
            expected = self.expected
            if self.sizes != {expected}:
                raise ValueError(f"unexpected decoded sizes {self.sizes}")
            (self.work / f"timing{self.i}.json").write_text(json.dumps(dict(
                fps=self.fps, reserve_ms=self.buffer.reserve_ms if self.buffer else 0,
                ready=self.ready, write_ms=self.write_ms,
                clocks=self.buffer.counts if self.buffer else [],
                wake_ms=self.buffer.wake_ms if self.buffer else [],
                runqueue_ms=self.buffer.runqueue_ms if self.buffer else [],
                deadlines=self.buffer.deadlines if self.buffer else [],
                stretch_ms=self.buffer.stretch_ms if self.buffer else 0,
                peak=self.buffer.peak if self.buffer else 0,
                ends=self.ends, decoded=self.decoded, published=self.published,
                jpeg_bytes=self.jpeg_bytes, size=expected, cpu_s=time.process_time(),
                peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            )))
        return dict(
            frames=self.frames,
            packets=self.packets,
            first_packet_s=self.first_packet,
            first_picture_s=self.first_picture,
        )


def main():
    """Take RTP only from the isolated local network after endpoint authentication."""
    t = Path(os.environ["T"])
    work = t / "pass"
    i = int(os.environ["SUIT_INDEX"])
    Gst.init(None)
    view = View(i, work, float((work / "release.time").read_text()))
    digest = hashlib.sha256()
    out = work / f"runtime/node11/suit{9 + i}/output"
    with ExitStack() as sockets:
        writer = None
        if os.getenv("LUNAR_LOCAL_RTP") == "1":
            sock, writer = socket.socketpair(type=socket.SOCK_DGRAM)
            sockets.enter_context(writer)
            sockets.enter_context(sock)
        else:
            sock = sockets.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            if view.trace:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 212992)
            sock.bind(("127.0.0.1", 46721 + 2 * i))
        sock.settimeout(0.1)
        with subprocess.Popen([t / "rtp_output"], cwd=out, stdin=writer) as child:
            if writer:
                writer.close()
            try:
                while True:
                    try:
                        pkt = sock.recv(65536)
                    except TimeoutError:
                        if child.poll() is not None:
                            break
                        continue
                    seq, ts, ssrc = struct.unpack_from("!HII", pkt, 2)
                    if ssrc != 1000 + i:
                        raise ValueError("unregistered camera")
                    digest.update(struct.pack("!H", len(pkt)) + pkt)
                    view.push(pkt, seq, ts)
                if child.returncode:
                    raise RuntimeError(f"publisher failed {child.returncode}")
            finally:
                if child.poll() is None:
                    child.terminate()
    (work / f"decoded{i}.json").write_text(
        json.dumps(dict(view=view.finish(), sha256=digest.hexdigest()))
    )


if __name__ == "__main__":
    main()
