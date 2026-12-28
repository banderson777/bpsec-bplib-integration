# SPDX-License-Identifier: Apache-2.0
"""Private BPv7 transit harness for an optional third-party forwarding node."""

from contextlib import ExitStack
import os
from pathlib import Path
import socket
import subprocess
import sys
from types import SimpleNamespace


def transit(stack, folder, name):
    """Start one real implementation in a dedicated network and IPC namespace."""
    import cbor2
    from compare_relays import ion_node, hdtn_node
    from expanded_relays import external

    base = 23100
    addr = lambda n: ("127.0.0.1",base+n)
    if name=="ud3tn":
        listener=stack.enter_context(socket.create_server(addr(100)))
        listener.settimeout(8)
        external(stack,folder,name,17,base,"mtcp","ud3tn")
        sender=stack.enter_context(socket.create_connection(addr(34),timeout=5))
        sender.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        receiver=stack.enter_context(listener.accept()[0])
        receiver.settimeout(5)
        def mtcp(data):
            """Send one encapsulated protected record over MTCP."""
            sender.sendall(cbor2.dumps(data))
            def take(n):
                """Read an exact byte count, including short CBOR strings."""
                buf = bytearray()
                while len(buf) < n:
                    more = receiver.recv(n-len(buf))
                    if not more:
                        raise EOFError("Short MTCP response")
                    buf.extend(more)
                return bytes(buf)
            prefix = take(1)[0]
            if prefix not in (0x58, 0x59, 0x5a):
                raise ValueError("Expected an MTCP byte string")
            size = int.from_bytes(take(1 << (prefix-0x58)), "big")
            if not 24 <= size <= 16384:
                raise ValueError("Invalid MTCP length")
            return take(size)
        return mtcp
    udp=stack.enter_context(socket.socket(socket.AF_INET,socket.SOCK_DGRAM))
    udp.bind(addr(100))
    udp.settimeout(5)
    if name=="hdtn":
        args=SimpleNamespace(hdtn_root=Path(os.environ["HDTN_ROOT"]),uncapped=True)
        hdtn_node(args,stack,folder,17,"udp","udp",base)
    elif name=="ion":
        args=SimpleNamespace(ion_root=Path(os.environ["ION_ROOT"]),ion_libs=os.environ["ION_LIBS"],uncapped=True,
                             c_peer=folder/"unused")
        stack.enter_context(ion_node(args,folder,17,"udp","udp",base))
    else:
        raise ValueError("Unsupported transit router")
    def forward(data):
        """Send one encapsulated protected record over UDP."""
        udp.sendto(data,addr(34))
        return udp.recv(65535)
    return forward


def main():
    """Require an actual routed payload before passing it back to the custodian."""
    import cbor2
    from crew.downlink import bundle
    # ION starts detached processes. PID 1 must reap them so bpadmin can
    # distinguish a stopped daemon from a zombie during normal shutdown.
    if os.getpid() == 1:
        child = os.fork()
        if child:
            while True:
                pid, status = os.wait()
                if pid == child:
                    sys.exit(0 if status == 0 else 1)
    subprocess.run(["ip","link","set","lo","up"],check=True)
    with socket.socket(fileno=int(sys.argv[2])) as local, ExitStack() as stack:
        forward=transit(stack,Path.cwd(),sys.argv[1])
        local.sendall(b"ready")
        number=0
        while wire:=local.recv(16384):
            number+=1
            envelope=bundle(1,number,"telemetry",wire)
            sent=cbor2.loads(envelope)
            blocks=cbor2.loads(forward(envelope))
            payload,=[b for b in blocks[1:] if b[0]==1]
            if blocks[0]!=sent[0] or payload!=sent[1]:
                raise RuntimeError("Transit router changed protected record")
            local.sendall(payload[4])


if __name__=="__main__":
    main()
