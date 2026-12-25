"""Verify all grouped SQLite transfers and regenerate the two measurement tables."""
from collections import defaultdict
import csv
from math import isclose, isfinite
from pathlib import Path
from statistics import median

from compare_ltp import require, validate_row
from compare_ltp_groups import plan
from ltp_file_controls import COUNT, CHUNK

DOCS = Path(__file__).resolve().parents[1]/"docs"
RAW = DOCS/"alma-ltp-groups.csv"
SIZE = COUNT*CHUNK


def verified(path=RAW):
    """Reject missing trials, misidentified profiles and inconsistent counters."""
    data = defaultdict(list)
    with path.open(newline="") as stream:
        for case, r in zip(plan(), csv.DictReader(stream), strict=True):
            cycle, lang, admit, release, replies, wait = case
            require(tuple(int(r[k]) for k in ("cycle", "admit", "release", "replies", "wait_ms"))
                    == (cycle, admit, release, replies, wait), "group policy")
            require(r["sender"] == lang.lower() and r["receiver"] == ("C" if lang == "C" else "Rust CPU")
                    and r["medium"] == "xfs" and int(r["page_bytes"]) == 1024, "endpoint or medium")
            validate_row(r, COUNT, CHUNK)
            require(int(r["report_ms"]) == int(r["checkpoint_ms"]) == 1000, "LTP timers")
            require(0 <= float(r["load1"]) < float("inf") and int(r["samples"]) > 0, "sample count")
            require(int(r["source_bytes"]) >= int(r["udp_payload_bytes"]) and
                    int(r["sink_bytes"]) > 0 and int(r["write_bytes"]) > 0, "duplex or disk counters")
            for side, role in (("tx", "sender"), ("rx", "receiver")):
                require(int(r[side+"_syncs"]) > 0 and 0 < float(r[side+"_sync_ms"]) < float("inf"),
                        "sync evidence")
                for metric in ("pss", "rss"):
                    require(int(r[f"{role}_peak_{metric}_kib"]) >= int(r[f"{role}_idle_{metric}_kib"]) > 0,
                            "memory evidence")
            done = float(r["through_both_s"])
            require(isfinite(done) and float(r["publication_s"]) > 0 and
                    isclose(done, max(float(r["publication_s"]), float(r["release_to_custody_drain_s"]))),
                    "file completion")
            data[lang, admit, release].append(r)
    return data


def report(path=RAW):
    """Show file goodput and resource demand without pooling different receiver profiles."""
    performance, io = [], []
    for (lang, admit, release), rows in sorted(verified(path).items()):
        def mid(fn):
            """Take the median of per-run ratios."""
            return median(fn(r) for r in rows)

        def memory(r, stage):
            """Sum both endpoint PSS values."""
            return sum(int(r[f"{role}_{stage}_pss_kib"]) for role in ("sender", "receiver"))/1024

        name = f"{admit}/{release}" if admit else "Prior"
        rates = [SIZE*8e-6/float(r["through_both_s"]) for r in rows]
        tx, rx = (mid(lambda r: float(r[k+"_cpu_pct"])) for k in ("sender", "receiver"))
        cpu = mid(lambda r: (float(r["sender_cpu_ms"])+float(r["receiver_cpu_ms"]))/4000)
        ack = [float(r["checkpoint_ack_ms"]) for r in rows if r["checkpoint_ack_ms"]]
        latency = f"{median(ack):.3f}" if ack else "—"
        useful = mid(lambda r: 100*SIZE/(int(r["source_bytes"])+int(r["sink_bytes"])))
        ready = mid(lambda r: memory(r,"idle"))
        peak = max(memory(r,"peak") for r in rows)
        performance.append(f"| {lang} | {name} | {median(rates):.3f} | {min(rates):.2f}–{max(rates):.2f} | "
                           f"{tx:.1f}/{rx:.1f} | {cpu:.3f} | {latency} ({len(ack)}) | {useful:.2f} | {ready:.2f}/{peak:.2f} |")
        calls = "/".join(str(mid(lambda r: int(r[k+"_syncs"]))) for k in ("tx","rx"))
        ms = "/".join(f'{mid(lambda r: float(r[k+"_sync_ms"])):.0f}' for k in ("tx","rx"))
        writes = mid(lambda r: int(r["write_bytes"])/2**20)
        reverse = mid(lambda r: int(r["reverse_checkpoints"]))
        io.append(f"| {lang} | {name} | {calls} | {ms} | {writes:.2f} | {writes/4:.2f} | {reverse} |")
    print("| Stack | Group | Mbps | Range | CPU % Tx/Rx | CPU s/MiB | ACK ms (n) | Useful % | PSS MiB ready/peak |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    print(*performance, sep="\n")
    print()
    print("| Stack | Group | Sync calls Tx/Rx | Sync ms Tx/Rx | Writes MiB | Writes/payload | Reverse checkpoints |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: |")
    print(*io, sep="\n")


if __name__ == "__main__":
    report()
