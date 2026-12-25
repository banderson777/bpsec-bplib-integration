"""Check the mission evidence and reproduce the published rover tables."""
import json
from math import isclose, isfinite
from pathlib import Path
from statistics import median
import sys

RAW = Path(__file__).resolve().parents[1]/"docs/alma-rover.jsonl"
FLOWS = {"science": ("20 → 50",), "suit": ("10 → 20", "20 → 40"), "command": ("50 → 20",)}


def check(ok):
    """Fail even when Python assertions are disabled."""
    if not ok:
        raise ValueError("inconsistent rover evidence")


def verified(rows, window=False):
    """Require every scheduled control, four observed links and completed restarts."""
    jobs = [(cycle, build, mode) for cycle in (1, 2, 3)
            for build in (("C", "Rust") if cycle != 2 else ("Rust", "C"))
            for mode in (("negative", "live", "restart") if cycle == 1 else ("live", "restart"))]
    if window:
        jobs = [(c, "C", m) for c in (1, 2, 3) for m in ("live", "restart")]
    for row, job in zip(rows, jobs, strict=True):
        check((row["cycle"], row["build"], row["mode"]) == job)
        check(row.get("suit_window") == (64 if window else None))
        if row["mode"] == "negative":
            check(row["command_delivered"] == 0 and all(row[k] is True for k in
                  ("custody_retained", "bad_command_rejected", "bad_ccs_rejected")))
            continue
        check(row["timers_ms"] == [1000]*3 and set(row["flows"]) == set(FLOWS))
        check(0 < row["idle_kib"] <= row["peak_kib"] and 3 <= row["threads"]
              and 0 < row["cpu_s"] <= row["all_cpu_s"] < float("inf"))
        check(0 < row["wall_s"] < 120 and 0 <= row["load"] < float("inf"))
        check(min(row[k] for k in ("blocked", "busy", "refused")) >= 0)
        if row["mode"] == "restart":
            check(row["retained"] >= 4 and row["offline_s"] >= 2 and row["recovery_s"] > 0)
            check(row["recovery_s"]+row["offline_s"] < row["flows"]["suit"]["seconds"])
        else:
            check(row["retained"] == row["recovery_s"] == row["offline_s"] == 0)
        check(isclose(row["cpu_s"], sum(flow["cpu_s"] for flow in row["flows"].values())))
        for key, flow in row["flows"].items():
            size, count = (16384, 65) if key == "command" else (4194304, 1025)
            check(flow["bytes"] == size and isclose(flow["mbps"]*flow["seconds"], size*8e-6))
            check(0 < flow["first_ms"] <= flow["seconds"]*1000 <= row["wall_s"]*1000
                  and flow["writes"] > 0 and flow["cpu_s"] > 0)
            check(len(flow["links"]) == len(FLOWS[key]))
            for n, link in enumerate(flow["links"], 1):
                check(link["edge"] == n and link["data"] >= link["observed"] >= count
                      and 0 < link["overlapping"] <= link["data"] and link["replies"] > 0)
                check(0 < link["p50_ms"] <= link["p95_ms"] and isfinite(link["p95_ms"]))
                check(link["packet_bytes"] > size and
                      isclose(link["useful_pct"]*link["packet_bytes"], size*100))
    return rows


def report(path=RAW, control=RAW.with_name("alma-rover-window.jsonl")):
    """Use per-trial ratios before medians and the highest sampled memory peak."""
    rows = verified([json.loads(line) for line in path.read_text().splitlines()])
    tuned = verified([json.loads(line) for line in control.read_text().splitlines()], True)
    rates, resources, hops = [], [], []
    for mode in ("live", "restart"):
        for lang in ("C", "Rust", "C 64"):
            group = ([r for r in tuned if r["mode"] == mode] if lang == "C 64" else
                     [r for r in rows if r["build"] == lang and r["mode"] == mode])

            def mid(fn):
                """Median across a matched group of three."""
                return median(fn(r) for r in group)

            prefix = f"| {mode} | {lang} |"
            s = [r["flows"]["science"]["mbps"] for r in group]
            t = [r["flows"]["suit"]["mbps"] for r in group]
            cmd = [r["flows"]["command"] for r in group]
            recovery = f'{mid(lambda r: r["recovery_s"]):.3f}' if mode == "restart" else "—"
            rates.append(f"{prefix} {median(s):.3f} ({min(s):.2f}–{max(s):.2f}) | "
                         f"{median(t):.3f} ({min(t):.2f}–{max(t):.2f}) | "
                         f"{median(c['first_ms'] for c in cmd):.1f} | "
                         f"{median(c['seconds'] for c in cmd)*1000:.1f} | "
                         f"{median(c['mbps'] for c in cmd):.3f} | {recovery} |")
            cpu = mid(lambda r: r["cpu_s"]/r["wall_s"]*100)
            all_cpu = mid(lambda r: r["all_cpu_s"]/r["wall_s"]*100)
            writes = mid(lambda r: sum(v["writes"] for v in r["flows"].values())/2**20)
            ready = mid(lambda r: r["idle_kib"]/1024)
            peak = max(r["peak_kib"] for r in group)/1024
            resources.append(f"{prefix} {cpu:.1f} | {all_cpu:.1f} | {mid(lambda r:r['cpu_s']):.3f} | "
                             f"{ready:.2f} / {peak:.2f} | {writes:.2f} | {mid(lambda r:r['wall_s']):.3f} |")
            for f, names in FLOWS.items():
                for j, name in enumerate(names):
                    records = [r["flows"][f]["links"][j] for r in group]
                    p50, p95, ratio = (median(e[k] for e in records)
                                       for k in ("p50_ms", "p95_ms", "useful_pct"))
                    hops.append(f"{prefix} {name} | {p50:.3f} | {p95:.3f} | {ratio:.2f} | "
                                f"{min(e['overlapping'] for e in records)} |")
    print("| Mode | Stack | Science Mbps (range) | Suit Mbps (range) | First command ms | Burst ms | Command Mbps | Recovery s |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    print(*rates, sep="\n")
    print("\n| Mode | Stack | Rover CPU % | All CPU % | Rover CPU s | Ready / peak PSS MiB | Rover writes MiB | Drain s |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    print(*resources, sep="\n")
    print("\n| Mode | Stack | IPN hop | p50 ms | p95 ms | Useful % | Min concurrent starts |")
    print("| --- | --- | --- | ---: | ---: | ---: | ---: |")
    print(*hops, sep="\n")


if __name__ == "__main__":
    report(*(Path(arg) for arg in sys.argv[1:]))
