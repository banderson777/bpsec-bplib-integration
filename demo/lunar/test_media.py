# SPDX-License-Identifier: Apache-2.0
"""Loopback checks for the standalone Rust and C media adapters."""

import os
import socket
import struct
import subprocess as sp
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def rtp(n, source=1001):
    """One small dynamic payload with a fixed loopback source."""
    return struct.pack("!BBHII", 128, 224, n, 123, source) + b"frame"


class Media(unittest.TestCase):
    """Test rollover, framing and refusal of ambiguous or incomplete inputs."""

    def source(self, packets):
        """Start a fresh receiver, then signal local end of source."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "session").write_bytes(os.urandom(16))
        q = root / "input"
        q.mkdir()
        with sp.Popen([ROOT / "rtp_input"], cwd=root, stderr=sp.DEVNULL) as proc:
            try:
                for _ in range(100):
                    if (q / "ready").exists():
                        break
                    time.sleep(0.01)
                self.assertTrue((q / "ready").exists())
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    for p in packets:
                        s.sendto(p, ("127.0.0.1", 46720 + 2 * int(os.getenv("SUIT_INDEX", "0"))))
                (q / "stop").touch()
                return q, proc.wait(2)
            finally:
                if proc.poll() is None:
                    proc.kill()

    def test_local_burst(self):
        """Pause each local reader with a tiny queue and preserve every packet across wrap."""
        packets = [rtp((65500+i) % 65536, 1002) + bytes(1120) for i in range(384)]
        env = dict(os.environ, LUNAR_LOCAL_RTP="1", LUNAR_CREW="3", SUIT_INDEX="2")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "session").write_bytes(os.urandom(16))
            q = root / "input"
            q.mkdir()
            a, b = socket.socketpair(type=socket.SOCK_DGRAM)
            with a, b:
                b.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 8192)
                b.settimeout(3)
                with sp.Popen([ROOT / "rtp_input"], cwd=root, env=env, stdin=a) as proc:
                    try:
                        for packet in packets:
                            self.assertEqual(b.send(packet), len(packet))
                        (q / "stop").touch()
                        self.assertEqual(proc.wait(3), 0)
                    finally:
                        if proc.poll() is None:
                            proc.kill()
            n = int((q / "eof").read_text())
            for i in range(n):
                (q / f"ground-{i:06}.ts").write_bytes((q / f"{i:08}.adu").read_bytes()[40:])
            (q / "complete").write_bytes((q / f"{n:08}.adu").read_bytes())
            a, b = socket.socketpair(type=socket.SOCK_DGRAM)
            with a, b:
                a.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 8192)
                b.settimeout(3)
                with sp.Popen([ROOT / "rtp_output"], cwd=q, env=env, stdin=a) as child:
                    try:
                        time.sleep(.15)
                        self.assertIsNone(child.poll())
                        self.assertEqual([b.recv(1500) for _ in packets], packets)
                        self.assertEqual(child.wait(3), 0)
                    finally:
                        if child.poll() is None:
                            child.kill()

    def test_local_gap(self):
        """Backpressure does not allow skipping validation or changing camera."""
        env = dict(os.environ, LUNAR_LOCAL_RTP="1", LUNAR_CREW="3", SUIT_INDEX="1")
        for invalid in [rtp(2, 1002), rtp(3)]:
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "session").write_bytes(os.urandom(16))
                q = Path(d) / "input"
                q.mkdir()
                a, b = socket.socketpair(type=socket.SOCK_DGRAM)
                with a, b:
                    b.send(rtp(1))
                    b.send(invalid)
                    result = sp.run([ROOT / "rtp_input"], cwd=d, stdin=a, env=env,
                                    stderr=sp.PIPE, timeout=3)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse((q / "eof").exists())

    def test_loop(self):
        """Verify byte identity across RTP sequence rollover and an EOF."""
        self.round_trip([rtp(65535), rtp(0)])

    def test_three_cameras(self):
        """Allow independent rollover while rejecting unknown or skipped SSRC sequences."""
        with patch.dict(os.environ, LUNAR_CREW="3"):
            streams = [(65535, 1001), (1, 1002), (0, 1003), (0, 1001), (2, 1002)]
            self.round_trip([rtp(n, source) for n, source in streams])
            for invalid in ([rtp(0, 1004)], [rtp(1), rtp(2, 1002), rtp(3)]):
                q, status = self.source(invalid)
                self.assertNotEqual(status, 0)
                self.assertFalse((q / "eof").exists())

    def round_trip(self, packets):
        """Pass all datagrams through the Rust queue and C publisher in arrival order."""
        q, status = self.source(packets)
        self.assertEqual(status, 0)
        n = int((q / "eof").read_text())
        for i in range(n):
            record = (q / f"{i:08}.adu").read_bytes()
            self.assertEqual(record[:4], b"BPD1")
            (q / f"ground-{i:06}.ts").write_bytes(record[40:])
        (q / "complete").write_bytes((q / f"{n:08}.adu").read_bytes())
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("127.0.0.1", 46721 + 2 * int(os.getenv("SUIT_INDEX", "0"))))
            sock.settimeout(2)
            sp.run([ROOT / "rtp_output"], cwd=q, timeout=2, check=True)
            self.assertEqual(packets, [sock.recv(1500) for _ in packets])

    def test_pinned_camera(self):
        """Reject another astronaut even when the supplied SSRC is registered."""
        for i in (1, 2, 3):
            with patch.dict(os.environ, LUNAR_CREW="3", SUIT_INDEX=str(i)):
                self.round_trip([rtp(1, 1000+i)])
                other = rtp(1, 1001+i%3)
                q, status = self.source([other])
                self.assertNotEqual(status, 0)
                self.assertFalse((q / "eof").exists())
                (q / "ground-000000.ts").write_bytes(struct.pack("!H", len(other)) + other)
                self.assertEqual(sp.run([ROOT / "rtp_output"], cwd=q, timeout=2).returncode, 8)

    def test_invalid_source(self):
        """Discard short, wrong-type, gapped, duplicate and mixed-source sessions."""
        for stream in (
            [b"bad"],
            [bytes(13)],
            [rtp(1), rtp(3)],
            [rtp(1), rtp(1)],
            [rtp(1), rtp(2)[:8] + bytes(4) + b"z"],
        ):
            q, status = self.source(stream)
            self.assertNotEqual(status, 0)
            self.assertFalse((q / "eof").exists())

    def test_invalid_output(self):
        """Reject an incomplete prefix, length overflow, zero length or wrong RTP version."""
        with tempfile.TemporaryDirectory() as d:
            for record in (b"\0", b"\xff\xff", b"\0\0", b"\0\r" + bytes(13)):
                (Path(d) / "ground-000000.ts").write_bytes(record)
                self.assertNotEqual(
                    sp.run([ROOT / "rtp_output"], cwd=d, timeout=2).returncode, 0
                )


if __name__ == "__main__":
    unittest.main()
