# SPDX-License-Identifier: Apache-2.0
"""Decode ordered Houston RTP and publish the most recent picture per camera."""

import hashlib
import json
import os
import socket
import struct
import subprocess
import time
from pathlib import Path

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
        self.pipe = Gst.parse_launch(
            "appsrc name=inlet is-live=true format=time block=true max-bytes=262144 ! rtpvp9depay ! vp9dec threads=2 ! videoconvert ! jpegenc quality=82 ! appsink name=screen emit-signals=true sync=false async=false max-buffers=2"
        )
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

    def push(self, pkt, seq, ts):
        """Detect gaps at the local UDP boundary."""
        if seq != (64000 + self.packets) % 65536:
            raise ValueError("Houston sequence")
        if not self.packets:
            self.first_packet = time.monotonic() - self.t0
        buf = Gst.Buffer.new_wrapped(pkt)
        buf.pts = buf.dts = ts * Gst.SECOND // 90000
        if self.src.emit("push-buffer", buf) != Gst.FlowReturn.OK:
            raise ValueError("bad RTP")
        self.packets += 1

    def display(self, sink):
        """Publish one complete decoded frame by atomic replacement."""
        buf = sink.emit("pull-sample").get_buffer()
        now = time.monotonic() - self.t0
        if not self.frames:
            self.first_picture = now
        self.frames += 1
        tmp = self.work / f"view{self.i}.tmp"
        tmp.write_bytes(
            struct.pack("!BII", self.i, self.frames, round(self.t0 * 1000) % 2**32)
            + buf.extract_dup(0, buf.get_size())
        )
        tmp.replace(self.work / f"view{self.i}")
        return Gst.FlowReturn.OK

    def finish(self):
        """Flush the decoder and summarize independently observed frames."""
        self.src.emit("end-of-stream")
        msg = self.pipe.get_bus().timed_pop_filtered(
            4 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS
        )
        self.pipe.set_state(Gst.State.NULL)
        if not msg or msg.type != Gst.MessageType.EOS:
            raise ValueError("decoder EOS")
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
    Gst.init(None)
    views = [
        View(i, work, float((work / "release.time").read_text())) for i in range(1, 4)
    ]
    digest = hashlib.sha256()
    out = work / "runtime/node11/output"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 46721))
        sock.settimeout(0.1)
        with subprocess.Popen([t / "rtp_output"], cwd=out) as child:
            try:
                while True:
                    try:
                        pkt = sock.recv(65536)
                    except TimeoutError:
                        if child.poll() is not None:
                            break
                        continue
                    seq, ts, ssrc = struct.unpack_from("!HII", pkt, 2)
                    if not 1001 <= ssrc <= 1003:
                        raise ValueError("unregistered camera")
                    digest.update(struct.pack("!H", len(pkt)) + pkt)
                    views[ssrc - 1001].push(pkt, seq, ts)
                if child.returncode:
                    raise RuntimeError(f"publisher failed {child.returncode}")
            finally:
                if child.poll() is None:
                    child.terminate()
    (work / "decoded.json").write_text(
        json.dumps(dict(views=[v.finish() for v in views], sha256=digest.hexdigest()))
    )


if __name__ == "__main__":
    main()
