"""Alternate previous and updated Rust builds during a five-node custody restart."""
import argparse
import csv
import os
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


def tail_plan():
    """Pair the original outlier workload and live CPU controls in both build orders."""
    for size, mode, cap, payload, rounds in [
            (16, "gap", 1, 2, 8), (16, "live", 1, 2, 4), (64, "live", 16, 4, 4),
            (256, "live", 4, 2, 4), (1024, "live", 16, 4, 4)]:
        for trial in range(1, rounds+1):
            for updated in ((0, 1) if trial % 2 else (1, 0)):
                yield size, trial, updated, mode, cap, payload


def publication_plan():
    """Rotate all four arms through every position and balance carryover within each size."""
    arms = (("cpu", 0), ("gpu", 0), ("cpu", 1), ("gpu", 1))
    for size in SIZES:
        for trial in range(1, 5):
            for offset in (0, 1, 3, 2):
                arm, updated = arms[(trial - 1 + offset) % 4]
                yield size, trial, updated, "gap", 16 if arm == "gpu" else 0, 2, arm


def publication_report(rows):
    """Compare the same arm before and after the file changes, then compare GPU with CPU."""
    print("| KiB | Arm | Prior s | Current s | Saving ms | Faster | Prior sink CPU s | Current sink CPU s | "
          "Prior CPU s/MiB | Current CPU s/MiB |")
    print("|" + " ---: |"*10)
    for size in SIZES:
        for arm in ("cpu", "gpu"):
            old, new = [[r for r in rows if int(r["segment_bytes"]) == size*1024 and
                         r["arm"] == arm and int(r["updated"]) == i] for i in (0, 1)]
            a, b = [[float(r["recovery_s"]) for r in g] for g in (old, new)]
            savings = [1000*(x-y) for x, y in zip(a, b)]
            costs = [median(float(r[k]) for r in g) for k in ("cpu5_s", "cpu_s_mib") for g in (old, new)]
            print(f"| {size} | {arm.upper()} | {median(a):.3f} | {median(b):.3f} | {median(savings):+.1f} | "
                  f"{sum(v>0 for v in savings)}/4 | {costs[0]:.3f} | {costs[1]:.3f} | "
                  f"{costs[2]:.4f} | {costs[3]:.4f} |")

    print()
    print("| KiB | Prior GPU delay ms | Current GPU delay ms | Prior GPU wins | Current GPU wins |")
    print("|" + " ---: |"*5)
    for size in (*SIZES, 0):
        gaps = []
        for updated in (0, 1):
            cpu, gpu = [[float(r["recovery_s"]) for r in rows if r["arm"] == arm and
                         int(r["updated"]) == updated and (not size or int(r["segment_bytes"]) == size*1024)]
                        for arm in ("cpu", "gpu")]
            gaps.append([1000*(g-c) for c, g in zip(cpu, gpu)])
        wins = [sum(d < 0 for d in group) for group in gaps]
        n = len(gaps[0])
        print(f"| {size or 'All'} | {median(gaps[0]):.1f} | {median(gaps[1]):.1f} | "
              f"{wins[0]}/{n} | {wins[1]}/{n} |")


def steps_for(tail, publication=False):
    """Return all run parameters for one study in measurement order."""
    if publication:
        return list(publication_plan())
    if tail:
        return [(*step, "gpu") for step in tail_plan()]
    return [(size, trial, updated, "gap", 16, 2, "gpu") for size, trial, updated in plan()]


def tail_report(rows):
    """Report matched extremes, medians, throughput and combined host cost."""
    from compare_application import combined_cpu
    print("| Contact | KiB | Cap | Bundle MiB | Build | Recovery s | Max s | MiB/s | CPU % | "
          "CPU s/MiB | Open CPU s | Sync CPU s |")
    print("|" + " ---: |"*12)
    for size, trial, updated, mode, cap, payload in tail_plan():
        if trial != 1:
            continue
        group = [r for r in rows if int(r["segment_bytes"]) == size*1024 and
                 r["mode"] == mode and int(r["updated"]) == updated]
        recovery = [float(r["recovery_s"]) for r in group if mode == "gap"]
        times = f"{median(recovery):.3f} | {max(recovery):.3f}" if recovery else "– | –"
        cpu = median(100*combined_cpu(r)/float(r["serial_s"]) for r in group)
        cost = median(combined_cpu(r)/32 for r in group)
        rate = median(float(r["serial_kib_s"])/1024 for r in group)
        opened, sync = [median(float(r[k]) for r in group) for k in ("sink_open_s", "sink_sync_s")]
        print(f"| {mode} | {size} | {cap} | {payload} | {'New' if updated else 'Old'} | {times} | "
              f"{rate:.3f} | {cpu:.2f} | {cost:.5f} | {opened:.3f} | {sync:.3f} |")


