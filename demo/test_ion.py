"""Exercise live ION BPv7 UDP endpoints and keyless ION/HDTN transit."""
import argparse
import base64
from contextlib import contextmanager
import ctypes
import json
import os
from pathlib import Path
import secrets
import sys
import socket
import subprocess
import tempfile
import time

import cbor2
from test_hdtn_custody import stop_station, wait_station
from test_hdtn_ground import block_crc, clear_blocks, configure_route, primary_crc, transform, wire

HOST = '127.0.0.1'


def require(condition, message):
    """Keep qualification checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


def udp(port=0):
    """Reserve a loopback UDP socket and bound each receive."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((HOST, port))
    sock.settimeout(5)
    return sock


@contextmanager
def ion(args, work, node, peer, port, policy='', *, induct=None, outduct='udp', relay=False, transit=False, reverse=False, prefix=()):
    """Start one private ION instance and stop only its local services."""
    work.mkdir(mode=0o700)
    if policy:
        policy = security(work, node, *policy)
    if induct is None:
        with udp() as probe:
            address = probe.getsockname()
        incoming = 'udp'
    else:
        incoming, bind_port = induct
        address = HOST, bind_port
    key = secrets.randbelow(2**29) + 2**28
    env = dict(os.environ, ION_NODE_LIST_DIR=str(work), ION_NODE_WDNAME=str(work))
    env['PATH'] = f'{args.ion_root}/bin:' + env['PATH']
    paths = [str(args.ion_root / 'lib'), str(args.ion_root / 'lib64'), args.ion_libs,
             env.get('LD_LIBRARY_PATH')]
    env['LD_LIBRARY_PATH'] = ':'.join(filter(None, paths))
    (work / 'ionconfig').write_text(
        f'wmKey {key}\nsdrName i{key}\nwmSize 10000000\nconfigFlags 1\nheapWords 1000000\n')
    (work / 'ionrc').write_text(
        f'1 {node} ionconfig\ns\na contact +0 +3600 {node} {peer} 1000000\n'
        f'a range +0 +3600 {node} {peer} 1\nm horizon +0\n')
    (work / 'secrc').write_text('1\n')
    out = f'{HOST}:{port}'
    protocols = ''.join(f'a protocol {name} 1400 100\n'
                        for name in sorted({incoming, outduct}))
    extra = ''
    clo = outduct+'clo'
    if reverse and outduct == 'tcp':
        # tcpcli owns the active TCPCLv3 connection as well as the local induct.
        extra = f'a induct tcp {HOST}:{bind_port+1} tcpcli\n'
        clo = "''"
    if transit:
        # The destination alone may accept offers from ipn:10.0 in this lab.
        protocols += 'a cbraccept custodian ipn:999.0\n'
    (work / 'bprc').write_text(
        f"1\na scheme ipn 'ipnfw' 'ipnadminep'\na endpoint ipn:{node}.0 x\n"
        f"a endpoint ipn:{node}.1 q\n{protocols}"
        f"a induct {incoming} {HOST}:{address[1]} {incoming}cli\n"
        f"a outduct {outduct} {out} {clo}\n{extra}"
        f"{policy}s\n")
    target = 10 if reverse else 50
    route = f'a exit {target} {target} ipn:{peer}.0\n' if relay else ''
    (work / 'ipnrc').write_text(f'a plan {peer} {outduct}/{out}\n{route}')
    with (work / 'console.log').open('wb') as log:
        options = dict(cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT,
                       stdin=subprocess.DEVNULL)

        def admin(command, filename):
            """Run a node-scoped ION administration command."""
            subprocess.run([*prefix, command, filename], check=True, timeout=25, **options)

        echo = None
        try:
            admin('ionadmin', 'ionrc')
            admin('ionsecadmin', 'secrc')
            admin('bpadmin', 'bprc')
            admin('ipnadmin', 'ipnrc')
            if node != 30 and not relay:
                echo = subprocess.Popen(['bpecho', f'ipn:{node}.1'], **options)
            time.sleep(2)
            require(echo is None or echo.poll() is None, 'ION echo failed at startup')
            require('Invalid command' not in (work / 'console.log').read_text(errors='replace'),
                    'ION rejected an administration command')
            yield address
            if relay:
                subprocess.run([*prefix, 'bpstats'], check=True, timeout=5, **options)
        finally:
            if echo is not None:
                stop_station(echo)
            if (work / 'ion_nodes').exists():
                try:
                    admin('bpadmin', '.')
                finally:
                    admin('ionadmin', '.')


