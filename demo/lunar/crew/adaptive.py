# SPDX-License-Identifier: Apache-2.0
"""Queue feedback and timestamp-based preview scheduling for the isolated crew lab."""

import json
import queue
import threading
import time


def atomic(path, value):
    """Publish complete feedback or clock anchors within a private pass."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value))
    tmp.replace(path)


class Feedback:
    """Select between aligned VP9 rates with hysteresis and a recovery dwell."""

    def __init__(self, work, low=24, high=48, recovery=3):
        """Thresholds count outstanding rover records, including pending handoffs."""
        if not 0 <= low < high or not 1 <= recovery <= 60:
            raise ValueError("invalid rover thresholds")
        self.work = work
        self.low, self.high, self.recovery = low, high, recovery
        self.rate = 5000
        self.since = None
        self.last = None

    def sample(self, now, depth):
        """Publish a preference at the existing storage monitor cadence."""
        if depth < 0:
            raise ValueError("negative queue depth")
        if self.last is not None and now - self.last > 2:
            self.since = None
            self.rate = 3200
        self.last = now
        if depth >= self.high:
            self.rate = 3200
        if depth <= self.low:
            if self.since is None:
                self.since = now
            if now - self.since >= self.recovery:
                self.rate = 5000
        else:
            self.since = None
        atomic(self.work / "rover.json", [now, depth, self.rate])
        with (self.work / "feedback.jsonl").open("a") as log:
            print(json.dumps([now, depth, self.rate]), file=log)


def choose(work, now):
    """Choose the lower rate on stale or absent local feedback."""
    try:
        stamp, depth, rate = json.loads((work / "rover.json").read_text())
    except FileNotFoundError:
        return [None, None, 3200]
    if rate not in (3200, 5000) or depth < 0:
        raise ValueError("invalid feedback")
    if not 0 <= now - stamp <= 2:
        rate = 3200
    return [stamp, depth, rate]


def validate_ladder(high, low):
    """Require matching lengths and profile-0 VP9 keyframes with sync codes."""
    if not high or len(high) != len(low) or len(high) % 20:
        raise ValueError("unaligned fixtures")
    for frames in (high, low):
        if any(f[:4] != bytes.fromhex("82498342") for f in frames[::20]):
            raise ValueError("expected keyframe")


class Playout:
    """Keep one bounded producer queue per decoder and time only the publisher."""

    def __init__(self, publish, delay_ms, slots=32):
        """Use absolute source deadlines and one writer for the latest JPEG."""
        if not 1 <= slots <= 128 or not 1 <= delay_ms <= 5000:
            raise ValueError("invalid playback bounds")
        self.delay = delay_ms / 1000
        self.pending = queue.Queue(slots)
        self.publish = publish
        self.error = None
        self.peak = 0
        self.deadlines = []
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def submit(self, origin, pts_ns, record):
        """Keep decoded media ordered and reject oversized or unbufferable previews."""
        if self.error:
            raise RuntimeError("playback failed") from self.error
        if not 9 < len(record) < 524288 or pts_ns != len(self.deadlines) * 50000000:
            raise ValueError("invalid preview size or timestamp")
        target = origin + pts_ns / 1e9 + self.delay
        self.pending.put_nowait((target, record))
        self.deadlines.append(target)
        self.peak = max(self.peak, self.pending.qsize())

    @staticmethod
    def due(target, previous):
        """Allow up to double-speed recovery after a late arrival."""
        return target if previous is None else max(target, previous + 0.025)

    def run(self):
        """Drain without sleeping on the GStreamer streaming thread."""
        previous = None
        try:
            while (item := self.pending.get()) is not None:
                target, record = item
                seconds = self.due(target, previous) - time.monotonic()
                if seconds > 0:
                    time.sleep(seconds)
                self.publish(record)
                previous = time.monotonic()
        except Exception as exc:
            self.error = exc

    def finish(self):
        """Require all queued records to be published before verification."""
        self.pending.put(None, timeout=6)
        self.thread.join(timeout=7)
        if self.error or self.thread.is_alive():
            raise RuntimeError("playback incomplete") from self.error
