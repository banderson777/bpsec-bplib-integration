# SPDX-License-Identifier: Apache-2.0
"""Exercise live session windows against independent loopback reports."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time

from orbit_evidence import queue_stats
from relay_metrics import private_network
from test_forward_queue import HOST
from test_ion import require
from test_mixed_cla import launch


def take(data):
    """Split an SDNV without changing its encoded bytes."""
    for n, byte in enumerate(data[:10], 1):
        if byte < 128:
            return data[:n], data[n:]
    raise AssertionError('truncated field')


def decode(packet, frame):
    """Check the full one-segment all-red layout before generating feedback."""
    require(packet[:2] == b'\x03\x13', 'wrong engine or segment')
    session, tail = take(packet[2:])
    require(tail[:4] == bytes([0, 1, 0, len(frame)]), 'profile')
    cp, tail = take(tail[4:])
    require(tail == b'\0'+frame, 'changed block')
    return b'\x13'+session+b'\0', cp


def challenge(peer, cancel):
    """Force concurrent sessions, duplicate reports and a missing oldest report."""
    base = 20600
    frames = [bytes([i])*32 for i in range(5)]
    env = dict(os.environ, BPLTP_FORWARD_SLOTS='5', BPLTP_TX_SESSIONS='4')
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        path = Path(tmp)/'19'
        path.mkdir()
        sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        sock.bind((HOST, base+40))
        sock.settimeout(3)
        proc = launch(stack, path, [peer, '19', 'udp', 'ltp', str(base), '5', 'timed'],
                      [b'ready\n'], env)
        for frame in frames:
            sock.sendto(frame, (HOST, base+38))
        first, address = sock.recvfrom(1024)
        key, cp = decode(first, frames[0])
        deadline = time.monotonic()+.8
        while not (path/'wire-4').exists() and time.monotonic() < deadline:
            time.sleep(.001)

        def acknowledge(addr, tag, checkpoint):
            """Require the correct ACK before credit can be returned."""
            sock.sendto(b'\x08'+tag+b'\x01'+checkpoint+b'\x20\x00\x01\x00\x20', addr)
            require(sock.recvfrom(1024) == (b'\x09'+tag+b'\x01', addr), 'wrong ACK')

        acknowledge(address, key, cp)
        start = time.monotonic()
        packets = [sock.recvfrom(1024) for _ in range(4)]
        require(len({addr for _, addr in packets}) == 1, 'multiple sockets')
        address = packets[0][1]
        fields = [decode(p, f) for (p, _), f in zip(packets, frames[1:])]
        require(len({k for k, _ in fields}) == 4, 'session collision')
        tag, checkpoint = fields[0]
        if cancel:
            sock.sendto(b'\x0e'+tag+b'\x02', address)
            require(sock.recv(1024) == b'\x0f'+tag, 'missing cancellation ACK')
            require(proc.wait(timeout=3) != 0, 'cancellation accepted as delivery')
            return
        for index in (3, 2, 2, 1):
            acknowledge(address, *fields[index])
        # Neither a mismatched checkpoint nor an incomplete claim releases the first.
        sock.sendto(b'\x08'+tag+b'\x01\x00\x20\x00\x01\x00\x20', address)
        sock.sendto(b'\x08'+tag+b'\x01'+checkpoint+b'\x20\x00\x01\x00\x1f', address)
        require(sock.recvfrom(1024) == packets[0] and .95 <= time.monotonic()-start < 2,
                'wrong checkpoint or deadline')
        acknowledge(address, tag, checkpoint)
        require(proc.wait(timeout=3) == 0, 'window exit')
        q = queue_stats(path/'console.log', 5, 5, 4)
        require(q['windows'] == [1, 4] and q['repeats'] == [0, 1], 'wrong retry accounting')


def split_port(peer):
    """Check both data and retry destinations when ION uses a distinct report socket."""
    base = 20400
    frame = bytes(range(32))
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        path = Path(tmp)/'19'
        path.mkdir()
        data, reports = [stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
                         for _ in range(2)]
        data.bind((HOST, base+40))
        data.settimeout(3)
        reports.bind((HOST, base+41))
        env = dict(os.environ, LAB_ION_REPORT_PORT=str(base+41), BPLTP_TX_SESSIONS='1')
        proc = launch(stack, path, [peer, '19', 'udp', 'ltp', str(base), '1', 'timed'],
                      [b'ready\n'], env)
        data.sendto(frame, (HOST, base+38))
        packet, addr = data.recvfrom(1024)
        tag, cp = decode(packet, frame)
        require(addr == (HOST, base+39), 'wrong return socket')
        require(data.recvfrom(1024) == (packet, addr), 'misdirected retry')
        reports.sendto(b'\x08'+tag+b'\x01'+cp+b'\x20\x00\x01\x00\x20', addr)
        require(data.recvfrom(1024) == (b'\x09'+tag+b'\x01', addr), 'misdirected ACK')
        require(proc.wait(timeout=3) == 0, 'split port exit')


def main():
    """Run both implementations and reject unsafe limits before readiness."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('c-peer', 'rust-peer'):
        parser.add_argument('--'+name, type=lambda v: Path(v).resolve(), required=True)
    parser.add_argument('--split-port', action='store_true', help='require the ION lab adapter')
    args = parser.parse_args()
    private_network()
    if args.split_port:
        split_port(args.rust_peer)
    for peer in (args.c_peer, args.rust_peer):
        for slots, width in [(16, '0'), (16, '17'), (2, '3'), (0, '2'), (4, '4x')]:
            proc = subprocess.run([peer, '19', 'udp', 'ltp', '20100', '1', 'timed'],
                                  env=dict(os.environ, BPLTP_FORWARD_SLOTS=str(slots),
                                           BPLTP_TX_SESSIONS=width), capture_output=True, timeout=3)
            require(proc.returncode and b'ready' not in proc.stdout, 'invalid session limit')
        challenge(peer, False)
        challenge(peer, True)
        print(peer.name, 'passed report routing, deadlines, cancellation and limits')


if __name__ == '__main__':
    main()