def bundle(body, src=10, dst=50, crc=False):
    """Construct a fresh nonfragmented BPv7 bundle with a unique creation tuple."""
    stamp = time.time_ns() // 1000000 - 946684800000
    primary = primary_crc([7, 4, 0, [2, [dst, 1]], [2, [src, 1]], [2, [src, 0]],
                           [stamp, secrets.randbits(30)], 600000])
    payload = [1, 1, 0, 0, body]
    if crc:
        payload[3] = 2
        payload.append(b'')
        payload[-1] = block_crc(payload, 2)
    return wire([primary, payload])


def exchange(sock, address, data):
    """Offer exactly one datagram and capture the native outduct reply."""
    sock.sendto(data, address)
    return sock.recv(65535)


def security(work, node, mode, key):
    """Configure ION's sample BSL policy for just the payload and one role."""
    bib = mode == 'bib'
    accept = node == 50
    context = 1 if bib else 2
    params = dict(key_name='9100', key_wrap='0')
    if bib:
        params.update(sha_variant='7', scope_flags='7')
    else:
        params.update(aes_variant='3', aad_scope='7')
    rule = dict(desc='payload', filter=dict(rule_id='1', role='a' if accept else 's',
                src='ipn:10.*', dest='ipn:50.*', tgt=1, loc='appout' if accept else 'appin',
                sc_id=context), spec=dict(svc='bib-integrity' if bib else 'bcb-confidentiality',
                sc_id=context, sc_parms=[dict(id=k, value=v) for k, v in params.items()]),
                policy_action_on_fail='delete_bundle')
    entry = dict(policyrule=rule)
    if accept:
        rule['es_ref'] = 'delivery'
        entry['event_set'] = dict(es_ref='delivery', events=[
            dict(event_id='sop_processed', actions=['remove_all_target_sops'])])
    (work / 'policy.json').write_text(json.dumps(dict(policyrule_set=[entry])))
    (work / 'keys.json').write_text(json.dumps(dict(keys=[
        dict(kty='oct', kid='9100', k=base64.b64encode(key).decode())])))
    crc = '' if accept else 'm payloadcrc 0\n'
    return f"{crc}m bsl 'ipn:{node}.0' 'keys.json' 'policy.json'\n"


class Rejected(Exception):
    """A clean Rust CLI rejection without an output file."""


def rust(cli, stage, action, data):
    """Require rejection to leave no output, and distinguish it from a crash."""
    with tempfile.TemporaryDirectory(dir=stage) as tmp:
        source, output = Path(tmp) / 'in', Path(tmp) / 'out'
        source.write_bytes(data)
        result = subprocess.run([cli, action, stage / 'key', source, output],
                                capture_output=True, timeout=10)
        if result.returncode == 1 and not output.exists():
            raise Rejected(result.stderr.decode().strip())
        result.check_returncode()
        return output.read_bytes()


