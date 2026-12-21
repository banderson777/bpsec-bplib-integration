"""Carry checksummed BPv7 application payloads inside the encrypted five-node mission."""
import argparse
import csv
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import tempfile
import time

from compare_secure import require, trial

MIB = 1 << 20
BATCH = 4 * MIB


def read_frames(stream, count, size):
    """Collect bounded length-prefixed BPv7 wires from the local producer."""
    frames = bytearray()
    for _ in range(count):
        header = stream.read(4)
        length = int.from_bytes(header, "big")
        require(len(header) == 4 and size < length <= size + 256, "bad application bundle size")
        body = stream.read(length)
        require(len(body) == length, "incomplete application bundle")
        frames.extend(header)
        frames.extend(body)
    return bytes(frames)


def codec(binary, directory, gpu, inputs=None, *, size=MIB, count=8):
    """Time a warmed application codec, including its local STCP interface."""
    width = BATCH // size
    sending = inputs is None
    with socket.create_server(("127.0.0.1", 0)) as listener:
        local = socket.create_connection(listener.getsockname(), timeout=60)
        remote, _ = listener.accept()
    with local, remote, local.makefile("rb") as stream:
        fd = remote.fileno()
        args = [1, size, count, -1, fd, 0] if sending else [5, size, count, fd, -1, 0]
        proc = subprocess.Popen([binary, *map(str, args)], cwd=directory,
                                pass_fds=[fd], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        remote.close()
        try:
            if sending:
                warm = read_frames(stream, width, size)
            else:
                warm, measured = inputs
                local.sendall(warm)
            require(select.select([proc.stdout], [], [], 60)[0] and proc.stdout.readline() == b"READY\n",
                    "codec warmup failed")
            proc.stdin.write(b"\n")
            proc.stdin.flush()
            start = time.monotonic_ns()
            if sending:
                measured = read_frames(stream, count, size)
                end = time.monotonic_ns()
            else:
                local.sendall(measured)
            lines = proc.communicate(timeout=60)[0].splitlines()
            require(proc.returncode == 0 and len(lines) == count + 1, "codec failed")
            cpu, _, _, launches = map(int, lines[0].split())
            expected = count // width if sending else count
            require(launches == (expected if gpu else 0), "incorrect application CUDA count")
            if sending:
                start = int(lines[1])
            else:
                end = int(lines[-1])
            return warm, measured, (end-start)/1e6, cpu/1e6, launches
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()


def main():
    """Feed the application wires to the mission, then check the actual reassembled output."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("codecs", type=Path)
    parser.add_argument("arm", choices=("c", "cpu", "gpu"))
    parser.add_argument("mode", choices=("live", "gap"))
    parser.add_argument("csv", type=Path)
    parser.add_argument("--trial", type=int, default=1)
    parser.add_argument("--port", type=int, default=29500)
    parser.add_argument("--scalar-control", action="store_true",
                        help="retain the same STCP window but run one CUDA launch per target")
    parser.add_argument("--segment-kib", choices=(4, 16, 64, 256, 1024), type=int, default=4)
    parser.add_argument("--batch-size", choices=(1, 2, 4, 8, 16), type=int, default=16)
    parser.add_argument("--payload-mib", type=int, choices=(1, 2, 4), default=1)
    parser.add_argument("--total-mib", type=int, choices=(8, 32), default=8)
    parser.add_argument("--audit-temporary", type=Path, metavar="RUST_REPO",
                        help="verify Rust archives before recording results and release temporary trial storage")
    args = parser.parse_args()
    require(__debug__ and 1024 <= args.port <= 65530, "enable assertions and choose a valid port")
    require(not any(k.startswith("BPNODE_") for k in os.environ), "use a clean benchmark shell")
    os.umask(0o077)
    args.build = args.build.resolve()
    if args.audit_temporary:
        with tempfile.TemporaryDirectory(prefix="nested-", dir=args.build) as directory:
            measure(args, Path(directory))
    else:
        measure(args, Path(tempfile.mkdtemp(prefix="nested-", dir=args.build)))


def measure(args, root):
    """Record a trial only after verifying the complete application and requested archive audit."""
    size = args.payload_mib * MIB
    count = args.total_mib // args.payload_mib
    print(root, flush=True)
    binary = args.codecs.resolve() / args.arm
    gpu = args.arm == "gpu"
    warm, data, tx, tx_cpu, tx_count = codec(binary, root, gpu, size=size, count=count)
    # Only the last mission segment is padded.
    padded = data + bytes(-len(data) % (args.segment_kib*1024))
    row = trial(args, root, padded)
    folder = root / "native/runtime/node5/output"
    actual = b"".join(p.read_bytes() for p in sorted(folder.glob("ground-*.ts")))
    require(actual == padded, "reassembled stream mismatch")
    _, _, rx, rx_cpu, rx_count = codec(binary, root, gpu, (warm, actual[:len(data)]),
                                      size=size, count=count)
    total = row["seconds"] + (tx + rx)/1000
    row.update(wire_bytes=len(data), app_tx_ms=tx, app_rx_ms=rx, app_tx_cpu_ms=tx_cpu,
               app_rx_cpu_ms=rx_cpu, cuda_tx=tx_count, cuda_rx=rx_count,
               serial_s=round(total, 6), serial_kib_s=round(args.total_mib*1024/total, 6))
    if args.total_mib != 8 or args.payload_mib != 1 or args.audit_temporary:
        row.update(payload_mib=args.payload_mib, bundles=count)
    if args.audit_temporary:
        audited = 0
        if args.arm != "c":
            from audit_secure_gcm import audit
            sys.path.insert(0, str(args.audit_temporary.resolve() / "examples"))
            import combined_reference_peer as peer
            audited = audit(root, peer)
            require(audited == row["archived_frames"], "archive audit count")
        row.update(audited=audited)
    with args.csv.open("a+", newline="") as output:
        output.seek(0)
        require(next(csv.reader(output), list(row)) == list(row), "incompatible CSV header")
        output.seek(0, os.SEEK_END)
        writer = csv.DictWriter(output, fieldnames=row, lineterminator="\n")
        if output.tell() == 0:
            writer.writeheader()
        writer.writerow(row)
    print(row, flush=True)


if __name__ == "__main__":
    main()
