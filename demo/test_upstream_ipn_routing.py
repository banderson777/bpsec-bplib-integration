"""Compare two unprotected native BPNode builds using their TX mission tables."""

import argparse
from contextlib import closing
from functools import reduce
import operator
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import struct
import subprocess
import time

import cbor2


def encode_block(fields):
    """Serialize a BPv7 block with its CRC-32C computed over a zeroed CRC field."""
    crc = 0xffffffff
    for octet in cbor2.dumps(fields + [bytes(4)]):
        crc ^= octet
        for _ in range(8):
            crc = (crc >> 1) ^ (0x82f63b78 if crc & 1 else 0)
    return cbor2.dumps(fields + [(crc ^ 0xffffffff).to_bytes(4, 'big')])


def bundle(destination, stamp, sequence, ipn_report=False):
    """Build a uniquely identifiable noncustodial test bundle for the given IPN SSP."""
    primary = [7, 4, 2, [2, destination], [2, [10, 1]] if ipn_report else [2, [101, 1]],
               [2, [10, 0]] if ipn_report else [1, 0],
               [stamp, sequence], 86400000]
    payload = f'ipn-route-{sequence}'.encode()
    return b'\x9f' + encode_block(primary) + encode_block([1, 1, 0, 2, payload]) + b'\xff'


def wait_for(process, predicate, description):
    """Wait for an observable milestone, failing early if the flight process exits."""
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f'BPNode exited with {process.returncode} during {description}')
        if predicate():
            return
        time.sleep(0.1)
    raise TimeoutError(description)


def start_contact(process, sender, log, contact):
    """Set up and start the specified native contact, checking both event receipts."""
    for code, action in ((29, 'setup'), (30, 'start')):
        packet = bytearray(struct.pack('>HHHBB', 0x1838, 0xc000, 5, code, 0))
        packet.extend(struct.pack('<I', contact))
        packet[7] = reduce(operator.xor, packet, 255)
        sender.sendto(packet, ('127.0.0.1', 1234))
        event = f'Successful contact-{action} directive for contact ID = {contact}'
        wait_for(process, lambda: event in log.read_text(errors='replace'), event)


def stored(directory):
    """Read durable route keys and egress flags without creating a database."""
    uri = (directory / 'bplib-storage.db').as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return db.execute('SELECT dest_node, dest_service, egress_attempted '
                          'FROM bundle_data ORDER BY id').fetchall()


def exercise(build, directory, upstream, rust_cli=None):
    """Hold contact zero closed to observe decoding, then open it and verify delivery."""
    cf = directory / 'cf'
    cf.mkdir(parents=True)
    (directory / 'storage').mkdir()
    shutil.copy2(build / 'core-tx', directory)
    for pattern in ('*.so', '*.tbl', 'cfe_es_startup.scr'):
        for item in (build / 'cf').glob(pattern):
            shutil.copy2(item, cf)
    def codec(protect, data):
        """Optionally apply the Rust combined profile outside the native forwarding node."""
        if rust_cli is None:
            return data
        from test_hdtn_ground import rust_transform
        result = rust_transform(rust_cli, directory, aes, hmac, protect, data)
        if result is None:
            raise AssertionError('Rust security transform rejected the routing fixture')
        return result

    aes, hmac = os.urandom(32), os.urandom(64)
    log = directory / 'console.log'
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender, \
         socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver, log.open('wb') as output:
        receiver.bind(('127.0.0.1', 4551))
        process = subprocess.Popen(['stdbuf', '-oL', '-eL', './core-tx'], cwd=directory,
                                   stdout=output, stderr=subprocess.STDOUT)
        try:
            wait_for(process, lambda: all(marker in log.read_text(errors='replace')
                     for marker in ('BPNode Initialized', 'CI_LAB listening on UDP port: 1234')),
                     'BPNode and command ingress startup')
            start_contact(process, sender, log, 2)
            stamp = int(time.time() * 1000) - 946684800000
            destinations = ([200, 64], [0, 200, 64], [200, 64])
            rows = []
            for sequence, dest in enumerate(destinations):
                sender.sendto(codec(True, bundle(dest, stamp, sequence, bool(rust_cli))), ('127.0.0.1', 4502))
                rows.append((0, 200, 0) if upstream and sequence == 1 else (200, 64, 0))
                wait_for(process, lambda: len(stored(directory)) >= len(rows), 'storage admission')
                actual = stored(directory)
                print(directory.name, dest, actual[-1], flush=True)
                if actual != rows:
                    raise AssertionError(f'Expected {rows}, stored {actual}')
            start_contact(process, sender, log, 0)
            expected = {0, 2} if upstream else {0, 1, 2}
            seen = set()
            receiver.settimeout(20)
            while seen != expected:
                primary, *blocks = cbor2.loads(codec(False, receiver.recv(65535)))
                created, seq = primary[6]
                if (created != stamp or seq not in expected - seen or
                        primary[3] != [2, destinations[seq]] or
                        blocks[-1][4] != f'ipn-route-{seq}'.encode()):
                    raise AssertionError(f'Unexpected forwarded bundle {primary}')
                seen.add(seq)
            final = [(0, 200, 0)] if upstream else []
            wait_for(process, lambda: stored(directory) == final, 'post-egress storage state')
            print(directory.name, 'forwarded', sorted(seen), 'remaining', final, flush=True)
        finally:
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def main():
    """Run both installations sequentially on the TX mission's fixed loopback ports."""
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('upstream', 'fork', 'run-dir'):
        parser.add_argument('--' + option, type=Path, required=True)
    parser.add_argument('--rust-cli', type=Path, help='Seal and open the forwarded bundles with Rust lab_bpsec')
    args = parser.parse_args()
    directory = args.run_dir.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    exercise(args.upstream, directory / 'upstream', True, args.rust_cli)
    exercise(args.fork, directory / 'fork', False, args.rust_cli)


if __name__ == '__main__':
    main()
