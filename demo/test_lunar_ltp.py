"""Regression for mixed C/Rust LTP on a delayed, lossy loopback channel.

Use a shared C library compiled with LTP and EPP and the matching Rust
lunar_ltp_peer. Only the datagram delay/impairment model lives in Python.
One maximum-size all-red block per case. No BP custody claim is made.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes as ct
import heapq
from pathlib import Path
import socket
import subprocess
import time

IP = '127.0.0.1'
BODY = bytes(i % 251 for i in range(17000))
GATE = ct.CFUNCTYPE(ct.c_int, ct.c_void_p)


class Options(ct.Structure):
    """Mirror the eight uint32_t fields of BP_LtpOptions."""

    _fields_ = [(name, ct.c_uint32) for name in
                'owlt margin checkpoint report retries segment sessions suspend'.split()]


def library(path):
    """Declare the real native ABI, including pointer widths."""
    lib = ct.CDLL(str(path.resolve()))
    ptr = ct.c_void_p
    lib.BP_LtpOpenEpp.argtypes = lib.BP_LtpOpen.argtypes = [
        ct.c_char_p, ct.c_uint16, ct.c_char_p, ct.c_uint64]
    lib.BP_LtpOpenEpp.restype = lib.BP_LtpOpen.restype = ptr
    lib.BP_LtpConfigure.argtypes = [ptr, ct.POINTER(Options)]
    lib.BP_LtpTransfer.argtypes = [ct.c_int, ct.c_char_p, ct.c_uint16, ct.c_uint64,
                                  ptr, ct.c_size_t, ct.POINTER(Options), GATE, ptr]
    lib.BP_LtpPort.argtypes = [ptr]
    lib.BP_LtpPort.restype = ct.c_uint16
    lib.BP_LtpPoll.argtypes = [ptr, ptr, ct.c_size_t]
    lib.BP_LtpClose.argtypes = [ptr]
    lib.BP_LtpAvailable.argtypes = lib.BP_LtpFinish.argtypes = [ptr, ct.c_int]
    lib.BP_LtpAvailable.restype = lib.BP_LtpFinish.restype = lib.BP_LtpClose.restype = None
    return lib


def require(condition, message):
    """Keep every check enabled under optimized Python."""
    if not condition:
        raise RuntimeError(message)


def decode(packet, epp):
    """Inspect framing and data extent independent of either codec."""
    if epp:
        h = 1 << (packet[0] & 3)
        require(packet[0] >> 2 == 57 and int.from_bytes(packet[h//2:h], 'big') == len(packet),
                'wrong EPI or length')
        packet = packet[h:]
    kind = packet[0]
    if kind not in (0, 1, 3):
        return kind, None, None
    pos, fields = 1, []
    for index in range(5 if not kind else 7):
        value = 0
        while True:
            value = value * 128 + (packet[pos] & 127)
            pos += 1
            if packet[pos - 1] < 128:
                break
        fields.append(value)
        if index == 1:
            require(packet[pos] == 0, 'unexpected extension')
            pos += 1
    start, n = fields[3:5]
    require(0 < n <= 1024 and packet[pos:] == BODY[start:start+n] and len(packet)-pos == n,
            'incorrect segment range')
    return kind, start, n


def run(lib, binary, rust_sender, epp, case, owlt, margin=500, retries=2):
    """Forward opaque datagrams in both directions and audit admissions and retries."""
    gap = (4200 if owlt >= 1000 else 900) if case == 'blackout' else 0
    o = Options(owlt, margin, 0, 0, retries, 1024, 2, 1)
    args = [str(int(epp)), str(owlt), str(margin), str(retries), str(gap)]
    child = rx = None
    buf = ct.create_string_buffer(len(BODY))
    label = f'{"Rust-C" if rust_sender else "C-Rust"} {"EPP" if epp else "UDP"} {case} RTT={2*owlt}ms'
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as link, ThreadPoolExecutor(1) as pool:
        link.bind((IP, 0))
        link.setblocking(False)
        port = link.getsockname()[1]
        try:
            if rust_sender:
                rx = (lib.BP_LtpOpenEpp if epp else lib.BP_LtpOpen)(IP.encode(), 0, IP.encode(), 123)
                require(rx and lib.BP_LtpConfigure(rx, ct.byref(o)) == 0, 'C induct setup')
                dest = (IP, lib.BP_LtpPort(rx))
            else:
                child = subprocess.Popen([binary, '0', *args], stdout=subprocess.PIPE, text=True)
                dest = (IP, int(child.stdout.readline()))
            started = time.monotonic()

            def open_now():
                """Signal a planned outage independently of packet loss."""
                return not 50 <= (time.monotonic()-started)*1000 < 50+gap

            gate = GATE(lambda _: int(open_now()))
            if rust_sender:
                child = subprocess.Popen([binary, str(port), *args], stderr=subprocess.PIPE, text=True)
                sender = pool.submit(child.wait)
            else:
                sender = pool.submit(lib.BP_LtpTransfer, epp, IP.encode(), port, 123,
                                     BODY, len(BODY), ct.byref(o), gate, None)
            pending, data, controls, accepted = [], [], [], 0
            end = None
            while True:
                now = time.monotonic()
                require(now-started < 32, f'{label} timed out')
                if sender.done() and end is None:
                    end = now
                if end and now-end > owlt/1000 + 0.12:
                    break
                if not rust_sender:
                    require(child.poll() is None, 'Rust induct exited')
                try:
                    packet, src = link.recvfrom(20000)
                except BlockingIOError:
                    packet = None
                if packet:
                    kind, offset, size = decode(packet, epp)
                    if src == dest:
                        target = source
                    else:
                        source, target = src, dest
                    drop = False
                    if offset is not None:
                        data.append((kind, offset, size))
                        if case == 'holes' and offset in (2048, 5120):
                            drop = sum(d[1] == offset for d in data) == 1
                        if case == 'checkpoint' and kind == 3:
                            drop = sum(d[0] == 3 for d in data) == 1
                    else:
                        controls.append(kind)
                        if case == 'report' and kind == 8:
                            drop = controls.count(8) == 1
                        if case == 'exhaust' and kind == 13 and controls.count(13) == 1:
                            drop = True
                        if case == 'exhaust' and kind == 8:
                            drop = True
                    if not drop:
                        heapq.heappush(pending, (now+owlt/1000, packet, target))
                while pending and pending[0][0] <= now:
                    _, packet, target = heapq.heappop(pending)
                    if open_now():
                        link.sendto(packet, target)
                if rx:
                    lib.BP_LtpAvailable(rx, int(open_now()))
                    n = lib.BP_LtpPoll(rx, buf, len(buf))
                    require(n >= 0, 'C poll failure')
                    if n:
                        require(n == len(BODY) and buf.raw == BODY, 'C admission mismatch')
                        accepted += 1
                        lib.BP_LtpFinish(rx, 1)
                time.sleep(.0005)
            if not rust_sender:
                child.terminate()
                out = child.communicate(timeout=3)[0]
                accepted = out.splitlines().count('accepted')
            if rust_sender and case == 'exhaust':
                require('TimedOut' in child.stderr.read(), label+' missing explicit timeout')
            require((sender.result() == 0) == (case != 'exhaust'), label+' wrong sender result')
            require(accepted == 1, label+' admission count '+str(accepted))
            require([d[1] for d in data[:17]] == list(range(0, len(BODY), 1024)), label+' initial extents')
            if case == 'holes':
                require(data[17:] == [(0, 2048, 1024), (1, 5120, 1024)], label+' wrong repair')
            elif case == 'exhaust':
                require(controls.count(12) == 2 and controls.count(13) == 2 and len(data) == 18, label+' cancellation')
            elif case == 'blackout':
                require(end-started > (gap + 6*owlt + margin - 100)/1000 and len(data) == 34 and data[17] == data[16],
                        label+f' suspended timer {end-started:.3f}s {len(data)} segments')
            elif case == 'checkpoint':
                require(len(data) == 18 and data[-1] == data[16], label+' checkpoint retry')
            elif case == 'report':
                require(2 <= controls.count(8) and 17 <= len(data) <= 18, label+' report retry')
            else:
                require(len(data) == 17 and controls.count(8) == 1, label+' spurious retry')
            if case != 'exhaust':
                require(9 in controls, label+' missing report ACK')
            print('PASS', label, 'data', len(data), 'reports', controls.count(8),
                  'admissions', accepted, 'sender_ms', round((end-started)*1000), flush=True)
        finally:
            if rx:
                lib.BP_LtpClose(rx)
            if child and child.poll() is None:
                child.kill()
                child.wait()


class NativeDelay:
    """Delay the two LTP directions between native C nodes 1 and 2.

    Node 1 runs at base+100. Its data goes to base+102 and its return
    induct is base+112. Node 2 uses the normal base+2 and base+12.
    A sender uses an ephemeral source port. Route each reply by session.
    """

    def __init__(self, base, delay_ms, epp):
        """Bind both link directions before either core starts."""
        import threading
        self.delay = delay_ms / 1000
        self.epp = epp
        self.stop = threading.Event()
        self.links = {}
        self.dropped = self.repairs = self.forward = self.reverse = 0
        self.pool = ThreadPoolExecutor(1)
        try:
            for port, target in [(base+102, base+2), (base+12, base+112)]:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.links[sock] = (IP, target)
                sock.bind((IP, port))
                sock.setblocking(False)
            self.worker = self.pool.submit(self.pump)
        except BaseException:
            self.close()
            raise

    def pump(self):
        """Drop one non-final forward segment. Delay every other packet including ACKs."""
        from collections import OrderedDict
        pending, peers = [], OrderedDict()
        sequence = 0
        while not self.stop.is_set():
            now = time.monotonic()
            for index, (sock, induct) in enumerate(self.links.items()):
                try:
                    packet, addr = sock.recvfrom(20000)
                except BlockingIOError:
                    continue
                start = (1 << (packet[0] & 3)) if self.epp else 0
                if self.epp:
                    require(packet[0] >> 2 == 57, 'unexpected service on EPI 1 contact')
                kind = packet[start]
                pos = start + 1
                for _ in range(2):
                    while packet[pos] & 128:
                        pos += 1
                    pos += 1
                session = (index, packet[start+1:pos])
                if addr == induct:
                    target = peers[session]
                else:
                    target = induct
                    peers[session] = addr
                    if len(peers) > 256:
                        peers.popitem(last=False)
                    if not index and kind == 0 and not self.dropped:
                        self.dropped += 1
                        continue
                    if not index and kind == 1:
                        self.repairs += 1
                    if kind == 3:
                        if index:
                            self.reverse += 1
                        else:
                            self.forward += 1
                sequence += 1
                heapq.heappush(pending, (now+self.delay, sequence, sock, packet, target))
            while pending and pending[0][0] <= now:
                _, _, sock, packet, target = heapq.heappop(pending)
                sock.sendto(packet, target)
            self.stop.wait(.0005)

    def close(self):
        """Stop only the test-owned worker and release both packet ports."""
        self.stop.set()
        self.pool.shutdown(wait=True)
        for sock in self.links:
            sock.close()
        if hasattr(self, 'worker'):
            self.worker.result()

    def verify(self):
        """Require actual bidirectional data and an observed selective repair."""
        require(self.dropped == 1 and self.repairs and self.forward and self.reverse,
                'native impairment or reverse custody traffic missing')
        print(f'PASS: delayed LTP data forward={self.forward} reverse={self.reverse} '
              f'dropped={self.dropped} repairs={self.repairs}')


def main():
    """Run a short deterministic fault matrix plus optional lunar-delay cases."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library', type=Path)
    parser.add_argument('rust_peer', type=Path)
    parser.add_argument('--lunar', action='store_true')
    args = parser.parse_args()
    lib = library(args.library)
    binary = str(args.rust_peer.resolve())
    for rust in (False, True):
        for epp in (False, True):
            for case in ('holes', 'checkpoint', 'report', 'blackout', 'exhaust'):
                run(lib, binary, rust, epp, case, 100 if case == 'blackout' else 20, 220, 1 if case == 'exhaust' else 2)
        if args.lunar:
            for delay in (1300, 1700):
                run(lib, binary, rust, True, 'clean', delay)
            run(lib, binary, rust, True, 'holes', 1300)
            run(lib, binary, rust, True, 'blackout', 1300)


if __name__ == '__main__':
    main()
