"""Alternate one and two streams on the same GPU binary, then verify the pairs."""
import argparse
import csv
import hashlib
from pathlib import Path
from statistics import median
import subprocess
import sys

from report_segment_sweep import check_row, require


def order():
    """Balance position within eight pairs of 32 MiB live transfers."""
    for trial in range(1, 9):
        for streams in ((1, 2) if trial % 2 else (2, 1)):
            yield trial, streams


def run(build, port):
    """Run serially with fresh keys and distinct private custody stores."""
    path = build / "stream-pairs.csv"
    require(not path.exists() and (build / "gpu/streams.enabled").is_file(),
            "use a streams build without prior pairs")
    for i, (trial, streams) in enumerate(order(), 1):
        cmd = [sys.executable, Path(__file__).with_name("compare_secure.py"),
               build, "gpu", "live", path, "--trial", str(trial), "--port", str(port + i*10),
               "--segment-kib", "1024", "--segments", "32", "--batch-size", "1"]
        if streams == 1:
            cmd.append("--single-stream")
        subprocess.run(cmd, check=True)
    return path


def report(path):
    """Check actual launches, workload and timing before summarizing."""
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(len(rows) == len(list(order())), "incomplete pairs")
    digest = hashlib.sha256(hashlib.shake_256(b"five-node-large-v1").digest(32 << 20)).hexdigest()
    results = {1: [], 2: []}
    for row, (trial, streams) in zip(rows, order()):
        require((row["arm"], row["mode"], int(row["trial"]), int(row["segment_bytes"]),
                 int(row["batch_size"]), row["sha256"]) == ("gpu", "live", trial, 1048576, 1, digest),
                "unexpected paired workload")
        measured = check_row(row, False, single=streams == 1)
        require(int(row["streams"]) == streams and
                measured["splits_tx"] == measured["splits_rx"] == (streams-1)*32,
                "unexpected stream usage")
        results[streams].append(measured)
    print("| Streams | MiB/s | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Wins |")
    print("|" + " ---: |"*9)
    for streams, runs in results.items():
        rates = [r["kib_s"]/1024 for r in runs]
        wins = sum(a["kib_s"] > b["kib_s"] for a, b in zip(runs, results[3-streams]))
        metrics = [median(r[k] for r in runs) for k in
                   ("first_ms", "seconds", "drain_s", "cpu_pct", "cpu_s_mib")]
        print(f"| {streams} | {median(rates):.3f} | {min(rates):.3f}–{max(rates):.3f} | "
              f"{metrics[0]:.1f} | {metrics[1]:.3f} | {metrics[2]:.3f} | "
              f"{metrics[3]:.1f} | {metrics[4]:.4f} | {wins}/8 |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--build", type=Path)
    source.add_argument("--csv", type=Path)
    parser.add_argument("--port", type=int, default=27800)
    args = parser.parse_args()
    report(args.csv if args.csv else run(args.build.resolve(), args.port))
