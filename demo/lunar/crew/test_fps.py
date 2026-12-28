# SPDX-License-Identifier: Apache-2.0
"""Frame clocks, stalls and feedback from the two smaller suit cameras."""

import os
import tempfile
import unittest
from bisect import bisect_right
from pathlib import Path
from unittest.mock import patch

from crew.adaptive import (
    Feedback, Playout, PreviewGuard, atomic, camera_fps, camera_size, choose, fixture_names,
    source_ns, validate_ladder,
)
from crew.compare_fps import markers, previous_pacing
from crew.diagnostics import frame_gaps
from crew.uhd_results import playback


class FrameRates(unittest.TestCase):
    """Exercise both rates without GStreamer or a live VM."""

    def test_clock(self):
        """Round-trip all three minutes at 90 kHz without a single tick of drift."""
        for fps in (20, 30):
            for n in range(fps * 180):
                stamp = source_ns(n, fps)
                ticks = stamp * 90000 // 1_000_000_000
                self.assertEqual(ticks, n * (90000 // fps))
                self.assertEqual(ticks * 1_000_000_000 // 90000, n * 1_000_000_000 // fps)

    def test_config(self):
        """UHD rate overrides never change the two independent background clocks."""
        with patch.dict(os.environ, LUNAR_UHD="1", LUNAR_UHD_FPS="30"):
            self.assertEqual([camera_fps(i) for i in (1, 2, 3)], [30, 20, 20])
            for name, value in (("LUNAR_UHD_FPS", "25"), ("LUNAR_UHD", "0")):
                with patch.dict(os.environ, {name: value}), self.assertRaises(ValueError):
                    camera_fps(1)
        for slots, fps, reserve in [(21, 30, 550), (32, 25, 550), (32, 20, 1001), (32, 30, -1)]:
            with self.assertRaises(ValueError):
                Playout(None, 2250, slots, 400, fps, reserve)

    def test_three_uhd(self):
        """Keep the three VP9 ladders independent while matching geometry and clocks."""
        with patch.dict(os.environ, LUNAR_UHD="1", LUNAR_UHD_FPS="30", LUNAR_ALL_UHD="1"):
            names = set()
            for i in (1, 2, 3):
                self.assertEqual(camera_fps(i), 30)
                self.assertEqual(camera_size(i, True, True), (3840, 2160))
                for profile in ("standard", "shared"):
                    names.update(fixture_names(i, profile).values())
            self.assertEqual(len(names), 12)
            self.assertEqual(fixture_names(1), {5000: "1.ivf", 3200: "3200.ivf"})
            self.assertEqual(camera_size(3, True), (512, 384))
            for key, value in (("LUNAR_UHD", "0"), ("LUNAR_ALL_UHD", "2")):
                with patch.dict(os.environ, {key: value}), self.assertRaises(ValueError):
                    camera_fps(2)
        with self.assertRaises(ValueError):
            fixture_names(1, "unknown")
        with self.assertRaises(ValueError):
            camera_size(2, False, True)

    def test_shared_feedback(self):
        """Recover only after low pressure persists and reject mixed profiles."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            controller = Feedback(root, 32, 56, 2, "shared")
            self.assertEqual(choose(root, 0, "shared")[-1], 1600)
            for now, depth, expected in ((1, 0, 2400), (2, 56, 1600), (3, 32, 1600),
                                         (4, 32, 1600), (5, 32, 2400)):
                controller.sample(now, depth)
                self.assertEqual(choose(root, now, "shared")[-1], expected)
            self.assertEqual(choose(root, 8, "shared")[-1], 1600)
            atomic(root / "rover.json", [8, 0, 5000])
            with self.assertRaises(ValueError):
                choose(root, 8, "shared")

    def test_30hz_reserve(self):
        """Conserve the queue only under pressure and respect the bounded drift."""
        writer = Playout(None, 2250, 32, 400, 30, 550)
        try:
            self.assertEqual((writer.low, writer.high), (17, 20))
            with patch("crew.adaptive.time.monotonic", return_value=20):
                writer.last_ready = 19.99
                self.assertAlmostEqual(writer.paced(20, 20, 16), 20 + 1 / 30)
                writer.last_ready = 19.8
                self.assertAlmostEqual(writer.paced(20, 20, 16), 20 + .060)
                self.assertAlmostEqual(writer.paced(20, 20, 17), 20 + 1 / 30)
                self.assertAlmostEqual(writer.paced(20, 20, 20), 20 + 1 / 60)
                self.assertAlmostEqual(writer.paced(20, 20.37, 0), 20.4)
                self.assertAlmostEqual(writer.paced(20, 20.9, 0), 20.9 + 1 / 60)
        finally:
            writer.finish()

    def test_30hz_order(self):
        """Allow rounded-down 90 kHz decoder time and reject skipped or repeated PTS."""
        seen = []
        writer = Playout(seen.append, 1, 32, 0, 30)
        try:
            writer.submit(0, 0, bytes(12))
            for invalid in [0, 33333334, 50000000, 66666666]:
                with self.assertRaises(ValueError):
                    writer.submit(0, invalid, bytes(11))
            writer.submit(0, 33333333, bytes(13))
            writer.submit(0, 66666666, bytes(14))
            writer.submit(0, 100000000, bytes(15))
        finally:
            writer.finish()
        self.assertEqual([len(record) for record in seen], [12, 13, 14, 15])

    def test_ladder(self):
        """Require keyframes at second boundaries in both VP9 representations."""
        frames = [bytes.fromhex("82498342")] + [b"p"] * 29
        validate_ladder(frames * 2, frames * 2, 30)
        for broken in (frames + [b"p"] * 30, frames * 2 + [b"p"]):
            with self.assertRaises(ValueError):
                validate_ladder(broken, broken, 30)

    def test_stale_second_view(self):
        """A single stale camera must request a lower rate before rover congestion."""
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LUNAR_ALL_VIEWS="1"):
            guard = PreviewGuard(Path(tmp), 0, 2250, 400)
            for name, t in (("latest", 8.5), ("latest2", 8.0), ("latest3", 8.4)):
                atomic(Path(tmp) / (name + ".json"), t)
            self.assertEqual([guard.pressure(a) for a in guard.observations(10)], [0, 2, 0])
            with patch.dict(os.environ, LUNAR_ALL_VIEWS="0"):
                self.assertEqual(guard.observations(10), [1500])

    def test_drought(self):
        """Stress the previously observed 962 ms gap and 376 ms deadline miss together."""
        targets = [2.25 + i / 20 for i in range(120)]
        # A constructed envelope from two maxima, not a recovered arrival trace.
        ready = [t - .536 if i < 60 else max(targets[60] + .376, t - .55)
                 for i, t in enumerate(targets)]
        self.assertAlmostEqual(ready[60] - ready[59], .962)
        old = previous_pacing(dict(ready=ready, deadlines=targets, fps=20))
        self.assertAlmostEqual(old["interval_ms"]["maximum"], 146)
        writer = Playout(None, 2250, 32, 400, 20, 550)
        output = []
        try:
            for i, target in enumerate(targets):
                previous = output[-1] if output else None
                now = max(previous or 0, ready[i])
                count = bisect_right(ready, now)
                writer.last_ready = ready[count - 1]
                if count == len(ready):
                    writer.ending.set()
                with patch("crew.adaptive.time.monotonic", return_value=now):
                    output.append(max(now, writer.paced(target, previous, count - i - 1)))
        finally:
            writer.finish()
        self.assertLess(max(t - p for p, t in zip(output, output[1:])), .107)
        self.assertEqual(output[-1], targets[-1])

    def test_markers(self):
        """Check the last packet, clock and source even when a frame spans two records."""
        def packet(ts):
            """Construct one minimal marked RTP packet from suit 1."""
            return b"\x00\x0d\x80\xe0\x00\x00" + ts.to_bytes(4, "big") + (1001).to_bytes(4, "big") + b"x"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ground-000000.ts").write_bytes(packet(0).replace(b"\xe0", b"\x60"))
            (root / "ground-000001.ts").write_bytes(packet(0) + packet(3000))
            self.assertEqual(list(markers(root, 2, 30, 1001)), [2, 2])
            for rate, source in ((20, 1001), (30, 1002)):
                with self.assertRaises(ValueError):
                    list(markers(root, 2, rate, source))

    def test_timing_bins(self):
        """Use source seconds for the reported worst gap and per-second latency bins."""
        schedule = [k / 30 for k in range(60)]
        ready = [t + 1 for t in schedule]
        actual = [t + 2.25 + (0.3 if i >= 30 else 0) for i, t in enumerate(schedule)]
        rx = dict(fps=30, peak=21, ready=ready, ends=ready, decoded=ready, published=actual,
                  deadlines=[t + 2.25 for t in schedule])
        summary = playback(dict(times=schedule, fps=30), rx, schedule)
        self.assertEqual(summary["ready_one_second_means_ms"], [1000.0, 1000.0])
        self.assertEqual(frame_gaps(rx)["largest_publication_gaps_ms"][0]["source_s"], 1)


if __name__ == "__main__":
    unittest.main()
