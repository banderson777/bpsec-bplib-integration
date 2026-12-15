"""Independent RFC 9173 wire peer for strict BIB, BCB and historical lab fixtures.

Only test keys belong here. The caller supplies a separate 96-bit IV per
BCB. The peer implements scope 7 for the checksummed primary and CRC-free encrypted payload.
It uses cbor2, HMAC and AESGCM directly and never calls the C bundle library.
"""
import hmac
import io

import cbor2
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def block_crc(block, kind):
    """Compute a BPv7 CRC over deterministic CBOR with zeroed CRC value bytes."""
    width, polynomial = {1: (16, 0x8408), 2: (32, 0x82f63b78)}[kind]
    mask = (1 << width) - 1
    value = mask
    for octet in cbor2.dumps([*block[:-1], bytes(width // 8)]):
        value ^= octet
        for _ in range(8):
            value = (value >> 1) ^ (polynomial if value & 1 else 0)
    return (value ^ mask).to_bytes(width // 8, 'big')


def primary_crc(primary, kind=2):
    """Return a checksummed nonfragment primary header after constructing or editing it."""
    header = list(primary[:8]) + [b'']
    header[2] = kind
    header[-1] = block_crc(header, kind)
    return header


def sequence(*items):
    """Encode a CBOR sequence, without an enclosing array."""
    return b''.join(cbor2.dumps(item) for item in items)


def scope(primary, target, security):
    """Build full-scope AAD or the IPPT prefix from the three block headers."""
    return sequence(7, primary, *target[:3], *security[:3])


def asb(target, context, parameters, result):
    """Construct the lab's single-target ASB with one security result."""
    return sequence([target], context, 1, [2, [10, 0]], parameters, [[[1, result]]])


def protect(primary, payload, key, integrity, nonces):
    """Build the encrypted wire blocks and optionally authenticate the payload."""
    target = list(payload)
    bib = [11, 2, 0, 0, b'']
    if integrity is not None:
        digest = hmac.digest(integrity, scope(primary, target, bib) + cbor2.dumps(target[4]), 'sha512')
        bib[4] = asb(1, 1, [[1, 7], [3, 7]], digest)
    targets = [target] if integrity is None else [target, bib]
    security = []
    for index, block in enumerate(targets):
        bcb = [12, len(targets) + 1 + index, int(block[1] == 1), 0, b'']
        iv = nonces[index]
        sealed = AESGCM(key).encrypt(iv, block[4], scope(primary, block, bcb))
        block[4] = sealed[:-16]
        bcb[4] = asb(block[1], 2, [[1, iv], [2, 3], [4, 7]], sealed[-16:])
        security.append(bcb)
    return [primary] + ([bib] if integrity is not None else []) + security + [target]


def fields(data):
    """Read one complete six-field ASB and reject trailing data."""
    # cbor2 can read ahead into its private buffer. Keep one decoder for
    # the entire CBOR sequence and check that buffer for trailing octets,
    # including the start of a truncated seventh item.
    decoder = cbor2.CBORDecoder(io.BytesIO(data))
    items = [decoder.decode() for _ in range(6)]
    try:
        extra = decoder.read(1)
    except cbor2.CBORDecodeEOF:
        return items
    if extra:
        raise ValueError('trailing ASB data')
    return items


def accept(blocks, key, integrity):
    """Authenticate and open C-produced records using independent crypto operations."""
    primary, *canonical = blocks
    expected = [11, 12, 12, 1] if integrity is not None else [12, 1]
    if [b[0] for b in canonical] != expected:
        raise ValueError('unexpected profile')
    by_number = {b[1]: list(b) for b in canonical}
    sealed = set()
    for security in (b for b in canonical if b[0] == 12):
        targets, context, flags, source, params, results = fields(security[4])
        number, = targets
        parameters = dict(params)
        if (context, flags, source, parameters.get(2), parameters.get(4)) != (2, 1, [2, [10, 0]], 3, 7):
            raise ValueError('unexpected BCB parameters')
        if number in sealed:
            raise ValueError('duplicate target')
        sealed.add(number)
        target = by_number[number]
        tag = dict(results[0])[1]
        target[4] = AESGCM(key).decrypt(parameters[1], target[4] + tag, scope(primary, target, security))
    if sealed != ({1, 2} if integrity is not None else {1}):
        raise ValueError('missing target')
    payload = by_number[1]
    if integrity is not None:
        bib = by_number[2]
        digest = hmac.digest(integrity, scope(primary, payload, bib) + cbor2.dumps(payload[4]), 'sha512')
        if not hmac.compare_digest(bib[4], asb(1, 1, [[1, 7], [3, 7]], digest)):
            raise ValueError('invalid BIB')
    return [primary, payload]


def standard_vectors():
    """Derive fixed known answers without production encoders or cryptography.

    Test keys only. A unique IV is mandatory on live traffic. The fixed
    plaintext, key and IV below define one repeatable test, never a sender.
    Export hexadecimal bytes so Rust can test the same independent oracle.
    """
    def frame(blocks):
        """Encode RFC 9171 §4.2.1 outer framing with definite inner arrays."""
        return (bytes([0x9f]) + sequence(*blocks) + bytes([0xff])).hex()

    primary = primary_crc([7, 4, 0, [2, [50, 1]], [2, [10, 1]], [2, [10, 0]],
                           [1000, 1], 3600000])
    target = [1, 1, 0, 0, b'CCSDS interoperability']
    bib = [11, 2, 0, 0, b'']
    ippt = scope(primary, target, bib) + cbor2.dumps(target[4])
    digest = hmac.digest(bytes(range(64, 128)), ippt, 'sha512')
    bib[4] = asb(1, 1, [[1, 7], [3, 7]], digest)
    encrypted = protect(primary, target, bytes(range(32)), None, [bytes(range(12))])
    # HDTN originates security after allocating Previous Node #2. The
    # scope-7 HMAC binds the resulting BIB header with block number 3.
    hop = [6, 2, 16, 2, cbor2.dumps([2, [10, 0]]), b'']
    hop[-1] = block_crc(hop, 2)
    hdtn_bib = [11, 3, 0, 0, b'']
    mac = hmac.digest(bytes(range(64, 128)), scope(primary, target, hdtn_bib)
                      + cbor2.dumps(target[4]), 'sha512')
    hdtn_bib[4] = asb(1, 1, [[1, 7], [3, 7]], mac)
    # RFC 9171 null report-to, with checksums on the actual representation.
    admin = primary_crc([7, 6, 0, [2, [20, 0]], [2, [30, 0]], [1, 0], [1000, 1], 60000])
    signal = [1, 1, 0, 2, cbor2.dumps([13, {1: [[7, 5, [1]]]}]), b'']
    signal[-1] = block_crc(signal, 2)
    # RFC 9173 §4.4. Same authenticated bytes and ciphertext as the detached
    # fixture. Move only the 16-byte tag and encode one empty result set.
    _, security, ciphertext = encrypted
    params = fields(security[4])
    tag = params[-1][0][0][1]
    appended = [primary, security[:4] + [sequence(*params[:-1], [[]])],
                ciphertext[:4] + [ciphertext[4] + tag]]
    return dict(bcb_appended=frame(appended), hdtn_bib=frame([primary, hdtn_bib, hop, target]), hdtn_ccs=frame([admin, signal]),
                plain=frame([primary, target]), bib=frame([primary, bib, target]),
                bcb=frame(encrypted), accept=cbor2.dumps([13, {1: [[7, 5, [1]]]}]).hex(),
                refuse=cbor2.dumps([13, {-1: [[[2, [50, 1]], 5, [1]]]}]).hex(),
                sparse=cbor2.dumps([13, {1: [[7, 5, [1, 2, 1]]], -1: [[7, 6, 2]]}]).hex())


if __name__ == '__main__':
    # Byte-stable exchange file, with only public test parameters.
    for name, value in standard_vectors().items():
        print(name, value)
