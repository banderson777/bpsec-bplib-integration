# SPDX-License-Identifier: Apache-2.0
"""Queue feedback and timestamp-based preview scheduling for the isolated crew lab."""

import json
import math
import os
import queue
import threading
import time


def all_uhd():
    """Expand the UHD profile to all three suits only when explicitly requested."""
    flag = os.getenv("LUNAR_ALL_UHD", "0")
    if flag not in ("0", "1") or (flag == "1" and os.getenv("LUNAR_UHD") != "1"):
        raise ValueError("invalid all-camera UHD profile")
    return flag == "1"


def camera_size(i, uhd, all_views=False):
    """Use the same geometry for capture, decoder checks and offline validation."""
    if i not in (1, 2, 3) or (all_views and not uhd):
        raise ValueError("invalid camera profile")
    return (3840, 2160) if uhd and (i == 1 or all_views) else (512, 384)


def bitrate_pair(profile):
    """Return the low and high target rates in kbps for aligned fixtures."""
    if profile == "standard":
        return 3200, 5000
    if profile == "shared":
        return 1600, 2400
    raise ValueError("unknown camera bitrate profile")


def fixture_names(i, profile="standard"):
    """Keep the original first-camera filenames and isolate the other rate ladders."""
    if i not in (1, 2, 3):
        raise ValueError("invalid camera index")
    low, high = bitrate_pair(profile)
    if profile == "shared":
        return {rate: f"{i}-{rate}.ivf" for rate in (high, low)}
    return {high: f"{i}.ivf", low: "3200.ivf" if i == 1 else f"{i}-3200.ivf"}


def camera_fps(i):
    """Select the UHD rate only for cameras assigned UHD fixtures."""
    fps = int(os.getenv("LUNAR_UHD_FPS", "20"))
    if fps not in (20, 30) or (fps == 30 and os.getenv("LUNAR_UHD") != "1"):
        raise ValueError("unsupported UHD frame rate")
    triple = all_uhd()
    return fps if i == 1 or triple else 20


def source_ns(n, fps):
    """Round up before the payloader floors nanoseconds to 90 kHz ticks."""
    return (n * 1_000_000_000 + fps - 1) // fps


