#!/usr/bin/env python3
"""Compare five independent BPv7 workers over four STCP loopback links on Linux."""
import argparse
from contextlib import ExitStack
import csv
import hashlib
import itertools
import math
from pathlib import Path
import select
import socket
import statistics
import subprocess
import tempfile

MIB = 1 << 20
BATCH = 4 * MIB
ARMS = ("c", "cpu", "gpu")


def links(stack):
    """Create connected TCP pairs, retaining only the descriptors for each node."""
    ends = [-1]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        for _ in range(4):
            sender = stack.enter_context(socket.create_connection(listener.getsockname()))
            receiver = stack.enter_context(listener.accept()[0])
            sender.setblocking(True)
            receiver.setblocking(True)
            ends.extend([sender.fileno(), receiver.fileno()])
    return ends + [-1]


def transfer(binary, size, count, paused):
    """Warm up all five workers and release downstream nodes before the source."""
    workers = []
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        try:
            with ExitStack() as stack:
                fds = links(stack)
                for i in range(5):
                    pair = fds[2*i:2*i+2]
                    args = [i+1, size, count, *pair, int(paused)]
                    workers.append(subprocess.Popen(
                        [binary, *map(str, args)], pass_fds=[fd for fd in pair if fd >= 0],
                        cwd=tmp, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True))
            for worker in workers:
                if not select.select([worker.stdout], [], [], 60)[0] or worker.stdout.readline() != "READY\n":
                    raise RuntimeError(f"warmup failed for {worker.args}")
            digest = hashlib.sha256((Path(tmp) / "sample").read_bytes()).hexdigest()
            for worker in reversed(workers):
                worker.stdin.write("\n")
                worker.stdin.flush()
            rows = []
            for worker in workers:
                lines = worker.communicate(timeout=120)[0].splitlines()
                if worker.returncode or len(lines) != count + 1:
                    raise RuntimeError(f"incomplete transfer at {worker.args}")
                rows.append((list(map(int, lines[0].split())), list(map(int, lines[1:]))))
            return digest, rows
        finally:
            for worker in workers:
                if worker.poll() is None:
                    worker.kill()
                worker.wait()


def metrics(rows, size, count, paused, gpu):
    """Reject incomplete, out-of-order or fallback runs and compute trial metrics."""
    stats, stamps = zip(*rows)
    cpu, encode, reopen, launches = zip(*stats)
    group = max(1, MIB // size)
    expected = (count * size // BATCH,) + (count // group,) * 4 if gpu else (0,) * 5
    if launches != expected:
        raise ValueError(f"unexpected per-node CUDA counts {launches}, expected {expected}")
    if not all(x > 0 for x in cpu) or encode[0] <= 0 or any(encode[1:]):
        raise ValueError("invalid CPU or encoder timing")
    if tuple(t > 0 for t in reopen) != (False, False, paused, False, False):
        raise ValueError("missing or unexpected egress pause")
    if any(sorted(ts) != ts for ts in stamps) or any(sorted(ts) != list(ts) for ts in zip(*stamps)):
        raise ValueError("nonmonotone timestamps")
    src, sink = stamps[0], stamps[-1]
    seconds = (sink[-1] - src[0]) / 1e9
    latency = [(b-a)/1e6 for a, b in zip(src, sink)]
    mib = count * size / MIB
    result = dict(seconds=seconds, mib_s=mib/seconds, first_ms=latency[0],
                  p50_ms=statistics.median(latency),
                  p95_ms=sorted(latency)[math.ceil(.95*count)-1], max_ms=max(latency),
                  cpu_pct=sum(cpu)/1e7/seconds, cpu_s_gib=sum(cpu)/1e9*1024/mib,
                  encode_ms=encode[0]/1e6, cuda_batches=launches[0],
                  resume_ms=(sink[count//2]-reopen[2])/1e6 if paused else "",
                  drain_ms=(sink[-1]-reopen[2])/1e6 if paused else "")
    for i, checks in enumerate(launches[1:], 2):
        result[f"cuda_rx{i}"] = checks
    for i, t in enumerate(cpu, 1):
        result[f"cpu{i}_ms"] = t/1e6
    return {k: round(v, 6) if isinstance(v, float) else v for k, v in result.items()}


def main():
    """Cycle through all six orders, keeping a CSV row per accepted transfer."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bindir", type=Path, help="directory with c, cpu and gpu workers")
    parser.add_argument("output", type=Path)
    parser.add_argument("--mib", type=int, choices=range(8, 1025, 8), default=128, metavar="N")
    parser.add_argument("--smoke", action="store_true", help="one order, 8 MiB per transfer")
    args = parser.parse_args()
    writer = None
    samples = {}
    orders = list(itertools.permutations(ARMS))
    with args.output.open("x", newline="") as output:
        for trial, order in enumerate(orders[:1] if args.smoke else orders, 1):
            for kib in (64, 1024, 4096):
                size = kib * 1024
                count = (8 if args.smoke else args.mib) * MIB // size
                for paused in (False, True):
                    for pos, arm in enumerate(order, 1):
                        digest, rows = transfer(args.bindir.resolve()/arm, size, count, paused)
                        if digest != samples.setdefault(size, digest):
                            raise ValueError(f"different wire sample at {kib} KiB for {arm}")
                        row = dict(trial=trial, position=pos, kib=kib, bundles=count,
                                   profile="hold" if paused else "live", arm=arm,
                                   **metrics(rows, size, count, paused, arm == "gpu"),
                                   sample_sha256=digest)
                        if writer is None:
                            writer = csv.DictWriter(output, fieldnames=row, lineterminator="\n")
                            writer.writeheader()
                        writer.writerow(row)
                        output.flush()
                        print(trial, kib, row["profile"], arm, row["mib_s"], flush=True)


if __name__ == "__main__":
    main()
