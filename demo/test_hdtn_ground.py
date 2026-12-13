"""Run the compiled BSL bridge against NASA's native HDTN ground-station process."""
import argparse
from contextlib import closing
import ctypes
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import time
import tempfile

import cbor2
from bsl_reference_peer import block_crc, fields, primary_crc


def wire(blocks):
    """Encode a BPv7 indefinite array while preserving each canonical block."""
    return bytes([0x9f]) + b''.join(cbor2.dumps(block) for block in blocks) + bytes([0xff])


def application_blocks(data):
    """Compare endpoint content across a relay that may insert a Previous Node block."""
    primary, *canonical = cbor2.loads(data)
    return [primary] + [b for b in canonical if b[0] != 6]


def configure_route(root, work, station):
    """Write the loopback UDP route and contact plan shared by the HDTN tests."""
    configs = root / 'config_files'
    layout = json.loads((configs / 'hdtn' /
                         'hdtn_ingress1udp_port4556_egress1udp_port4558flowid2_0.8Mbps.json').read_text())
    layout.update(myNodeId=station, userInterfaceOn=False)
    layout['inductsConfig']['inductVector'][0]['numRxCircularBufferElements'] = 32
    layout['outductsConfig']['outductVector'][0].update(nextHopNodeId=50, remoteHostname='127.0.0.1')
    layout['storageConfig']['totalStorageCapacityBytes'] = 16000000
    plan = {'contacts': [dict(contact=1, source=station, dest=50, startTime=0,
                              endTime=600, rateBitsPerSec=10000000, owlt=1)]}
    for name, value in [('hdtn', layout), ('plan', plan)]:
        (work / (name + '.json')).write_text(json.dumps(value, indent=2))


def configure(root, work, combined, outgoing, aes, hmac):
    """Configure the route and exact-EID security rules for the endpoint matrix."""
    configure_route(root, work, 10 if outgoing else 40)
    configs = root / 'config_files'
    suffix = 'con_plus_int' if combined else 'con'
    template = configs / 'bpsec' / f'ipn2.1_{suffix}.json'
    policy = json.loads(template.read_text())
    for rule in policy['policyRules']:
        rule.update(securityRole='source' if outgoing else 'acceptor',
                    securitySource='ipn:10.1' if outgoing else 'ipn:10.0',
                    bundleSource=['ipn:10.1'], bundleFinalDestination=['ipn:50.1'])
        for param in rule['securityContextParams']:
            if param['paramName'] == 'keyFile':
                key = aes if rule['securityService'] == 'confidentiality' else hmac
                filename = work / (rule['securityService'] + '.key')
                filename.write_text(key.hex())
                filename.chmod(0o600)
                param['value'] = str(filename)
            elif param['paramName'] == 'shaVariant':
                param['value'] = 512
    for event_set in policy['securityFailureEventSets']:
        event_set['securityOperationEvents'] = [
            {'eventId': event, 'actions': ['failBundleForwarding']}
            for event in ('sopCorruptedAtAcceptor', 'sopMisconfiguredAtAcceptor')]
    (work / 'policy.json').write_text(json.dumps(policy, indent=2))


def transform(lib, protect, data):
    """Apply the production bridge and return bytes on success or None on rejection."""
    output = ctypes.create_string_buffer(17000)
    size = ctypes.c_size_t()
    status = lib.BPLib_BSL_SecurityTransform(protect, data, len(data), output,
                                              len(output), ctypes.byref(size))
    if status and size.value:
        raise AssertionError('Rejected transformation returned data')
    return None if status else output.raw[:size.value]


def rust_transform(rust_cli, work, aes, hmac, protect, data):
    """Run the Rust wire CLI with private ephemeral keys and require complete output."""
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        stage = Path(tmp)
        mode = ('seal-combined' if protect else 'open-combined') if hmac else ('protect' if protect else 'unprotect')
        command = [rust_cli, mode, stage / 'aes']
        (stage / 'aes').write_bytes(aes)
        if hmac:
            (stage / 'hmac').write_bytes(hmac)
            command.append(stage / 'hmac')
        (stage / 'input').write_bytes(data)
        result = subprocess.run([*command, stage / 'input', stage / 'output'], capture_output=True)
        if result.returncode == 1 and not (stage / 'output').exists():
            return None
        result.check_returncode()
        return (stage / 'output').read_bytes()


def clear_blocks(data):
    """Verify any restored local payload CRC and compare application-visible content."""
    blocks = application_blocks(data)
    payload = blocks[-1]
    if payload[3]:
        if payload[-1] != block_crc(payload, payload[3]):
            raise AssertionError('Invalid local plaintext CRC')
        blocks[-1] = [*payload[:3], 0, payload[4]]
    return blocks


