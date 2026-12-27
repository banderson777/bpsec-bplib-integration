# SPDX-License-Identifier: Apache-2.0
"""Live bounded relay checks. Use the same port-bound binaries as the mixed route."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import socket
import subprocess
import tempfile

from orbit_evidence import queue_stats
from relay_metrics import private_network
from test_ion import require
from test_mixed_cla import launch

HOST = '127.0.0.1'


def check(peer, other, slots, mode, count, outage=False):
    """Drive real LTP, including wraparound and a worker failing with a full queue."""
    base = 20100
    env = dict(os.environ, BPLTP_FORWARD_SLOTS=str(slots))
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        tx, rx = Path(tmp)/'19', Path(tmp)/'20'
        tx.mkdir()
        rx.mkdir()
        sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        sock.settimeout(8)
        sock.bind((HOST, base+(40 if outage else 42)))
        if not outage:
            sink = launch(stack, rx, [other, '20', mode, 'udp', str(base), str(count), 'timed'],
                          [b'ready\n'], env)
        relay = launch(stack, tx, [peer, '19', 'udp', mode, str(base), str(count), 'timed'],
                       [b'ready\n'], env)
        frames = [i.to_bytes(4, 'big')+bytes([i])*80 for i in range(count)]
        for frame in frames:
            sock.sendto(frame, (HOST, base+38))
        if outage:
            # Keep the destination port bound so the sender has to time out.
            require(sock.recv(65535), 'missing LTP checkpoint')
            require(relay.wait(timeout=9) != 0, 'silent send failure')
            require(len(list(tx.glob('wire-*'))) == slots, 'read past bound or lost credit')
            require(b'queue ' not in (tx/'console.log').read_bytes(), 'false completion')
            return
        require([sock.recv(65535) for _ in frames] == frames, 'data reordered or lost')
        require(relay.wait(timeout=5) == sink.wait(timeout=5) == 0, 'unclean exit')
        if slots:
            row = queue_stats(tx/'console.log', slots, count)
            require(1 <= row['peak'] <= slots, 'occupancy')
        else:
            require(b'forward ' not in (tx/'console.log').read_bytes(), 'serial mode')


def invalid(peer):
    """Reject empty, signed, trailing and out-of-range settings before readiness."""
    for value in ('', '-1', '65', '2x', ' 2', '99999999999999999999999999999'):
        result = subprocess.run([peer, '19', 'udp', 'ltp', '20100', '1', 'timed'],
                                env=dict(os.environ, BPLTP_FORWARD_SLOTS=value),
                                capture_output=True, timeout=3)
        require(result.returncode != 0 and b'ready' not in result.stdout, 'invalid capacity')


def main():
    """Use a fresh loopback namespace and test both language directions."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('c-peer', 'rust-peer'):
        parser.add_argument('--'+flag, required=True, type=lambda p: Path(p).resolve())
    args = parser.parse_args()
    private_network()
    for peer, other in [(args.c_peer, args.rust_peer), (args.rust_peer, args.c_peer)]:
        invalid(peer)
        for slots, mode in [(0, 'ltp'), (1, 'ltp'), (2, 'ltpepp'), (64, 'ltp')]:
            check(peer, other, slots, mode, 80)
        check(peer, other, 2, 'ltp', 5, outage=True)
        print(peer.name, 'passed FIFO, saturation, worker failure and invalid settings')


if __name__ == '__main__':
    main()
