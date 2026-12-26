# SPDX-License-Identifier: Apache-2.0
"""Compare bounded durable source and custody groups on XFS with both file endpoints."""
import argparse
import csv
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

from compare_ltp import require
import ltp_file_controls as native


def plan():
    """Bracket the old binaries with a seeded shuffle and alternate endpoint order."""
    for cycle in range(1, 4):
        sizes = [(0, 0), (1, 1), (1, 8), (8, 1), (4, 4), (8, 8), (16, 16), (32, 32), (64, 64)]
        random.Random(20261225+cycle).shuffle(sizes)
        for n, (admit, release) in enumerate(sizes):
            for lang in (("C", "Rust") if (cycle+n) % 2 else ("Rust", "C")):
                # Hold the receiver policy fixed throughout the SQL sweep.
                rust = lang == "Rust"
                yield (cycle, lang, admit, min(release, 32) if rust else release,
                       8 if rust and admit else 0, 25 if rust and admit else 0)


def paired_plan():
    """Compare the same caps across revisions and a serial control in alternating order."""
    for cycle in range(1, 4):
        variants = [('old', 1), ('old', 8), ('opt', 8)]
        variants = variants[cycle-1:] + variants[:cycle-1]
        for build, cap in variants:
            for lang in (('C', 'Rust') if cycle != 2 else ('Rust', 'C')):
                yield build, (cycle, lang, cap, cap, 8 if lang == 'Rust' else 0,
                              25 if lang == 'Rust' else 0)


def run(root, target, index, paired=False, delivery=None):
    """Collect one trial with an isolated cFS namespace and sync traces on tmpfs."""
    if paired:
        revision, settings = delivery[:2] if delivery else list(paired_plan())[index]
        cycle, lang, admit, release, replies, wait = settings
        build = root/revision
    else:
        cycle, lang, admit, release, replies, wait = list(plan())[index]
        build = root/("current" if admit else "base")
    require((build/"five.delivery8").exists(), "publication clock required")
    os.environ["LD_LIBRARY_PATH"] = ":".join(map(str, (
        build, build/"native/integration", build/"src/BSL/build/default/src",
        Path(os.environ["QCBOR"])/"lib", os.environ.get("LD_LIBRARY_PATH") or "/usr/lib64")))
    with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
        for node in ("1", "5"):
            (Path(tmp)/node).touch(mode=0o600, exist_ok=False)
        profile = cycle, lang, (admit, release, replies, wait, Path(tmp))
        row = native.run(build, index, pages=1024, profile=profile)
    if paired:
        row.update(revision=revision, license="Apache-2.0")
    if delivery:
        row.update(file_group=delivery[2])
    with target.open("a", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row, lineterminator="\n")
        if not stream.tell():
            writer.writeheader()
        writer.writerow(row)
    rate = 8e-6*row["file_bytes"]/row["through_both_s"]
    print(index, lang, admit, release, round(rate, 3), row["tx_syncs"], row["rx_syncs"], flush=True)


def main():
    """Use fresh output and stop on any missing security or performance evidence."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--index", type=int, choices=range(len(list(plan()))), help=argparse.SUPPRESS)
    parser.add_argument("--paired-storage", action="store_true",
                        help="compare old/ and opt/ native builds on identical encrypted files")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root/("paired.csv" if args.paired_storage else "groups.csv")
    count = len(list(paired_plan() if args.paired_storage else plan()))
    if args.index is not None:
        require(args.index < count, "index")
        return run(root, target, args.index, args.paired_storage)
    require(not target.exists(), "use a fresh result directory")
    for index in range(count):
        subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--", sys.executable,
                        str(Path(__file__).resolve()), str(root), "--index", str(index),
                        *(["--paired-storage"] if args.paired_storage else [])], check=True)


if __name__ == "__main__":
    main()
