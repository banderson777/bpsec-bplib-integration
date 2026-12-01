"""Exercise the native BPNode report archive using a loopback TCPCLv4 peer."""

import argparse
import gzip
import json
import socket
import struct
import subprocess
import time
from pathlib import Path

from five_node import initialize_run, node_command


def with_crc16(block):
    """Replace the two trailing CRC placeholders with the CRC-16/X-25 value."""
    crc = 0xffff
    for byte in block:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0x8408 if crc & 1 else 0)
    return block[:-2] + struct.pack('>H', crc ^ 0xffff)


def fixtures(node, include_standard=False):
    """Build a deletion report, a legacy envelope, and optionally a type-14 CRS."""
    now = int(time.time() * 1000) - 946684800000
    sender, destination = (node - 1) * 10, node * 10
    # Primary block uses IPN destination, source, and report-to EIDs.
    primary = (bytes.fromhex('8907020182028218') + bytes([destination]) +
               bytes.fromhex('0082028218') + bytes([sender]) +
               bytes.fromhex('0082028218') + bytes([sender]) +
               bytes.fromhex('00821b') + struct.pack('>Q', now) +
               bytes.fromhex('011a000927c0420000'))
    # Type 1 asserts only deletion. Type 3 uses an opaque synthetic body.
    status = (bytes.fromhex('8201848481f481f481f482f51b') + struct.pack('>Q', now) +
              bytes.fromhex('018202820a01821b') + struct.pack('>Q', now - 1000) + b'\x07')
    payloads = [status, bytes.fromhex('820380')]
    if include_standard:
        # Type-14 forwarding event for BSID 7 and BSNs 100 and 101.
        payloads.append(bytes.fromhex('820ea101818307186402'))
    for payload in payloads:
        length = bytes([0x40 + len(payload)]) if len(payload) < 24 else bytes([0x58, len(payload)])
        canonical = bytes.fromhex('8601010001') + length + payload + b'\x42\0\0'
        yield b'\x9f' + with_crc16(primary) + with_crc16(canonical) + b'\xff'


def read_exact(peer, length):
    """Read exactly one bounded protocol field or report premature closure."""
    data = bytearray()
    while len(data) < length:
        chunk = peer.recv(length - len(data))
        if not chunk:
            raise EOFError('TCPCL peer closed before sending a complete field')
        data.extend(chunk)
    return data


def send_reports(port, node, bundles):
    """Send a sequence of single-segment transfers to the native lab contact."""
    deadline = time.monotonic() + 10
    while True:
        try:
            peer = socket.create_connection(('127.0.0.1', port), timeout=2)
            break
        except ConnectionRefusedError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)
    with peer:
        peer.settimeout(5)
        contact = b'dtn!\x04\0'
        peer.sendall(contact)
        if read_exact(peer, len(contact)) != contact:
            raise ValueError('unexpected contact header')
        eid = f'ipn:{(node - 1) * 10}.0'.encode()
        peer.sendall(struct.pack('>BHQQH', 7, 0, 4096, 17000, len(eid)) + eid + bytes(4))
        kind, _, segment, transfer, length = struct.unpack('>BHQQH', read_exact(peer, 21))
        if kind != 7 or length > 256:
            raise ValueError('unexpected session header')
        if read_exact(peer, length) != f'ipn:{node * 10}.0'.encode() or read_exact(peer, 4) != bytes(4):
            raise ValueError('unexpected session identity or extensions')
        for index, wire in enumerate(bundles, 1):
            if len(wire) > min(segment, transfer):
                raise ValueError('fixture exceeds the negotiated segment limit')
            peer.sendall(struct.pack('>BBQIQ', 1, 3, index, 0, len(wire)) + wire)
            if read_exact(peer, 18) != struct.pack('>BBQQ', 2, 3, index, len(wire)):
                raise ValueError('unexpected transfer acknowledgment')


