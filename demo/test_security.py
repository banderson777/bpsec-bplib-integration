"""Exercise the compiled endpoint policy on genuine BPv7/BPSec wire bundles."""
import ctypes
import io
import tempfile
from unittest.mock import patch
import os
from pathlib import Path
import sys
import unittest
import cbor2
if __package__:
    from . import bsl_reference_peer as peer
else:
    import bsl_reference_peer as peer
from cryptography.exceptions import InvalidTag

DEFAULT_LIBRARY = Path(__file__).resolve().parents[1] / 'demo/build/integration/libbplib_bsl_security.so'
LIBRARY = Path(os.environ.get('BPSEC_SECURITY_TEST_LIBRARY', DEFAULT_LIBRARY)).resolve()


def wire(blocks):
    """Encode the BPv7 outer indefinite array used by BPLib and BSL."""
    return b'\x9f' + b''.join(cbor2.dumps(block) for block in blocks) + b'\xff'


class EndpointSecurity(unittest.TestCase):
    """Exercise the compiled C endpoint policy with independent keys and wire fixtures."""
    @classmethod
    def setUpClass(cls):
        """Load the compiled bridge once and declare its pointer and size argument types."""
        cls.lib = ctypes.CDLL(str(LIBRARY))
        cls.lib.BPLib_BSL_SecurityInitLunarPair.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
        cls.lib.BPLib_BSL_SecurityInitLunar.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
        cls.lib.BPLib_BSL_SecurityInit.argtypes = [ctypes.c_void_p]
        cls.lib.BPLib_BSL_SecurityInitProfile.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_bool]
        cls.lib.BPLib_BSL_SecurityInitWithIntegrity.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        cls.lib.BPLib_BSL_SecurityInitExperimental.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        cls.lib.BPLib_BSL_SecurityTransform.argtypes = [ctypes.c_bool, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]

        cls.lib.BPLib_BSL_ProtectBCB.argtypes = cls.lib.BPLib_BSL_SecurityTransform.argtypes

    def setUp(self):
        """Initialize a fresh endpoint key and a minimal BPv7 bundle for each test."""
        self.key = os.urandom(32)
        self.assertEqual(self.lib.BPLib_BSL_SecurityInit(self.key), 0)
        self.addCleanup(self.lib.BPLib_BSL_SecurityClose)
        self.plain = wire([peer.primary_crc([7, 4, 0, [2, [50, 1]], [2, [10, 1]], [2, [10, 0]], [1000, 1], 3600000]), [1, 1, 0, 0, b'authenticated video chunk']])

    def transform(self, protect, data, success=True, capacity=17000):
        """Run the bridge and assert either encoded output or a fail-closed buffer."""
        output = ctypes.create_string_buffer(b'x' * capacity)
        length = ctypes.c_size_t(99)
        result = self.lib.BPLib_BSL_SecurityTransform(protect, data, len(data), output, capacity, ctypes.byref(length))
        if success:
            self.assertEqual(result, 0)
            return output.raw[:length.value]
        self.assertNotEqual(result, 0)
        self.assertEqual(length.value, 0)
        self.assertEqual(output.raw[:capacity], b'x' * capacity)

    def test_tag_placement(self):
        """RFC 9173 §§4.4, 4.8.1. Test both source forms without changing the default."""
        source = self.lib.BPLib_BSL_ProtectBCB
        original = cbor2.loads(self.plain)
        for append in (False, True, False):
            output = ctypes.create_string_buffer(17000)
            size = ctypes.c_size_t()
            self.assertEqual(source(append, self.plain, len(self.plain), output, len(output),
                                    ctypes.byref(size)), 0)
            frame = output.raw[:size.value]
            primary, bcb, payload = cbor2.loads(frame)
            params, result = peer.fields(bcb[4])[-2:]
            self.assertEqual(len(payload[4]), len(original[-1][4]) + (16 if append else 0))
            if append:
                self.assertEqual(result, [[]])
                sealed = payload[4]
            else:
                tag = result[0][0][1]
                self.assertEqual(len(tag), 16)
                sealed = payload[4] + tag
            self.assertEqual(peer.AESGCM(self.key).decrypt(dict(params)[1], sealed,
                             peer.scope(primary, payload, bcb)), original[-1][4])
            self.assertEqual(cbor2.loads(self.transform(False, frame)), original)
            if append:
                for damaged in (sealed[:-1], sealed[:15], sealed[:-1] + bytes([sealed[-1] ^ 1])):
                    self.transform(False, wire([primary, bcb, payload[:4] + [damaged]]), False)
                fields = peer.fields(bcb[4])
                fields[-1] = [[[1, sealed[-16:]]]]
                self.transform(False, wire([primary, bcb[:4] + [peer.sequence(*fields)], payload]), False)
                self.assertEqual(len(peer.fields(cbor2.loads(self.transform(True, self.plain))[1][4])[-1][0]), 1)

    def test_demo_tag_selection(self):
        """Capture the option only at init. Reject invalid and non-BCB settings."""
        close = self.lib.BPLib_BSL_SecurityClose
        init = self.lib.BPLib_BSL_SecurityInitProfile
        close()
        with patch.dict(os.environ, BPNODE_DEMO_APPEND_AUTHTAG='true'):
            self.assertNotEqual(init(self.key, None, 0, False), 0)
        with patch.dict(os.environ, BPNODE_DEMO_APPEND_AUTHTAG='1'):
            for aes, mac in ((None, bytes(64)), (self.key, bytes(64))):
                self.assertNotEqual(init(aes, mac, 0, aes is not None), 0)
            self.assertEqual(init(self.key, None, 0, False), 0)
        self.assertEqual(peer.fields(cbor2.loads(self.transform(True, self.plain))[1][4])[-1], [[]])
        close()
        self.assertEqual(init(None, bytes(64), 0, False), 0)
        output = ctypes.create_string_buffer(b'unchanged')
        size = ctypes.c_size_t(42)
        self.assertNotEqual(self.lib.BPLib_BSL_ProtectBCB(True, self.plain, len(self.plain),
                            output, len(output), ctypes.byref(size)), 0)
        self.assertEqual((output.value, size.value), (b'unchanged', 0))

    def test_strict_profiles(self):
        """RFC 9172 §3.9. Never infer permission to stack BIB and BCB from two keys."""
        aes, mac = bytes(range(32)), bytes(range(64, 128))
        init = self.lib.BPLib_BSL_SecurityInitProfile
        close = self.lib.BPLib_BSL_SecurityClose
        close()
        self.assertNotEqual(self.lib.BPLib_BSL_SecurityInitWithIntegrity(aes, mac), 0)
        for a, h, experimental in ((aes, mac, False), (None, None, False),
                                   (None, mac, True), (aes, None, True)):
            self.assertNotEqual(init(a, h, 0, experimental), 0)
        vectors = peer.standard_vectors()
        plain, signed, encrypted = (bytes.fromhex(vectors[n]) for n in ('plain', 'bib', 'bcb'))
        self.assertEqual(init(aes, mac, 0, True), 0)
        combined = self.transform(True, plain)
        close()
        for a, h, correct, wrong in ((None, mac, signed, encrypted), (aes, None, encrypted, signed)):
            self.assertEqual(init(a, h, 0, False), 0)
            self.assertEqual(cbor2.loads(self.transform(False, correct)), cbor2.loads(plain))
            produced = self.transform(True, plain)
            if h:
                self.assertEqual(produced, signed)
            else:
                self.assertEqual(peer.accept(cbor2.loads(produced), aes, None), cbor2.loads(plain))
            for invalid in (wrong, combined, plain, correct[:-1]):
                self.transform(False, invalid, False)
            for index in (0, 1, 2):
                blocks = cbor2.loads(correct)
                if index == 0:
                    blocks[0][7] += 1
                    blocks[0] = peer.primary_crc(blocks[0])
                else:
                    blocks[index][4] = blocks[index][4][:-1] + bytes([blocks[index][4][-1] ^ 1])
                self.transform(False, wire(blocks), False)
            close()

    def test_roundtrip_and_fresh_ivs(self):
        """Require distinct ciphertext on repeat protection and recover the original bundle."""
        first = self.transform(True, self.plain)
        second = self.transform(True, self.plain)
        self.assertNotEqual(first, second)
        self.assertNotIn(b'authenticated video chunk', first)
        self.assertEqual(cbor2.loads(self.transform(False, first)), cbor2.loads(self.plain))
        self.assertEqual([block[0] for block in cbor2.loads(first)[1:]], [12, 1])

    def test_asb_sequence_boundaries(self):
        """Read six buffered ASB items and reject missing or trailing bytes."""
        fields = [[1], 2, 1, [2, [10, 0]], [[1, bytes(12)]], [[1, bytes(16)]]]
        encoded = b"".join(map(cbor2.dumps, fields))
        self.assertEqual(peer.fields(encoded), fields)
        with self.assertRaises(cbor2.CBORDecodeEOF):
            peer.fields(encoded[:-1])
        for suffix in (bytes([0]), bytes([0x58])):
            with self.subTest(suffix=suffix), self.assertRaisesRegex(ValueError, "trailing"):
                peer.fields(encoded + suffix)

    def test_independent_peer(self):
        """Exchange both profiles bidirectionally and reject an authenticated primary-field change."""
        plain = cbor2.loads(self.plain)
        for integrity in (None, bytes(range(64))):
            self.lib.BPLib_BSL_SecurityClose()
            key = bytes(range(32))
            self.assertEqual(self.lib.BPLib_BSL_SecurityInitExperimental(key, integrity), 0)
            produced = cbor2.loads(self.transform(True, self.plain))
            self.assertEqual(peer.accept(produced, key, integrity), plain)
            nonces = [bytes([ordinal + (2 if integrity else 0)]) * 12 for ordinal in (1, 2)]
            incoming = peer.protect(*plain, key, integrity, nonces)
            self.assertEqual(cbor2.loads(self.transform(False, wire(incoming))), plain)
            for sample in (incoming, produced):
                sample[0] = list(sample[0])
                sample[0][7] += 1
                sample[0] = peer.primary_crc(sample[0])
                self.transform(False, wire(sample), success=False)
                with self.assertRaises(InvalidTag):
                    peer.accept(sample, key, integrity)

    def test_reference_rfc9173_a4(self):
        """Open the published multi-target A.4 fixture and check its inner BIB at context level."""
        import hmac
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        corpus = Path(__file__).resolve().parents[1] / 'BSL/test/fuzz_mock_bpa_bpv7_cbor-corpus'
        encoded = (corpus / 'rfc9173-exA45.cbor').read_bytes()
        primary, bib, bcb, payload = cbor2.loads(encoded)
        targets, _, _, _, params, results = peer.fields(bcb[4])
        cipher = AESGCM(b'qwertyuiopasdfgh' * 2)
        self.assertEqual((sorted(targets), len(results)), ([1, 3], 2))
        for number, tags in zip(targets, results):
            target = {1: payload, 3: bib}[number]
            target[4] = cipher.decrypt(dict(params)[1], target[4] + dict(tags)[1],
                                       peer.scope(primary, target, bcb))
        self.assertEqual(payload, cbor2.loads((corpus / 'rfc9173-exA113.cbor').read_bytes())[-1])
        digest = hmac.digest(bytes.fromhex('1a2b') * 8,
                             peer.scope(primary, payload, bib) + cbor2.dumps(payload[4]), 'sha384')
        self.assertEqual(dict(peer.fields(bib[4])[-1][0])[1], digest)
        self.transform(False, encoded, success=False)

    def test_lunar_endpoint_scope(self):
        """Verify sender pinning, all four protected source identities, and isolation of the five-node profile."""
        integrity_key = os.urandom(64)
        encrypted = []
        self.lib.BPLib_BSL_SecurityClose()
        self.assertNotEqual(self.lib.BPLib_BSL_SecurityInitLunar(self.key, None, 10), 0)
        self.assertNotEqual(self.lib.BPLib_BSL_SecurityInitLunar(self.key, integrity_key, 14), 0)
        for source in range(10, 14):
            self.assertEqual(self.lib.BPLib_BSL_SecurityInitLunar(self.key, integrity_key, source), 0)
            blocks = cbor2.loads(self.plain)
            blocks[0][4][1][0] = source
            blocks[0] = peer.primary_crc(blocks[0])
            plain = wire(blocks)
            encrypted.append((plain, self.transform(True, plain)))
            blocks[0][4][1][0] = 14
            blocks[0] = peer.primary_crc(blocks[0])
            self.transform(True, wire(blocks), success=False)
            self.lib.BPLib_BSL_SecurityClose()
        self.assertEqual(self.lib.BPLib_BSL_SecurityInitLunar(self.key, integrity_key, 0), 0)
        for plain, protected in encrypted:
            self.assertEqual(cbor2.loads(self.transform(False, protected)), cbor2.loads(plain))
            substituted = cbor2.loads(protected)
            substituted[0][4][1][0] = 13 if substituted[0][4][1][0] == 10 else 10
            substituted[0] = peer.primary_crc(substituted[0])
            self.transform(False, wire(substituted), success=False)
        self.lib.BPLib_BSL_SecurityClose()
        self.assertEqual(self.lib.BPLib_BSL_SecurityInitExperimental(self.key, integrity_key), 0)
        self.transform(False, encrypted[1][1], success=False)

    def test_dedicated_moc_routes(self):
        """Only the configured LUN and MOC tuples are authorized, even with identical test keys."""
        init_pair = self.lib.BPLib_BSL_SecurityInitLunarPair
        integrity = os.urandom(64)
        self.lib.BPLib_BSL_SecurityClose()
        self.assertNotEqual(init_pair(self.key, integrity, 0), 0)
        self.assertNotEqual(init_pair(self.key, integrity, 5), 0)
        protected = {}
        for pair in range(1, 5):
            self.assertEqual(init_pair(self.key, integrity, pair), 0)
            blocks = cbor2.loads(self.plain)
            blocks[0][3][1][0] = 49 + pair
            blocks[0][4][1][0] = 9 + pair
            blocks[0] = peer.primary_crc(blocks[0])
            plain = wire(blocks)
            protected[pair] = self.transform(True, plain)
            self.assertEqual(cbor2.loads(self.transform(False, protected[pair])), blocks)
            blocks[0][3][1][0] = 50 + pair % 4
            blocks[0] = peer.primary_crc(blocks[0])
            self.transform(True, wire(blocks), success=False)
            self.lib.BPLib_BSL_SecurityClose()
        for pair in range(1, 5):
            self.assertEqual(init_pair(self.key, integrity, pair), 0)
            for other, bundle in protected.items():
                if other != pair:
                    self.transform(False, bundle, success=False)
            self.lib.BPLib_BSL_SecurityClose()

    def test_combined_bib_and_bcb_roundtrip(self):
        """Require both GCM targets and the full-scope BIB before delivery."""
        aes_only = self.transform(True, self.plain)
        integrity_key = os.urandom(64)
        self.lib.BPLib_BSL_SecurityClose()
        self.assertEqual(self.lib.BPLib_BSL_SecurityInitExperimental(self.key, integrity_key), 0)
        self.transform(False, aes_only, False)

        protected = self.transform(True, self.plain)
        blocks = cbor2.loads(protected)
        self.assertEqual([block[0] for block in blocks[1:]], [11, 12, 12, 1])
        self.assertEqual(blocks[-1][3], 0)
        self.assertNotIn(b'authenticated video chunk', protected)
        self.assertEqual(cbor2.loads(self.transform(False, protected)), cbor2.loads(self.plain))
        for index in (1, -1):
            changed = cbor2.loads(protected)
            changed[index][4] = bytes([changed[index][4][0] ^ 1]) + changed[index][4][1:]
            self.transform(False, wire(changed), False)

        self.lib.BPLib_BSL_SecurityClose()
        self.assertEqual(self.lib.BPLib_BSL_SecurityInitExperimental(self.key, os.urandom(64)), 0)
        self.transform(False, protected, False)
        self.lib.BPLib_BSL_SecurityClose()
        self.assertEqual(self.lib.BPLib_BSL_SecurityInit(self.key), 0)
        self.transform(False, protected, False)

    def test_wire_profiles_and_limits(self):
        """Check CRC removal, nonce auditing and the maximum protected size in both profiles."""
        primary = cbor2.loads(self.plain)[0]
        for key in (None, os.urandom(64)):
            self.lib.BPLib_BSL_SecurityClose()
            self.assertEqual(self.lib.BPLib_BSL_SecurityInitExperimental(self.key, key), 0)
            payload = [1, 1, 0, 1, b'payload', bytes(2)]
            crc = 0xffff
            for byte in cbor2.dumps(payload):
                crc ^= byte
                for _ in range(8):
                    crc = (crc >> 1) ^ (0x8408 if crc & 1 else 0)
            payload[-1] = (crc ^ 0xffff).to_bytes(2, 'big')
            with tempfile.TemporaryDirectory() as tmp:
                audit = Path(tmp) / 'ivs'
                with patch.dict(os.environ, BPNODE_DEMO_IV_AUDIT=str(audit)):
                    protected = self.transform(True, wire([primary, payload]))
                records = audit.read_text().splitlines()
            blocks = cbor2.loads(protected)
            self.assertEqual(blocks[-1][:4], [1, 1, 0, 0])
            self.assertEqual(len(blocks[-1]), 5)
            self.assertEqual(cbor2.loads(self.transform(False, protected))[-1][4], b'payload')
            nonces = []
            for block in blocks[1:]:
                if block[0] == 12:
                    fields = self.asb_fields(block)
                    nonces.append(dict(fields[4])[1].hex())
            self.assertEqual(records, nonces)
            self.assertEqual(len(set(nonces)), 2 if key else 1)

            def sized(count):
                """Build a bundle whose encoded security overhead is stable near the limit."""
                return wire([primary, [1, 1, 0, 0, bytes(count)]])
            overhead = len(self.transform(True, sized(16000))) - 16000
            plain = sized(17000 - overhead)
            exact = self.transform(True, plain)
            self.assertEqual(len(exact), 17000)
            self.assertEqual(self.transform(False, exact), plain)
            self.transform(True, sized(17001 - overhead), False, capacity=20000)

    @staticmethod
    def asb_fields(block):
        """Decode the six consecutive CBOR items in a generated BCB."""
        decoder = cbor2.CBORDecoder(io.BytesIO(block[4]))
        return [decoder.decode() for _ in range(6)]

    def test_required_crcs(self):
        """Both endpoint profiles require a valid primary CRC and a CRC-free ciphertext."""
        for integrity in (None, os.urandom(64)):
            self.lib.BPLib_BSL_SecurityClose()
            self.assertEqual(self.lib.BPLib_BSL_SecurityInitExperimental(self.key, integrity), 0)
            # An otherwise authentic GCM tag cannot replace the primary CRC.
            header, payload = cbor2.loads(self.plain)
            header.pop()
            header[2] = 0
            nonces = [os.urandom(12) for _ in range(2 if integrity else 1)]
            missing = peer.protect(header, payload, self.key, integrity, nonces)
            self.transform(False, wire(missing), False)
            for kind in (1, 2):
                blocks = cbor2.loads(self.plain)
                blocks[0] = peer.primary_crc(blocks[0], kind)
                protected = self.transform(True, wire(blocks))
                self.assertEqual(self.transform(False, protected), wire(blocks))
                for protect, data in ((True, wire(blocks)), (False, protected)):
                    bad = cbor2.loads(data)
                    bad[0][-1] = bytes([bad[0][-1][0] ^ 1]) + bad[0][-1][1:]
                    self.transform(protect, wire(bad), False)
                    bad[0].pop()
                    bad[0][2] = 0
                    self.transform(protect, wire(bad), False)
                sealed = cbor2.loads(protected)
                payload = sealed[-1]
                payload[3] = kind
                payload.append(b'')
                payload[-1] = peer.block_crc(payload, kind)
                self.transform(False, wire(sealed), False)

    def test_invalid_payload_structure(self):
        """Reject a second payload-type block on both sides of the bridge."""
        for protect, data in [(True, self.plain), (False, self.transform(True, self.plain))]:
            blocks = cbor2.loads(data)
            blocks.insert(1, [1, 9, 0, 0, b'additional payload'])
            self.transform(protect, wire(blocks), False)

    def test_detached_tag_length(self):
        """Require the complete detached authentication result for each security target."""
        for key in (None, os.urandom(64)):
            self.lib.BPLib_BSL_SecurityClose()
            self.assertEqual(self.lib.BPLib_BSL_SecurityInitExperimental(self.key, key), 0)
            encrypted = self.transform(True, self.plain)
            for index, block in enumerate(cbor2.loads(encrypted)[1:], 1):
                if block[0] != 12:
                    continue
                fields = self.asb_fields(block)
                tag = fields[-1][0][0][1]
                self.assertEqual(len(tag), 16)
                for length in (0, 1, 15, 17):
                    fields[-1][0][0][1] = (tag + bytes(1))[:length]
                    changed = cbor2.loads(encrypted)
                    changed[index][4] = b''.join(map(cbor2.dumps, fields))
                    self.transform(False, wire(changed), False)
            self.assertEqual(self.transform(False, encrypted), self.plain)

    def test_wrong_key_missing_bcb_and_tampering(self):
        """Reject missing BCB, changed ciphertext or primary fields, and a different key."""
        protected = self.transform(True, self.plain)
        self.transform(False, self.plain, False)
        blocks = cbor2.loads(protected)
        blocks[-1][4] = bytes([blocks[-1][4][0] ^ 1]) + blocks[-1][4][1:]
        self.transform(False, wire(blocks), False)
        blocks = cbor2.loads(protected); blocks[0][6][1] += 1
        blocks[0] = peer.primary_crc(blocks[0])
        self.transform(False, wire(blocks), False)
        self.lib.BPLib_BSL_SecurityClose()
        self.assertEqual(self.lib.BPLib_BSL_SecurityInit(os.urandom(32)), 0)
        self.transform(False, protected, False)

    def test_wrong_endpoints_and_repeated_protection(self):
        """Reject non-policy destinations and refuse to add a second BCB."""
        blocks = cbor2.loads(self.plain); blocks[0][3] = [2, [40, 1]]
        blocks[0] = peer.primary_crc(blocks[0])
        self.transform(True, wire(blocks), False)
        protected = self.transform(True, self.plain)
        self.transform(True, protected, False)

    def test_mutable_relay_blocks_preserve_endpoint_security(self):
        """Allow relay updates to previous-node and hop-count blocks without losing authentication."""
        blocks = cbor2.loads(self.plain)
        blocks.insert(1, [7, 2, 0, 0, cbor2.dumps([2, [20, 0]])])
        blocks.insert(2, [10, 3, 0, 0, cbor2.dumps([10, 1])])
        protected = cbor2.loads(self.transform(True, wire(blocks)))
        for block in protected[1:]:
            if block[0] == 7: block[4] = cbor2.dumps([2, [40, 0]])
            if block[0] == 10: block[4] = cbor2.dumps([10, 4])
        accepted = cbor2.loads(self.transform(False, wire(protected)))
        self.assertEqual(accepted[-1][4], b'authenticated video chunk')

    def test_truncation_and_capacity_fail_closed(self):
        """Reject truncated CBOR and undersized output without returning partial data."""
        self.transform(False, b'\x9f', False)
        output = ctypes.create_string_buffer(1); length = ctypes.c_size_t()
        self.assertNotEqual(self.lib.BPLib_BSL_SecurityTransform(True, self.plain, len(self.plain), output, 1, ctypes.byref(length)), 0)
        self.assertEqual(length.value, 0)

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1].endswith('.so'):
        LIBRARY = Path(sys.argv.pop(1)).resolve()
    unittest.main(verbosity=2)
