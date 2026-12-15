"""Qualify strict HDTN endpoints with the production C and Rust BPSec paths."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from contextlib import ExitStack

import cbor2
from test_hdtn_ground import (application_blocks, block_crc, clear_blocks, configure,
                              fields, primary_crc, transform, wire)
from test_hdtn_custody import stop_station, wait_station


def tag_matrix(lib, rust, work, plain, exchange):
    """Test RFC 9173 §4.4 with unchanged bridge output on all three receivers.

    Bracket negative UDP observations with authenticated positive controls.
    The Rust CLI must never leave stale successful bytes after a rejection.
    """
    original = clear_blocks(plain)
    for index, append in enumerate((False, True, False)):
        buf = ctypes.create_string_buffer(17000)
        size = ctypes.c_size_t()
        if lib.BPLib_BSL_ProtectBCB(append, plain, len(plain), buf, len(buf), ctypes.byref(size)):
            raise AssertionError('C BCB source failed')
        frame = buf.raw[:size.value]
        _, bcb, payload = cbor2.loads(frame)
        results = fields(bcb[4])[-1]
        if (results == [[]]) != append or len(payload[4]) != len(original[-1][4]) + 16 * append:
            raise AssertionError('unexpected wire tag placement')
        if clear_blocks(transform(lib, False, frame)) != original:
            raise AssertionError('C opened different bytes')
        def rust_open(data, suffix, valid):
            """Each negative CLI call must fail without creating an output file."""
            source = work / f'tag-{index}-{suffix}.bp'
            dest = source.with_suffix('.out')
            source.write_bytes(data)
            proc = subprocess.run([rust, 'unprotect', 'key', source, dest], cwd=work,
                                  capture_output=True, timeout=10)
            if valid:
                if proc.returncode or clear_blocks(dest.read_bytes()) != original:
                    raise AssertionError(f'Rust tag mismatch: {proc.stderr!r}')
            elif proc.returncode != 1 or dest.exists():
                raise AssertionError('Rust exposed unverified data')

        rust_open(frame, 'valid', True)
        if clear_blocks(exchange(frame)) != original:
            raise AssertionError('HDTN opened different bytes')
        if append:
            primary = cbor2.loads(frame)[0]
            for label, bad in [('changed', payload[4][:-1] + bytes([payload[4][-1] ^ 1])),
                               ('short', payload[4][:15]), ('missing', payload[4][:-16])]:
                damaged = wire([primary, bcb, payload[:4] + [bad]])
                rust_open(damaged, label, False)
                exchange(damaged, True)
                if transform(lib, False, damaged) is not None:
                    raise AssertionError('C released unverified data')
        print('append_authtag', append, 'C Rust HDTN PASS', flush=True)


def trial(root, lib, rust, work, service, outgoing, key, ivs):
    """Require authorization, target shape, CRC restoration and payload identity."""
    role = 'source' if outgoing else 'accept'
    mode = f'{role}-{service}'
    bib = service == 'bib'
    work.mkdir(mode=0o700)
    configure(root, work, bib, outgoing, key, key)
    policy = work / 'policy.json'
    config = json.loads(policy.read_text())
    config['policyRules'] = [x for x in config['policyRules']
                             if x['securityService'] == ('integrity' if bib else 'confidentiality')]
    config['policyRules'][0]['securitySource'] = 'ipn:10.0'
    policy.write_text(json.dumps(config))
    (work / 'key').write_bytes(key)
    if lib.BPLib_BSL_SecurityInitProfile(None if bib else key, key if bib else None, 0, False):
        raise RuntimeError('C security profile rejected')
    with ExitStack() as stack:
        stack.callback(lib.BPLib_BSL_SecurityClose)
        log = stack.enter_context((work / 'console.log').open('wb'))
        udp = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        udp.bind(('127.0.0.1', 4558))
        proc = subprocess.Popen([root / 'build/module/hdtn_one_process/hdtn-one-process',
                                 '--hdtn-config-file=hdtn.json', '--contact-plan-file=plan.json',
                                 '--bpsec-config-file=policy.json'], cwd=work,
                                env=dict(os.environ, HDTN_SOURCE_ROOT=str(root), HDTN_ENDPOINT_PROFILE=mode),
                                stdout=log, stderr=log)
        stack.callback(stop_station, proc)
        wait_station(proc, work / 'console.log')

        def exchange(frame, reject=False):
            """A negative case must be silent and bracketed by working positives."""
            udp.settimeout(0.4 if reject else 3)
            udp.sendto(frame, ('127.0.0.1', 4556))
            try:
                result = udp.recv(65535)
            except socket.timeout:
                if reject and proc.poll() is None:
                    return
                raise
            if reject:
                raise AssertionError(f'{mode} emitted rejected traffic')
            return result

        for peer in ('C', 'Rust'):
            def apply(frame):
                """Call the real library or Rust CLI for this direction."""
                if peer == 'C':
                    return transform(lib, not outgoing, frame)
                (work / 'input').write_bytes(frame)
                op = ('verify' if outgoing else 'sign') if bib else ('unprotect' if outgoing else 'protect')
                subprocess.run([rust, op, 'key', 'input', 'output'], cwd=work, check=True)
                return (work / 'output').read_bytes()

            for seq in range(2):
                stamp = time.time_ns() // 1000000 - 946684800000
                primary = primary_crc([7, 4, 0, [2, [50, 1]], [2, [10, 1]], [2, [10, 0]],
                                       [stamp, seq], 600000])
                payload = [1, 1, 0, 2, os.urandom(40)]
                payload.append(block_crc([*payload, None], 2))
                plain = wire([primary, payload])
                if not bib and not outgoing and peer == 'C' and not seq:
                    tag_matrix(lib, rust, work, plain, exchange)
                if outgoing:
                    sealed = exchange(plain)
                    blocks = application_blocks(sealed)
                    if len(blocks) != 3 or blocks[1][0] != (11 if bib else 12) or blocks[-1][3]:
                        raise AssertionError('wrong outgoing security block or payload CRC')
                    asb = fields(blocks[1][4])
                    if asb[0] != [1] or asb[3] != [2, [10, 0]]:
                        raise AssertionError('wrong security source or target')
                    if not bib:
                        iv = dict(asb[4])[1]
                        if len(iv) != 12 or iv in ivs:
                            raise AssertionError('missing or repeated GCM IV')
                        ivs.add(iv)
                    opened = apply(sealed)
                    if not opened or clear_blocks(opened) != [primary, payload[:3] + [0, payload[4]]]:
                        raise AssertionError(f'{peer} rejected {mode} output or plaintext mismatch')
                else:
                    sealed = apply(plain)
                    if not sealed or application_blocks(exchange(sealed)) != [primary, payload]:
                        raise AssertionError('plaintext, primary or restored CRC mismatch')
                if not seq:
                    exchange(sealed if outgoing else plain, True)
                    if not outgoing:
                        damaged = cbor2.loads(sealed)
                        damaged[-1][4] = bytes([damaged[-1][4][0] ^ 1]) + damaged[-1][4][1:]
                        exchange(wire(damaged), True)
                        damaged = cbor2.loads(sealed)
                        damaged[1][4] = damaged[1][4].replace(bytes.fromhex('8202820a00'),
                                                               bytes.fromhex('8202820a01'), 1)
                        exchange(wire(damaged), True)
            print(mode, peer, 'PASS', flush=True)


def main():
    """Run both directions, restarting the AES source with the same key."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('hdtn', 'library', 'rust'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    work = Path(tempfile.mkdtemp(prefix='hdtn-profiles-'))
    print(work, flush=True)
    lib = ctypes.CDLL(str(args.library.resolve()))
    lib.BPLib_BSL_SecurityInitProfile.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                  ctypes.c_uint32, ctypes.c_bool]
    lib.BPLib_BSL_SecurityTransform.argtypes = [ctypes.c_bool, ctypes.c_void_p, ctypes.c_size_t,
                                                ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    lib.BPLib_BSL_ProtectBCB.argtypes = lib.BPLib_BSL_SecurityTransform.argtypes
    ivs = set()
    for service in ('bcb', 'bib'):
        key = os.urandom(32 if service == 'bcb' else 64)
        for i in range(3 if service == 'bcb' else 2):
            trial(args.hdtn.resolve(), lib, args.rust.resolve(), work / f'{service}-{i}',
                  service, i != 1, key, ivs)
    print('Unique AES-GCM IVs across restart:', len(ivs))


if __name__ == '__main__':
    main()
