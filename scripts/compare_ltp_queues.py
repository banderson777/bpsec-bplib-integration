"""Measure encrypted LTP custody drain, CPU and resident memory across reply capacities."""
import argparse
import csv
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time

from compare_ltp import cpu_plan, overlap_enabled, require, trial, validate_row

CHUNK = 8000
ROLES = ("sender", "receiver")


class Memory:
    """Sample endpoint memory from the controller during its normal drain polls."""

    def __init__(self):
        """Leave sampling disabled until both endpoint processes are ready."""
        self.paths = []
        self.row = {"samples": 0}

    def read(self, stage):
        """Capture kernel rollup values in KiB, retaining per-field maxima under load."""
        for role, path in zip(ROLES, self.paths):
            values = {k: int(v.split()[0]) for line in path.read_text().splitlines()
                      for k, _, v in [line.partition(":")] if k in ("Pss", "Rss")}
            for metric in ("Rss", "Pss"):
                key = f"{role}_{stage}_{metric.lower()}_kib"
                self.row[key] = max(values[metric], self.row.get(key, 0))

    def ready(self, pids):
        """Take a baseline after startup but before the file release."""
        self.paths = [Path("/proc")/str(pid)/"smaps_rollup" for pid in pids]
        self.read("idle")
        self.next = time.monotonic() + .010

    def poll(self):
        """Avoid extra wakeups and leave the verification phase unmetered."""
        if self.paths and time.monotonic() >= self.next:
            self.read("peak")
            self.row["samples"] += 1
            self.next = time.monotonic() + .010

    def stop(self):
        """Require active observations and stop prior to sink verification."""
        self.paths = []
        require(self.row["samples"] > 0, "no memory samples")


def plan(slots, trials):
    """Rotate capacities, file sizes and source order. Zero denotes a C receiver."""
    require(1 <= trials <= 30 and 1 <= len(slots) <= 16 and len(set(slots)) == len(slots)
            and all(1 <= n <= 1024 for n in slots), "invalid sweep")
    queue = [0, *slots]
    for cycle in range(trials):
        shift = cycle * max(1, len(queue)//trials) % len(queue)
        for pos, n in enumerate(queue[shift:]+queue[:shift]):
            for i, count in enumerate((250, 500) if (cycle+pos)%2 == 0 else (500, 250)):
                for sender in (("c", "rust") if (cycle+pos+i)%2 == 0 else ("rust", "c")):
                    yield cycle+1, n, count, sender


def run(args, jobs):
    """Use one private IPC namespace per transfer and the same Rust binary throughout."""
    build = args.build.resolve()
    path = build/"queues.csv"
    require(overlap_enabled(build) and (build/"rust-host").samefile(build/"rust-wide"),
            "build the configurable Rust receiver with C sync overlap")
    cpus = cpu_plan(args.layout)
    require(1024 <= args.port <= 65535-20*len(jobs), "port range")
    if args.index is None:
        require(not path.exists(), "use a fresh output directory")
        libs = os.pathsep.join([str(build/"src/BSL/build/default/src"),
                                os.environ.get("LD_LIBRARY_PATH", "")]).rstrip(os.pathsep)
        for i in range(len(jobs)):
            subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--", sys.executable,
                            str(Path(__file__).resolve()), *sys.argv[1:], "--index", str(i)],
                           check=True, env=dict(os.environ, LD_LIBRARY_PATH=libs))
        return path
    require(0 <= args.index < len(jobs), "trial index")
    cycle, slots, count, sender = jobs[args.index]
    memory = Memory()
    load = os.getloadavg()[0]
    with tempfile.TemporaryDirectory(dir=build) as root:
        row = trial(build, Path(root), "Rust CPU" if slots else "C", sender, args.port+20*args.index,
                    count=count, chunk=CHUNK, cpus=cpus, reply_slots=slots or None, memory=memory)
    row.update(cycle=cycle, slots=slots, layout=args.layout, load1=load, checkpoint_ms=1000,
               report_ms=1000, **memory.row)
    # Match CSV semantics so numeric zeros remain distinct from missing fields.
    validate_row({key: str(value) for key, value in row.items()}, count, CHUNK)
    with path.open("a", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row, lineterminator="\n")
        if stream.tell() == 0:
            writer.writeheader()
        writer.writerow(row)
    print(args.index+1, sender, row["receiver"], slots, count, round(row["file_through_drain_Mbps"], 3),
          row["receiver_would_block"], memory.row["samples"], flush=True)


