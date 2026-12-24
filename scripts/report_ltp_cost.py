"""Validate and reproduce the AlmaLinux LTP cost and native file tables."""
from collections import defaultdict
import csv
from itertools import product
from math import isclose
from pathlib import Path
from statistics import median

import compare_ltp_cost as cost
from compare_ltp import validate_row
import ltp_file_controls as native

DOCS = Path(__file__).resolve().parents[1]/"docs"
MIB = 1024*1024


def component_rows(path):
    """Reject missing, mixed or reordered cells before calculating contrasts."""
    cells = defaultdict(list)
    with path.open(newline="") as stream:
        for case, row in zip(cost.plan(), csv.DictReader(stream), strict=True):
            actual = (int(row["cycle"]), row["stack"], row["medium"],
                      int(row["encrypted"]), int(row["custody"]))
            cost.require(actual == case, "unexpected component trial")
            cost.validate(row)
            for side in ("tx", "rx"):
                cost.require(0 <= int(row[side+"_storage_bytes"]) and
                             all(0 <= int(row[f"{side}_{k}_ns"]) <= int(row["elapsed_ns"])*1.1
                                 for k in ("bcb", "ccs", "store")), "invalid component counter")
            cells[case[1:]].append(row)
    return cells


def file_rows(path, publication):
    """Check native drain counters, media, timing and optional publication evidence."""
    cells = defaultdict(list)
    with path.open(newline="") as stream:
        for (cycle, lang, medium), r in zip(native.plan(), csv.DictReader(stream), strict=True):
            validate_row(r, native.COUNT, native.CHUNK)
            cost.require((int(r["cycle"]), r["sender"], r["medium"]) == (cycle, lang.lower(), medium)
                         and r["receiver"] == ("C" if lang == "C" else "Rust CPU")
                         and int(r["checkpoint_ms"]) == int(r["report_ms"]) == 1000,
                         "native profile mismatch")
            cost.require(int(r["source_bytes"]) >= int(r["udp_payload_bytes"]) > cost.SIZE
                         and int(r["sink_bytes"]) > 0 and int(r["samples"]) > 0, "duplex evidence")
            cost.require(int(r["write_bytes"]) >= 0 and
                         all(int(r[f"{role}_{stage}_pss_kib"]) > 0
                             for role in ("sender", "receiver") for stage in ("idle", "peak")), "resource evidence")
            cost.require(("publication_s" in r) == publication, "wrong publication profile")
            if publication:
                cost.require(float(r["publication_s"]) > 0 and
                             isclose(float(r["through_both_s"]), max(float(r["publication_s"]),
                                     float(r["release_to_custody_drain_s"]))), "completion time")
            cells[lang, medium].append(r)
    return cells