def atomic(path, value):
    """Publish complete feedback or clock anchors within a private pass."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value))
    tmp.replace(path)


class Feedback:
    """Select between aligned VP9 rates with hysteresis and a recovery dwell."""

    def __init__(self, work, low=24, high=48, recovery=3, profile="standard"):
        """Thresholds count outstanding rover records, including pending handoffs."""
        if not 0 <= low < high or not 1 <= recovery <= 60:
            raise ValueError("invalid rover thresholds")
        self.work = work
        self.low, self.high, self.recovery = low, high, recovery
        self.slow, self.fast = bitrate_pair(profile)
        self.rate = self.fast
        self.since = None
        self.last = None

    def sample(self, now, depth, pressure=0):
        """Publish a preference at the existing storage monitor cadence."""
        if depth < 0:
            raise ValueError("negative queue depth")
        if self.last is not None and now - self.last > 2:
            self.since = None
            self.rate = self.slow
        self.last = now
        if depth >= self.high or pressure == 2:
            self.rate = self.slow
        if depth <= self.low and pressure == 0:
            if self.since is None:
                self.since = now
            if now - self.since >= self.recovery:
                self.rate = self.fast
        else:
            self.since = None
        atomic(self.work / "rover.json", [now, depth, self.rate])
        with (self.work / "feedback.jsonl").open("a") as log:
            print(json.dumps([now, depth, self.rate]), file=log)


class PreviewGuard:
    """Reserve time for propagation jitter using unpaced receiver progress."""

    def __init__(self, work, start, target_ms, reserve_ms):
        """Require an extra 100 ms of headroom before starting the recovery dwell."""
        if not 0 < reserve_ms < target_ms - 100:
            raise ValueError("invalid playout reserve")
        self.limit = target_ms - reserve_ms
        self.work, self.start = work, start

    @classmethod
    def configured(cls, work, start):
        """Keep depth-only behavior available without buffered playout."""
        reserve = int(os.getenv("LUNAR_HEADROOM_MS", "0"))
        return cls(work, start, int(os.getenv("LUNAR_PLAYOUT_MS", "0")), reserve) if reserve else None

    def observations(self, now):
        """Age independently clocked views, including a stalled background camera."""
        indices = (1, 2, 3) if os.getenv("LUNAR_ALL_VIEWS") == "1" else (1,)
        return [self.age(now, i) for i in indices]

    def age(self, now, i=1):
        """Age the newest complete frame through a receiver stall, including initial startup."""
        try:
            origin = json.loads((self.work / ("latest.json" if i == 1 else f"latest{i}.json")).read_text())
        except FileNotFoundError:
            origin = self.start
        return (now - origin) * 1000

    def pressure(self, age):
        """Return clear, inhibit recovery, or downshift, treating clock faults as stale."""
        if not math.isfinite(age) or age < 0 or age >= self.limit:
            return 2
        return int(age >= self.limit - 100)


def choose(work, now, profile="standard"):
    """Choose the lower rate on stale or absent local feedback."""
    slow, fast = bitrate_pair(profile)
    try:
        stamp, depth, rate = json.loads((work / "rover.json").read_text())
    except FileNotFoundError:
        return [None, None, slow]
    if rate not in (slow, fast) or depth < 0:
        raise ValueError("invalid feedback")
    if not 0 <= now - stamp <= 2:
        rate = slow
    return [stamp, depth, rate]


def validate_ladder(high, low, fps=20):
    """Require matching lengths and profile-0 VP9 keyframes with sync codes."""
    if not high or len(high) != len(low) or fps not in (20, 30) or len(high) % fps:
        raise ValueError("unaligned fixtures")
    for frames in (high, low):
        if any(f[:4] != bytes.fromhex("82498342") for f in frames[::fps]):
            raise ValueError("expected keyframe")


class Playout:
    """Keep one bounded producer queue per decoder and time only the publisher."""

    def __init__(self, publish, delay_ms, slots=32, stretch_ms=0, fps=20, reserve_ms=0):
        """Use absolute source deadlines and one writer for the latest JPEG."""
        if not 1 <= slots <= 128 or not 1 <= delay_ms <= 5000:
            raise ValueError("invalid playback bounds")
        if not 0 <= stretch_ms <= 500 or (stretch_ms and slots < 12):
            raise ValueError("invalid playout stretch")
        if fps not in (20, 30) or not 0 <= reserve_ms <= 1000:
            raise ValueError("invalid preview cadence")
        self.fps = fps
        self.low = math.ceil((reserve_ms or 400) * fps / 1000)
        self.high = self.low + fps // 10
        if stretch_ms and slots < self.high + 2:
            raise ValueError("insufficient slots for reserve")
        self.reserve_ms = reserve_ms
        self.last_ready = None
        self.stretch_ms = stretch_ms
        self.ending = threading.Event()
        self.delay = delay_ms / 1000
        self.pending = queue.Queue(slots)
        self.publish = publish
        self.error = None
        self.wake_ms = []
        self.runqueue_ms = []
        self.peak = 0
        self.deadlines = []
        count = int(os.getenv("LUNAR_PLAYOUT_WORKERS", "1"))
        if not 1 <= count <= 3:
            raise ValueError("invalid number of playback workers")
        self.counts = [0] * count
        self.lock = threading.Lock()
        self.current = self.previous = None
        self.stopped = False
        self.workers = [threading.Thread(target=self.run, args=(i,), daemon=True) for i in range(count)]
        for worker in self.workers:
            worker.start()

    def submit(self, origin, pts_ns, record):
        """Keep decoded media ordered and reject oversized or unbufferable previews."""
        if self.error:
            raise RuntimeError("playback failed") from self.error
        if not 9 < len(record) < 524288 or pts_ns != len(self.deadlines) * 1_000_000_000 // self.fps:
            raise ValueError("invalid preview size or timestamp")
        target = origin + pts_ns / 1e9 + self.delay
        self.last_ready = time.monotonic()
        self.pending.put((target, record), timeout=1)
        self.deadlines.append(target)
        self.peak = max(self.peak, self.pending.qsize())

    @staticmethod
    def due(target, previous, fps=20):
        """Allow up to double-speed recovery after a late arrival."""
        return target if previous is None else max(target, previous + 0.5 / fps)

    def paced(self, target, previous, depth):
        """Slow briefly on low water, coast until refill, then recover the source clock."""
        due = self.due(target, previous, self.fps)
        if previous is None or not self.stretch_ms or self.ending.is_set() or depth >= self.high:
            return due
        # Avoid stretching a healthy stream simply because a burst is small.
        # During a drought, use the additional reserve before the queue empties.
        low = depth < self.low
        if self.reserve_ms:
            fresh = self.last_ready is not None and time.monotonic() - self.last_ready < 0.1
            low = low and (not fresh or depth / self.fps < 0.35)
        period = (1.8 if self.reserve_ms else 1.7) / self.fps if low else 1 / self.fps
        return max(due, min(target + self.stretch_ms / 1000, previous + period))

    def run(self, index):
        """Sleep independently for the same deadline. Only one writer advances the queue."""
        from pathlib import Path
        sched = Path("/proc/thread-self/schedstat")
        trace = sched.is_file()
        try:
            while True:
                with self.lock:
                    if self.stopped or self.error:
                        return
                    if self.current is None:
                        item = self.pending.get()
                        if item is None:
                            self.stopped = True
                            return
                        self.current = item
                        self.deadline = self.paced(item[0], self.previous, self.pending.qsize())
                    item, due = self.current, self.deadline
                start = int(sched.read_text().split()[1]) if trace else 0
                seconds = due - time.monotonic()
                if seconds > 0:
                    time.sleep(seconds)
                with self.lock:
                    if self.current is not item or self.error:
                        continue
                    self.wake_ms.append(1000*(time.monotonic()-due))
                    try:
                        self.publish(item[1])
                    except Exception as exc:
                        self.error = exc
                        return
                    self.previous = time.monotonic()
                    self.current = None
                    self.counts[index] += 1
                    if trace:
                        self.runqueue_ms.append((int(sched.read_text().split()[1])-start)*1e-6)
        except Exception as exc:
            self.error = exc

    def finish(self):
        """Require all queued records to be published before verification."""
        self.ending.set()
        self.pending.put(None, timeout=6)
        stop = time.monotonic() + 7
        for worker in self.workers:
            worker.join(timeout=max(0, stop-time.monotonic()))
        if self.error or any(worker.is_alive() for worker in self.workers):
            raise RuntimeError("playback incomplete") from self.error
