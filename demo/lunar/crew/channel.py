# SPDX-License-Identifier: Apache-2.0
"""Three concurrent, independently paced suit cameras on the shared encrypted uplink."""

import hashlib
import json
import os
import subprocess as sp
import sys
import time
from pathlib import Path

from rtp import stop


class Capture:
    """Keep video capture independent of the delayed route and of browser pacing."""

    def __init__(self, stack, work, nodes, start):
        """Start Houston and the bounded Rust ingress before releasing cameras."""
        self.root = Path(os.environ["T"])
        self.work, self.input = work, nodes[1] / "input"
        self.start = start
        self.done = None
        self.ingest = sp.Popen(
            [self.root / "rtp_input", os.getenv("RTP_BATCH_MS", "15")], cwd=nodes[1]
        )
        stack.callback(stop, self.ingest)
        while not (self.input / "ready").exists():
            if time.monotonic() - start > 3 or self.ingest.poll() is not None:
                raise RuntimeError("no RTP ingest")
            time.sleep(0.005)
        self.rx = sp.Popen([sys.executable, "-m", "crew.receiver"])
        stack.callback(stop, self.rx)
        self.cameras = []
        for i in range(1, 4):
            child = sp.Popen([sys.executable, "-m", "crew.camera", str(i)])
            self.cameras.append(child)
            stack.callback(stop, child)

    def poll(self):
        """Close the common queue after every camera has finished."""
        for p in [self.ingest, self.rx, *self.cameras]:
            if p.poll() not in (None, 0):
                raise RuntimeError(f"media process {p.args} failed")
        if self.done is None and all(p.poll() == 0 for p in self.cameras):
            self.done = time.monotonic() - self.start
            (self.input / "stop").touch()

    def verify(self, out):
        """Check source records, demultiplexed RTP, frame counts and early display."""
        if self.ingest.wait(3) or self.rx.wait(10):
            raise RuntimeError("stream completion")
        count = int((self.input / "eof").read_text())
        data = bytearray()
        for i in range(count):
            body = (out / f"ground-{i:06}.ts").read_bytes()
            if body != (self.input / f"{i:08}.adu").read_bytes()[40:]:
                raise ValueError("record mismatch")
            data.extend(body)
        d = json.loads((self.work / "decoded.json").read_text())
        if d["sha256"] != hashlib.sha256(data).hexdigest():
            raise ValueError("wrong UDP digest")
        for i, v in enumerate(d["views"], 1):
            if (
                v["frames"] != int((self.root / f"sent{i}").read_text())
                or not 0 < v["first_packet_s"] <= v["first_picture_s"] < self.done
            ):
                raise ValueError(f"camera {i} failed {v}")
        d["source_end_s"] = self.done
        (self.work / "crew.json").write_text(json.dumps(d, indent=2) + "\n")
        return count, bytes(data)
