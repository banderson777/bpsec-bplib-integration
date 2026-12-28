# SPDX-License-Identifier: Apache-2.0
"""Three concurrent, independently paced suit cameras on the shared encrypted uplink."""

import hashlib
import json
import os
import socket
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
        from contact import SUITS

        self.work, self.start = work, start
        self.sources = {}
        senders = {}
        for i, node in enumerate(SUITS, 1):
            env = dict(os.environ, SUIT_INDEX=str(i))
            reader = None
            if os.getenv("LUNAR_LOCAL_RTP") == "1":
                reader, writer = socket.socketpair(type=socket.SOCK_DGRAM)
                stack.callback(reader.close)
                stack.callback(writer.close)
                senders[i] = writer
            ingest = sp.Popen(
                [self.root / "rtp_input", os.getenv("RTP_BATCH_MS", "15")], cwd=nodes[node], env=env, stdin=reader
            )
            stack.callback(stop, ingest)
            if reader:
                reader.close()
            rx = sp.Popen([sys.executable, "-m", "crew.receiver"], env=env)
            stack.callback(stop, rx)
            self.sources[i] = (node, nodes[node] / "input", ingest, rx)
        for _, folder, ingest, _ in self.sources.values():
            while not (folder / "ready").exists():
                if time.monotonic() - start > 3 or ingest.poll() is not None:
                    raise RuntimeError("no RTP ingest")
                time.sleep(0.005)
        self.done = {}
        self.cameras = {}
        for i in self.sources:
            child = sp.Popen([sys.executable, "-m", "crew.camera", str(i)], stdin=senders.get(i))
            if i in senders:
                senders[i].close()
            self.cameras[i] = child
            stack.callback(stop, child)

    def poll(self):
        """Each suit closes its own queue after its last frame."""
        for i, (_, folder, ingest, rx) in self.sources.items():
            camera = self.cameras[i]
            for p in [ingest, rx, camera]:
                if p.poll() not in (None, 0):
                    raise RuntimeError(f"media process {p.args} failed")
            if i not in self.done and camera.poll() == 0:
                self.done[i] = time.monotonic() - self.start
                (folder / "stop").touch()

    def verify(self, out):
        """Require separate record, RTP, digest, frame and early playback checks."""
        views = []
        total = bytearray()
        records = 0
        for i, (node, folder, ingest, rx) in self.sources.items():
            if ingest.wait(3) or rx.wait(10):
                raise RuntimeError("stream completion")
            count = int((folder / "eof").read_text())
            data = bytearray()
            for j in range(count):
                body = (out.parent / f"suit{9 + i}/output/ground-{j:06}.ts").read_bytes()
                if body != (folder / f"{j:08}.adu").read_bytes()[40:]:
                    raise ValueError("record mismatch")
                data.extend(body)
            d = json.loads((self.work / f"decoded{i}.json").read_text())
            v = d["view"]
            if (
                d["sha256"] != hashlib.sha256(data).hexdigest()
                or v["frames"] != int((self.root / f"sent{i}").read_text())
                or not 0 < v["first_packet_s"] <= v["first_picture_s"] < self.done[i]
            ):
                raise ValueError(f"camera {i} failed {v}")
            views.append(
                dict(
                    **v,
                    node=node,
                    source=f"ipn:{9 + i}.1",
                    records=count,
                    source_end_s=self.done[i],
                    octets=len(data),
                    sha256=d["sha256"],
                )
            )
            total.extend(data)
            records += count
        if len({v["sha256"] for v in views}) != 3:
            raise ValueError("duplicate streams")
        report = dict(
            views=views,
            sha256=hashlib.sha256(total).hexdigest(),
            source_end_s=max(self.done.values()),
        )
        (self.work / "crew.json").write_text(json.dumps(report, indent=2) + "\n")
        return records, bytes(total)