def check_case(directory, build, base, node, override, custom):
    """Start an isolated BPNode, inject reports, and check archive contents."""
    initialize_run(directory, build)
    (directory / 'manifest.json').write_text(json.dumps({'build': str(build)}))
    command, env = node_command(directory, node, base)
    env.pop('BPNODE_DEMO_SAVE_REPORTS', None)
    env.pop('BPNODE_DEMO_REPORT_DIR', None)
    if override is not None:
        env['BPNODE_DEMO_SAVE_REPORTS'] = str(int(override))
    runtime = directory / f'node{node}'
    archive = runtime / ('custom-archive' if custom else 'bundle-reports')
    if custom:
        env['BPNODE_DEMO_REPORT_DIR'] = str(archive)
    bsr, legacy, crs = fixtures(node, include_standard=True)
    enabled = node == 5 if override is None else override
    with (directory / 'node.log').open('wb') as log, subprocess.Popen(
        command, cwd=runtime, env=env, stdout=log, stderr=subprocess.STDOUT,
    ) as process:
        try:
            if node == 5 and enabled:
                # Withdraw only this disposable run's directory after configuration.
                deadline = time.monotonic() + 10
                while not archive.exists() and time.monotonic() < deadline:
                    time.sleep(0.05)
                hidden = archive.with_name("offline-archive")
                archive.rename(hidden)
                try:
                    try:
                        send_reports(base + node, node, (bsr,))
                    except (EOFError, ConnectionResetError):
                        pass
                    else:
                        raise AssertionError("report acknowledged while archive was unavailable")
                finally:
                    hidden.rename(archive)
            # Send transit traffic last. Forwarding can generate a reverse-direction
            # transfer, which this one-way archive test peer does not consume.
            foreign = next(fixtures(5 if node == 4 else 4))
            send_reports(base + node, node, (bsr, legacy, crs, foreign))
            if not enabled:
                if archive.exists():
                    raise ValueError(f'unexpected report directory: {archive}')
                return
            deadline = time.monotonic() + 5
            while process.poll() is None:
                bsrs = list(archive.glob('*.bsr.cbor.gz'))
                signals = list(archive.glob('*.crs.cbor'))
                if len(bsrs) == 1 and len(signals) == 2:
                    if gzip.decompress(bsrs[0].read_bytes()) != bsr or {path.read_bytes() for path in signals} != {legacy, crs}:
                        raise ValueError('archived report bytes differ from the received wire bundles')
                    return
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
            raise RuntimeError(f'expected both reports at {archive}; see {log.name}')
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def main():
    """Run sink and relay cases with default and overridden archive settings."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', required=True, type=Path)
    parser.add_argument('--run-dir', required=True, type=Path)
    parser.add_argument('--port-base', default=14600, type=int)
    args = parser.parse_args()
    root = args.run_dir.resolve()
    build = args.build_dir.resolve()
    cases = [('sink', 5, None, False), ('sink-disabled', 5, False, False),
             ('relay', 4, None, False), ('relay-enabled', 4, True, True)]
    for index, (name, node, override, custom) in enumerate(cases):
        check_case(root / name, build, args.port_base + 10 * index, node, override, custom)
        if name == 'sink':
            # Reopen the same runtime without prepare, which would replace its session.
            runtime = root / name / 'node5'
            archive = runtime / 'bundle-reports'
            original = {path.name: path.read_bytes() for path in archive.iterdir()}
            command, env = node_command(root / name, 5, args.port_base)
            env.pop('BPNODE_DEMO_SAVE_REPORTS', None)
            env.pop('BPNODE_DEMO_REPORT_DIR', None)
            with (root / name / 'restart.log').open('wb') as log:
                proc = subprocess.Popen(command, cwd=runtime, env=env, stdout=log, stderr=subprocess.STDOUT)
                try:
                    replay = next(fixtures(5))
                    send_reports(args.port_base + 5, 5, (replay,))
                    current = {path.name: path.read_bytes() for path in archive.iterdir()}
                    assert all(current.get(name) == data for name, data in original.items())
                    added, = current.keys() - original.keys()
                    assert gzip.decompress(current[added]) == replay
                finally:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
        print(f'PASS: {name}', flush=True)


if __name__ == '__main__':
    main()
