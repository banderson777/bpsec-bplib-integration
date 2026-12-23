"""Profile C receiver file and directory syncs in isolated LTP/UDP transfers."""
import argparse
import csv
from itertools import permutations
import os
from pathlib import Path
from statistics import median
import struct
import subprocess
import sys
import tempfile

from compare_ltp import COUNT, PAYLOAD, require, trial

VERSIONS = ("original", "prior", "updated")
FIELDS = ("round", "version", "records", "file_syncs", "dir_syncs",
          "receipt_ms", "receipt_dir_ms", "output_ms", "output_dir_ms",
          "checkpoint_ack_ms", "last_data_ms", "response_ms", "drain_ms")


MIXED_FIELDS = FIELDS[:5] + ("files_ms", "dirs_ms", "overlap_ms", "sync_wall_ms") + FIELDS[9:]


def plan():
    """Use each ordering once so every binary runs twice in each position."""
    return [(n, v) for n, order in enumerate(permutations(VERSIONS), 1) for v in order]


def measure(data, syncs, version, mixed=False):
    """Match receiver syncs to each unrepeated data session, excluding EOF."""
    edges = sorted((t, k) for t, _, k, _ in struct.iter_unpack("=QQQQ", data) if k in (3, 9))
    require([k for _, k in edges] == [3, 9] * (COUNT+1), "ambiguous checkpoint sequence")
    calls = iter(sorted((a, b, tag) for tag, a, b in struct.iter_unpack("=QQQ", syncs)))
    current = next(calls, None)
    # Label by order only after checking descriptor types and boundaries.
    updated = version == "updated"
    tags = (1, 1, 2, 2) if updated else (1, 2, 1, 2)
    durations = [0] * 4
    total = 0
    for (start, _), (end, _) in zip(edges[:-2:2], edges[1:-2:2], strict=True):
        while current and current[0] < start:
            require(current[1] <= start, "overlapping sync")
            current = next(calls, None)
        if mixed:
            # A helper can enter or finish its sync on either side of the
            # receipt sync. Sort by start and integrate their union once.
            limit = start
            types = []
            ended = []
            for i in range(4):
                require(current and start <= current[0] < current[1] <= end, "bad mixed sync")
                a, b, tag = current
                require(tag in (1, 2), "bad mixed sync type")
                types.append(tag)
                ended.append(b)
                if i == 3:
                    require(tag == 2 and a >= limit, "early output directory sync")
                if tag == 2 and i < 3:
                    require(any(t == 1 and finish <= a for t, finish in zip(types, ended)),
                            "early receipt directory sync")
                if version != "updated":
                    require(a >= limit, "unexpected prior overlap")
                durations[tag-1] += b-a
                durations[2] += max(0, min(b, limit)-a)
                durations[3] += max(0, b-max(a, limit))
                limit = max(limit, b)
                current = next(calls, None)
            require(types.count(1) == 2 and (version == "updated" or types == [1, 1, 2, 2]),
                    "bad mixed sync counts")
            require(not current or current[0] >= end, "extra mixed sync")
            total += end-start
            continue
        previous = start
        for i, tag in enumerate(tags):
            require(current and current[2] == tag and previous <= current[0] <= current[1] <= end,
                    "bad sync order or interval")
            durations[i] += current[1] - current[0]
            previous = current[1]
            current = next(calls, None)
        require(not current or current[0] >= end, "extra sync")
        total += end - start
    if updated and not mixed:
        durations[1], durations[2] = durations[2], durations[1]
    return [v / 1e6 for v in (*durations, total)]


