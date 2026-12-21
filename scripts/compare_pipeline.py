"""Measure paired final-hop and four-hop Rust GPU windows with identical binaries."""
import argparse
import csv
import hashlib
from pathlib import Path
from statistics import median
import subprocess
import sys

from report_segment_sweep import check_row, require


def plan():
    """Alternate the order within four rounds at each of the three profile sizes."""
    for size, cap in ((16, 16), (256, 4), (1024, 1)):
        for trial in range(1, 5):
            for hops in ((1, 4) if trial % 2 else (4, 1)):
                yield size, cap, trial, hops


def run(build, port):
    """Give each 32 MiB transfer fresh private state and its own port range."""
    path = build / "pipeline-pairs.csv"
    require(not path.exists() and (build / "gpu/pipeline.enabled").is_file(),
            "use a pipeline build without prior pairs")
    for index, (size, cap, trial, hops) in enumerate(plan(), 1):
        cmd = [sys.executable, Path(__file__).with_name("compare_secure.py"), build,
               "gpu", "live", path, "--trial", str(trial), "--port", str(port + index*10),
               "--segment-kib", str(size), "--segments", str(32768//size), "--batch-size", str(cap)]
        if hops == 1:
            cmd.append("--final-hop-only")
        subprocess.run(cmd, check=True)
    return path


def report(path):
    """Check every row before computing ratios of medians and paired wins."""
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(len(rows) == len(list(plan())), "incomplete pipeline pairs")
    digest = hashlib.sha256(hashlib.shake_256(b"five-node-large-v1").digest(32 << 20)).hexdigest()
    groups = {}
    for row, (size, cap, trial, hops) in zip(rows, plan()):
        require((row["arm"], row["mode"], int(row["trial"]), int(row["segment_bytes"]),
                 int(row["batch_size"]), int(row["streams"]), int(row["pipeline_hops"]), row["sha256"])
                == ("gpu", "live", trial, size*1024, cap, 2, hops, digest), "unexpected control")
        result = check_row(row, False, final_only=hops == 1)
        groups.setdefault((size, cap), {1: [], 4: []})[hops].append(result)
    print("| KiB | Cap | Windowed hops | MiB/s | Range | Gain | First ms | EOF s | CPU % | CPU s/MiB | Wins |")
    print("|" + " ---: |"*11)
    for (size, cap), paired in groups.items():
        base = median(r["kib_s"] for r in paired[1])
        for hops, runs in paired.items():
            rates = [r["kib_s"]/1024 for r in runs]
            wins = sum(a["kib_s"] > b["kib_s"] for a, b in zip(runs, paired[5-hops]))
            first, eof, cpu, cost = (median(r[k] for r in runs) for k in
                                     ("first_ms", "seconds", "cpu_pct", "cpu_s_mib"))
            gain = "-" if hops == 1 else f"{100*(median(rates)*1024/base-1):+.1f}%"
            print(f"| {size} | {cap} | {hops} | {median(rates):.3f} | {min(rates):.3f}–{max(rates):.3f} | "
                  f"{gain} | {first:.1f} | {eof:.3f} | {cpu:.1f} | {cost:.4f} | {wins}/4 |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--build", type=Path)
    source.add_argument("--csv", type=Path)
    parser.add_argument("--port", type=int, default=28100)
    args = parser.parse_args()
    report(args.csv if args.csv else run(args.build.resolve(), args.port))
