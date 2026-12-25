"""Measure Linux socket efficiency and adjacent-node timing outside the main series."""
import argparse
import csv
from collections import defaultdict
import os
from pathlib import Path
from statistics import median
import struct
import subprocess
import tempfile

from cla_certs import certificates
from compare_cla import PAIRS, SIZE, modes, plan

PAIR = "round source sink cla bytes ns cpu_us rss_kib hwm_kib p50_us p95_us"
HOP = "build edge data_sessions ccs_sessions bytes p50_us p95_us"
IO = "build node rchar wchar syscr syscw read_bytes write_bytes voluntary_ctxt_switches nonvoluntary_ctxt_switches"


def timing(values):
    """Return median and nearest-rank p95 in microseconds."""
    times = sorted(values)
    if not times or times[0] <= 0:
        raise ValueError("missing or inverted timing")
    return round(median(times)/1000, 3), round(times[(95*len(times)-1)//100]/1000, 3)


def pairs(binary, meter, writer, root):
    """Use one CLA for both directions and check each disposable endpoint process."""
    for node in ("10", "50"):
        (root/node).mkdir()
    certificates(root, (10, 50))
    for index, (trial, source, sink, data, ack) in enumerate(plan()):
        if ack != data:
            continue
        with tempfile.TemporaryDirectory(dir=root) as folder:
            work = Path(folder)
            for name, size in (("bcb", 32), ("bib", 64)):
                (work/name).write_bytes(os.urandom(size))
            env = dict(os.environ, LD_PRELOAD=str(meter), CLA_METER="1")
            env.pop("LTP_HOPS", None)
            output = subprocess.check_output(
                [binary, source, sink, data, ack, str(28001+4*index)],
                cwd=work, timeout=20, text=True, env=env)
            ns, cpu, rss, peak, *stamps = map(int, output.split())
            total = sum(size for size, in struct.iter_unpack("=Q", (work/"socket.bin").read_bytes()))
            if total <= SIZE or len(stamps) != 16 or min(ns, cpu, rss) <= 0 or peak < rss:
                raise ValueError("incomplete CLA profile")
            writer.writerow([trial, source, sink, data, total, ns, cpu, rss, peak, *timing(stamps)])


def hops(root, port, count):
    """Match raw LTP sessions across nodes and charge control traffic to the same edge."""
    sessions = defaultdict(list)
    edges = {i: [[], 0, 0] for i in range(1, 5)}
    for node in range(1, 6):
        raw = (root/"run"/f"node{node}"/"socket.bin").read_bytes()
        for size, ns, dest, kind, engine, session in struct.iter_unpack("=6Q", raw):
            sessions[engine, session].append((ns, node, dest, kind, size))
    for packets in sessions.values():
        ordered = sorted(packets)
        start, source, dest, kind, _ = ordered[0]
        edge = dest-port-1
        forward = edge in edges
        if not forward:
            edge -= 10
        if edge not in edges or kind not in (0, 3) or source != edge + int(not forward):
            raise ValueError("unmatched LTP session")
        times, _, _ = edges[edge]
        target = edge + int(forward)
        reports = [t for t, node, _, k, _ in ordered if k == 8 and node == target]
        if not reports or not any(k == 9 and node == source for _, node, _, k, _ in ordered):
            raise ValueError("missing report or report ACK")
        if forward:
            times.append(reports[0]-start)
        else:
            edges[edge][1] += 1
        edges[edge][2] += sum(row[-1] for row in ordered)
    for edge, (times, reverse, total) in edges.items():
        if len(times) < count+1 or not reverse or total <= count*4096:
            raise ValueError("incomplete hop")
        yield edge, len(times), reverse, total, *timing(times)


def table(path):
    """Regenerate the matched-CLA table after checking coverage and measured totals."""
    rows = defaultdict(list)
    with path.open() as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != PAIR.split():
            raise ValueError("wrong profile columns")
        cases = (case for case in plan() if case[3] == case[4])
        for row, (trial, a, b, mode, _) in zip(reader, cases, strict=True):
            if list(row.values())[:4] != [str(trial), a, b, mode]:
                raise ValueError("incorrect CLA grid")
            size, ns, cpu, rss, peak, mid, tail = map(float, list(row.values())[4:])
            if not (size > SIZE and ns > 0 and cpu > 0 and peak >= rss > 0 and tail >= mid > 0):
                raise ValueError("invalid CLA measurement")
            rows[a, b, mode].append((100*SIZE/size, mid, tail, SIZE*8000/ns,
                                     cpu*100000/ns, rss/1024, peak/1024))
    print("| Pair | CLA | Useful % | p50 µs | p95 µs | Mbit/s | CPU % | RSS MiB | HWM MiB |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for a, b in PAIRS:
        for mode in modes((a, b)):
            samples = rows[a, b, mode]
            values = [median(col) for col in zip(*samples)]
            values[-1] = max(s[-1] for s in samples)
            print(f"| {a} → {b} | {mode} | " + " | ".join(f"{v:.2f}" for v in values) + " |")


def main():
    """Use a fresh output path for each measurement, or display a saved pair table."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--meter", type=Path)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--port", type=int, default=31000)
    parser.add_argument("--arm", choices=("C", "Rust"))
    parser.add_argument("--label")
    parser.add_argument("--groups", help="source admission,release caps")
    parser.add_argument("--replies", help="five-node Rust reply count,wait_ms")
    args = parser.parse_args()
    if not args.meter:
        table(args.output)
        return
    meter = args.meter.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as folder, args.output.open("x") as out:
        root = Path(folder).resolve()
        writer = csv.writer(out, lineterminator="\n")
        if args.binary:
            writer.writerow(PAIR.split())
            pairs(args.binary.resolve(strict=True), meter, writer, root)
        else:
            from compare_ltp_five import reply_policy, sql_groups, trial
            if not args.arm or not args.label or not args.build:
                parser.error("hop profiles need --arm, --label and --build")
            samples = {}
            trial(root, args.build.resolve(strict=True), args.port, 1024, args.arm, "live",
                  meter=meter, counters=samples, replies=reply_policy(args.replies), groups=sql_groups(args.groups))
            writer.writerow(HOP.split())
            for row in hops(root, args.port, 1024):
                writer.writerow([args.label, *row])
            with args.output.with_suffix(".io.csv").open("x") as io:
                output = csv.writer(io, lineterminator="\n")
                output.writerow(IO.split())
                for node, stats in samples.items():
                    output.writerow([args.label, node, *(stats[k] for k in IO.split()[2:])])


if __name__ == "__main__":
    main()
