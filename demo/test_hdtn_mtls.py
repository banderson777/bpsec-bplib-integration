# SPDX-License-Identifier: Apache-2.0
"""Exercise real HDTN and Rust TCPCLv4 peers with disposable TLS identities on Linux."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

import compare_relays as relay
from cla_certs import certificates
from compare_relays import client_identity, require


def memory(pid):
    """Read resident and high-water KiB plus the current thread count."""
    status = (Path('/proc')/str(pid)/'status').read_text()
    return {key: int(re.search(rf'^{key}:\s+(\d+)', status, re.M)[1])
            for key in ('VmRSS', 'VmHWM', 'Threads')}


def tcp(port):
    """Count both directions once at the client socket, excluding TCP/IP headers."""
    time.sleep(0.10)  # allow deferred transfer acknowledgments to settle
    info = subprocess.check_output(['ss', '-Htin', 'state', 'established',
                                    'dport', '=', f':{port}'], text=True, timeout=5)
    stats = {}
    for field in ('bytes_sent', 'bytes_received'):
        values = re.findall(rf'\b{field}:(\d+)', info)
        require(len(values) == 1, 'expected one local TCPCL connection with byte counters')
        stats[field] = int(values[0])
    return stats


def positive(args, root):
    """Keep instrumentation outside the existing timed delivery and CPU intervals."""
    row = {}
    batch = relay.batch
    readings = []
    peers = {}
    launch = relay.launch

    def track(stack, folder, *params, **options):
        """Record the two launched PIDs in source and destination order by node."""
        process = launch(stack, folder, *params, **options)
        peers[folder.name] = process.pid
        return process

    def snapshot():
        """Measure HDTN and then Rust while both are alive."""
        return [memory(peers[node]) for node in ('16', '17')]

    def observe(sock, base, count, *params, **options):
        """Snapshot the connection after warm-up and the two nonterminal bursts."""
        if not readings:
            row['ready'] = snapshot()
        result = batch(sock, base, count, *params, **options)
        if not readings:
            row['first_bundle_ns'] = result[0]
        if len(readings) < relay.ROUNDS:
            readings.append(tcp(base + 34))
            if len(readings) == relay.ROUNDS:
                row['loaded'] = snapshot()
        return result

    with patch.object(relay, 'batch', observe), patch.object(relay, 'launch', track):
        row['burst_ns'] = [x[0] for x in relay.trial(args, ('tls', 'HDTN', 'Rust'), root, args.port, row)]
    log = (root/'16/console.log').read_text()
    require('using secure protocol: TLSv1.3' in log and 'preverified=true' in log and
            'subjectAltName matches' in log, 'missing authenticated server evidence')
    row['tcp'] = [{key: b[key]-a[key] for key in a} for a, b in zip(readings, readings[1:])]
    require(all(r['bytes_sent'] >= relay.COUNT * relay.SIZE and r['bytes_received'] > 0
                for r in row['tcp']), 'incomplete TCP accounting')
    return row


def reject(args, root, case, node, reason):
    """Require a specific local diagnostic and failed delivery, never timeout alone."""
    def issue(folder, nodes):
        """Create a different issuing root or a valid credential for a different node."""
        if case == 'wrong-node':
            (folder/'18').mkdir()
            certificates(folder, (*nodes, 18))
        else:
            certificates(folder, nodes)
        if case == 'unknown-client':
            other = folder/'other'
            other.mkdir()
            certificates(other, ())
            (folder/'17/ca.pem').write_bytes((other/'ca.pem').read_bytes())

    def identity(folder):
        """Change only one property of the sender under test."""
        if case == 'absent':
            return {}
        fields = client_identity(folder.parent/'18' if case == 'wrong-node' else folder)
        if case == 'untrusted-server':
            fields['certificationAuthorityPemFileForVerification'] = str(folder.parent/'ca.pem')
        if case == 'key-mismatch':
            fields['clientPrivateKeyPemFile'] = str(folder.parent/'17/peer.key')
        if case == 'partial':
            del fields['clientPrivateKeyPemFile']
        if case == 'optional':
            fields['tlsIsRequired'] = False
        if case == 'no-san':
            fields['verifySubjectAltNameInX509Certificate'] = False
        if case == 'no-chain':
            fields['doX509CertificateVerification'] = False
        return fields

    batch = relay.batch

    def no_delivery(*params, **options):
        """Stop immediately if even the warm-up payload gets through."""
        batch(*params, **options)
        raise AssertionError(f'{case}: unexpected delivery')

    with patch.object(relay, 'batch', no_delivery), \
            patch.object(relay, 'certificates', issue), patch.object(relay, 'client_identity', identity):
        try:
            relay.trial(args, ('tls', 'HDTN', 'Rust'), root, args.port, {})
        except (RuntimeError, TimeoutError):
            log = (root/node/'console.log').read_text()
            require(reason in log, f'{case}: missing expected error {reason!r}')
        else:
            raise RuntimeError(f'{case}: unexpected delivery')


def main():
    """Run one test at a time because the HDTN process uses shared resources."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('hdtn-root', 'rust-peer'):
        parser.add_argument('--'+name, type=lambda p: Path(p).resolve(), required=True)
    # Keep this below the pair driver's port range beginning at 18000.
    parser.add_argument('--port', default=16500, type=int)
    parser.add_argument('--runs', default=3, type=int)
    args = parser.parse_args()
    if args.runs < 1 or not 1024 <= args.port <= 65435:
        parser.error('invalid count or port range')
    args.cpu, args.c_peer = True, None
    args.rx_budget, args.rx_sessions, args.rx_wait_ms = 32, 2, 1000
    os.umask(0o077)
    for _ in range(args.runs):
        with TemporaryDirectory() as folder:
            print(json.dumps(positive(args, Path(folder).resolve())), flush=True)
    policy = 'client credentials require a pair and mandatory verified TLS'
    for case, node, reason in [
            ('absent', '17', 'peer did not return a certificate'),
            ('unknown-client', '17', 'certificate verify failed'),
            ('wrong-node', '17', 'TLS peer certificate does not authenticate the TCPCL node ID'),
            ('untrusted-server', '16', 'X.509 certificate not verified'),
            ('key-mismatch', '16', 'key values mismatch'),
            *((case, '16', policy) for case in ('partial', 'optional', 'no-san', 'no-chain'))]:
        with TemporaryDirectory() as folder:
            reject(args, Path(folder).resolve(), case, node, reason)
            print(case, 'rejected', flush=True)


if __name__ == '__main__':
    main()