def exercise(root, work, lib, combined, outgoing, transit=False, rust_cli=None):
    """Check one protected exchange with a routing control and record the station log."""
    work.mkdir(mode=0o700)
    aes, hmac = os.urandom(32), os.urandom(64)
    configure(root, work, combined, outgoing, aes, hmac)
    if lib.BPLib_BSL_SecurityInitWithIntegrity(aes, hmac if combined else None):
        raise RuntimeError('BSL initialization failed')
    stamp = time.time_ns() // 1000000 - 946684800000
    primary = primary_crc([7, 4, 0, [2, [50, 1]], [2, [10, 1]], [2, [10, 0]], [stamp, 1], 600000])
    payload = [1, 1, 0, 0, os.urandom(40)]
    plain = wire([primary, payload])
    def endpoint(protect, data):
        """Use the same keys and input encoding for either independent endpoint."""
        if rust_cli is None:
            return transform(lib, protect, data)
        return rust_transform(rust_cli, work, aes, hmac if combined else None, protect, data)

    protected = endpoint(True, plain)
    if not protected:
        raise RuntimeError('BSL could not protect test bundle')
    if rust_cli:
        from_rust = transform(lib, False, protected)
        from_c = endpoint(False, transform(lib, True, plain))
        if not from_rust or not from_c or any(clear_blocks(b) != [primary, payload] for b in (from_rust, from_c)):
            raise AssertionError('Direct Rust/C endpoint exchange failed')
    binary = root / 'build/module/hdtn_one_process/hdtn-one-process'
    with (work / 'console.log').open('wb') as log, closing(socket.socket(
            socket.AF_INET, socket.SOCK_DGRAM)) as sock:
        sock.bind(('127.0.0.1', 4558))
        sock.settimeout(1)
        command = [binary, '--hdtn-config-file=hdtn.json', '--contact-plan-file=plan.json']
        if not transit:
            command.append('--bpsec-config-file=policy.json')
        proc = subprocess.Popen(command,
                                cwd=work, env=dict(os.environ, HDTN_SOURCE_ROOT=str(root)),
                                stdout=log, stderr=subprocess.STDOUT)
        def exchange(data):
            """Send one datagram through HDTN and wait for the next egress datagram."""
            if proc.poll() is not None:
                raise RuntimeError(f'HDTN exited; inspect {work}/console.log')
            sock.sendto(data, ('127.0.0.1', 4556))
            try:
                return sock.recv(65535)
            except socket.timeout:
                return None
        try:
            control_header = primary.copy()
            control_header[4] = [2, [99, 1]]
            for attempt in range(30):
                control_header[6] = [stamp, 100 + attempt]
                control_header = primary_crc(control_header)
                control = wire([control_header, payload])
                response = exchange(control)
                if response and cbor2.loads(response)[0] == control_header:
                    break
            else:
                raise AssertionError(f'No routing control received; inspect {work}/console.log')
            sock.settimeout(3)
            response = exchange(plain if outgoing else protected)
            if response:
                (work / 'egress.cbor').write_bytes(response)
            (work / 'plain.cbor').write_bytes(plain)
            if transit:
                opened = endpoint(False, response) if response else None
                if (not opened or application_blocks(response) != application_blocks(protected)
                        or clear_blocks(opened) != [primary, payload]):
                    raise AssertionError('Transit changed protected wire or endpoint failed to open it')
                outcome = 'forwarded intact; BSL opened at destination'
            elif outgoing:
                if not response or 12 not in [b[0] for b in cbor2.loads(response)[1:]]:
                    raise AssertionError('HDTN did not emit a BCB')
                blocks = cbor2.loads(response)
                if blocks[0] != primary or blocks[-1][4] == payload[4]:
                    raise AssertionError('Unexpected HDTN primary block or clear payload')
                bcbs = [fields(b[4]) for b in blocks[1:] if b[0] == 12]
                if any(asb[3] != [2, [10, 1]] for asb in bcbs):
                    raise AssertionError('Unexpected HDTN security source')
                targets = {number for asb in bcbs for number in asb[0]}
                expected = {b[1] for b in blocks[1:] if b[0] in (1, 11)}
                if targets != expected or combined != any(b[0] == 11 for b in blocks[1:]):
                    raise AssertionError('HDTN target coverage differs from the requested profile')
                opened = endpoint(False, response)
                if opened and clear_blocks(opened) != [primary, payload]:
                    raise AssertionError('HDTN-to-BSL plaintext mismatch')
                outcome = 'accepted' if opened else 'BSL rejected HDTN wire'
            elif response:
                forwarded = application_blocks(response)
                if len(forwarded) != 2 or forwarded[0] != primary:
                    raise AssertionError('HDTN changed the primary header or retained security blocks')
                clear = forwarded[1]
                crc_kind = clear[3]
                if crc_kind and (len(clear) != 6 or clear[-1] != block_crc(clear, crc_kind)):
                    raise AssertionError('Invalid restored payload CRC')
                if clear[:3] != payload[:3] or clear[4] != payload[4]:
                    raise AssertionError('HDTN egress was not the original clear bundle')
                second_header = primary.copy()
                second_header[6] = [stamp, 2]
                damaged = cbor2.loads(endpoint(True, wire([primary_crc(second_header), payload])))
                damaged[-1][4] = bytes([damaged[-1][4][0] ^ 1]) + damaged[-1][4][1:]
                if exchange(wire(damaged)) is not None:
                    raise AssertionError('HDTN forwarded damaged ciphertext')
                outcome = ('accepted; damaged ciphertext dropped; forwarded payload CRC ' +
                           ('present' if crc_kind else 'missing'))
            else:
                outcome = 'HDTN dropped BSL wire'
            response = exchange(control)
            if not response or application_blocks(response) != [control_header, payload]:
                raise AssertionError('Lost routing after security trial')
        finally:
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            lib.BPLib_BSL_SecurityClose()
            for key_file in work.glob('*.key'):
                key_file.unlink()
    if not outgoing and not transit:
        diagnostics = (work / 'console.log').read_text(errors='replace')
        required = ('failed to target all of the canonical block types' if combined
                    else 'unable to decrypt the target block number 1')
        if required not in diagnostics:
            raise AssertionError(f'Missing HDTN rejection evidence: {required}')
    return outcome.replace('BSL', 'Rust') if rust_cli else outcome


