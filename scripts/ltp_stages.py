"""Split final LTP custody response time using opt-in BPLib traces on Linux."""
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

from compare_ltp import COUNT, require, trial

COLUMNS = ("sender", "round", "version", "signals", "data_to_collection_ms",
           "collection_to_submit_ms", "submit_to_egress_ms", "egress_wait_ms",
           "dequeue_to_send_ms", "data_to_send_ms")


def split(runtime, port, row):
    """Correlate a complete unrepaired transfer with its final administrative egress."""
    def checkpoints(node, destination):
        """Read successful LTP end-of-block sends on one directed link."""
        raw = (runtime / node / "tx.bin").read_bytes()
        return [t for t, _, kind, dest in struct.iter_unpack("=QQQQ", raw)
                if kind == 3 and dest == destination]

    data = checkpoints("node1", port+2)
    replies = checkpoints("node5", port+12)
    log = (runtime / "node5/log").read_text(errors="replace")
    events = re.findall(r"BPTRACE (\d+) (\w+) (.*)", log)
    queued = [int(t) for t, event, info in events if event == "signal_queue"
              and "contact=0 " in info and info.endswith("status=0")]
    submitted = [int(t) for t, event, info in events if event == "signal_submit"
                 and info == "contact=0 status=0"]

    def egress(kind):
        """Retain ordering and administrative identities at the selected contact."""
        return [(int(t), info.split(" depth=")[0]) for t, event, info in events
                if event == kind and "src=50 " in info and "admin=1 " in info]

    put, get = egress("orb_enqueue"), egress("orb_dequeue")
    require(len(data) == len(queued) == COUNT+1, "incomplete or repeated data")
    require(len(submitted) == len(put) == len(get) == len(replies) == row["reverse_checkpoints"]
            and [k for _, k in put] == [k for _, k in get], "unmatched CCS trace")
    times = (max(data), max(queued), max(submitted), put[-1][0], get[-1][0], max(replies))
    require(list(times) == sorted(times), "unordered final signal")
    elapsed = (times[-1]-times[0])/1e6
    require(abs(elapsed - 1000*(row["release_to_last_ccs_s"]-row["release_to_last_data_s"])) < .00001,
            "inconsistent wire clock")
    return [len(replies), *[(b-a)/1e6 for a, b in zip(times, times[1:])], elapsed]


def plan():
    """Interleave the two builds and alternate the first sender."""
    for n in range(1, 7):
        for sender in (("rust", "c") if n % 2 else ("c", "rust")):
            for version in (("prior", "updated") if n % 2 else ("updated", "prior")):
                yield sender, n, version


def collect(args):
    """Give each trace run independent IPC, BSL, feed files and custody databases."""
    with tempfile.TemporaryDirectory() as work, args.csv.open("x", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(COLUMNS)
        for index, (sender, n, version) in enumerate(plan()):
            build = (args.previous if version == "prior" else args.build).resolve()
            path = str(build / "src/BSL/build/default/src")
            env = dict(os.environ, BPLIB_ORBIT_PROBE="1", BPLIB_TRACE_EGRESS_CONTACT="0",
                       LD_LIBRARY_PATH=os.pathsep.join(filter(None, (path, os.getenv("LD_LIBRARY_PATH")))))
            subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--", sys.executable,
                            str(Path(__file__).resolve()), str(Path(work) / str(index)), "--build", str(build),
                            "--index", str(index)], check=True, env=env)
            writer.writerow([sender, n, version, *(Path(work) / str(index)).read_text().split()])
            f.flush()


def report(path):
    """Validate the exact trial set and show medians of individual intervals."""
    with path.open(newline="") as stream:
        rows = csv.DictReader(stream)
        require(tuple(rows.fieldnames) == COLUMNS, "unexpected trace columns")
        groups = {}
        for case, row in zip(plan(), rows, strict=True):
            require((row["sender"], int(row["round"]), row["version"]) == case
                    and 0 < int(row["signals"]) <= COUNT+1, "bad trace case")
            times = [float(row[k]) for k in COLUMNS[4:]]
            require(all(0 <= v < 120000 for v in times)
                    and abs(sum(times[:-1])-times[-1]) < .00001, "bad trace timing")
            groups.setdefault((case[0], case[2]), []).append(times)
    print("| Sender | C build | To collection | To submission | To egress | Egress wait | To send | Total |")
    print("| --- | --- |" + " ---: |"*6)
    for (sender, version), values in groups.items():
        cells = [f"{median(col):.3f}" for col in zip(*values)]
        print(f"| {'C' if sender == 'c' else 'Rust CPU'} | {version} | " + " | ".join(cells) + " |")


def main():
    """Collect traces in private builds or check an archived trace CSV."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--index", type=int, choices=range(24), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.index is not None:
        sender, _, _ = list(plan())[args.index]
        port = 24200 + args.index*20
        with tempfile.TemporaryDirectory(dir=args.build) as directory:
            root = Path(directory)
            row = trial(args.build, root, "C", sender, port)
            parts = split(root / "runtime", port, row)
            args.csv.write_text(" ".join(map(str, parts)))
        return
    if args.build or args.previous:
        if not (args.build and args.previous):
            parser.error("provide both trace builds")
        collect(args)
    report(args.csv)


if __name__ == "__main__":
    main()
