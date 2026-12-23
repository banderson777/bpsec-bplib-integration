"""Independent UDP fixtures for the optional native LTP/UDP CLA.

No BPNode or peer process is required. Check the exact wire fields, retry
identity, receiver admission boundary and complete-report requirement.
"""
import ctypes as ct
import os
import select
import socket
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

lib = ct.CDLL(sys.argv.pop(1))
ip = b'127.0.0.1'
lib.BP_LtpOpen.argtypes = [ct.c_char_p, ct.c_uint16, ct.c_char_p, ct.c_uint64]
lib.BP_LtpOpen.restype = ct.c_void_p
lib.BP_LtpWatch.argtypes = [ct.c_void_p, ct.POINTER(ct.c_uint)]
lib.BP_LtpAvailable.argtypes = [ct.c_void_p, ct.c_int]
lib.BP_LtpAvailable.restype = None
lib.BP_LtpPort.argtypes = [ct.c_void_p]
lib.BP_LtpPort.restype = ct.c_uint16
lib.BP_LtpPoll.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_size_t]
lib.BP_LtpPollBurst.argtypes = lib.BP_LtpPoll.argtypes
lib.BP_LtpPollLimited.argtypes = lib.BP_LtpPoll.argtypes + [ct.c_uint]
lib.BP_LtpWait.argtypes = [ct.c_void_p, ct.c_uint]
lib.BP_LtpFinish.argtypes = [ct.c_void_p, ct.c_int]
lib.BP_LtpClose.argtypes = [ct.c_void_p]
lib.BP_LtpClose.restype = lib.BP_LtpFinish.restype = None
lib.BP_LtpSend.argtypes = [ct.c_char_p, ct.c_uint16, ct.c_uint64, ct.c_void_p, ct.c_size_t, ct.c_uint]


def take(data):
    """Return one encoded SDNV and the unconsumed suffix for report construction."""
    i = next(i for i, byte in enumerate(data) if byte < 128)
    return data[:i + 1], data[i + 1:]