def main():
    """Run both security directions and profiles in fresh, isolated working directories."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rust-cli', type=Path, help='Also cross-check C and drive HDTN with the Rust lab_bpsec executable')
    parser.add_argument('--run-dir', type=Path, help='New evidence directory (default: unique temporary directory)')
    for arg in ('hdtn-root', 'library'):
        parser.add_argument('--' + arg, type=Path, required=True)
    args = parser.parse_args()
    if args.run_dir:
        run = args.run_dir.resolve()
        run.mkdir(mode=0o700, parents=True, exist_ok=False)
    else:
        run = Path(tempfile.mkdtemp(prefix='hdtn-interop-'))
    print(f'HDTN evidence: {run}', flush=True)
    lib = ctypes.CDLL(str(args.library.resolve()))
    lib.BPLib_BSL_SecurityInitWithIntegrity.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.BPLib_BSL_SecurityTransform.argtypes = [ctypes.c_bool, ctypes.c_void_p, ctypes.c_size_t,
                                                ctypes.c_void_p, ctypes.c_size_t,
                                                ctypes.POINTER(ctypes.c_size_t)]
    rust_cli = args.rust_cli.resolve() if args.rust_cli else None
    results = {}
    for combined in (False, True):
        for outgoing in (False, True):
            case = ('bib-bcb' if combined else 'bcb') + ('-from-hdtn' if outgoing else '-to-hdtn')
            results[case] = exercise(args.hdtn_root.resolve(), run / case, lib, combined, outgoing, rust_cli=rust_cli)
            print(case, results[case], flush=True)
        case = ('bib-bcb' if combined else 'bcb') + '-transit'
        results[case] = exercise(args.hdtn_root.resolve(), run / case, lib, combined, False, True, rust_cli)
        print(case, results[case], flush=True)
    (run / 'results.json').write_text(json.dumps(results, indent=2))
    expected = {
        'bcb-to-hdtn': 'accepted; damaged ciphertext dropped; forwarded payload CRC missing',
        'bib-bcb-to-hdtn': 'HDTN dropped BSL wire',
        'bcb-from-hdtn': 'BSL rejected HDTN wire',
        'bib-bcb-from-hdtn': 'BSL rejected HDTN wire',
        'bcb-transit': 'forwarded intact; BSL opened at destination',
        'bib-bcb-transit': 'forwarded intact; BSL opened at destination',
    }
    if rust_cli:
        expected = {case: result.replace('BSL', 'Rust') for case, result in expected.items()}
    if results != expected:
        raise AssertionError(f'Interoperability changed from the pinned baseline: {results}')


if __name__ == '__main__':
    main()
