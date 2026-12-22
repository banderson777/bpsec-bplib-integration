"""Alternate previous and updated Rust GPU builds during a five-node custody restart."""
import argparse
import csv
from pathlib import Path
from statistics import median
import subprocess
import sys

from compare_application import SIZES
from report_segment_sweep import check_row, require


def plan():
    """Balance the build order over four pairs per segment at a fixed cap of 16."""
    for index, size in enumerate(SIZES):
        for trial in range(1, 5):
            for updated in ((0, 1) if (index + trial) % 2 else (1, 0)):
                yield size, trial, updated


def read(path, *, partial=False):
    """Cross-check matched data, timing, archive verification and actual CUDA use."""
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    steps = list(plan())
    require(len(rows) == len(steps) or (partial and len(rows) < len(steps)), "trial count")
    digests = {}
    for row, (size, trial, updated) in zip(rows, steps):
        require(None not in row and None not in row.values(), "incomplete trial")
        require((int(row["segment_bytes"]), int(row["trial"]), int(row["updated"]),
                 row["arm"], row["mode"], int(row["batch_size"]), int(row["pipeline_hops"]),
                 int(row["payload_mib"]), int(row["bundles"])) ==
                (size*1024, trial, updated, "gpu", "gap", 16, 4, 2, 16), "unexpected trial")
        digest = row["sha256"]
        require(len(bytes.fromhex(digest)) == 32 and digests.setdefault(size, digest) == digest,
                "mismatched mission inputs")
        require(int(row["audited"]) == int(row["segments"]) + 1, "incomplete audit")
        check_row(row, True, app_mib=32, bundles=16)
    return rows


def run(previous, build, rust, port, resume):
    """Give each trial fresh private state while using identical application codecs."""
    require(previous != build and (rust / "examples/combined_reference_peer.py").is_file(),
            "supply distinct release trees and a trusted Rust checkout")
    for root in (previous, build):
        require(all((root / marker).is_file() for marker in
                    ("large.enabled", "gpu/gcm.enabled", "gpu/batch.enabled", "gpu/streams.enabled",
                     "gpu/pipeline.enabled")), "expected a large pipeline build")
    for binary in ("full_endpoint", "custody_node"):
        require((previous / "gpu" / binary).read_bytes() != (build / "gpu" / binary).read_bytes(),
                f"identical {binary} controls")
    path = build / "recovery-pairs.csv"
    require(resume or not path.exists(), "select an unused build or --resume")
    skip = len(read(path, partial=True)) if path.exists() else 0
    require(1024 <= port and port + 10*len(list(plan())) <= 65530, "invalid port range")
    for index, (size, trial, updated) in enumerate(plan(), 1):
        if index <= skip:
            continue
        root = build if updated else previous
        print(index, size, trial, updated, flush=True)
        trial_path = build / f"recovery-{index}.csv"
        require(not trial_path.exists(), "check incomplete trial before resuming")
        subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--",
                        sys.executable, Path(__file__).with_name("secure_x25.py"), root, build / "apps",
                        "gpu", "gap", trial_path, "--segment-kib", str(size), "--payload-mib", "2",
                        "--total-mib", "32", "--batch-size", "16", "--trial", str(trial),
                        "--port", str(port+10*index), "--audit-temporary", rust], check=True)
        with trial_path.open(newline="") as stream:
            row, = csv.DictReader(stream)
        row["updated"] = updated
        with path.open("a", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=row, lineterminator="\n")
            if stream.tell() == 0:
                writer.writeheader()
            writer.writerow(row)
    return path


def report(rows):
    """Compare median restart times and CPU cost using matched pairs."""
    print("| Segment KiB | Previous s | Updated s | Reduction | Paired saving ms | Wins | "
          "Previous CPU s/MiB | Updated CPU s/MiB |")
    print("|" + " ---: |"*8)
    for size in SIZES:
        sample = [r for r in rows if int(r["segment_bytes"]) == size*1024]
        old, new = [[r for r in sample if int(r["updated"]) == i] for i in (0, 1)]
        a, b = [[float(r["recovery_s"]) for r in group] for group in (old, new)]
        delta = [1000*(x-y) for x, y in zip(a, b)]
        costs = [median(float(r["cpu_s_mib"]) for r in group) for group in (old, new)]
        print(f"| {size} | {median(a):.3f} | {median(b):.3f} | {100*(1-median(b)/median(a)):.1f}% | "
              f"{median(delta):.1f} | {sum(d>0 for d in delta)}/4 | {costs[0]:.4f} | {costs[1]:.4f} |")