class Ltp(unittest.TestCase):
    """Use loopback with an ephemeral peer port and bounded socket waits."""

    def setUp(self):
        """Bind a fresh test socket for each trial."""
        self.sock = socket.socket(type=socket.SOCK_DGRAM)
        self.addCleanup(self.sock.close)
        self.sock.bind(('127.0.0.1', 0))
        self.port = self.sock.getsockname()[1]
        self.sock.settimeout(1)

    def test_limited_wait(self):
        """Invalid budgets leave data queued and readiness never admits a block."""
        rx = lib.BP_LtpOpen(ip, 0, ip, 128)
        self.assertTrue(rx)
        self.addCleanup(lib.BP_LtpClose, rx)
        dst = ('127.0.0.1', lib.BP_LtpPort(rx))
        data = ct.create_string_buffer(3)
        self.assertEqual(lib.BP_LtpWait(rx, 2), 0)
        lib.BP_LtpAvailable(rx, 0)
        self.assertLess(lib.BP_LtpWait(rx, 0), 0)
        lib.BP_LtpAvailable(rx, 1)
        self.sock.sendto(b'', dst)
        self.sock.sendto(bytes.fromhex('03 8100 02 00 01 00 03 04 00') + b'abc', dst)
        for budget in (0, 33):
            self.assertLess(lib.BP_LtpPollLimited(rx, data, 3, budget), 0)
        self.assertEqual(lib.BP_LtpPollLimited(rx, data, 3, 1), 0)
        self.assertEqual(lib.BP_LtpWait(rx, 1000), 1)
        self.assertEqual(lib.BP_LtpPollLimited(rx, data, 3, 1), 3)
        self.assertEqual(data.raw, b'abc')
        self.assertLess(lib.BP_LtpWait(rx, 0), 0)
        lib.BP_LtpFinish(rx, 1)
        report = self.sock.recv(100)
        # With no further arrivals, the pending report must shorten this wait.
        start = time.monotonic()
        self.assertEqual(lib.BP_LtpWait(rx, 5000), 0)
        self.assertLess(time.monotonic()-start, 4)
        self.assertEqual(lib.BP_LtpPollLimited(rx, data, 3, 4), 0)
        self.assertEqual(self.sock.recv(100), report)

    def test_watch(self):
        """Readiness preserves admission, report deadlines and immediate port reuse."""
        rx = lib.BP_LtpOpen(ip, 0, ip, 128)
        self.assertTrue(rx)
        dest = ("127.0.0.1", lib.BP_LtpPort(rx))
        window = ct.c_uint(0)
        try:
            self.assertLess(lib.BP_LtpWatch(rx, ct.byref(window)), 0)
            window.value = 2000
            lib.BP_LtpAvailable(rx, 0)
            self.assertLess(lib.BP_LtpWatch(rx, ct.byref(window)), 0)
            lib.BP_LtpAvailable(rx, 1)
            fd = lib.BP_LtpWatch(rx, ct.byref(window))
            self.assertGreaterEqual(fd, 0)
            self.addCleanup(os.close, fd)
            self.assertFalse(os.get_inheritable(fd))
            watcher = select.poll()
            watcher.register(fd, select.POLLIN)
            self.assertFalse(watcher.poll(0))
            packet = bytes.fromhex('03 8100 02 00 01 00 03 04 00') + b'abc'
            self.sock.sendto(packet, dest)
            self.assertTrue(watcher.poll(1000))
            data = ct.create_string_buffer(3)
            self.assertEqual(lib.BP_LtpPollBurst(rx, data, 3), 3)
            self.assertEqual(data.raw, b'abc')
            self.assertFalse(watcher.poll(0))
            self.assertLess(lib.BP_LtpWatch(rx, ct.byref(window)), 0)
            lib.BP_LtpFinish(rx, 1)
            again = lib.BP_LtpWatch(rx, ct.byref(window))
            self.assertGreaterEqual(again, 0)
            os.close(again)
            self.assertLessEqual(window.value, 1000)
        finally:
            lib.BP_LtpClose(rx)
        # The old watch must neither pin the port nor follow a replacement.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as replacement:
            replacement.bind(dest)
            self.sock.sendto(b"x", dest)
            self.assertFalse(watcher.poll(0))

    def test_receive(self):
        """Exercise invalid formats, refusal, replay, conflicting data and report ACK."""
        rx = lib.BP_LtpOpen(ip, 0, ip, 128)
        self.assertTrue(rx)
        self.addCleanup(lib.BP_LtpClose, rx)
        dest = ('127.0.0.1', lib.BP_LtpPort(rx))
        buf = ct.create_string_buffer(3)

        def poll(packet):
            """Send exactly one segment and process it on the local induct."""
            self.sock.sendto(packet, dest)
            return lib.BP_LtpPoll(rx, buf, len(buf))

        packet = bytes.fromhex('03 8100 02 00 01 00 03 04 00') + b'abc'
        for bad in [packet[:i] for i in range(len(packet))] + [
                packet + b'x', packet + bytes(20000), b'\x03' + b'\xff' * 11 + packet,
                b'\x03\x80' + packet[1:], b'\x03\x7f' + packet[3:],
                b'\x07' + packet[1:], packet[:4] + b'\x10' + packet[5:]]:
            self.assertEqual(poll(bad), 0)
        self.assertEqual(poll(packet), 3)
        lib.BP_LtpFinish(rx, 0)
        self.sock.settimeout(.04)
        with self.assertRaises(socket.timeout):
            self.sock.recv(96)
        self.assertEqual(poll(packet), 3)
        self.assertEqual(buf.raw, b'abc')
        lib.BP_LtpFinish(rx, 1)
        self.sock.settimeout(1)
        report = self.sock.recv(96)
        self.assertEqual(report[:5], bytes.fromhex('08 8100 02 00'))
        serial, rest = take(report[5:])
        self.assertNotEqual(serial, b'\0')
        self.assertEqual(rest, bytes.fromhex('04 03 00 01 00 03'))
        self.assertEqual(poll(packet), 0)
        self.assertEqual(self.sock.recv(96), report)
        self.assertEqual(poll(b'\x09' + report[1:5] + serial), 0)
        self.assertEqual(poll(packet[:-1] + b'z'), 0)
        self.sock.settimeout(.04)
        with self.assertRaises(socket.timeout):
            self.sock.recv(96)

    def test_distinct_claim(self):
        """Duplicates and gaps cannot turn a partial block into a complete claim."""
        rx = lib.BP_LtpOpen(ip, 0, ip, 128)
        self.assertTrue(rx)
        self.addCleanup(lib.BP_LtpClose, rx)
        dest = ("127.0.0.1", lib.BP_LtpPort(rx))
        buf = ct.create_string_buffer(8)
        for offset, data in ((0, b"ab"), (0, b"ab"), (4, b"ef"), (1, b"Xcd")):
            self.sock.sendto(bytes.fromhex("00 8100 02 00 01") + bytes([offset, len(data)]) + data, dest)
            self.assertEqual(lib.BP_LtpPollBurst(rx, buf, 8), 0)
        self.sock.sendto(bytes.fromhex("03 8100 02 00 01 06 02 04 00") + b"gh", dest)
        self.assertEqual(lib.BP_LtpPollBurst(rx, buf, 8), 0)
        serial, claims = take(self.sock.recv(96)[5:])
        self.assertEqual(claims, bytes.fromhex("04 08 00 02 00 02 04 04"))
        self.sock.sendto(bytes.fromhex("01 8100 02 00 01 02 02 05") + serial + b"cd", dest)
        self.assertEqual(lib.BP_LtpPollBurst(rx, buf, 8), 8)
        self.assertEqual(buf.raw, b"abcdefgh")
        lib.BP_LtpFinish(rx, 1)
        _, claims = take(self.sock.recv(96)[5:])
        self.assertEqual(claims, bytes.fromhex("05 08 00 01 00 08"))

    def test_burst(self):
        """Bound control and invalid traffic and stop at each admission decision."""
        rx = lib.BP_LtpOpen(ip, 0, ip, 128)
        self.assertTrue(rx)
        self.addCleanup(lib.BP_LtpClose, rx)
        dest = ('127.0.0.1', lib.BP_LtpPort(rx))
        buf = ct.create_string_buffer(3)

        def burst():
            """Poll the induct once, allowing up to 32 receives."""
            return lib.BP_LtpPollBurst(rx, buf, len(buf))

        self.assertEqual(burst(), 0)
        # Exactly 32 datagrams before the first checkpoint. A zero-length
        # datagram is consumed too. None of these may trigger admission.
        for data in [b''] + [b'x'] * 30 + [bytes.fromhex('00 8100 02 00 01 00 02') + b'ab']:
            self.sock.sendto(data, dest)
        checkpoint = bytes.fromhex('03 8100 02 00 01 02 01 04 00') + b'c'
        self.sock.sendto(checkpoint, dest)
        self.sock.sendto(checkpoint, dest)
        self.assertEqual(burst(), 0)
        self.assertEqual(burst(), 3)
        self.assertEqual(buf.raw, b'abc')
        self.assertEqual(burst(), -1)
        lib.BP_LtpFinish(rx, 0)
        self.assertEqual(burst(), 3)
        self.sock.settimeout(.05)
        with self.assertRaises(socket.timeout):
            self.sock.recv(96)
        lib.BP_LtpFinish(rx, 1)
        report = self.sock.recv(96)
        serial, _ = take(report[5:])
        self.sock.sendto(b'\x09' + report[1:5] + serial, dest)
        self.sock.sendto(bytes.fromhex('00 8100 03 00 01 00 02') + b'xy', dest)
        self.sock.sendto(bytes.fromhex('03 8100 03 00 01 02 01 05 00') + b'z', dest)
        self.assertEqual(burst(), 3)
        self.assertEqual(buf.raw, b'xyz')
        lib.BP_LtpFinish(rx, 1)
        self.assertEqual(self.sock.recv(96)[3], 3)
        self.assertEqual(burst(), 0)

    def test_report_matching(self):
        """Partial or stale claims cannot complete a send. The retry must be identical."""
        with ThreadPoolExecutor(max_workers=1) as pool:
            sent = pool.submit(lib.BP_LtpSend, ip, self.port, 128, b'abc', 3, 250)
            packet, peer = self.sock.recvfrom(128)
            self.assertEqual(packet[:3], bytes.fromhex('03 8100'))
            session, rest = take(packet[3:])
            self.assertEqual(rest[:4], bytes.fromhex('00 01 00 03'))
            cp, rest = take(rest[4:])
            self.assertEqual(rest, b'\0abc')
            claim = bytes.fromhex('08 8100') + session + b'\0\x07' + cp + bytes.fromhex('03 00 01 00 03')
            for bad in [claim[:-1] + b'\x02', claim + b'x', b'\x08\x01' + claim[3:]]:
                self.sock.sendto(bad, peer)
            self.assertEqual(self.sock.recvfrom(128), (packet, peer))
            self.sock.sendto(claim, peer)
            self.assertEqual(self.sock.recv(96), bytes.fromhex('09 8100') + session + b'\0\x07')
            self.assertEqual(sent.result(), 0)

    def test_policy_and_shutdown(self):
        """Check automatic margins, overrides, limits and stop during suspension."""
        words = ct.c_uint32 * 8
        lib.BP_LtpResolve.argtypes = [ct.c_void_p, ct.c_void_p]
        policy = words(1300, 500, 0, 4000, 2, 1024, 2, 1)
        out = words()
        self.assertEqual(lib.BP_LtpResolve(policy, out), 0)
        self.assertEqual(out[2:4], [3100, 4000])
        for i, value in [(0, 2**32 - 1), (2, 86400001), (4, 33), (5, 63),
                         (5, 17001), (6, 0), (6, 17), (7, 2)]:
            bad = words(*policy)
            bad[i] = value
            self.assertNotEqual(lib.BP_LtpResolve(bad, out), 0)
        gate = ct.CFUNCTYPE(ct.c_int, ct.c_void_p)
        lib.BP_LtpTransfer.argtypes = [ct.c_int, *lib.BP_LtpSend.argtypes[:-1],
                                      ct.c_void_p, gate, ct.c_void_p]
        states = iter([0, 0, -1])
        started = time.monotonic()
        self.assertNotEqual(lib.BP_LtpTransfer(0, ip, self.port, 1, b'x', 1, policy,
                                             gate(lambda _: next(states, -1)), None), 0)
        self.assertLess(time.monotonic()-started, 1)

    def test_session_limit_overlap_and_cancel(self):
        """Reject inconsistent overlaps and free bounded incomplete sessions on CS."""
        rx = lib.BP_LtpOpen(ip, 0, ip, 1)
        self.assertTrue(rx)
        self.addCleanup(lib.BP_LtpClose, rx)
        lib.BP_LtpConfigure.argtypes = [ct.c_void_p, ct.c_void_p]
        self.assertEqual(lib.BP_LtpConfigure(rx, (ct.c_uint32*8)(0, 500, 0, 0, 2, 64, 1, 1)), 0)
        buf = ct.create_string_buffer(3)

        def poll(*values):
            """Inject one datagram and collect the admission result."""
            self.sock.sendto(bytes(values), ('127.0.0.1', lib.BP_LtpPort(rx)))
            return lib.BP_LtpPoll(rx, buf, len(buf))

        self.assertEqual(poll(0, 1, 2, 0, 1, 0, 2, 1, 2), 0)
        self.assertEqual(poll(0, 1, 2, 0, 1, 1, 2, 7, 9), 0)
        self.assertEqual(poll(3, 1, 3, 0, 1, 0, 1, 1, 0, 8), 0)
        self.assertEqual(poll(3, 1, 2, 0, 1, 2, 1, 1, 0, 3), 3)
        self.assertEqual(buf.raw, bytes([1, 2, 3]))
        lib.BP_LtpFinish(rx, 1)
        self.sock.recv(96)
        self.assertEqual(poll(0, 1, 3, 0, 1, 0, 1, 4), 0)
        self.assertEqual(poll(12, 1, 3, 0, 0), 0)
        self.assertEqual(self.sock.recv(96), bytes([13, 1, 3, 0]))
        self.assertEqual(poll(3, 1, 4, 0, 1, 0, 1, 1, 0, 8), 1)
        lib.BP_LtpFinish(rx, 1)

    def test_limits(self):
        """Check the mission maximum, oversize rejection and finite retries on a silent link."""
        for n in [0, 17001]:
            self.assertNotEqual(lib.BP_LtpSend(ip, self.port, 1, bytes(n), n, 10), 0)
        start = time.monotonic()
        self.assertNotEqual(lib.BP_LtpSend(ip, self.port, 1, bytes(17000), 17000, 20), 0)
        self.assertLess(time.monotonic() - start, 2)
        original = self.sock.recv(18000)
        self.assertTrue(original.endswith(bytes(17000)))
        self.assertEqual(self.sock.recv(18000), original)
        self.assertEqual(self.sock.recv(18000), original)
        self.sock.settimeout(.04)
        with self.assertRaises(socket.timeout):
            self.sock.recv(18000)


if __name__ == '__main__':
    unittest.main()
