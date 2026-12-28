#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Independent SPP vectors and optional live, isolated BPv7 ION pair matrix."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import select
import struct
import subprocess
import tempfile
import time


def check(ok, message):
    """Never elide acceptance checks under python -O."""
    if not ok:
        raise RuntimeError(message)


def record(body):
    """Prefix provider records, independently of SPP packet length."""
    return struct.pack('>I', len(body)) + body


def frame(data, seq=0, apid=123, kind=0):
    """Reference six-octet primary header with no padding or secondary header."""
    return struct.pack('>HHH', (kind << 12) | apid, 0xc000 | seq, len(data) - 1) + data


def peer(program, mode, data, apid=123, kind=0, seq=0, reject=False):
    """Exchange exact records with a standalone outduct or induct."""
    result = subprocess.run([program, mode, str(apid), str(kind), str(seq)], input=data,
                            capture_output=True, timeout=10)
    if reject:
        check(result.returncode in (1, 2) and not result.stdout, f'unsafe rejection: {mode}')
    else:
        check(result.returncode == 0, f'{program} {mode} failed: {result.stderr[:256]!r}')
    return result.stdout


def vectors(program):
    """Exercise valid extremes, rollover, wrong channel and invalid framing."""
    samples = [bytes(n) for n in (1, 255, 256, 257, 65530, 65536)]
    plain = b''.join(map(record, samples))
    for apid, kind in ((0, 0), (123, 0), (2046, 1)):
        wire = b''.join(record(frame(b, (16383+i) % 16384, apid, kind)) for i, b in enumerate(samples))
        check(peer(program, 'tx', plain, apid, kind, 16383) == wire, 'header or sequence mismatch')
        check(peer(program, 'rx', wire, apid, kind) == plain, 'decapsulation mismatch')
    good = frame(b'abc')
    malformed = [good[:i] for i in range(len(good))] + [good + b'x', frame(b'a', apid=2047)]
    for pos, mask in ((0, 32), (0, 16), (0, 8), (1, 1), (2, 64), (2, 128), (2, 192), (5, 1)):
        p = bytearray(good)
        p[pos] ^= mask
        malformed.append(bytes(p))
    for packet in malformed:
        peer(program, 'rx', record(packet), reject=True)
    for mode in ('tx', 'rx'):
        for bad in (b'\x00', b'\xff'*4, record(good)[:-1], record(b'')):
            peer(program, mode, bad, reject=True)
        for config in ((2047, 0, 0), (0, 2, 0), (0, 0, 16384)):
            peer(program, mode, record(good), *config, reject=True)
    peer(program, 'tx', record(bytes(65537)), reject=True)
    print('PASS', program, '18 packet round trips and', len(malformed)+15, 'negative cases', flush=True)


def transfer(fd, count, data=None):
    """Bound FIFO waits and cope with partial record transfers."""
    end = time.monotonic() + 8
    result = bytearray()
    while len(result) < count:
        timeout = end - time.monotonic()
        check(timeout > 0, 'ION FIFO timeout')
        if data is None:
            check(select.select([fd], [], [], timeout)[0], 'ION output timeout')
            result.extend(os.read(fd, count - len(result)))
        else:
            check(select.select([], [fd], [], timeout)[1], 'ION input timeout')
            n = os.write(fd, data[len(result):])
            result.extend(data[len(result):len(result)+n])
    return bytes(result)


def matrix(args):
    """Use genuine ION induct/outduct processes with private IPC and FIFO names."""
    from compare_relays import ion_node
    from test_ion import bundle, udp
    from bsl_reference_peer import block_crc
    import cbor2
    programs = dict(zip(('C', 'Rust'), args.peer, strict=True))
    sizes = [1, 256, 4096, 16384]
    with tempfile.TemporaryDirectory(prefix='spp-') as tmp:
        root = Path(tmp)
        provider = (args.ion_source/'bpv7/spp/stub/spp_loopback_provider.c').read_text()
        check(provider.count('"/tmp/spp_loopback_fifo"') == 1, 'unknown ION provider path')
        (root/'provider.c').write_text(provider.replace('"/tmp/spp_loopback_fifo"', '"../link"'))
        subprocess.run(['cc', '-shared', '-fPIC', '-pthread', '-o', root/'spp.so', root/'provider.c'], check=True)
        # ion_node locates providers beside this path. Never alter the executable's directory.
        args.c_peer = root/'provider_locator'
        for source in (*programs, 'ION'):
            for sink in (*programs, 'ION'):
                case = root/(source + '-' + sink)
                case.mkdir()
                os.mkfifo(case/'link', 0o600)
                with ExitStack() as stack:
                    sock = stack.enter_context(udp(args.base+100))
                    fd = os.open(case/'link', os.O_RDWR | os.O_NONBLOCK)
                    stack.callback(os.close, fd)
                    for node, impl, incoming, outgoing in ((17, sink, 'spp', 'udp'), (16, source, 'udp', 'spp')):
                        if impl == 'ION':
                            path = case/str(node)
                            path.mkdir()
                            stack.enter_context(ion_node(args, path, node, incoming, outgoing, args.base))
                    for seq, size in enumerate(sizes):
                        body = os.urandom(size)
                        bp = bundle(body, crc=True)
                        if source == 'ION':
                            sock.sendto(bp, ('127.0.0.1', args.base+32))
                            if sink != 'ION':
                                n, = struct.unpack('>I', transfer(fd, 4))
                                check(6 < n <= 65536, 'invalid ION frame size')
                                packet = transfer(fd, n)
                                check(packet == frame(packet[6:], seq), 'ION SPP header')
                        else:
                            wire = peer(programs[source], 'tx', record(bp), seq=seq)
                            check(wire == record(frame(bp, seq)), 'outduct bytes')
                            packet = wire[4:]
                            if sink == 'ION':
                                transfer(fd, len(wire), wire)
                        if sink == 'ION':
                            delivered = sock.recv(65535)
                        else:
                            decoded = peer(programs[sink], 'rx', record(packet))
                            check(decoded == record(packet[6:]), 'induct bytes')
                            delivered = decoded[4:]
                        primary, *blocks = cbor2.loads(delivered)
                        old = cbor2.loads(bp)[0]
                        check(primary[0] == 7 and primary[3:5] == old[3:5] and primary[6] == old[6], 'BP identity')
                        check(primary[2] and primary[-1] == block_crc(primary, primary[2]), 'primary CRC')
                        payload, = [b for b in blocks if b[0] == 1]
                        check(payload[4] == body and payload[3] == 2 and payload[-1] == block_crc(payload, 2),
                              'BP payload or CRC mismatch')
                print(f'PASS {source} -> {sink} {len(sizes)} bundles', flush=True)
    return 0


def main():
    """Run vectors on each peer and optionally the C/Rust/ION matrix."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--peer', type=Path, action='append', required=True)
    parser.add_argument('--ion-root', type=Path)
    parser.add_argument('--ion-source', type=Path)
    parser.add_argument('--ion-libs', default='')
    parser.add_argument('--base', type=int, default=38400)
    args = parser.parse_args()
    if args.ion_root:
        args.ion_root = args.ion_root.resolve()
        from test_ion import isolated
        if not args.ion_source or len(args.peer) != 2 or not 1024 <= args.base <= 65435:
            parser.error('supply C then Rust peers, ION source and a valid port range')
        check(args.peer[0].resolve() != args.peer[1].resolve(), 'C and Rust need distinct executables')
        if not os.environ.get('ION_LAB_PARENT'):
            for p in args.peer:
                vectors(p)
        return isolated(matrix, args)
    for p in args.peer:
        vectors(p)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
