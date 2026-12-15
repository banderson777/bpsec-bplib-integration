"""CCSDS 133.1-B-3 §§4–5 packet vectors, bounds and Linux channel checks."""
import ctypes as ct
import socket
import sys
import unittest

lib = ct.CDLL(sys.argv.pop(1))
ip = b'127.0.0.1'
lib.BP_EppHeader.argtypes = [ct.c_void_p, ct.c_uint, ct.c_size_t]
lib.BP_EppHeader.restype = ct.c_size_t
lib.BP_EppOffset.argtypes = [ct.c_void_p, ct.c_size_t, ct.c_uint]
lib.BP_EppOffset.restype = ct.c_size_t
lib.BP_EppOpen.argtypes = [ct.c_char_p, ct.c_uint16, ct.c_char_p, ct.c_uint16]
lib.BP_EppOpen.restype = ct.c_void_p
lib.BP_EppPort.argtypes = [ct.c_void_p]
lib.BP_EppPort.restype = ct.c_uint16
lib.BP_EppSend.argtypes = lib.BP_EppPoll.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_size_t]
lib.BP_EppClose.argtypes = [ct.c_void_p]
lib.BP_EppClose.restype = None


class Epp(unittest.TestCase):
    """The fixtures construct packets independently of the native encoder."""

    def test_lengths(self):
        """Check inclusive big-endian lengths without allocating the 4 GiB boundary."""
        out = ct.create_string_buffer(8)
        for size, expected in [(1, 'f103'), (253, 'f1ff'), (254, 'f2000102'),
                               (65531, 'f200ffff'), (65532, 'f300000000010004'),
                               (4294967287, 'f3000000ffffffff')]:
            n = lib.BP_EppHeader(out, 4, size)
            self.assertEqual(out.raw[:n], bytes.fromhex(expected))
        for epi, size in [(4, 0), (0, 1), (6, 1), (7, 1), (4, 4294967288)]:
            self.assertEqual(lib.BP_EppHeader(out, epi, size), 0)
        self.assertEqual(lib.BP_EppHeader(out, 1, 2), 2)
        self.assertEqual(out.raw[:2], b'\xe5\x04')

    def test_fixed_and_adaptive(self):
        """Accept user bits and all supported header sizes. Reject wrong-SAP traffic."""
        for vector in ['f10342', 'f2d0000542', 'f30000000000000942']:
            packet = bytes.fromhex(vector)
            self.assertEqual(lib.BP_EppOffset(packet, len(packet), 4), len(packet)-1)
            self.assertEqual(lib.BP_EppOffset(packet, len(packet), 1), 0)
            for n in range(len(packet)):
                self.assertEqual(lib.BP_EppOffset(packet, n, 4), 0)
            self.assertEqual(lib.BP_EppOffset(packet + b'x', len(packet)+1, 4), 0)
        for vector in ['e0', 'e102', 'e200000542', 'f0', 'f102', 'd10342',
                       'fa04000542', 'f201000542', 'f30001000000000942']:
            packet = bytes.fromhex(vector)
            self.assertEqual(lib.BP_EppOffset(packet, len(packet), 4), 0)

    def test_link(self):
        """Deliver only the configured channel's complete BP SDU within the mission cap."""
        with socket.socket(type=socket.SOCK_DGRAM) as peer, socket.socket(type=socket.SOCK_DGRAM) as other:
            peer.bind(('127.0.0.1', 0))
            peer.settimeout(1)
            link = lib.BP_EppOpen(ip, 0, ip, peer.getsockname()[1])
            self.assertTrue(link)
            self.addCleanup(lib.BP_EppClose, link)
            addr = ('127.0.0.1', lib.BP_EppPort(link))
            buf = ct.create_string_buffer(17000)
            packet = b'\xf1\x05abc'
            other.sendto(packet, addr)
            self.assertEqual(lib.BP_EppPoll(link, buf, len(buf)), 0)
            for invalid in [b'\xe0', b'\xe5\x05abc', packet[:-1], packet+b'!']:
                peer.sendto(invalid, addr)
                self.assertEqual(lib.BP_EppPoll(link, buf, len(buf)), 0)
            peer.sendto(packet, addr)
            self.assertEqual(lib.BP_EppPoll(link, buf, 2), -1)
            peer.sendto(b'\xf3\0\0\0\0\0\x42\x70' + bytes(17001), addr)
            self.assertEqual(lib.BP_EppPoll(link, buf, len(buf)), -1)
            body = bytes(range(250)) * 68
            self.assertEqual(lib.BP_EppSend(link, body, len(body)), 0)
            expected = b'\xf2\0\x42\x6c' + body
            self.assertEqual(peer.recvfrom(18000), (expected, addr))
            peer.sendto(expected, addr)
            self.assertEqual(lib.BP_EppPoll(link, buf, len(buf)), len(body))
            self.assertEqual(buf.raw, body)
            self.assertEqual(lib.BP_EppSend(link, body, 17001), -1)


if __name__ == '__main__':
    unittest.main()