def collect(args):
    """Run one sender against three C receivers in a fresh IPC namespace per transfer."""
    builds = dict(zip(VERSIONS, (args.original, args.prior, args.updated), strict=True))
    if args.index is None:
        with args.csv.open("x", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerow(MIXED_FIELDS if args.mixed else FIELDS)
        for i, (_, version) in enumerate(plan()):
            lib = builds[version].resolve() / "src/BSL/build/default/src"
            env = dict(os.environ, METER_SINK_SYNCS="1",
                       LD_LIBRARY_PATH=os.pathsep.join(filter(None, (str(lib), os.getenv("LD_LIBRARY_PATH")))))
            subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--",
                            sys.executable, *sys.argv, "--index", str(i)], env=env, check=True)
        return
    n, version = plan()[args.index]
    build = builds[version].resolve()
    with tempfile.TemporaryDirectory(dir=build) as tmp, tempfile.TemporaryDirectory(dir="/dev/shm") as ram:
        root = Path(tmp)
        trace = root / "runtime/node5/sync.bin" if args.disk else Path(ram) / "sync.bin"
        os.environ.pop("METER_SYNC_TRACE", None)
        if not args.disk:
            os.environ["METER_SYNC_TRACE"] = str(trace)
        row = trial(build, root, "C", "rust" if args.mixed else "c", args.port + args.index*20)
        runtime = root / "runtime"
        values = measure((runtime / "node1/tx.bin").read_bytes(),
                         trace.read_bytes(), "updated" if args.two_workers and version == "prior" else version,
                         args.mixed)
        last = row["release_to_last_data_s"]
        with args.csv.open("a", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerow([
                n, version, COUNT, COUNT*2, COUNT*2, *values, last*1000,
                (row["release_to_last_ccs_s"]-last)*1000, row["release_to_custody_drain_s"]*1000])


def read_groups(path, mixed, two_workers=False):
    """Validate the balanced schedule and group transfer totals by receiver build."""
    fields = MIXED_FIELDS if mixed else FIELDS
    groups = {v: [] for v in VERSIONS}
    with path.open(newline="") as stream:
        rows = csv.DictReader(stream)
        require(tuple(rows.fieldnames) == fields, "bad sync columns")
        for (n, version), row in zip(plan(), rows, strict=True):
            require((int(row["round"]), row["version"]) == (n, version)
                    and [int(row[k]) for k in fields[2:5]] == [COUNT, COUNT*2, COUNT*2], "bad sync case")
            times = [float(row[k]) for k in fields[5:]]
            calls, elapsed, last, response, drain = times[:4], *times[4:]
            if mixed:
                files, directories, overlap, wall = calls
                require(all(0 <= x < 121000 for x in times) and files > 0 and directories > 0
                        and (version == "updated" or (two_workers and version == "prior") or overlap == 0) and overlap <= wall
                        and abs(files+directories-overlap-wall) < 1e-6
                        and 0 < wall <= elapsed <= last and last+response <= drain+1e-6,
                        "bad mixed sync timing")
                groups[version].append([*calls, elapsed, last, response, 0.008*PAYLOAD/drain])
                continue
            require(all(0 <= x < 121000 for x in times)
                    and 0 < sum(calls) <= elapsed <= last and last+response <= drain+1e-6,
                    "bad sync timing")
            groups[version].append([*calls, sum(calls), elapsed, last, response, 0.008*PAYLOAD/drain])
    return groups


def report(path, mixed=False, two_workers=False):
    """Tabulate medians of per-file totals."""
    groups = read_groups(path, mixed, two_workers)
    if mixed:
        print("| C build | Files | Directories | Overlap | Sync wall | Checkpoint to ACK | Last data | Response | Mbit/s |")
        print("| --- |" + " ---: |"*8)
    else:
        print("| C build | Receipt | Receipt dir | Output | Output dir | All syncs | Checkpoint to ACK | Last data | Response | Mbit/s |")
        print("| --- |" + " ---: |"*9)
    for version, group in groups.items():
        print("| " + version + " | " + " | ".join(f"{median(col):.3f}" for col in zip(*group)) + " |")


def mixed_pairs(directory):
    """Pair within each of twelve three-build rounds, excluding the timing matrix."""
    runs = [read_groups(directory / f"wsl-ltp-mixed-sync-{s}.csv", True) for s in ("a", "b")]
    print("| Change | Pairs | Sync wall Δ ms | Other time to last data Δ ms | Last data Δ ms |"
          " Sync shorter | Faster files | Paired rate change |")
    print("| --- |" + " ---: |"*7)
    for before, after in zip(VERSIONS, VERSIONS[1:]):
        pairs = [pair for run in runs for pair in zip(run[before], run[after], strict=True)]
        sync = [b[3]-a[3] for a, b in pairs]
        last = [b[5]-a[5] for a, b in pairs]
        other = [t-s for t, s in zip(last, sync, strict=True)]
        rates = [100*(b[-1]/a[-1]-1) for a, b in pairs]
        print(f"| {before} → {after} | {len(pairs)} | {median(sync):+.2f} | {median(other):+.2f} |"
              f" {median(last):+.2f} | {sum(s < 0 for s in sync)} | {sum(r > 0 for r in rates)} |"
              f" {median(rates):+.1f}% |")


def pooled(directory):
    """Compare separate medians, paired outcomes and equal-byte aggregate goodput."""
    print("| Series | Sender | Pairs | File Mbit/s | Change | Faster | Median paired change | Aggregate Mbit/s | Response ms |")
    print("| --- | --- |" + " ---: |"*7)
    for series, sender in (("admission", "c"), ("barriers", "c"), ("barriers", "rust")):
        samples = []
        for suffix in ("-prior", ""):
            group = []
            for part in ("", "-check", "-cc" if sender == "c" else "-focus", "-confirm"):
                if part == "-confirm" and sender != "c":
                    continue
                with (directory / f"wsl-ltp-{series}{part}{suffix}.csv").open(newline="") as stream:
                    subset = [r for r in csv.DictReader(stream) if r["receiver"] == "C" and r["sender"] == sender]
                require(len(subset) == (3 if part in ("", "-check") else 15), "bad pooled count")
                group.extend(subset)
            samples.append(group)
        rates, aggregate, response = [], [], []
        for rows in samples:
            times = [float(r["release_to_custody_drain_s"]) for r in rows]
            rates.append([8e-6*PAYLOAD/t for t in times])
            aggregate.append(8e-6*PAYLOAD*len(rows)/sum(times))
            response.append(median(1000*(float(r["release_to_last_ccs_s"])-float(r["release_to_last_data_s"]))
                                   for r in rows))
        a, b = map(median, rates)
        changes = [100*(y/x-1) for x, y in zip(*rates, strict=True)]
        print(f"| {series} | {'C' if sender == 'c' else 'Rust CPU'} | {len(changes)} | {a:.3f} → {b:.3f} | "
              f"{100*(b/a-1):+.1f}% | {sum(x > 0 for x in changes)} | {median(changes):+.1f}% | "
              f"{aggregate[0]:.3f} → {aggregate[1]:.3f} | {response[0]:.2f} → {response[1]:.2f} |")


def main():
    """Collect from three fresh builds or report an archived profile."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    for version in VERSIONS:
        parser.add_argument("--" + version, type=Path)
    parser.add_argument("--port", type=int, default=29000)
    parser.add_argument("--two-workers", action="store_true", help="allow overlap in both prior and updated builds")
    parser.add_argument("--mixed", action="store_true", help="profile a Rust sender and concurrent C syncs")
    parser.add_argument("--disk", action="store_true", help="write receiver telemetry beside the measured files")
    parser.add_argument("--index", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.two_workers and not args.mixed:
        parser.error("--two-workers requires --mixed")
    builds = [getattr(args, v) for v in VERSIONS]
    if any(builds):
        require(all(builds) and len({d.resolve() for d in builds}) == 3, "need three distinct builds")
        require(1024 <= args.port <= 65535-20*len(plan()), "invalid port range")
        collect(args)
    if args.index is None:
        report(args.csv, args.mixed, args.two_workers)


if __name__ == "__main__":
    main()