def read(path, *, partial=False, tail=False, publication=False):
    """Cross-check matched data, timing, archive verification and actual CUDA use."""
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    steps = steps_for(tail, publication)
    require(len(rows) == len(steps) or (partial and len(rows) < len(steps)), "trial count")
    digests = {}
    for row, (size, trial, updated, mode, cap, payload, arm) in zip(rows, steps):
        require(None not in row and None not in row.values(), "incomplete trial")
        require((int(row["segment_bytes"]), int(row["trial"]), int(row["updated"]),
                 row["arm"], row["mode"], int(row["batch_size"]), int(row["pipeline_hops"]),
                 int(row["payload_mib"]), int(row["bundles"])) ==
                (size*1024, trial, updated, arm, mode, cap, 4, payload, 32//payload), "unexpected trial")
        digest = row["sha256"]
        require(len(bytes.fromhex(digest)) == 32 and digests.setdefault((size, payload), digest) == digest,
                "mismatched mission inputs")
        require(int(row["audited"]) == int(row["segments"]) + 1, "incomplete audit")
        check_row(row, True, app_mib=32, bundles=32//payload)
        if tail or publication:
            require(all(row.get(k) for k in ("sink_open_s", "sink_sync_s", "sink_admit_s", "sink_main_s")),
                    "missing sink clocks")
        if publication:
            require("sink_stage_s" in row and bool(row["sink_stage_s"]) == bool(updated),
                    "unexpected staging worker")
    return rows


def run(previous, build, rust, port, resume, *, tail=False, publication=False):
    """Give each trial fresh private state while using matched application data."""
    require(previous != build and (rust / "examples/combined_reference_peer.py").is_file(),
            "supply distinct release trees and a trusted Rust checkout")
    for root in (previous, build):
        require(all((root / marker).is_file() for marker in
                    ("large.enabled", "gpu/gcm.enabled", "gpu/batch.enabled", "gpu/streams.enabled",
                     "gpu/pipeline.enabled")), "expected a large pipeline build")
    binaries = ["gpu/full_endpoint", "apps/gpu" if tail else "gpu/custody_node"]
    if publication:
        binaries = ["gpu/full_endpoint", "cpu/full_endpoint"]
    for binary in binaries:
        require((previous / binary).read_bytes() != (build / binary).read_bytes(),
                f"identical {binary} controls")
    label = "publication" if publication else "tail" if tail else "recovery"
    path = build / f"{label}-pairs.csv"
    steps = steps_for(tail, publication)
    require(resume or not path.exists(), "select an unused build or --resume")
    skip = len(read(path, partial=True, tail=tail, publication=publication)) if path.exists() else 0
    require(1024 <= port and port + 10*len(steps) <= 65530, "invalid port range")
    for index, (size, trial, updated, mode, cap, payload, arm) in enumerate(steps, 1):
        if index <= skip:
            continue
        root = build if updated else previous
        print(index, size, trial, updated, arm, flush=True)
        trial_path = build / f"{label}-{index}.csv"
        require(not trial_path.exists(), "check incomplete trial before resuming")
        apps = (root if tail else build) / "apps"
        subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--",
                        sys.executable, Path(__file__).with_name("secure_x25.py"), root, apps,
                        arm, mode, trial_path, "--segment-kib", str(size), "--payload-mib", str(payload),
                        "--total-mib", "32", "--batch-size", str(cap or 16), "--trial", str(trial),
                        "--port", str(port+10*index), "--audit-temporary", rust], check=True,
                       env=dict(os.environ, DTN_SINK_CPU="1") if tail or publication else None)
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
    digests = {(r["segment_bytes"], r["payload_mib"]): r["sha256"] for r in after}
    require(all(digests[r["segment_bytes"], r["payload_mib"]] == r["sha256"] for r in controls),
            "changed control inputs")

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
    parser.add_argument("--tail", action="store_true", help="pair batch-one restarts and live GPU controls")
    parser.add_argument("--publication", action="store_true", help="match old and new CPU and GPU restarts")
    args = parser.parse_args()
    if args.publication and (args.tail or args.host_cost):
        parser.error("--publication uses a separate four-arm comparison")
    if args.tail and args.host_cost:
        parser.error("--tail already includes host cost")
    if args.build:
        require(args.previous and args.rust, "supply --previous and --rust")
        args.csv = run(args.previous.resolve(), args.build.resolve(), args.rust.resolve(),
                       args.port, args.resume, tail=args.tail, publication=args.publication)
    controls = read(args.csv, tail=args.tail, publication=args.publication)
    if args.publication:
        publication_report(controls)
    elif args.tail:
        tail_report(controls)
    else:
        report(controls)
    if args.host_cost:
        print()
        host_report(controls)
    if args.matrices:
        matrix_report(*args.matrices, controls, host_cost=args.host_cost or args.tail or args.publication)