def file_table(cells, publication):
    """Report application completion separately from source custody drain."""
    print("| Stack | Medium | Drain Mbps | Both Mbps | Tx / Rx CPU % | CPU s/MiB | Ready / peak MiB | Useful % | Writes MiB |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for lang, medium in product(("C", "Rust"), ("xfs", "tmpfs")):
        rows = cells[lang, medium]

        def mid(fn):
            """Take medians of per-run ratios."""
            return median(fn(r) for r in rows)

        drain = mid(lambda r: float(r["file_through_drain_Mbps"]))
        rate = f'{mid(lambda r: cost.SIZE*8e-6/float(r["through_both_s"])):.3f}' if publication else "—"
        tx, rx = (mid(lambda r: float(r[role+"_cpu_pct"])) for role in ("sender", "receiver"))
        cpu = mid(lambda r: (float(r["sender_cpu_ms"])+float(r["receiver_cpu_ms"]))/4000)
        idle = mid(lambda r: (int(r["sender_idle_pss_kib"])+int(r["receiver_idle_pss_kib"]))/1024)
        peak = max((int(r["sender_peak_pss_kib"])+int(r["receiver_peak_pss_kib"]))/1024 for r in rows)
        eff = mid(lambda r: 100*cost.SIZE/(int(r["source_bytes"])+int(r["sink_bytes"])))
        writes = mid(lambda r: int(r["write_bytes"])/MIB)
        print(f"| {lang} | {medium} | {drain:.3f} | {rate} | {tx:.1f} / {rx:.1f} | {cpu:.3f} | "
              f"{idle:.2f} / {peak:.2f} | {eff:.2f} | {writes:.2f} |")


def component_table(cells):
    """Give both node costs, adjacent latency, efficiency, memory and I/O per profile."""
    print("| Stack | Store | AES | CT | Mbps | Tx / Rx CPU % | CPU ms/MiB | p50 / p95 µs | Useful % | Ready / peak MiB | Writes MiB |")
    print("| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for key in product(("C", "Rust"), cost.MEDIA, (0, 1), (0, 1)):
        lang, medium, aes, custody = key
        rows = cells[key]

        def mid(fn):
            """Summarize the three observations in a single cell."""
            return median(fn(r) for r in rows)

        def both(r, field):
            """Sum the two independent endpoint counters."""
            return int(r["tx_"+field])+int(r["rx_"+field])

        rate = mid(lambda r: cost.SIZE*8000/int(r["elapsed_ns"]))
        tx, rx = (mid(lambda r: 100*int(r[role+"_cpu_ns"])/int(r["elapsed_ns"])) for role in ("tx", "rx"))
        cpu = mid(lambda r: both(r, "cpu_ns")/4e6)
        p50, p95 = (mid(lambda r: float(r[k])/1000) for k in ("p50_ns", "p95_ns"))
        eff = mid(lambda r: 100*cost.SIZE/both(r, "udp_bytes"))
        idle = mid(lambda r: both(r, "idle_kib")/1024)
        peak = max(both(r, "peak_kib")/1024 for r in rows)
        writes = mid(lambda r: both(r, "storage_bytes")/MIB)
        print(f"| {lang} | {medium} | {aes} | {custody} | {rate:.3f} | {tx:.1f} / {rx:.1f} | {cpu:.2f} | "
              f"{p50:.1f} / {p95:.1f} | {eff:.2f} | {idle:.2f} / {peak:.2f} | {writes:.2f} |")


def effects(cells):
    """Change one factor while keeping the other two in the stated configuration."""
    print("| Change | C Mbps before → after | C Δ ms | Rust Mbps before → after | Rust Δ ms |")
    print("| --- | ---: | ---: | ---: | ---: |")
    for title, before, after in [
        ("AES alone, RAM", ("none", 0, 0), ("none", 1, 0)),
        ("Signed custody alone, RAM", ("none", 0, 0), ("none", 0, 1)),
        ("SQLite in RAM, AES + custody", ("none", 1, 1), ("memory", 1, 1)),
        ("Durable SQLite, AES + custody", ("memory", 1, 1), ("xfs", 1, 1)),
        ("AES with durable custody", ("xfs", 0, 1), ("xfs", 1, 1)),
        ("Signed custody with AES on XFS", ("xfs", 1, 0), ("xfs", 1, 1)),
    ]:
        entries = []
        for lang in ("C", "Rust"):
            a, b = (median(int(r["elapsed_ns"]) for r in cells[(lang, *k)]) for k in (before, after))
            entries.append(f"{cost.SIZE*8000/a:.3f} → {cost.SIZE*8000/b:.3f} | {(b-a)/1e6:+.1f}")
        print(f"| {title} | " + " | ".join(entries) + " |")


def report(directory=DOCS):
    """Regenerate the published tables from the three raw CSVs."""
    cells = component_rows(directory/"alma-ltp-isolation.csv")
    effects(cells)
    print()
    file_table(file_rows(directory/"alma-ltp-isolation-published.csv", True), True)
    print()
    file_table(file_rows(directory/"alma-ltp-isolation-native.csv", False), False)
    print()
    component_table(cells)


if __name__ == "__main__":
    report()
