# SPDX-License-Identifier: Apache-2.0
"""Check both native selectors and the actual IPv4 markings on mixed peers."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import socket
import subprocess
import tempfile

from orbital_links import Lane, RATE, policies, traffic
from relay_metrics import private_network
from test_ion import require
from test_ltp_windows import HOST, decode
from test_mixed_cla import launch


def selection(native):
    """Exercise every mask, starvation guards and serialized service without wall time."""
    for mask in range(8):
        for high in range(10):
            for controls in range(6):
                values = [fn(mask, high, controls) for fn in native.values()]
                require(values[0] == values[1], 'native disagreement')
                k = values[0]
                require((not mask and k == 3) or mask & (1 << k), 'idle or empty FIFO')
                if high >= 8 and mask & 1:
                    require(k == 0, 'data starved')
                elif controls >= 4 and mask & 2:
                    require(k == 1, 'custody starved')
                elif mask:
                    require(k == mask.bit_length()-1, 'priority inversion')
    for choose in [None, *native.values()]:
        lane = Lane(19, 20, 'test', choose)
        for i, kind in enumerate([0, 0, 1, 2, 1, 2]):
            lane.enqueue(kind, (1., i, 0, None, None, b'x'*100, 0))
            if not i:
                first = lane.dispatch()
        order = [lane.dispatch()[1] for _ in range(5)]
        require(first[1] == 0 and order == ([3, 5, 2, 4, 1] if choose else [1, 2, 3, 4, 5]),
                'nonpreemption or class FIFO')
        require(abs(lane.free-(1+6*128*8/RATE)) < 1e-9, 'serialization budget')
    for data, back, tos in [(b'\x03', False, 160), (b'\x03', True, 0), (b'\x08', False, 128)]:
        try:
            traffic(data, back, [(socket.IPPROTO_IP, socket.IP_TOS, bytes([tos]))])
        except RuntimeError:
            continue
        raise AssertionError('accepted an incorrect traffic class')


def live(peer, wrapped, reverse, enabled):
    """Observe original RED and ACK datagrams without rewriting the protected payload."""
    base = 21600
    env = dict(os.environ, BPLTP_PRIORITY=str(enabled), BPLTP_FORWARD_SLOTS='4',
               BPLTP_TX_SESSIONS='1')
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        sock.bind((HOST, base+(36 if reverse else 40)))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_RECVTOS, 1)
        sock.settimeout(3)

        def read(expected):
            """Check a received TOS field and optional EPI 1 wrapper."""
            data, meta, flags, address = sock.recvmsg(1024, 128)
            require(not flags and len(meta) == 1 and meta[0][:2] == (socket.IPPROTO_IP, socket.IP_TOS)
                    and meta[0][2][0] >> 2 == expected*enabled, 'TOS')
            if wrapped:
                require(data[:2] == bytes([0xe5, len(data)]), 'EPI 1')
                data = data[2:]
            return data, address

        command = [peer, '19', 'udp', 'ltpepp' if wrapped else 'ltp', str(base), '1',
                   'reverse' if reverse else 'timed']
        proc = launch(stack, Path(tmp), command, [b'ready\n'], env)
        frame = b'x'*32
        sock.sendto(frame, (HOST, base+38))
        data, addr = read(32 if reverse else 0)
        key, cp = decode(data, frame)
        report = b'\x08'+key+b'\x01'+cp+b'\x20\x00\x01\x00\x20'
        if wrapped:
            report = bytes([0xe5, len(report)+2])+report
        sock.sendto(report, addr)
        require(read(40) == (b'\x09'+key+b'\x01', addr), 'report ACK')
        require(proc.wait(timeout=3) == 0, 'exit')


def main():
    """Run native conformance checks followed by isolated network tests."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('c-peer', 'rust-peer', 'priority-libs'):
        parser.add_argument('--'+flag, type=lambda v: Path(v).resolve(), required=True)
    args = parser.parse_args()
    selection(policies(args.priority_libs))
    private_network()
    for peer in [args.c_peer, args.rust_peer]:
        proc = subprocess.run([peer, '19', 'udp', 'ltp', '21600', '1', 'timed'],
                              env=dict(os.environ, BPLTP_PRIORITY='2'), timeout=3, capture_output=True)
        require(proc.returncode and b'ready' not in proc.stdout, 'invalid policy')
        for i in range(8):
            live(peer, bool(i & 1), bool(i & 2), i >> 2)
    print('432 selector states, queue order, mask errors and 16 native marking trials passed')


if __name__ == '__main__':
    main()
