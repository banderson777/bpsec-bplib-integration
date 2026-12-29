# SPDX-License-Identifier: Apache-2.0
"""Check live C/Rust LTP headers, timers, partitioned reports and service 4."""
import ctypes as ct
import json
import socket
import subprocess
import sys
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

shared, rust = sys.argv[1:]
root = Path(__file__).resolve().parents[1]
os.environ["BPNODE_LTP_CLIENT_SERVICE"] = "1"
sys.path.insert(0, str(Path(root)/'demo'))
from test_lunar_ltp import library, Options, IP, BODY, GATE, require
lib = library(Path(shared))
opt = Options(10, 150, 0, 0, 1, 1024, 2, 1)


def pack(*values):
    """Encode a tuple of nonnegative test values as canonical SDNVs."""
    out = bytearray()
    for n in values:
        digits = [n & 127]
        n >>= 7
        while n:
            digits.append(128 | (n & 127))
            n >>= 7
        out.extend(reversed(digits))
    return bytes(out)


def number(stream):
    """Read one SDNV from the local peer output."""
    v = 0
    for b in stream:
        v = (v << 7) | (b & 127)
        if b < 128:
            return v
    raise ValueError('short SDNV')


def header(kind, sid, ext=b''):
    """Build a raw segment header for the configured test engine."""
    return bytes([kind])+pack(123, sid)+(b'\x10'+ext if ext else b'\0')


def read(packet):
    """Decode the common outbound header independently of the libraries."""
    stream = iter(packet)
    kind = next(stream)
    require(number(stream) == 123, 'engine')
    sid = number(stream)
    require(next(stream) == 0, 'unexpected outbound extension')
    return kind, sid, stream


def peer(port):
    """Start a private Rust sender or receiver on loopback."""
    return subprocess.Popen([rust, str(port), '0', '10', '150', '1', '0'],
                            stdout=subprocess.PIPE, text=True)


