"""Pair old and new native builds and repeat encrypted SQLite cost controls."""
import argparse
import csv
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import compare_ltp_cost as cost
import ltp_file_controls as files


def sizes(lang):
    """Return the previous creation default and the new one for fresh queues."""
    return (4096 if lang == "C" else 2048), 1024


def pairs():
    """Reverse the old/new order across rounds and across implementations."""
    for index, (cycle, lang, medium) in enumerate(files.plan()):
        order = ("base", "current")
        if (cycle == 2) != (lang == "C"):
            order = order[::-1]
        for label in order:
            yield index, label, cycle, lang, medium, sizes(lang)[label == "current"]


def libraries(build, extra):
    """Keep the native libraries paired with their own build."""
    return ":".join(filter(None, map(str, (
        build, build/"native/integration", build/"src/BSL/build/default/src",
        Path(os.environ["QCBOR"])/"lib", extra))))


def probes():
    """Use the same pair order with one custody-on and one custody-off control."""
    for _, label, cycle, lang, medium, pages in pairs():
        yield label, (cycle, lang, "xfs", 1, int(medium == "xfs")), pages


def main():
    """Run the two native controls in separate IPC namespaces, then the component probes."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--child", type=int, choices=range(24), help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    if args.child is not None:
        index, label, _, _, _, pages = list(pairs())[args.child]
        files.run(root/label, index, pages=pages)
        return
    for label in ("base", "current"):
        cost.require((root/label/"five.delivery8").exists() and
                     not (root/label/"native-controls.csv").exists(), "need fresh published builds")
    cost.require(subprocess.check_output(["stat", "-f", "-c", "%T", root], text=True).strip()
                 == "xfs", "need XFS")
    extra = os.environ.get("LD_LIBRARY_PATH", "")
    with (root/"sqlite-probes.csv").open("x", newline="") as stream:
        for i, (_, label, *_) in enumerate(pairs()):
            build = root/label
            os.environ["LD_LIBRARY_PATH"] = libraries(build, extra)
            subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--", sys.executable,
                            str(Path(__file__).resolve()), str(root), "--child", str(i)], check=True)
        # Same diagnostic binary for both sizes. Both paths share Rust Store.
        build = root/"current"
        os.environ["LD_LIBRARY_PATH"] = libraries(build, extra)
        for i, (label, case, pages) in enumerate(probes()):
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                row = cost.measure(build/"ltp-cost", Path(tmp), case, 26000+4*i, pages=pages)
            if i == 0:
                writer = csv.DictWriter(stream, fieldnames=row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            stream.flush()
            print("probe", i, label, case, pages, flush=True)


if __name__ == "__main__":
    main()