def host_report(rows):
    """Show mission CPU over the complete trial, including the offline period."""
    print("| KiB | Previous CPU % | Updated CPU % | CPU s/MiB change | Lower CPU % | "
          "Lower CPU s/MiB | Faster and lower cost |")
    print("|" + " ---: |"*7)
    for size in SIZES:
        groups = [[r for r in rows if int(r["segment_bytes"]) == size*1024 and int(r["updated"]) == i]
                  for i in (0, 1)]
        usage, cost = [[median(float(r[k]) for r in group) for group in groups]
                       for k in ("cpu_pct", "cpu_s_mib")]

        def wins(*keys):
            """Count strict improvements in every specified measure within each trial."""
            return sum(all(float(a[k]) > float(b[k]) for k in keys) for a, b in zip(*groups))

        print(f"| {size} | {usage[0]:.2f} | {usage[1]:.2f} | {100*(cost[1]/cost[0]-1):+.1f}% | "
              f"{wins('cpu_pct')}/4 | {wins('cpu_s_mib')}/4 | {wins('cpu_s_mib', 'recovery_s')}/4 |")


def application_cost(before, after):
    """Compare complete GPU application trials across sweeps with equal inputs."""
    from compare_application import combined_cpu
    print("| KiB | Contact | Previous CPU % | Updated CPU % | Previous CPU s/MiB | "
          "Updated CPU s/MiB | Lower cost | Median rate change | Median first change ms |")
    print("|" + " ---: |"*9)
    for size in SIZES:
        for mode in ("live", "gap"):
            groups = [[r for r in rows if r["arm"] == "gpu" and r["mode"] == mode and
                       int(r["segment_bytes"]) == size*1024] for rows in (before, after)]
            usage = [median(100*combined_cpu(r)/float(r["serial_s"]) for r in group)
                     for group in groups]
            cost = [median(combined_cpu(r)/32 for r in group) for group in groups]
            pairs = list(zip(*groups))
            lower = sum(combined_cpu(a) > combined_cpu(b) for a, b in pairs)
            rate = median(100*(float(b["serial_kib_s"])/float(a["serial_kib_s"])-1) for a, b in pairs)
            first = median(float(b["first_ms"])-float(a["first_ms"]) for a, b in pairs)
            print(f"| {size} | {mode} | {usage[0]:.1f} | {usage[1]:.1f} | {cost[0]:.4f} | "
                  f"{cost[1]:.4f} | {lower}/{len(pairs)} | {rate:+.1f}% | {first:+.1f} |")


def matrix_report(reference, current, controls, *, host_cost=False):
    """Match GPU runs to their CPU peers and compare gaps across the two full sweeps."""
    from compare_application import read as read_matrix
    before, after = read_matrix(reference), read_matrix(current)
    require(all(a["sha256"] == b["sha256"] for a, b in zip(before, after)), "changed application inputs")
    digests = {r["segment_bytes"]: r["sha256"] for r in after if r["payload_mib"] == "2"}
    require(all(digests[r["segment_bytes"]] == r["sha256"] for r in controls), "changed control inputs")

    if host_cost:
        print()
        application_cost(before, after)

    def pairs(rows, size):
        """Use one CPU measurement per payload, segment, contact and round."""
        for offset in range(0, len(rows), 5):
            group = rows[offset:offset+5]
            if size and int(group[0]["segment_bytes"]) != size*1024:
                continue
            cpu = next(r for r in group if r["arm"] == "cpu")
            for gpu in group:
                if gpu["arm"] == "gpu":
                    yield cpu, gpu

    def overhead(comparisons):
        """Positive values mean GPU recovered later."""
        return [1000*(float(g["recovery_s"]) - float(c["recovery_s"]))
                for c, g in comparisons if c["mode"] == "gap"]

    print()
    print("| KiB | Previous gap ms | Updated gap ms | CPU recovery wins | GPU live app wins | GPU gap app wins |")
    print("|" + " ---: |"*6)
    for size in (*SIZES, 0):
        previous = overhead(pairs(before, size))
        matched = list(pairs(after, size))
        updated = overhead(matched)
        wins = [sum(float(g["serial_s"]) < float(c["serial_s"])
                    for c, g in matched if c["mode"] == mode) for mode in ("live", "gap")]
        n = len(updated)
        print(f"| {size or 'All'} | {median(previous):.1f} | {median(updated):.1f} | "
              f"{sum(d > 0 for d in updated)}/{n} | {wins[0]}/{n} | {wins[1]}/{n} |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--build", type=Path)
    source.add_argument("--csv", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--rust", type=Path)
    parser.add_argument("--port", type=int, default=27500)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--matrices", nargs=2, type=Path, metavar=("PRIOR", "UPDATED"),
                        help="also report CPU and GPU differences across two full application CSVs")
    parser.add_argument("--host-cost", action="store_true", help="include paired mission and application CPU tables")
    args = parser.parse_args()
    if args.build:
        require(args.previous and args.rust, "supply --previous and --rust")
        args.csv = run(args.previous.resolve(), args.build.resolve(), args.rust.resolve(),
                       args.port, args.resume)
    controls = read(args.csv)
    report(controls)
    if args.host_cost:
        print()
        host_report(controls)
    if args.matrices:
        matrix_report(*args.matrices, controls, host_cost=args.host_cost)