def observe_sender(lang):
    """Capture the full block and present complementary reports."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, ThreadPoolExecutor(1) as pool:
        sock.bind((IP, 0))
        sock.settimeout(2)
        port = sock.getsockname()[1]
        child = peer(port) if lang == 'Rust' else None
        job = (pool.submit(child.wait) if child else
               pool.submit(lib.BP_LtpTransfer, 0, IP.encode(), port, 123, BODY,
                           len(BODY), ct.byref(opt), GATE(lambda _: 1), None))
        block = bytearray()
        while True:
            packet, remote = sock.recvfrom(65535)
            kind, sid, s = read(packet)
            require(kind in (0, 3), 'data')
            client, offset, size = (number(s) for _ in range(3))
            if kind == 3:
                cp = number(s)
                require(number(s) == 0, 'original checkpoint')
            data = bytes(s)
            require(offset == len(block) and size == len(data), 'extent')
            block.extend(data)
            if kind == 3:
                break
        # Model two report segments covering disjoint contiguous scopes.
        half = len(block)//2
        for serial, lo, hi in [(1, 0, half), (2, half, len(block))]:
            sock.sendto(header(8, sid)+pack(serial, cp, hi, lo, 1, 0, hi-lo), remote)
        sock.settimeout(.07)
        acks = []
        try:
            for _ in range(2):
                k, session, tail = read(sock.recv(65535))
                require(k == 9 and session == sid, 'unexpected split response')
                acks.append(number(tail))
        except socket.timeout:
            pass
        if not acks:
            # Independent full-scope control to complete the same transfer.
            sock.settimeout(1)
            sock.sendto(header(8, sid)+pack(3, cp, len(block), 0, 1, 0, len(block)), remote)
            require(sock.recv(65535) == header(9, sid)+pack(3), 'report acknowledgment')
        require(job.result(timeout=3) == 0, 'sender failed')
        return dict(split_report_acks=acks, session=sid, initial_checkpoint=cp, client=client,
                    raw_input_unchanged=block == BODY, bytes=len(block))


def observe_receiver(lang, case):
    """Check report scope, retransmission and extension handling on fresh sessions."""
    child = rx = None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((IP, 0))
        sock.settimeout(.001)
        buf = ct.create_string_buffer(len(BODY))
        reports, cancels = [], []
        admitted = 0
        try:
            if lang == 'C':
                rx = lib.BP_LtpOpen(IP.encode(), 0, IP.encode(), 123)
                require(rx and lib.BP_LtpConfigure(rx, ct.byref(opt)) == 0, 'C setup')
                addr = (IP, lib.BP_LtpPort(rx))
            else:
                child = peer(0)
                addr = (IP, int(child.stdout.readline()))
            ext = b'\xce\x01\x01' if case == 'unknown_header' else b''
            if case == 'intermediate':
                first = header(1, 1)+pack(1, 0, 1024, 7, 0)+BODY[:1024]
            else:
                first = header(3, 1, ext)+pack(1, len(BODY)-1, 1, 7, 0)+BODY[-1:]
            if case == 'unknown_trailer':
                first = first[:3]+b'\x01'+first[4:]+b'\xce\x01\x11'
            if case in ('bad_length', 'auth', 'cookie'):
                tag = {'bad_length': 206, 'auth': 0, 'cookie': 1}[case]
                first = first[:3]+bytes([16, tag, 120 if tag == 206 else 1, 1])+first[4:]
            if case == 'partition':
                # 69 disjoint one-byte runs force two adjacent scopes.
                for i in range(0, 136, 2):
                    sock.sendto(header(0, 1)+pack(1, i, 1)+BODY[i:i+1], addr)
                    if rx:
                        require(lib.BP_LtpPoll(rx, buf, len(buf)) == 0, 'premature admission')
                first = header(3, 1)+pack(1, 136, 1, 7, 0)+BODY[136:137]
            sock.sendto(first, addr)
            end = time.monotonic()+(.95 if case == 'repair' else .45)
            while time.monotonic() < end:
                if rx:
                    n = lib.BP_LtpPoll(rx, buf, len(buf))
                    require(n >= 0, 'C poll')
                    if n:
                        require(n == len(BODY) and buf.raw == BODY, 'data mismatch')
                        admitted += 1
                        lib.BP_LtpFinish(rx, 1)
                try:
                    wire = sock.recv(65535)
                except socket.timeout:
                    continue
                kind, sid, s = read(wire)
                require(sid == 1, 'session')
                if kind == 14:
                    cancels.append(next(s))
                    continue
                require(kind == 8, 'unexpected control')
                serial, cp, hi, lo, count = (number(s) for _ in range(5))
                claims = [[number(s), number(s)] for _ in range(count)]
                require(not bytes(s), 'trailing report data')
                reports.append(dict(serial=serial, checkpoint=cp, upper=hi, lower=lo,
                                    claims=claims))
                if case == 'partition':
                    if len(reports) == 1:
                        sock.sendto(header(9, 1)+pack(serial), addr)
                    if len(reports) == 3:
                        break
                    continue
                if case != 'repair':
                    break
                if len(reports) == 1:
                    require(claims == [[16999, 1]] and cp == 7, 'first report')
                    sock.sendto(header(9, 1)+pack(serial), addr)
                    for start in range(0, len(BODY)-1, 1024):
                        part = BODY[start:min(start+1024, len(BODY)-1)]
                        last = start+len(part) == len(BODY)-1
                        fields = pack(1, start, len(part))+(pack(8, serial) if last else b'')
                        sock.sendto(header(int(last), 1)+fields+part, addr)
                    # Deliberately withhold the final report acknowledgment.
            if child:
                require(child.poll() is None, 'Rust receiver failed')
                child.terminate()
                admitted = child.communicate(timeout=2)[0].splitlines().count('accepted')
            return dict(reports=reports, receiver_cancel_codes=cancels, admissions=admitted)
        finally:
            if rx:
                lib.BP_LtpClose(rx)
            if child and child.poll() is None:
                child.terminate()
                child.wait(timeout=2)


result = {}
for lang in ('C', 'Rust'):
    result[lang] = dict(sender=observe_sender(lang))
    for case in ('repair', 'partition', 'unknown_header', 'intermediate', 'unknown_trailer', 'bad_length', 'auth', 'cookie'):
        result[lang][case] = observe_receiver(lang, case)
    a, b, retry = result[lang]['partition']['reports']
    require((a['lower'], a['upper'], b['lower'], b['upper']) == (0, 135, 135, 137),
            'non-contiguous scopes')
    require(a['claims'] == [[i, 1] for i in range(0, 136, 2)] and b['claims'] == [[1, 1]],
            'bad relative claim')
    require(b['serial'] == a['serial']+1 and b == retry, 'partition retry')
    sender = result[lang]['sender']
    require(1 <= sender['session'] <= 4294967295 and 1 <= sender['initial_checkpoint'] <= 16383,
            'out-of-range sender fields')
    require(sender['client'] == 1 and sender['raw_input_unchanged'], 'legacy BP framing')
    require(sorted(sender['split_report_acks']) == [1, 2], 'missing split acknowledgments')
    rx = result[lang]['repair']
    first, last, repeat = rx['reports']
    require(1 <= first['serial'] <= 16383 and last['serial'] == first['serial']+1, 'serial')
    require(last == repeat and rx['admissions'] == 1 and last['claims'] == [[0, 17000]], 'repair')
    require(rx['receiver_cancel_codes'] == [2, 2], 'missing receiver cancellation retry')
    for key in ('unknown_header', 'unknown_trailer', 'intermediate'):
        require(len(result[lang][key]['reports']) == 1, key)
    for key in ('bad_length', 'auth', 'cookie'):
        require(not result[lang][key]['reports'], key)


class Frame(ct.Structure):
    """Match the C BP_LtpFrame layout for borrowed payloads."""
    _fields_ = [('data', ct.c_void_p), ('size', ct.c_size_t)]


def aggregates(epp):
    """A single report follows two successful admissions in both directions."""
    lib.BP_LtpTransferBundles.argtypes = lib.BP_LtpTransfer.argtypes
    buf = ct.create_string_buffer(BODY)
    parts = (Frame*2)(Frame(ct.addressof(buf), 24), Frame(ct.addressof(buf)+24, 256))
    args = [str(epp), '10', '150', '1', '0']
    child = subprocess.Popen([rust, '0', *args], stdout=subprocess.PIPE, text=True)
    try:
        port = int(child.stdout.readline())
        require(lib.BP_LtpTransferBundles(epp, IP.encode(), port, 123, parts, 2,
                                        ct.byref(opt), GATE(lambda _: 1), None) == 0, 'C aggregate')
    finally:
        child.terminate()
        output = child.communicate(timeout=3)[0]
    require(output.splitlines() == ['accepted']*2, 'Rust admissions')
    rx = (lib.BP_LtpOpenEpp if epp else lib.BP_LtpOpen)(IP.encode(), 0, IP.encode(), 123)
    require(rx and lib.BP_LtpConfigure(rx, ct.byref(opt)) == 0, 'C setup')
    try:
        with subprocess.Popen([rust, str(lib.BP_LtpPort(rx)), *args]) as child:
            accepted = []
            end = time.monotonic()+2
            while child.poll() is None and time.monotonic() < end:
                packet = ct.create_string_buffer(256)
                n = lib.BP_LtpPoll(rx, packet, len(packet))
                require(n >= 0, 'poll failed')
                if n:
                    accepted.append(packet.raw[:n])
                    lib.BP_LtpFinish(rx, 1)
                time.sleep(.001)
            require(child.wait(timeout=2) == 0, 'Rust aggregate')
            require(accepted == [BODY[:24], BODY[24:280]], 'C admissions')
    finally:
        lib.BP_LtpClose(rx)


def exhausted_window():
    """Lose the first cancellation on a single-frame window. ACK its retry."""
    lib.BP_LtpSendWindow.argtypes = [
        ct.c_int, ct.c_char_p, ct.c_uint16, ct.c_uint64, ct.POINTER(Frame),
        ct.c_uint, ct.c_uint, ct.POINTER(ct.c_uint)]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, ThreadPoolExecutor(1) as pool:
        sock.bind((IP, 0))
        sock.settimeout(2)
        data = ct.create_string_buffer(b'ab')
        frame = Frame(ct.addressof(data), 2)
        retries = ct.c_uint()
        job = pool.submit(lib.BP_LtpSendWindow, 0, IP.encode(), sock.getsockname()[1],
                          123, ct.byref(frame), 1, 45, ct.byref(retries))
        wire, remote = sock.recvfrom(1024)
        kind, sid, _ = read(wire)
        require(kind == 3, 'window checkpoint')
        for _ in range(2):
            require(sock.recv(1024) == wire, 'changed window checkpoint')
        for _ in range(2):
            require(sock.recv(1024) == header(12, sid)+b'\x02', 'sender cancellation')
        sock.sendto(header(13, sid), remote)
        require(job.result(timeout=2) != 0 and retries.value == 2, 'window failure')


def negative_aggregate(lang):
    """Reject a truncated second item before admission of a valid prefix."""
    child = rx = None
    try:
        if lang == 'C':
            rx = lib.BP_LtpOpen(IP.encode(), 0, IP.encode(), 123)
            require(rx, 'bind')
            port = lib.BP_LtpPort(rx)
        else:
            child = peer(0)
            port = int(child.stdout.readline())
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind((IP, 0))
            sock.settimeout(1)
            data = b'\x58\x18'+BODY[:24]+b'\x59\x01\x00'+BODY[24:279]
            sock.sendto(header(3, 1)+pack(4, 0, len(data), 7, 0)+data, (IP, port))
            if rx:
                buf = ct.create_string_buffer(1024)
                require(lib.BP_LtpPoll(rx, buf, len(buf)) == 0, 'C partial admission')
            require(sock.recv(1024) == header(14, 1)+b'\x04', 'no invalid envelope cancellation')
            sock.sendto(header(15, 1), (IP, port))
    finally:
        if rx:
            lib.BP_LtpClose(rx)
        if child:
            child.terminate()
            require(not child.communicate(timeout=2)[0], 'Rust partial admission')


exhausted_window()
os.environ['BPNODE_LTP_CLIENT_SERVICE'] = '4'
for lang in ('C', 'Rust'):
    negative_aggregate(lang)
for mode in (0, 1):
    aggregates(mode)
result['service4'] = 'two items per block, both directions, UDP and EPI 1'
print(json.dumps(result, indent=2))
