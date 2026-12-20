"""Check balanced WSL mission results and regenerate the Markdown tables."""
import argparse
import csv
import math
from pathlib import Path
from statistics import median

ARMS = ("c", "cpu", "gpu")
MODES = ("live", "gap")
LABELS = {"c": "C", "cpu": "Rust CPU", "gpu": "Rust GPU build"}


def check(ok, message):
    """Keep evidence checks enabled with any Python optimization level."""
    if not ok:
        raise ValueError(message)


def read(path, nested, require_clean_ccs=False, require_gpu_gcm=False):
    """Check trial identity, controller clocks, CPU accounting and CUDA counts."""
    with path.open(newline="") as stream:
        raw = list(csv.DictReader(stream))
    repeats = 1 if nested else 3
    check(len(raw) == repeats*6, "incomplete results")
    check(len({r["sha256"] for r in raw}) == 1 and len(bytes.fromhex(raw[0]["sha256"])) == 32,
          "workloads differ")
    groups = {(m, a): [] for m in MODES for a in ARMS}
    for i, row in enumerate(raw):
        trial = i//6
        arm = ARMS[(trial+i%3) % 3]
        mode = MODES[(i//3) % 2]
        check((row["arm"], row["mode"], int(row["trial"])) == (arm, mode, trial+1), "wrong order")
        r = {k: float(v) for k, v in row.items() if k not in ("arm", "mode", "sha256") and v}
        check(all(math.isfinite(v) and v >= 0 for v in r.values()), "invalid measurement")
        check(r["segments"] == (2049 if nested else 1024), "unexpected size")
        check(0 < r["first_ms"]/1000 <= r["seconds"] <= r["drain_s"], "milestone order")
        if mode == "gap":
            check(r["offline_s"] >= 10 and r["survived"] >= 4, "missing restart evidence")
            check(0 < r["recovery_s"] < r["seconds"] - r["offline_s"], "invalid recovery")
        else:
            check("recovery_s" not in r and r["offline_s"] == r["survived"] == 0, "unexpected outage")
        cpu = sum(r[f"cpu{n}_s"] for n in range(1, 6))
        for key, expected in (("kib_s", 4*r["segments"]/r["seconds"]),
                              ("cpu_pct", 100*cpu/r["seconds"]),
                              ("cpu_s_mib", cpu*256/r["segments"])):
            check(math.isclose(r[key], expected, rel_tol=1e-5), f"bad {key}")
        if arm == "c":
            check(all(r[f"missing_seq{n}"].is_integer() for n in range(1, 6)), "C signal counters")
            if require_clean_ccs:
                check(not any(r[f"missing_seq{n}"] for n in range(1, 6)), "C custody lookup errors")
        else:
            check(r["archived_frames"] == r["segments"] + 1, "missing Rust archive evidence")
        if require_gpu_gcm or "gcm_tx" in row or "gcm_rx" in row:
            expected = 2*(r["segments"]+1) if arm == "gpu" else 0
            allowed = {expected} if require_gpu_gcm else {0, expected}
            check(r.get("gcm_tx") in allowed and r.get("gcm_tx") == r.get("gcm_rx"),
                  "missing or unexpected GCM launch counts")
        if nested:
            check(r["wire_bytes"] == 8389064, "unexpected application stream")
            check((r["cuda_tx"], r["cuda_rx"]) == ((2, 8) if arm == "gpu" else (0, 0)),
                  "missing or unexpected GPU work")
            serial = r["seconds"] + (r["app_tx_ms"] + r["app_rx_ms"])/1000
            check(math.isclose(r["serial_s"], serial, abs_tol=1e-6)
                  and math.isclose(r["serial_kib_s"], 8192/serial, rel_tol=1e-5), "serial time")
        groups[mode, arm].append(r)
    return groups


def tables(groups, nested):
    """Separate mission-only medians from one-pass application timings."""
    if nested:
        print("| Contact | Build | Mission KiB/s | Encode ms | Check ms | Serial KiB/s | CPU % | Recovery s |")
        print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    else:
        print("| Contact | Build | KiB/s | Range | First ms | EOF s | Drained s | CPU % | CPU s/MiB | Recovery s |")
        print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for (mode, arm), runs in groups.items():
        def mid(key):
            """Take medians within a single workload and contact mode."""
            return median(r[key] for r in runs)

        rates = [r["kib_s"] for r in runs]
        recovery = f"{mid('recovery_s'):.3f}" if mode == "gap" else "-"
        prefix = f"| {mode} | {LABELS[arm]} | {median(rates):.1f} |"
        if nested:
            print(f"{prefix} {mid('app_tx_ms'):.2f} | {mid('app_rx_ms'):.2f} | "
                  f"{mid('serial_kib_s'):.1f} | {mid('cpu_pct'):.1f} | {recovery} |")
        else:
            print(f"{prefix} {min(rates):.1f}-{max(rates):.1f} | {mid('first_ms'):.1f} | "
                  f"{mid('seconds'):.3f} | {mid('drain_s'):.3f} | {mid('cpu_pct'):.1f} | "
                  f"{mid('cpu_s_mib'):.3f} | {recovery} |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--nested", action="store_true")
    parser.add_argument("--require-clean-ccs", action="store_true",
                        help="reject C sequence lookup errors in the measured trials")
    parser.add_argument("--require-gpu-gcm", action="store_true",
                        help="require one CUDA transform per encrypted target at both endpoints")
    options = parser.parse_args()
    tables(read(options.csv, options.nested, options.require_clean_ccs, options.require_gpu_gcm),
           options.nested)
