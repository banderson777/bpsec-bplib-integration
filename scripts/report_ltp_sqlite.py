"""Check and summarize the paired SQLite LTP measurements."""
from collections import defaultdict
import csv
from statistics import median

import compare_ltp_sqlite as bench
import report_ltp_cost as tables
from compare_ltp_cost import require, SIZE


def read_probes(path):
    """Require paired page sizes and complete encrypted control evidence."""
    cells = defaultdict(list)
    with path.open(newline="") as stream:
        for (label, case, pages), row in zip(bench.probes(), csv.DictReader(stream), strict=True):
            tables.cost.validate(row)
            require((int(row["cycle"]), row["stack"], row["medium"], int(row["encrypted"]),
                     int(row["custody"])) == case and int(row["page_bytes"]) == pages,
                    "wrong probe profile")
            require(all(0 < int(row[f"{role}_{field}_ns"]) < int(row["elapsed_ns"])
                        for role in ("tx", "rx") for field in ("store", "bcb")), "component timers")
            cells[case[1], case[-1], label].append(row)
    return cells


def native(path, current):
    """Keep the observed page policy and medium tied to the correct native build."""
    cells = tables.file_rows(path, True)
    for (lang, medium), rows in cells.items():
        for r in rows:
            require(int(r["page_bytes"]) == bench.sizes(lang)[current], "wrong native page size")
            require(medium != "xfs" or int(r["write_bytes"]) > 0, "missing disk writes")
    return cells


def report(directory=tables.DOCS):
    """Recreate the two native tables and encrypted diagnostic controls."""
    for current, label in enumerate(("base", "current")):
        cells = native(directory/f"alma-ltp-sqlite-{label}.csv", current)
        tables.file_table(cells, True)
        print()
        print("| Stack | Medium | Page B | Mbps range | Checkpoint ACK ms | Traces | Writes / payload |")
        print("| --- | --- | ---: | ---: | ---: | ---: | ---: |")
        for (lang, medium), rows in sorted(cells.items()):
            rates = [SIZE*8e-6/float(r["through_both_s"]) for r in rows]
            ack = [float(r["checkpoint_ack_ms"]) for r in rows if r["checkpoint_ack_ms"]]
            latency = f"{median(ack):.3f}" if ack else "—"
            amp = median(int(r["write_bytes"])/SIZE for r in rows)
            print(f"| {lang} | {medium} | {rows[0]['page_bytes']} | {min(rates):.3f}–{max(rates):.3f} | "
                  f"{latency} | {len(ack)}/3 | {amp:.2f} |")
        print()
    print("| Path | Custody | Page B | Mbps | Store Tx / Rx ms | CPU ms/MiB | p50 / p95 µs | Useful % | Ready / peak MiB | Writes MiB |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for (lang, custody, _), rows in sorted(read_probes(directory/"alma-ltp-sqlite-probes.csv").items()):
        def mid(fn):
            """Take a median of individual trial values."""
            return median(fn(r) for r in rows)

        def both(row, key):
            """Combine source and receiver counts."""
            return sum(int(row[role+"_"+key]) for role in ("tx", "rx"))

        rate = mid(lambda r: SIZE*8000/int(r["elapsed_ns"]))
        tx = mid(lambda r: int(r["tx_store_ns"])/1e6)
        rx = mid(lambda r: int(r["rx_store_ns"])/1e6)
        cpu = mid(lambda r: both(r, "cpu_ns")/4e6)
        p50, p95 = (mid(lambda r: float(r[k])/1000) for k in ("p50_ns", "p95_ns"))
        eff = mid(lambda r: 100*SIZE/both(r, "udp_bytes"))
        idle = mid(lambda r: both(r, "idle_kib")/1024)
        peak = max(both(r, "peak_kib")/1024 for r in rows)
        writes = mid(lambda r: both(r, "storage_bytes")/tables.MIB)
        print(f"| {lang} | {custody} | {rows[0]['page_bytes']} | {rate:.3f} | {tx:.1f} / {rx:.1f} | "
              f"{cpu:.2f} | {p50:.1f} / {p95:.1f} | {eff:.2f} | {idle:.2f} / {peak:.2f} | {writes:.2f} |")


if __name__ == "__main__":
    report()
