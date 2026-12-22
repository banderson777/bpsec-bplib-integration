"""Validate both encrypted segment sweeps and print Markdown tables."""
import argparse
from collections import defaultdict
import hashlib
import math
from pathlib import Path
from statistics import median

from run_segment_sweep import add_confirmation_options, plan, read_rows, require


def check_row(row, nested, *, single=False, final_only=False, app_mib=8, bundles=8):
    """Cross-check clocks, payload accounting, custody and both CUDA paths."""
    r = {k: float(v) for k, v in row.items() if v and k not in ("arm", "mode", "sha256")}
    require(all(math.isfinite(v) and v >= 0 for v in r.values()), "bad measurement")
    arm, gap = row["arm"], row["mode"] == "gap"
    size, count, cap = (int(row[k]) for k in ("segment_bytes", "segments", "batch_size"))
    length = app_mib * 1048576 + 57 * bundles if nested else 32 * 1048576
    require(count == (length + size - 1)//size, "unexpected number of records")
    require(0 < r["first_ms"]/1000 <= r["seconds"] <= r["drain_s"], "milestone order")
    if gap:
        require(r["offline_s"] >= 10 and r["survived"] >= 4, "missing restart evidence")
        require(0 < r["recovery_s"] < r["seconds"] - r["offline_s"], "recovery clock")
    else:
        require("recovery_s" not in r and r["offline_s"] == r["survived"] == 0, "outage")
    cpu = sum(r[f"cpu{n}_s"] for n in range(1, 6))
    expected = dict(kib_s=count*size/1024/r["seconds"], cpu_pct=100*cpu/r["seconds"],
                    cpu_s_mib=cpu*1048576/(count*size))
    if nested:
        require(r["wire_bytes"] == length, "unexpected application length")
        require((r["cuda_tx"], r["cuda_rx"]) == ((app_mib // 4, bundles) if cap else (0, 0)), "CRC launches")
        elapsed = r["seconds"] + (r["app_tx_ms"] + r["app_rx_ms"])/1000
        expected.update(serial_s=elapsed, serial_kib_s=app_mib*1024/elapsed)
    for key, value in expected.items():
        require(math.isclose(r[key], value, rel_tol=1e-5, abs_tol=1e-6), f"bad {key}")
    workers = {"sink_main_s", "sink_open_s", "sink_admit_s", "sink_sync_s"}
    if "sink_stage_s" in r:
        workers.add("sink_stage_s")
    if workers.intersection(row):
        require(workers <= row.keys(), "incomplete sink clocks")
        if arm == "c":
            require(not workers.intersection(r), "unexpected C worker data")
        else:
            # /proc reports user and system ticks per thread, sampled
            # separately from the process. Driver threads are excluded.
            require(workers <= r.keys() and all(r[k] <= r["cpu5_s"] + .04 for k in workers),
                    "inconsistent sink worker clocks")
    if "sync_backoff" in row:
        if "sink_stage_s" in r:
            require(row["sync_backoff"] in ("0", "1", "2"), "bad sync backoff count")
        else:
            require(row["sync_backoff"] == "", "backoff without staging")
    if "pipeline_hops" in row:
        expected_hops = (1 if final_only else 4) if arm != "c" else 0
        require("streams" in row and int(row["pipeline_hops"]) == expected_hops,
                "incorrect pipeline settings")
    if arm == "c":
        require(r["window"] == 0 and all(r[f"missing_seq{n}"] == 0 for n in range(1, 6)),
                "C custody evidence")
    else:
        require(r["window"] == 16 and r["archived_frames"] == count + 1, "archive or window")
    stream_fields = {"streams", "splits_tx", "splits_rx"}
    dual = bool(stream_fields.intersection(row)) and not single
    tx_split = rx_split = 0
    if single:
        require(cap and int(row["streams"]) == 1 and r["splits_tx"] == r["splits_rx"] == 0,
                "invalid single-stream control")
    if dual:
        require(stream_fields <= row.keys(), "incomplete stream evidence")
        tx_split, rx_split = int(row["splits_tx"]), int(row["splits_rx"])
        require(int(row["streams"]) == (2 if cap else 0), "unexpected stream count")
        require(cap or tx_split == rx_split == 0, "non-GPU splits")
    if cap:
        replay = int(row["ack0_replays"])
        require(0 <= replay <= int(gap), "unexpected GCM replay")
        require(r["gcm_tx"] == 2*(count+1) and r["gcm_rx"] == 2*(count+1+replay), "GCM counts")
        tx_groups = int(row["launches_tx"]) - tx_split
        require(tx_groups == gap + (count+cap-gap)//cap, "source group count")
        received = count + 1 + replay
        rx_groups = int(row["launches_rx"]) - rx_split
        require(gap + (received-gap+cap-1)//cap <= rx_groups <= received, "sink group count")
        if dual:
            # At the four fixture sizes, headers and the lone EOF cannot
            # move a group with one fewer data record across 1 MiB.
            threshold = 1048576 // size
            full, tail = divmod(count - gap, cap)
            expected_splits = (gap and threshold == 1) + full*(cap >= threshold) + (tail >= threshold)
            require(tx_split == expected_splits, "source split count")
            require(0 <= rx_split <= rx_groups, "sink split count")
            # Split groups each hold threshold..cap data records. At most
            # one unsplit group can contain only the EOF.
            small = rx_groups - rx_split
            minimum = rx_split*threshold + max(0, small-1)
            maximum = rx_split*cap + small*min(cap, threshold-1)
            require((not rx_split or cap >= threshold) and minimum <= received-1 <= maximum,
                    "inconsistent sink split evidence")
        r["fill"] = received/rx_groups
    else:
        require(all(r[key] == 0 for key in ("ack0_replays", "gcm_rx", "gcm_tx",
                                            "launches_rx", "launches_tx")), "unexpected GPU use")
    return r


def read(path, nested, confirm=False):
    """Require complete trials and consistent workloads within each comparison."""
    rows = read_rows(path, nested, confirm)
    require(len(rows) == len(list(plan(nested, confirm))), "incomplete sweep")
    digest = None
    if not nested:
        digest = hashlib.sha256(hashlib.shake_256(b"five-node-large-v1").digest(32 << 20)).hexdigest()
    hashes = {}
    groups = defaultdict(list)
    for row in rows:
        size = int(row["segment_bytes"]) // 1024
        sha = row["sha256"]
        require(len(bytes.fromhex(sha)) == 32 and sha == hashes.setdefault(size, digest or sha),
                "different mission input")
        label = {"cpu": "Rust CPU", "c": "C", "gpu": "GPU " + row["batch_size"]}[row["arm"]]
        groups[size, row["mode"], label].append(check_row(row, nested))
    return groups


def report(groups, nested):
    """Compare ratios of medians and count faster runs within matching rounds."""
    rate = "serial_kib_s" if nested else "kib_s"
    common = "| KiB | Contact | Build | MiB/s | vs CPU |"
    if nested:
        print(common, "Mission MiB/s | Encode ms | Verify ms | Recovery s |")
        print("| ---: | --- | --- |" + " ---: |"*6)
    else:
        print(common, "Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |")
        print("| ---: | --- | --- |" + " ---: |"*11)
    for size in (16, 64, 256, 1024):
        for mode in ("live", "gap"):
            if (size, mode, "Rust CPU") not in groups:
                continue
            cpu = groups[size, mode, "Rust CPU"]
            base = median(r[rate] for r in cpu)
            for build in ("C", "Rust CPU", "GPU 1", "GPU 4", "GPU 16"):
                if (size, mode, build) not in groups:
                    continue
                rows = groups[size, mode, build]

                def mid(key):
                    """Return the median within one build, size and mode."""
                    return median(r[key] for r in rows)

                rates = [r[rate]/1024 for r in rows]
                delta = f"{100*(mid(rate)/base-1):+.1f}%" if rows is not cpu else "-"
                recovery = f"{mid('recovery_s'):.3f}" if mode == "gap" else "-"
                prefix = f"| {size} | {mode} | {build} | {median(rates):.3f} | {delta} |"
                if nested:
                    print(f"{prefix} {mid('kib_s')/1024:.3f} | {mid('app_tx_ms'):.2f} | "
                          f"{mid('app_rx_ms'):.2f} | {recovery} |")
                else:
                    wins = sum(a[rate] > b[rate] for a, b in zip(rows, cpu)) if rows is not cpu else "-"
                    fill = f"{mid('fill'):.2f}" if "fill" in rows[0] else "-"
                    print(f"{prefix} {wins} | {min(rates):.3f}–{max(rates):.3f} | {mid('first_ms'):.1f} | "
                          f"{mid('seconds'):.3f} | {mid('drain_s'):.3f} | {mid('cpu_pct'):.1f} | "
                          f"{mid('cpu_s_mib'):.4f} | {recovery} | {fill} |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--nested", action="store_true")
    add_confirmation_options(kind)
    args = parser.parse_args()
    report(read(args.csv, args.nested, args.confirm), args.nested)
