"""Validate a full compare_x25.py CSV and print the two results tables."""
import argparse
import csv
import itertools
import math
from pathlib import Path
from statistics import median


def require(ok, message):
    """Fail even when python runs with optimizations."""
    if not ok:
        raise ValueError(message)


def read_trials(path, require_rx=False):
    """Require a complete, balanced and internally consistent set of trials."""
    arms = ("c", "cpu", "gpu")
    groups = {}
    samples = {}
    with Path(path).open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(len(rows) == 108, "expected 108 trials")
    # The original source-only CSV predates receive counters.
    rx_fields = {f"cuda_rx{i}" for i in range(2, 6)}
    present = rx_fields.intersection(rows[0])
    require(present == rx_fields or (not present and not require_rx), "missing receiver counters")
    total = int(rows[0]["kib"]) * int(rows[0]["bundles"])
    require(total >= 8192 and total % 8192 == 0, "invalid transfer size")
    expected = itertools.product(enumerate(itertools.permutations(arms), 1),
                                 (64, 1024, 4096), ("live", "hold"), (1, 2, 3))
    for row, ((trial, order), size, profile, pos) in zip(rows, expected):
        arm = order[pos-1]
        require((int(row["trial"]), int(row["position"]), int(row["kib"]), row["profile"], row["arm"])
                == (trial, pos, size, profile, arm), "unexpected run order")
        require(int(row["bundles"]) * size == total, "inconsistent transfer size")
        digest = row["sample_sha256"]
        require(len(bytes.fromhex(digest)) == 32 and digest == samples.setdefault(size, digest),
                "wire images differ")
        require(int(row["cuda_batches"]) == (total // 4096 if arm == "gpu" else 0),
                "wrong number of CUDA batches")
        for field in present:
            require(int(row[field]) == (int(row["bundles"]) // max(1, 1024 // size) if arm == "gpu" else 0),
                    f"inconsistent {field} count")
        fields = ("seconds", "mib_s", "first_ms", "p50_ms", "p95_ms", "max_ms", "cpu_pct",
                  "cpu_s_gib", "encode_ms", *(f"cpu{i}_ms" for i in range(1, 6)))
        if profile == "hold":
            fields += ("resume_ms", "drain_ms")
        else:
            require(not row["resume_ms"] and not row["drain_ms"], "unexpected hold")
        data = {field: float(row[field]) for field in fields}
        require(all(math.isfinite(x) and x > 0 for x in data.values()), "invalid metric")
        require(data["p50_ms"] <= data["p95_ms"] <= data["max_ms"], "bad quantile order")
        cpu = sum(data[f"cpu{i}_ms"] for i in range(1, 6)) / 1000
        for key, value in (("mib_s", total/1024/data["seconds"]),
                           ("cpu_pct", 100*cpu/data["seconds"]),
                           ("cpu_s_gib", cpu*1024*1024/total)):
            require(math.isclose(data[key], value, rel_tol=0.0001), f"inconsistent {key}")
        groups.setdefault((profile, size, arm), []).append(data)
    return groups


def tables(groups):
    """Show per-cell medians and the full observed throughput range."""
    for profile in ("live", "hold"):
        print("## " + ("Continuous forwarding" if profile == "live" else "250 ms hold") + "\n")
        header = "| Payload | Build | MiB/s | Range | First ms | p50 ms | p95 ms | CPU % | CPU s/GiB | Source CPU ms | Encode ms |"
        if profile == "hold":
            header += " Resume ms | Drain ms |"
        print(header)
        print("| --- | --- |" + " ---: |" * (header.count("|")-3))
        for (scenario, size, arm), runs in groups.items():
            if scenario != profile:
                continue
            label = {"cpu": "Rust CPU", "gpu": "Rust GPU", "c": "C"}[arm]
            payload = "64 KiB" if size == 64 else f"{size//1024} MiB"
            rates = [r["mib_s"] for r in runs]
            keys = ["first_ms", "p50_ms", "p95_ms", "cpu_pct", "cpu_s_gib", "cpu1_ms", "encode_ms"]
            if profile == "hold":
                keys.extend(("resume_ms", "drain_ms"))
            values = " | ".join(f"{median(r[k] for r in runs):.2f}" for k in keys)
            print(f"| {payload} | {label} | {median(rates):.1f} | {min(rates):.1f}-{max(rates):.1f} | {values} |")
        print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-rx", action="store_true", help="require receive-side CUDA counters")
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    tables(read_trials(args.csv, args.require_rx))
