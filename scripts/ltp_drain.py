"""Split final C source custody drain using commit traces and the unchanged drain check."""
import argparse
import csv
import os
from pathlib import Path
import re
from statistics import median
import struct
import subprocess
import sys
import tempfile

from compare_ltp import COUNT, PAYLOAD, require, trial

FIELDS = ("round", "version", "signals", "last_records", "to_ct_ms",
          "commit_ms", "reclaim_observation_ms", "source_ms", "to_report_ms")


def plan():
    """Alternate order in six diagnostic pairs, separate from the timing runs."""
    for n in range(1, 7):
        for v in (("prior", "updated") if n % 2 else ("updated", "prior")):
            yield n, v


def split(runtime, port, row):
    """Correlate the final reverse send, receipt, committed identities and observed drain."""
    source = runtime / "node1"
    reverse = struct.iter_unpack("=QQQQ", (runtime / "node5/tx.bin").read_bytes())
    sends = sorted(t for t, _, k, d in reverse if k == 3 and d == port+12)
    reports = sorted(t for t, _, k, _ in struct.iter_unpack("=QQQQ", (source / "tx.bin").read_bytes()) if k == 8)
    require(len(sends) == len(reports) == row["reverse_checkpoints"] > 0 and
            all(a <= b for a, b in zip(sends, reports)), "ambiguous custody sessions")
    start = sends[-1]
    end = start + round((row["release_to_custody_drain_s"]-row["release_to_last_ccs_s"])*1e9)
    log = (source / "log").read_text(errors="replace")
    seen, committed = {}, {}
    pattern = r"BPTRACE (\d+) (signal_received|release_committed) id=(\d+) sid=(\d+) seq=(\d+)\b"
    for stamp, event, bundle, stream, seq in re.findall(pattern, log):
        dest = seen if event == "signal_received" else committed
        key = bundle, stream, seq
        require(key not in dest, "repeat custody identity")
        dest[key] = int(stamp)
    require(len(seen) == COUNT+1 and seen.keys() == committed.keys()
            and all(seen[k] <= committed[k] <= end for k in seen), "unmatched release")
    last = [k for k in seen if seen[k] >= start]
    require(last and reports[-1] <= end and
            all(committed[k] < start for k in seen if seen[k] < start), "overlapping custody batches")
    first = min(seen[k] for k in last)
    done = max(committed.values())
    return [len(sends), len(last), *[x/1e6 for x in
            (first-start, done-first, end-done, end-start, reports[-1]-start)]]


def collect(args):
    """Run each diagnostic transfer with new keys and a separate IPC namespace."""
    if args.index is not None:
        n, version = list(plan())[args.index]
        port = args.port + 20*args.index
        build = (args.previous if version == "prior" else args.build).resolve()
        with tempfile.TemporaryDirectory(dir=build) as tmp:
            row = trial(build, Path(tmp), "C", "c", port)
            values = split(Path(tmp) / "runtime", port, row)
            with args.csv.open("a", newline="") as stream:
                csv.writer(stream, lineterminator="\n").writerow([n, version, *values])
        return
    with args.csv.open("x", newline="") as stream:
        csv.writer(stream, lineterminator="\n").writerow(FIELDS)
    for i, (_, version) in enumerate(plan()):
        build = args.previous if version == "prior" else args.build
        lib = build.resolve() / "src/BSL/build/default/src"
        env = dict(os.environ, BPLIB_ORBIT_PROBE="1", BPLIB_TRACE_EGRESS_CONTACT="0",
                   LD_LIBRARY_PATH=os.pathsep.join(filter(None, (str(lib), os.getenv("LD_LIBRARY_PATH")))))
        subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--",
                        sys.executable, *sys.argv, "--index", str(i)], env=env, check=True)


def report(path):
    """Validate the paired source intervals and print median times in milliseconds."""
    groups = {"prior": [], "updated": []}
    with path.open(newline="") as stream:
        rows = csv.DictReader(stream)
        require(tuple(rows.fieldnames) == FIELDS, "bad drain fields")
        for (n, version), row in zip(plan(), rows, strict=True):
            require((int(row["round"]), row["version"]) == (n, version)
                    and all(0 < int(row[k]) <= COUNT+1 for k in FIELDS[2:4]), "bad drain case")
            times = [float(row[k]) for k in FIELDS[4:]]
            require(all(0 <= x < 121000 for x in times) and times[-1] <= times[3]
                    and abs(sum(times[:3])-times[3]) < 1e-5, "bad drain times")
            groups[version].append(times)
    print("| C build | To CT | Through commit | Reclaim and observe | Total | To report |")
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    for version, group in groups.items():
        print("| " + version + " | " + " | ".join(f"{median(col):.3f}" for col in zip(*group)) + " |")


def pooled(directory):
    """Recompute pooled medians and direction of paired changes from the five timed series."""
    print("| Sender | Receiver | Pairs | CCS to drain ms | Faster drains | Data to drain ms | File Mbit/s | Faster files | Aggregate Mbit/s |")
    print("| --- | --- |" + " ---: |"*7)
    for sender in ("c", "rust"):
        for receiver in ("C", "Rust CPU", "Rust CPU enlarged reply queue"):
            series = ["", "-check"]
            if receiver == "C":
                series.extend(["-cc", "-confirm"] if sender == "c" else ["-focus"])
            samples = []
            for suffix in ("-prior", ""):
                group = []
                for part in series:
                    with (directory / f"wsl-ltp-drain{part}{suffix}.csv").open(newline="") as stream:
                        subset = [r for r in csv.DictReader(stream) if r["receiver"] == receiver and r["sender"] == sender]
                    require(len(subset) == (3 if part in ("", "-check") else 15), "bad drain count")
                    group.extend(subset)
                samples.append(group)
            rates, aggregate, source, tail = [], [], [], []
            for rows in samples:
                times = [float(r["release_to_custody_drain_s"]) for r in rows]
                rates.append([8e-6*PAYLOAD/t for t in times])
                aggregate.append(8e-6*PAYLOAD*len(rows)/sum(times))
                source.append([1000*(t-float(r["release_to_last_ccs_s"])) for t, r in zip(times, rows)])
                tail.append(median(1000*(t-float(r["release_to_last_data_s"])) for t, r in zip(times, rows)))
            faster = sum(b < a for a, b in zip(*source, strict=True))
            wins = sum(b > a for a, b in zip(*rates, strict=True))
            print(f"| {'C' if sender == 'c' else 'Rust CPU'} | {receiver} | {len(rows)} | "
                  f"{median(source[0]):.2f} → {median(source[1]):.2f} | {faster} | {tail[0]:.2f} → {tail[1]:.2f} | "
                  f"{median(rates[0]):.3f} → {median(rates[1]):.3f} | {wins} | "
                  f"{aggregate[0]:.3f} → {aggregate[1]:.3f} |")


def main():
    """Collect from two trace builds or render an archived CSV."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--port", type=int, default=28800)
    parser.add_argument("--index", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.previous or args.build:
        require(args.previous and args.build and args.previous.resolve() != args.build.resolve(),
                "need two trace builds")
        require(1024 <= args.port <= 65535-20*12, "invalid port range")
        collect(args)
    if args.index is None:
        report(args.csv)


if __name__ == "__main__":
    main()
