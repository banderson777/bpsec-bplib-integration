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


def read(path, nested, require_clean_ccs=False, require_gpu_gcm=False,
         require_batch=False, scalar_control=False):
    """Check trial identity, controller clocks, CPU accounting and CUDA counts."""
    with path.open(newline="") as stream:
        raw = list(csv.DictReader(stream))
    repeats = 1 if nested else 3
    check(not (require_batch and scalar_control), "incompatible batch and control flags")
    arms = ("gpu",) if scalar_control else ARMS
    width = len(arms)
    check(len(raw) == repeats*2*width, "incomplete results")
    check(len({r["sha256"] for r in raw}) == 1 and len(bytes.fromhex(raw[0]["sha256"])) == 32,
          "workloads differ")
    groups = {(m, a): [] for m in MODES for a in arms}
    for i, row in enumerate(raw):
        trial = i//(2*width)
        arm = arms[(trial+i) % width]
        mode = MODES[(i//width) % 2]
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
        required = require_gpu_gcm or require_batch or scalar_control
        if required or "gcm_tx" in row or "gcm_rx" in row:
            expected = 2*(r["segments"]+1) if arm == "gpu" else 0
            allowed = {expected} if required else {0, expected}
            replay = r.get("ack0_replays", 0)
            check(replay == 0 or (replay == 1 and mode == "gap" and arm == "gpu"
                  and r.get("gcm_tx") == expected), "invalid GCM replay count")
            check(r.get("gcm_tx") in allowed and r.get("gcm_rx") == r["gcm_tx"] + 2*replay,
                  "missing or unexpected GCM launch counts")
        if require_batch or scalar_control or "launches_tx" in row or "launches_rx" in row:
            check("ack0_replays" in r, "missing ACK replay evidence")
            window = r.get("window")
            check(window == 0 if arm == "c" else window in (1, 16), "invalid final hop window")
            if (require_batch or scalar_control) and arm != "c":
                check(window == 16, "mismatched final hop window")
            tx, rx = r.get("launches_tx"), r.get("launches_rx")
            check(tx is not None and rx is not None and tx.is_integer() and rx.is_integer(),
                  "missing or fractional CUDA launch counts")
            targets = r["gcm_tx"]
            if arm == "gpu" and (require_batch or (window == 16 and not scalar_control)):
                count = int(r["segments"])+1
                prefix = int(mode == "gap")
                check(targets == 2*count and tx == prefix+math.ceil((count-prefix)/16),
                      "wrong source batch count")
                check(max(tx, math.ceil(r["gcm_rx"]/32)) <= rx < count, "no multi-bundle receive batching or invalid count")
            else:
                check(tx == targets and rx == r["gcm_rx"], "unexpected CUDA batching")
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
        label = LABELS[arm]
        if arm == "gpu" and runs[0].get("window") == 16:
            label = "Rust GPU scalar" if runs[0]["launches_tx"] == runs[0]["gcm_tx"] else "Rust GPU batch"
        prefix = f"| {mode} | {label} | {median(rates):.1f} |"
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
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--require-batch", action="store_true",
                       help="verify matched Rust windows and multi-bundle AES-GCM launches")
    group.add_argument("--scalar-control", action="store_true",
                       help="verify a separate window-matched GPU control file")
    options = parser.parse_args()
    tables(read(options.csv, options.nested, options.require_clean_ccs, options.require_gpu_gcm,
                options.require_batch, options.scalar_control),
           options.nested)
