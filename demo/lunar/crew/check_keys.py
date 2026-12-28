# SPDX-License-Identifier: Apache-2.0
"""Check C decapsulation and key separation on a completed private crew run."""

import ctypes as ct
import os
import sys
from pathlib import Path


def main():
    """Never persist or print the derived keys."""
    lib = ct.CDLL(str(Path(sys.argv[1]).resolve()))
    runtime = Path(sys.argv[2]).resolve()
    peer = ct.c_uint.in_dll(lib, "BPNode_Receiver")
    package = lib.BPNode_Package
    package.argtypes = [ct.c_int, ct.c_char_p, ct.c_char_p, ct.c_void_p]
    os.chdir(runtime / "node11")
    for node, source in [(1, 10), (12, 11), (13, 12)]:
        saved = (runtime / f"node{node}/pq.source").read_bytes()
        packet = saved[:4485]
        session = Path(f"suit{source}/session").read_bytes()
        keys = ct.create_string_buffer(96)
        peer.value = source
        if package(0, session, packet, keys) or keys.raw != saved[4485:]:
            raise ValueError("incorrect traffic keys")
        for other in (10, 11, 12, 13):
            if other != source:
                peer.value = other
                if not package(0, session, packet, keys) or any(keys.raw):
                    raise ValueError("wrong recipient accepted or keys retained")
        peer.value = source
        for at in (4, 6, 8, 24, 56, 88, 1176, 4484):
            modified = bytearray(packet)
            modified[at] ^= 1
            if not package(0, session, bytes(modified), keys) or any(keys.raw):
                raise ValueError("modified package accepted or keys retained")
    print("C PASS 3 matching key pairs and 33 rejections")


if __name__ == "__main__":
    main()