def library(path):
    """Load the native integration bridge without changing ION's library paths."""
    lib = ctypes.CDLL(str(path.resolve()))
    ptr = ctypes.c_void_p
    lib.BPLib_BSL_SecurityInitProfile.argtypes = [ptr, ptr, ctypes.c_uint32, ctypes.c_bool]
    lib.BPLib_BSL_SecurityTransform.argtypes = [
        ctypes.c_bool, ptr, ctypes.c_size_t, ptr, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    return lib


@contextmanager
def station(root, work):
    """Run the native HDTN UDP station without keys."""
    work.mkdir()
    configure_route(root, work, 40)
    binary = root / 'build/module/hdtn_one_process/hdtn-one-process'
    path = work / 'console.log'
    with path.open('wb') as log:
        proc = subprocess.Popen([binary, '--hdtn-config-file=hdtn.json',
                                 '--contact-plan-file=plan.json'], cwd=work,
                                env=dict(os.environ, HDTN_SOURCE_ROOT=str(root)),
                                stdout=log, stderr=subprocess.STDOUT)
        try:
            wait_station(proc, path)
            yield
        finally:
            stop_station(proc)


SIZES = (32, 256, 1024)


def check_delivery(frame, body, src, dst):
    """Check plaintext, endpoint identities, CRCs and removal of security operations."""
    require(frame, 'no delivered bundle')
    blocks = clear_blocks(frame)
    primary = blocks[0]
    require(primary[3:5] == [[2, [dst, 1]], [2, [src, 1]]], 'wrong endpoints')
    require(primary[2] and block_crc(primary, primary[2]) == primary[-1], 'bad primary CRC')
    require(blocks[-1][:2] == [1, 1] and blocks[-1][4] == body, 'wrong plaintext')
    require(not any(b[0] in (11, 12) for b in blocks[1:]), 'unconsumed security block')


def check_security(frame, mode, body):
    """Confirm a single selected service and the expected payload visibility."""
    primary, *blocks = cbor2.loads(frame)
    require(primary[3:5] == [[2, [50, 1]], [2, [10, 1]]], 'wrong protected endpoints')
    security_blocks = [b for b in blocks if b[0] in (11, 12)]
    require([b[0] for b in security_blocks] == [11 if mode == 'bib' else 12], 'wrong service')
    require(blocks[-1][:2] == [1, 1] and blocks[-1][3] == 0, 'unexpected target or CRC')
    require((blocks[-1][4] == body) == (mode == 'bib'), 'wrong payload visibility')
    return primary, security_blocks, blocks[-1]


def damage(frame):
    """Change only the last byte of a CRC-free payload preceding the break."""
    require(frame.endswith(b'\xff') and cbor2.loads(frame)[-1][3] == 0, 'bad negative fixture')
    return frame[:-2] + bytes([frame[-2] ^ 1, 255])


def accept(lib, args, work, target, mode, frame, body, rows, route):
    """Require successful delivery and an independent rejection of the modified target."""
    action = 'verify' if mode == 'bib' else 'unprotect'
    if target == 'C':
        opened = transform(lib, False, frame)
        require(transform(lib, False, damage(frame)) is None, 'C accepted corruption')
    else:
        opened = rust(args.rust_cli, work, action, frame)
        try:
            rust(args.rust_cli, work, action, damage(frame))
        except Rejected as error:
            expected = 'BIB payload authentication failed' if mode == 'bib' else 'payload authentication failed'
            require(str(error) == f'Error: "{expected}"', f'{route} {mode} unexpected rejection {error}')
        else:
            raise AssertionError('Rust accepted corruption')
    check_delivery(opened, body, 10, 50)
    rows.append(dict(route=route, profile=mode, size=len(body), result='pass', tamper_rejected=target))


def profile(args, work, lib, mode, key, sock, relay, chain, hdtn, rows):
    """Use real ION app delivery, native ION origination and two keyless routes."""
    (work / 'key').write_bytes(key)
    port = sock.getsockname()[1]
    inbox = work / (mode + '-in')
    with ion(args, inbox, 50, 10, port, (mode, key)) as destination:
        for sender, target in [('C', 'Rust'), ('Rust', 'C')]:
            def protect(body):
                """Use the sender's implementation with fresh primary fields."""
                plain = bundle(body)
                if sender == 'C':
                    return transform(lib, True, plain)
                action = 'sign' if mode == 'bib' else 'protect'
                return rust(args.rust_cli, work, action, plain)

            sock.sendto(damage(protect(os.urandom(128))), destination)
            sock.settimeout(1)
            try:
                sock.recv(65535)
            except socket.timeout:
                pass
            else:
                raise AssertionError('ION echoed corrupt target')
            finally:
                sock.settimeout(5)
            for size in SIZES:
                body = os.urandom(size)
                frame = protect(body)
                expected = check_security(frame, mode, body)
                check_delivery(exchange(sock, destination, frame), body, 50, 10)
                rows.append(dict(route=sender + '-ION', profile=mode, size=size, result='pass'))
                for route, receiver, address in [('direct', None, None), ('ION', sock, relay),
                                                 ('ION-HDTN', hdtn, chain)]:
                    rx = frame if address is None else exchange(receiver, address, frame)
                    require(check_security(rx, mode, body) == expected, 'relay changed protected fields')
                    path = f'{sender}-{route}-{target}'
                    accept(lib, args, work, target, mode, rx, body, rows, path)
        with ion(args, work / (mode + '-out'), 10, 50, port, (mode, key)) as source:
            for size in SIZES:
                body = os.urandom(size)
                rx = exchange(sock, source, bundle(body, 50, 10, True))
                expected = check_security(rx, mode, body)
                for target in ('C', 'Rust'):
                    accept(lib, args, work, target, mode, rx, body, rows, 'ION-' + target)
                # Observe both wire images without decoding and rebuilding either datagram.
                forwarded = exchange(hdtn, (HOST, 4556), rx)
                require(check_security(forwarded, mode, body) == expected, 'HDTN changed fields')
                check_delivery(exchange(sock, destination, forwarded), body, 50, 10)
                rows.append(dict(route='ION-HDTN-ION', profile=mode, size=size, result='pass'))
    log = (inbox / 'ion.log').read_text(errors='replace')
    require(log.count('Delete bundle due to failed security operation') == 2,
            'missing ION security failure evidence')


def exercise(args, work):
    """Run an unprotected control and both independent payload security services."""
    lib = library(args.library)
    rows = []
    with udp() as sock, udp(4558) as hdtn:
        port = sock.getsockname()[1]
        with ion(args, work / 'echo', 50, 10, port) as address:
            for size in SIZES:
                body = os.urandom(size)
                check_delivery(exchange(sock, address, bundle(body, crc=True)), body, 50, 10)
                rows.append(dict(route='echo', profile='plain', size=size, result='pass'))
        with station(args.hdtn_root, work / 'hdtn'), \
                ion(args, work / 'relay', 30, 50, port) as relay, \
                ion(args, work / 'chain', 30, 50, 4556) as chain:
            for mode, size in [('bib', 64), ('bcb', 32)]:
                key = os.urandom(size)
                status = lib.BPLib_BSL_SecurityInitProfile(
                    key if mode == 'bcb' else None, key if mode == 'bib' else None, 0, False)
                require(status == 0, 'BSL initialization failed')
                try:
                    profile(args, work, lib, mode, key, sock, relay, chain, hdtn, rows)
                finally:
                    lib.BPLib_BSL_SecurityClose()
    return rows


def main():
    """Isolate ION's global IPC state and emit only sanitized results."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('ion-root', 'hdtn-root', 'library', 'rust-cli'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--ion-libs', default='')
    args = parser.parse_args()
    args.ion_root = args.ion_root.resolve()
    args.hdtn_root = args.hdtn_root.resolve()
    for binary in ('ionadmin', 'ionsecadmin', 'bpadmin', 'ipnadmin', 'bpecho', 'udpcli', 'udpclo'):
        require((args.ion_root / 'bin' / binary).is_file(), f'missing ION executable {binary}')
    return isolated(run_matrix, args)


def isolated(run, args):
    """Re-execute the current driver with private IPC and named semaphores."""
    namespaces = ','.join(os.readlink('/proc/self/ns/' + ns) for ns in ('ipc', 'mnt'))
    parent = os.environ.get('ION_LAB_PARENT')
    if not parent:
        command = ['unshare', '--user', '--map-root-user', '--ipc', '--mount', '--propagation',
                   'private', '--fork', '--kill-child', 'sh', '-ec',
                   'mount -t tmpfs -o size=8m,nosuid,nodev,noexec tmpfs /dev/shm; exec "$@"',
                   'ion-lab', sys.executable, *sys.argv]
        return subprocess.call(command, env=dict(os.environ, ION_LAB_PARENT=namespaces))
    require(all(a != b for a, b in zip(parent.split(','), namespaces.split(','))),
            'ION requires private IPC and mount namespaces')
    os.umask(0o077)
    return run(args)


def run_matrix(args):
    """Collect results after the private lab exits."""
    with tempfile.TemporaryDirectory(prefix='ion-lab-') as tmp:
        rows = exercise(args, Path(tmp))
    require(len(rows) == 23 * len(SIZES), 'incomplete matrix')
    require(len({(r['route'], r['profile'], r['size']) for r in rows}) == len(rows),
            'duplicate matrix entry')
    drops = {peer: sum(row.get('tamper_rejected') == peer for row in rows) for peer in ('C', 'Rust')}
    require(drops == {'C': 24, 'Rust': 24}, 'incomplete corruption checks')
    print(json.dumps(dict(delivered=len(rows), incompatible=0, ion_tamper_drops=4,
                          endpoint_tamper_drops=drops, cases=rows), indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
