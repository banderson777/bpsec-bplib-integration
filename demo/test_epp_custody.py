"""Independent wire and failure checks for the shared EPP and LTP custody security policy."""
import ctypes as ct
import hmac
import sys
import unittest

import cbor2

from bsl_reference_peer import primary_crc, scope, sequence


def packet(*blocks):
    """Encode the BP array using definite blocks and an indefinite outer array."""
    return b'\x9f' + sequence(*blocks) + b'\xff'


class CustodySecurity(unittest.TestCase):
    """Emulate neighboring custodians 20 and 10 with separate BSL lifetimes."""

    def setUp(self):
        """Create a checksummed BP administrative bundle and disposable test keys."""
        self.key = b'1' * 64
        self.other = b'2' * 64
        self.aes = b'A' * 32
        self.primary = primary_crc([7, 6, 0, [2, [10, 0]], [2, [20, 0]], [2, [0, 0]], [1000, 1], 300000])
        self.data = [1, 1, 0, 0, cbor2.dumps([13, {1: [[1, 7, [1]]]}])]
        self.plain = packet(self.primary, self.data)
        self.addCleanup(lib.BPLib_BSL_SecurityClose)

    def transform(self, sign, raw, reject=False, capacity=2048):
        """Check both the status and absence of partially published output on failure."""
        out = ct.create_string_buffer(2048)
        length = ct.c_size_t(42)
        status = lib.BPLib_BSL_EppCcs(sign, raw, len(raw), out, capacity, ct.byref(length))
        if reject:
            self.assertNotEqual(status, 0)
            self.assertEqual(length.value, 0)
            self.assertEqual(out.raw, bytes(len(out)))
        else:
            self.assertEqual(status, 0)
            self.assertGreater(length.value, 0)
        return out.raw[:length.value]

    def signed(self):
        """Sign as relay 20, then discard its security state."""
        self.assertEqual(lib.BPLib_BSL_EppInit(20, None, self.key, self.other), 0)
        result = self.transform(True, self.plain)
        lib.BPLib_BSL_SecurityClose()
        return result

    def test_independent_mac_and_rejection(self):
        """Validate the full-scope input with Python and check tamper resistance."""
        raw = self.signed()
        primary, bib, data = cbor2.loads(raw)
        self.assertEqual(primary, self.primary)
        self.assertEqual(data, self.data)
        self.assertEqual(bib[:4], [11, 2, 0, 0])
        tag = hmac.digest(self.key, scope(primary, data, bib) + cbor2.dumps(data[4]), 'sha512')
        self.assertIn(tag, bib[4])
        self.assertEqual(lib.BPLib_BSL_EppInit(10, self.aes, None, self.key), 0)
        for invalid in (self.plain, raw[:-2], raw.replace(tag, bytes(64)),
                        packet(primary, bib, bib, data),
                        packet(primary, bib, [*data[:4], data[4][:-1] + b'\x02'])):
            self.transform(False, invalid, reject=True)
        self.transform(False, raw, reject=True, capacity=1)
        result = cbor2.loads(self.transform(False, raw))
        self.assertEqual(result[1][4], self.data[4])
        self.assertEqual(result[1][3], 1)

    def test_wrong_key_or_neighbor(self):
        """A shared key alone does not authorize the wrong neighbor or direction."""
        raw = self.signed()
        self.assertEqual(lib.BPLib_BSL_EppInit(10, self.aes, None, self.other), 0)
        self.transform(False, raw, reject=True)
        self.transform(True, self.plain, reject=True)
        lib.BPLib_BSL_SecurityClose()
        self.assertEqual(lib.BPLib_BSL_EppInit(30, None, self.other, self.key), 0)
        self.transform(False, raw, reject=True)
        self.transform(True, self.plain, reject=True)

    def test_spp_ion_return(self):
        """Accept only the pinned 40 -> 30 -> 20 path with an intact full-scope BIB."""
        primary = primary_crc([7, 2, 0, [2, [20, 0]], [2, [40, 0]], [1, 0], [1000, 1], 60000])
        bib = [11, 2, 0, 0, b'']
        tag = hmac.digest(self.key, scope(primary, self.data, bib) + cbor2.dumps(self.data[4]), 'sha512')
        bib[4] = sequence([1], 1, 1, [2, [40, 0]], [[1, 7], [3, 7]], [[[1, tag]]])
        previous = [6, 3, 16, 0, cbor2.dumps([2, [30, 0]])]
        age = [7, 4, 1, 0, cbor2.dumps(11)]
        valid = packet(primary, bib, previous, age, self.data)
        self.assertEqual(lib.BPLib_BSL_EppInit(20, None, self.other, self.key), 0)
        self.transform(False, valid, reject=True)
        self.assertNotEqual(lib.BPLib_BSL_NextCustodian(50), 0)
        self.assertEqual(lib.BPLib_BSL_NextCustodian(40), 0)
        for invalid in (valid.replace(tag, bytes(64)), packet(primary, previous, age, self.data),
                        packet(primary, bib, previous, previous, age, self.data),
                        packet(primary, bib, previous, self.data),
                        packet(primary, bib, age, self.data),
                        valid.replace(previous[4], cbor2.dumps([2, [31, 0]])),
                        packet(primary, bib, previous, [*age[:4], cbor2.dumps(60000)], self.data),
                        packet(primary, bib, previous, [*age[:4], bytes([24, 1])], self.data)):
            self.transform(False, invalid, reject=True)
        opened = cbor2.loads(self.transform(False, valid))
        self.assertEqual(next(b[4] for b in opened[1:] if b[0] == 1), self.data[4])

    def test_signing_policy(self):
        """Forbid key reuse, endpoint secrets on relays and signing other records."""
        for keys in ((self.aes, self.key, self.other), (None, self.key, self.key),
                     (None, self.key, None), (None, None, self.other)):
            self.assertNotEqual(lib.BPLib_BSL_EppInit(20, *keys), 0)
        self.assertEqual(lib.BPLib_BSL_EppInit(20, None, self.key, self.other), 0)
        self.transform(True, packet(self.primary, [*self.data[:4], cbor2.dumps([1, []])]), reject=True)
        self.transform(True, self.plain, reject=True, capacity=1)


if __name__ == '__main__':
    lib = ct.CDLL(sys.argv.pop(1))
    lib.BPLib_BSL_EppInit.argtypes = [ct.c_uint, ct.c_void_p, ct.c_void_p, ct.c_void_p]
    lib.BPLib_BSL_EppCcs.argtypes = [ct.c_bool, ct.c_void_p, ct.c_size_t, ct.c_void_p,
                                    ct.c_size_t, ct.POINTER(ct.c_size_t)]
    lib.BPLib_BSL_SecurityClose.restype = None
    unittest.main()