def report(path, slots, trials, layout):
    """Validate raw evidence before grouping by payload, direction and queue capacity."""
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    jobs = list(plan(slots, trials))
    require(len(rows) == len(jobs), "incomplete sweep")
    groups = {}
    for r, (cycle, n, count, sender) in zip(rows, jobs):
        require((int(r["cycle"]), int(r["slots"]), r["sender"], r["receiver"], r["layout"])
                == (cycle, n, sender, "Rust CPU" if n else "C", layout), "wrong trial")
        require(int(r["checkpoint_ms"]) == int(r["report_ms"]) == 1000 and
                0 <= float(r["load1"]) < float("inf") and int(r["samples"]) > 0 and
                int(r["reverse_checkpoints"]) > 0 and "sender_cpu_ms" in r, "invalid evidence")
        validate_row(r, count, CHUNK)
        for role in ROLES:
            for stage in ("idle", "peak"):
                require(0 < int(r[f"{role}_{stage}_pss_kib"]) <= int(r[f"{role}_{stage}_rss_kib"]),
                        "invalid memory sample")
        groups.setdefault((count, sender, n), []).append(r)
    for count in (500, 250):
        print(f"## {count*CHUNK:,} application bytes\n")
        print("| Tx | Rx | Slots | Mbit/s | Range | Tx CPU % | Rx CPU % | CPU ms/MiB | "
              "Tx PSS MiB | Rx PSS MiB | Extra CP | Blocked |")
        print("| --- | --- |" + " ---: |"*10)
        for sender in ("c", "rust"):
            for n in [0, *slots]:
                group = groups[count, sender, n]
                rates = [float(r["file_through_drain_Mbps"]) for r in group]
                wall = sum(float(r["release_to_custody_drain_s"]) for r in group)
                cpu = [sum(float(r[f"{role}_cpu_ms"]) for r in group) for role in ROLES]
                cost = sum(cpu)*2**20/(trials*count*CHUNK)
                tx, rx = [x/(10*wall) for x in cpu]
                mem = []
                for role in ROLES:
                    idle = median(int(r[f"{role}_idle_pss_kib"]) for r in group)
                    peak = max(int(r[f"{role}_peak_pss_kib"]) for r in group)
                    mem.append(f"{idle/1024:.2f} / {peak/1024:.2f}")
                extra = sum(int(r["data_checkpoints"])-count-1 for r in group)
                blocked = sum(int(r["receiver_would_block"]) for r in group)
                print(f"| {sender.title()} | {'Rust' if n else 'C'} | {n or '—'} | {median(rates):.2f} | "
                      f"{min(rates):.2f}–{max(rates):.2f} | {tx:.1f} | {rx:.1f} | {cost:.2f} | "
                      f"{mem[0]} | {mem[1]} | {extra} | {blocked} |")
        print()


def main():
    """Run a configurable sweep or regenerate a saved report."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", type=Path)
    mode.add_argument("--csv", type=Path)
    parser.add_argument("--slots", type=int, nargs="+", default=[8, 16, 32, 64, 128, 256])
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--layout", default="2,2,0")
    parser.add_argument("--port", type=int, default=24800)
    parser.add_argument("--index", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    require(args.index is None or args.build, "index requires a build")
    path = args.csv or run(args, list(plan(args.slots, args.trials)))
    if path:
        report(path, args.slots, args.trials, args.layout)


if __name__ == "__main__":
    main()
