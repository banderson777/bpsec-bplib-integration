# SPDX-License-Identifier: Apache-2.0
"""Deterministic control, validation and buffered delivery regressions."""

import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path

from crew.adaptive import Feedback, Playout, PreviewGuard, atomic, choose, validate_ladder
from crew.uhd_results import adaptation, playback


class Adaptive(unittest.TestCase):
    """Exercise the controller independently of a flight runtime."""

    def setUp(self):
        """Use private, disposable feedback paths."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def test_hysteresis(self):
        """A brief dip or an interrupted dwell must not raise the bitrate."""
        feedback = Feedback(self.work, 10, 40, 2)
        for t, depth, expected in [
            (0, 20, 5000), (1, 40, 3200), (2, 10, 3200), (3, 11, 3200),
            (4, 10, 3200), (5, 10, 3200), (6, 8, 5000), (7, 39, 5000),
        ]:
            feedback.sample(t, depth)
            self.assertEqual(choose(self.work, t + .1), [t, depth, expected])

    def test_residence(self):
        """Correlate reordered link observations and fail on missing stages."""
        import json
        from crew.diagnostics import residence

        directory = self.work / "pass"
        directory.mkdir()
        rows = [
            [[10, 0, 4], a, b, t, 0.05]
            for a, b, t in [(10, 11, 2.0), (6, 10, 1.5), (3, 6, 1.3),
                            (2, 3, 1.2), (1, 2, 1.0)]
        ]
        stages = directory / "stages.jsonl"
        stages.write_text("\n".join(map(json.dumps, rows)))
        result = residence(self.work)
        self.assertAlmostEqual(result["stations"][10]["residence_ms"]["mean"], 450)
        self.assertAlmostEqual(result["residence_ms"]["rover"]["mean"], 150)
        stages.write_text("\n".join(map(json.dumps, rows[:-1])))
        with self.assertRaises(ValueError):
            residence(self.work)

    def test_recovery_guard(self):
        """A quiet rover cannot raise the rate during downstream starvation."""
        guard = PreviewGuard(self.work, 1, 2250, 400)
        self.assertEqual(guard.pressure(guard.age(3)), 2)
        atomic(self.work / "latest.json", 2.5)
        self.assertEqual(guard.age(4), 1500)
        feedback = Feedback(self.work, 32, 56, 2)
        for tick, age, expected in [
            (0, 1850, 3200), (1, 1600, 3200), (2, 1750, 3200),
            (3, 1600, 3200), (4, 1700, 3200), (5, 1500, 5000),
            (6, 1800, 5000), (7, 1900, 3200),
        ]:
            feedback.sample(tick, 4, guard.pressure(age))
            self.assertEqual(feedback.rate, expected)
        for bad in [-1, float("inf"), float("nan")]:
            self.assertEqual(guard.pressure(bad), 2)
        with self.assertRaises(ValueError):
            PreviewGuard(self.work, 0, 2250, 2250)

    def test_stale(self):
        """Start low without feedback and require fresh evidence after a gap."""
        self.assertEqual(choose(self.work, 0)[2], 3200)
        feedback = Feedback(self.work)
        feedback.sample(1, 0)
        self.assertEqual(choose(self.work, 3.01)[2], 3200)
        feedback.sample(8, 0)
        self.assertEqual(choose(self.work, 8)[2], 3200)
        with self.assertRaises(ValueError):
            feedback.sample(9, -1)
        with self.assertRaises(ValueError):
            Feedback(self.work, 4, 4)

    def test_fixture_alignment(self):
        """Only matching one-second VP9 groups can be interchanged."""
        frames = [bytes.fromhex("82498342")] + [b"inter"] * 19
        validate_ladder(frames, frames)
        for bad in ([], frames[:-1], frames[1:] + frames[:1]):
            with self.assertRaises(ValueError):
                validate_ladder(frames, bad)

    def test_feedback_audit(self):
        """Reject a selection which does not agree with the recorded sample."""
        feedback = Feedback(self.work / "pass")
        feedback.work.mkdir()
        feedback.sample(1, 80)
        with self.assertRaises(ValueError):
            adaptation(self.work, {"times": [1.1], "decisions": [[1, 80, 5000]]})


class Buffered(unittest.TestCase):
    """Confirm bounds, timing and error propagation."""

    def test_clock(self):
        """Late arrival catches up at most twice as fast without shifting future targets."""
        self.assertEqual(Playout.due(2, None), 2)
        self.assertAlmostEqual(Playout.due(2, 2.1), 2.125)
        self.assertEqual(Playout.due(3, 2.25), 3)
        with self.assertRaises(ValueError):
            playback({}, {"ready": [], "deadlines": [1, 1.2], "published": []}, [0, .05])

    def test_fixed_replay(self):
        """Count a starvation gap even when several following frames arrive together."""
        from crew.diagnostics import fixed_replay

        result = fixed_replay(dict(ready=[0, 1.2, 1.2], deadlines=[1, 1.05, 1.1]))
        self.assertAlmostEqual(result["interval_ms"]["maximum"], 200)
        self.assertAlmostEqual(result["interval_ms"]["minimum"], 25)
        self.assertEqual(result["over_100ms"], 1)

    def test_elastic(self):
        """Stretch on low water, coast, catch up and respect the drift limit."""
        with self.assertRaises(ValueError):
            Playout(None, 2250, 8, 400)
        with self.assertRaises(ValueError):
            Playout(None, 2250, 32, 501)
        w = Playout(None, 2250, 32, 400)
        try:
            self.assertEqual(w.paced(10, None, 0), 10)
            self.assertAlmostEqual(w.paced(10, 9.95, 7), 10.035)
            self.assertAlmostEqual(w.paced(10, 10.36, 2), 10.4)
            self.assertAlmostEqual(w.paced(10, 10.1, 8), 10.15)
            self.assertAlmostEqual(w.paced(10, 10.1, 10), 10.125)
            self.assertAlmostEqual(w.paced(10, 11, 0), 11.025)
        finally:
            w.finish()
        self.assertEqual(w.paced(10, 9.95, 0), 10)

    def test_order(self):
        """Deliver complete ordered records before EOS and refuse invalid PTS or size."""
        seen = []
        writer = Playout(seen.append, 1, 2)
        origin = time.monotonic()
        with self.assertRaises(ValueError):
            writer.submit(origin, 1, bytes(12))
        with self.assertRaises(ValueError):
            writer.submit(origin, 0, bytes(524288))
        writer.submit(origin, 0, bytes(12))
        writer.submit(origin, 50000000, bytes(13))
        writer.finish()
        self.assertEqual(seen, [bytes(12), bytes(13)])
        self.assertLessEqual(writer.deadlines[-1], time.monotonic())

    def test_shared_deadline(self):
        """Each deadline advances exactly once even with three competing clocks."""
        import os
        from unittest.mock import patch

        with patch.dict(os.environ, LUNAR_PLAYOUT_WORKERS="3"):
            seen = []
            writer = Playout(seen.append, 1, 8, fps=30)
            origin = time.monotonic()
            records = [bytes([n])*12 for n in range(12)]
            for n, record in enumerate(records):
                writer.submit(origin, n*1000000000//30, record)
            writer.finish()
            self.assertEqual(seen, records)
            self.assertEqual(len(writer.workers), 3)
            self.assertEqual(sum(writer.counts), len(records))
            self.assertFalse(any(t.is_alive() for t in writer.workers))
        for value in ("0", "4"):
            with patch.dict(os.environ, LUNAR_PLAYOUT_WORKERS=value), self.assertRaises(ValueError):
                Playout(seen.append, 1)

    def test_bound(self):
        """A stalled publisher cannot grow memory or silently discard a frame."""
        entered = threading.Event()
        release = threading.Event()

        def pause(record):
            """Hold the writer while filling its one spare slot."""
            entered.set()
            release.wait(2)

        writer = Playout(pause, 1, 1)
        try:
            writer.submit(0, 0, bytes(12))
            self.assertTrue(entered.wait(1))
            writer.submit(0, 50000000, bytes(12))
            with self.assertRaises(queue.Full):
                writer.submit(0, 100000000, bytes(12))
        finally:
            release.set()
            writer.finish()
        self.assertEqual(writer.peak, 1)

    def test_error(self):
        """Propagate publication errors out of the thread."""
        def fail(record):
            """Simulate a failed atomic publication."""
            raise OSError("write failed")

        writer = Playout(fail, 1)
        writer.submit(0, 0, bytes(12))
        with self.assertRaises(RuntimeError):
            writer.finish()
        for delay, slots in [(0, 32), (1, 0), (5001, 20), (1, 129)]:
            with self.assertRaises(ValueError):
                Playout(fail, delay, slots)


if __name__ == "__main__":
    unittest.main()
