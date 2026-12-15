"""Independent UDP fixtures for the optional native LTP/UDP CLA.

No BPNode or peer process is required. Check the exact wire fields, retry
identity, receiver admission boundary and complete-report requirement.
"""
import ctypes as ct
import socket
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

lib = ct.CDLL(sys.argv.pop(1))
ip = b'127.0.0.1'
lib.BP_LtpOpen.argtypes = [ct.c_char_p, ct.c_uint16, ct.c_char_p, ct.c_uint64]
lib.BP_LtpOpen.restype = ct.c_void_p
lib.BP_LtpPort.argtypes = [ct.c_void_p]
lib.BP_LtpPort.restype = ct.c_uint16
lib.BP_LtpPoll.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_size_t]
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
