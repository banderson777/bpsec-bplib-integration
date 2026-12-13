"""Check BPK1 agreement and rejection in both directions with ephemeral lab keys."""

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def check(sender, receiver, root):
    """Compare the complete traffic secret digest and exercise each wire field."""
    sent = subprocess.run([sender, "send"], cwd=root, capture_output=True, check=True)
    packet = sent.stdout
    if len(packet) != 4485 or not re.fullmatch(rb"[a-f0-9]{64}\n", sent.stderr):
        raise ValueError("unexpected sender output")
    opened = subprocess.run(
        [receiver], cwd=root, input=packet, capture_output=True, check=True
    )
    if opened.stderr != sent.stderr:
        raise ValueError("traffic key mismatch")

    cases = {"short": packet[:-1], "long": packet + b"!"}
    for offset in (0, 4, 8, 24, 56, 88, 1175, 1176, 4484):
        changed = bytearray(packet)
        changed[offset] ^= 1
        cases[offset] = changed
    for label, data in cases.items():
        result = subprocess.run([receiver], cwd=root, input=data, capture_output=True)
        if result.returncode != 1:
            raise ValueError(
                f"{receiver.name} failed rejection case {label} ({result.returncode})"
            )
    print(f"{sender.name} -> {receiver.name} PASS matched keys, 11 negative cases")


def main():
    """Provision temporary endpoint inputs and run both implementation pairings."""
    if len(sys.argv) != 3:
        sys.exit("usage: check_pq_interop.py C_PROBE RUST_PROBE")
    c, rust = (Path(arg).resolve(strict=True) for arg in sys.argv[1:])
    if c.samefile(rust):
        sys.exit("supply two different probes")
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as root:
        for algorithm, stem in (("ML-KEM-768", "kem"), ("ML-DSA-65", "sign")):
            subprocess.run(
                ["openssl", "genpkey", "-algorithm", algorithm, "-out", stem + ".pem"],
                cwd=root,
                check=True,
            )
            subprocess.run(
                [
                    "openssl",
                    "pkey",
                    "-in",
                    stem + ".pem",
                    "-pubout",
                    "-out",
                    stem + ".pub",
                ],
                cwd=root,
                check=True,
            )
        (Path(root) / "session").write_bytes(os.urandom(16))
        check(c, rust, root)
        check(rust, c, root)


if __name__ == "__main__":
    main()
