"""Measure two loopback BP nodes with independently selected data and CCS links."""
import argparse
import csv
from itertools import product
import os
from pathlib import Path
import random
from statistics import median
import subprocess
import tempfile

from cla_certs import certificates

MODES = ("udp", "stcp", "v4", "epp", "ltp", "ltpepp")
PAIRS = tuple(product(("C", "Rust"), repeat=2))
FIELDS = ("trial", "source", "sink", "data", "ccs", "payload_bytes", "elapsed_ns")
SIZE = 16 * 4096
ROUNDS = 3


def modes(pair):
    """The authenticated TCPCLv4 TLS adapter exists only for Rust endpoints."""
    return MODES + ("tls",) if pair == ("Rust", "Rust") else MODES


def plan():
    """Use one off control per outduct because it never opens a reverse BP link."""
    for trial in range(1, ROUNDS + 1):
        cells = [(trial, *pair, data, ack) for pair in PAIRS
                 for data, ack in product(modes(pair), ("off", *modes(pair)))]
        random.Random(9171 + trial).shuffle(cells)
        yield from cells


def run(binary, output):
    """Run fresh endpoint pairs in private directories and retain only checked times."""
    with tempfile.TemporaryDirectory(dir=output.parent) as folder, output.open("x", newline="") as f:
        root = Path(folder)
        for node in ("10", "50"):
            (root / node).mkdir()
        certificates(root, (10, 50))
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        for index, case in enumerate(plan()):
            with tempfile.TemporaryDirectory(dir=root) as work:
                for name, size in (("bcb", 32), ("bib", 64)):
                    (Path(work) / name).write_bytes(os.urandom(size))
                command = [binary, *case[1:], str(18001 + index * 4)]
                result = subprocess.run(command, check=True, stdout=subprocess.PIPE,
                                        cwd=work, timeout=20, text=True)
                writer.writerow((*case, SIZE, int(result.stdout)))
                f.flush()


def report(path):
    """Reject incomplete grids or invalid counters before calculating median goodput."""
    rates = {}
    with path.open(newline="") as f:
        reader = csv.reader(f)
        if tuple(next(reader)) != FIELDS:
            raise ValueError("unexpected CLA columns")
        for case, row in zip(plan(), reader, strict=True):
            if tuple(row[:5]) != tuple(map(str, case)) or len(row) != 7:
                raise ValueError(f"unexpected case in row {reader.line_num}")
            elapsed = int(row[-1])
            if int(row[-2]) != SIZE or not 0 < elapsed < 20_000_000_000:
                raise ValueError("invalid trial measurement")
            rates.setdefault(case[1:], []).append(SIZE * 8000 / elapsed)
    for pair in PAIRS:
        columns = ("off", *modes(pair))
        print(f"### {pair[0]} → {pair[1]}\n")
        print("| Data | " + " | ".join(columns) + " |")
        print("| --- |" + " ---: |" * len(columns))
        for mode in modes(pair):
            cells = (median(rates[pair + (mode, ack)]) for ack in columns)
            print(f"| {mode} | " + " | ".join(f"{v:.3f}" for v in cells) + " |")
        print()


def main():
    """Collect a new matrix or validate and reproduce the tables from an existing one."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--binary", type=Path, help="run the compiled pair driver into a fresh CSV")
    args = parser.parse_args()
    if args.binary:
        run(args.binary.resolve(strict=True), args.csv)
    report(args.csv)


if __name__ == "__main__":
    main()
