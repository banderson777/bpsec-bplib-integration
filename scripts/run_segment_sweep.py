"""Run encrypted large-segment trials serially in a rotating arm order."""
import argparse
import csv
from pathlib import Path
import subprocess
import sys

from compare_secure import require


def plan(nested, confirm=False):
    """Yield trial identity in fixed execution order for running and checking."""
    if confirm:
        require(not nested, "confirmation uses standard input")
        require(confirm in (1, 4, 16), "unexpected confirmation batch")
        pair = [("cpu", 0), ("gpu", int(confirm))]
        for trial in range(1, 9):
            for arm, batch in pair:
                yield 256, trial, "live", arm, batch
            pair.reverse()
        return
    arms = [("c", 0), ("cpu", 0), ("gpu", 1), ("gpu", 4), ("gpu", 16)]
    for index, size in enumerate((16, 64, 256, 1024)):
        for trial in range(1, 2 if nested else 4):
            for offset, mode in enumerate(("live", "gap")):
                start = (index + 2*(trial-1) + offset) % len(arms)
                for arm, batch in arms[start:] + arms[:start]:
                    yield size, trial, mode, arm, batch


def read_rows(path, nested, confirm=False):
    """Reject reordered, duplicated or foreign rows before resuming."""
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    order = list(plan(nested, confirm))
    require(len(rows) <= len(order), "extra measurements")
    for row, (size, trial, mode, arm, batch) in zip(rows, order):
        require((int(row["segment_bytes"]), int(row["trial"]), row["mode"], row["arm"],
                 int(row["batch_size"])) == (1024*size, trial, mode, arm, batch)
                and ("serial_s" in row) == nested and None not in row and None not in row.values(),
                f"unexpected trial at {path} {size}/{trial}/{mode}/{arm}/{batch}")
    return rows


def add_confirmation_options(group):
    """Keep the original cap-one command and allow other sweep configurations."""
    group.add_argument("--confirm", action="store_const", const=1, help="repeat 256 KiB CPU vs GPU 1")
    group.add_argument("--confirm-batch", dest="confirm", type=int, choices=(1, 4, 16),
                       help="repeat 256 KiB live pairs with the selected GPU cap")


def main():
    """Use a private fresh build directory and retain runtime evidence for audit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--resume", action="store_true")
    add_confirmation_options(parser.add_mutually_exclusive_group())
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    build = args.build.resolve()
    require(all((build / marker).is_file() for marker in
                ("large.enabled", "gpu/gcm.enabled", "gpu/batch.enabled")), "wrong build profile")
    port = args.port if args.port is not None else (27000 if args.confirm else 25000)
    confirmation = "confirm.csv" if args.confirm == 1 else f"confirm-{args.confirm}.csv"
    files = [confirmation] if args.confirm else ["sweep.csv", "sweep-x25.csv"]
    for name in files:
        nested = name == "sweep-x25.csv"
        path = build / name
        require(args.resume or not path.exists(), "use a fresh directory or --resume")
        existing = read_rows(path, nested, args.confirm) if path.exists() else []
        if existing:
            require(("streams" in existing[0]) == (build / "gpu/streams.enabled").is_file(),
                    "cannot resume across CUDA stream profiles")
            require(("pipeline_hops" in existing[0]) == (build / "gpu/pipeline.enabled").is_file(),
                    "cannot resume across pipeline profiles")
        skip = len(existing)
        driver = Path(__file__).with_name("secure_x25.py" if nested else "compare_secure.py")
        for index, (size, trial, mode, arm, batch) in enumerate(plan(nested, args.confirm)):
            port += 10
            if index < skip:
                continue
            print(path.name, index+1, size, trial, mode, arm, batch, flush=True)
            cmd = [sys.executable, driver, build]
            if nested:
                cmd.append(build / "apps")
            cmd.extend([arm, mode, path, "--port", str(port), "--trial", str(trial),
                        "--segment-kib", str(size)])
            if not nested:
                cmd.extend(["--segments", str(32768 // size)])
            if batch:
                cmd.extend(["--batch-size", str(batch)])
            subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
