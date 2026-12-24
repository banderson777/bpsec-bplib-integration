"""Native encrypted one-hop file controls with identical custody settings on XFS and tmpfs."""
import argparse
import csv
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

from compare_ltp import overlap_enabled, require, trial, validate_row
from compare_ltp_queues import Memory

COUNT, CHUNK = 1024, 4096


def plan():
    """Alternate language and media order across three rounds."""
    cases = [("C", "xfs"), ("Rust", "tmpfs"), ("Rust", "xfs"), ("C", "tmpfs")]
    for i, order in enumerate((cases, cases[::-1], cases[2:] + cases[:2])):
        for lang, medium in order:
            yield i+1, lang, medium


class Usage(Memory):
    """Add process I/O at the memory sampler's release and drain boundaries."""

    def snapshot(self):
        """Count both nodes without counting the controller."""
        return sum(int(line.split()[1]) for path in self.paths
                   for line in path.with_name("io").read_text().splitlines()
                   if line.startswith("write_bytes:"))

    def ready(self, pids):
        """Sample the baseline after both nodes have started."""
        super().ready(pids)
        self.writes = self.snapshot()
        self.begin = time.monotonic_ns()

    def stop(self):
        """Capture storage charged through source drain."""
        self.end = time.monotonic_ns()
        self.row["write_bytes"] = self.snapshot()-self.writes
        super().stop()


def run(build, index, *, pages=None):
    """Keep real file admission, publication, cleanup and authentication in both profiles."""
    cycle, lang, medium = list(plan())[index]
    folder = build if medium == "xfs" else Path("/dev/shm")
    fs = subprocess.check_output(["stat", "-f", "-c", "%T", folder], text=True).strip()
    require(fs == medium and overlap_enabled(build), "wrong medium or native build")
    usage = Usage()
    os.environ["METER_BOTH"] = "1"
    load = os.getloadavg()[0]
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        root = Path(tmp)
        row = trial(build, root, "C" if lang == "C" else "Rust CPU", lang.lower(),
                    24000+index*20, count=COUNT, chunk=CHUNK, memory=usage, publication=(build/"five.delivery8").exists())
        if pages is not None:
            require("publication_s" in row, "need the publication clock")
            for node, name in ((1, "rust-bpnode.db"), (5, "rust-bpnode-in.db")):
                path = root/f"runtime/node{node}"/("bplib-storage.db" if lang == "C" else name)
                with path.open("rb") as db:
                    header = db.read(20)
                require(header[:16] == b"SQLite format 3\0" and
                        int.from_bytes(header[16:18], "big") == pages and
                        header[18:20] == b"\x02\x02", "unexpected SQLite page size or journal")
            row["page_bytes"] = pages
        totals = []
        for node in (1, 5):
            raw = (root/f"runtime/node{node}/tx.bin").read_bytes()
            packets = [(n, kind) for t, n, kind, _ in struct.iter_unpack("=4Q", raw)
                       if usage.begin <= t <= usage.end]
            require({3, 8, 9} <= {k for _, k in packets}, "incomplete duplex meter")
            totals.append(sum(n for n, _ in packets))
        row.update(cycle=cycle, medium=medium, load1=load, checkpoint_ms=1000, report_ms=1000,
                   source_bytes=totals[0], sink_bytes=totals[1], **usage.row)
        validate_row({k: str(v) for k, v in row.items()}, COUNT, CHUNK)
    with (build/"native-controls.csv").open("a", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row, lineterminator="\n")
        if not stream.tell():
            writer.writeheader()
        writer.writerow(row)
    print(index, lang, medium, row["file_through_drain_Mbps"], flush=True)


def main():
    """Use one private IPC namespace per endpoint pair."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--index", type=int, choices=range(12), help=argparse.SUPPRESS)
    args = parser.parse_args()
    build = args.build.resolve(strict=True)
    if args.index is not None:
        return run(build, args.index)
    require(not (build/"native-controls.csv").exists(), "use a fresh build")
    for i, _ in enumerate(plan()):
        subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--", sys.executable,
                        str(Path(__file__).resolve()), str(build), "--index", str(i)], check=True)


if __name__ == "__main__":
    main()
