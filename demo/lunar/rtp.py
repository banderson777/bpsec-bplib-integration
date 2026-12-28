# SPDX-License-Identifier: Apache-2.0
"""Real-time loopback VP9/RTP source and byte-exact delivery checks."""

import json
import os
import struct
import subprocess as sp
import time
from pathlib import Path

from test_ion import require


def stop(child):
    """Always reap our encoder or UDP input adapter."""
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(2)
        except sp.TimeoutExpired:
            child.kill()
            child.wait()


class Capture:
    """Drive a real RTP socket from the source media clock."""

    def __init__(self, stack, work, nodes, start):
        """Start the receiver first, then pace GStreamer on its running clock."""
        self.start = start
        self.work = work
        self.input = nodes[1] / "input"
        t = Path(os.environ["T"])
        self.ingest = sp.Popen(
            [t / "rtp_input", os.getenv("RTP_BATCH_MS", "60")], cwd=nodes[1]
        )
        stack.callback(stop, self.ingest)
        while not (self.input / "ready").exists():
            require(
                time.monotonic() - start < 3 and self.ingest.poll() is None,
                "UDP receiver failed",
            )
            time.sleep(0.005)
        self.camera = sp.Popen(
            [
                "gst-launch-1.0",
                "-q",
                "filesrc",
                f"location={t}/suit.webm",
                "!",
                "matroskademux",
                "!",
                "vp9parse",
                "!",
                "rtpvp9pay",
                "pt=96",
                "mtu=1200",
                "seqnum-offset=64000",
                "timestamp-offset=0",
                "ssrc=1001",
                "!",
                "identity",
                "sync=true",
                "sleep-time=140",
                "!",
                "udpsink",
                "host=127.0.0.1",
                "port=46720",
                "sync=false",
            ]
        )
        stack.callback(stop, self.camera)
        self.finished = False
        self.first = None
        self.last = 0
        self.samples = []

    def poll(self):
        """Detect failed children and close the stream only after the last UDP send."""
        elapsed = time.monotonic() - self.start
        require(
            self.ingest.poll() in (None, 0) and self.camera.poll() in (None, 0),
            "RTP source failed",
        )
        if not self.finished and self.camera.poll() == 0:
            (self.input / "stop").touch()
            self.finished = elapsed
        out = self.work / "runtime/node11/output"
        if not self.first and (out / "ground-000000.ts").exists():
            self.first = elapsed
        while (out / f"ground-{self.last:06}.ts").exists():
            self.last += 1
        self.samples.append([round(elapsed, 4), self.last])

    def verify(self, out):
        """Compare all ordered records, including RTP sequence rollover and markers."""
        require(self.ingest.wait(2) == 0, "UDP producer")
        count = int((self.input / "eof").read_text())
        total = bytearray()
        frames = packets = 0
        last = None
        for n in range(count):
            body = (out / f"ground-{n:06}.ts").read_bytes()
            require(
                (self.input / f"{n:08}.adu").read_bytes()[40:] == body,
                "segment mismatch",
            )
            total.extend(body)
            while body:
                (size,) = struct.unpack("!H", body[:2])
                pkt, body = body[2 : 2 + size], body[2 + size :]
                require(len(pkt) == size and size > 12, "truncated RTP")
                seq, stamp = struct.unpack("!HI", pkt[2:8])
                require(seq == (64000 + packets) % 65536, "RTP gap")
                packets += 1
                if pkt[1] & 128:
                    frames += 1
                    last = stamp
        require(
            frames == 900 and self.first < self.finished,
            "expected 900 frames during live transfer",
        )
        metrics = dict(
            frames=frames,
            packets=packets,
            segments=count,
            source_end_s=self.finished,
            first_segment_s=self.first,
            last_pts_s=last / 90000,
            progress=self.samples,
        )
        (self.work / "rtp.json").write_text(json.dumps(metrics, indent=2) + "\n")
        return count, bytes(total)
