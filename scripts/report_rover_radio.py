# SPDX-License-Identifier: Apache-2.0
"""Validate constrained-contact rover trials and reproduce the public comparisons."""
import json
import math
from pathlib import Path
from statistics import median

RAW = Path(__file__).resolve().parents[1]/"docs/alma-rover-contact.jsonl"
HOPS = {"science": ["20→50"], "suit": ["10→20", "20→40"], "command": ["50→20"]}


def check(condition):
    """Reject partial or inconsistent measurements even under python -O."""
    if not condition:
        raise ValueError("inconsistent radio evidence")


def net(row):
    """Return useful application bytes per traversal, UDP bytes and IPv4 bytes."""
    useful = udp = 0
    for flow in row["flows"].values():
        for e in flow["links"]:
            useful += flow["bytes"]
            udp += e["packet_bytes"]
    return useful, udp, udp+28*row["radio"]["packets"]


def validate(rows, repeats=False, pipeline=False):
    """Require both stacks, matched policies, complete application overlap and recovery."""
    expected = {(arm, fifo, mode, cycle)
                for arm in ("C", "Rust") for fifo in (False, True)
                for mode in ("live", "restart")
                for cycle in range(1, 4 if mode == "live" else 2)}
    negative = {"C", "Rust"}
    if pipeline:
        check(not repeats)
        expected = {(arm, width, mode, cycle)
                    for arm in ("C","Rust") for width in (1,2,3)
                    for mode in ("live","restart")
                    for cycle in range(1, 4 if mode == "live" else 2)}
        negative = {(arm, width) for arm in ("C","Rust") for width in (1,2,3)}
    if repeats:
        negative.clear()
        expected = {("Rust",True,"restart",c) for c in (1,2)}
    for r in rows:
        if r["mode"] == "negative":
            control = (r["build"],r["tx_window"]) if pipeline else r["build"]
            check(control in negative and r["cycle"] == 1 and r["command_delivered"] == 0)
            negative.remove(control)
            check(all(r[k] is True for k in ("custody_retained","bad_command_rejected","bad_ccs_rejected")))
            continue
        radio = r["radio"]
        if pipeline:
            check(radio["fifo"] is False)
        key = r["build"],radio["tx_window" if pipeline else "fifo"],r["mode"],r["cycle"]
        check(key in expected)
        expected.remove(key)
        check(radio["weights"] == [1,1,4] and radio["slots"] == 128 and radio["bps"] == 128000)
        check(radio["reserve"] == (0 if radio["fifo"] else 25))
        check(radio["delay_ms"] == [1300,1,8,1300] and
              radio["timers"] == {"science":[3600,8000],"suit":[1000,1000],"command":[3600,8000]})
        check(0 < radio["peak_queue"] <= 384 and radio["cmd_contention"] >= 1)
        check(len(radio["p95_wait_ms"]) == 3 and all(0 < v <= 60000 for v in radio["p95_wait_ms"]))
        check(radio["p95_wait_ms"][2] <= radio["max_cmd_wait_ms"] <= 60000)
        check(0 < r["radio_cpu_s"] < r["cpu_s"] <= r["all_cpu_s"] < math.inf)
        check(r["threads"] >= 4 and 0 < r["idle_kib"] <= r["peak_kib"] and 0 < r["wall_s"] < 120)
        check(set(r["flows"]) == set(HOPS) and r["radio_writes"] >= 0 and 0 <= r["load"] < math.inf)
        check(min(r[k] for k in ("busy","blocked","refused")) >= 0)
        check(math.isclose(r["cpu_s"],r["radio_cpu_s"]+sum(f["cpu_s"] for f in r["flows"].values())))
        if r["mode"] == "restart":
            check(r["retained"] >= 4 and r["offline_s"] >= 2 and r["recovery_s"] > 0)
            check(r["offline_s"]+r["recovery_s"] < r["flows"]["suit"]["seconds"])
        else:
            check(r["retained"] == r["offline_s"] == r["recovery_s"] == 0)
        sessions = 0
        for name, flow in r["flows"].items():
            size,count = {"science":(49152,13) if pipeline else (24576,7),"suit":(196608,49),"command":(512,3)}[name]
            check(flow["bytes"] == size and math.isclose(flow["seconds"]*flow["mbps"],size*8e-6))
            check(0 < flow["first_ms"] <= flow["seconds"]*1000 <= r["wall_s"]*1000)
            check(flow["cpu_s"] > 0 and flow["writes"] > 0 and len(flow["links"]) == len(HOPS[name]))
            for i,e in enumerate(flow["links"]):
                delay = (1,8)[i] if name == "suit" else 1300
                check(e["edge"] == i+1 and e["data"] >= e["observed"] >= count)
                check(delay <= e["p50_ms"] <= e["p95_ms"] < 120000)
                check(e["replies"] > 0 and 0 < e["overlapping"] <= e["data"])
                check(e["packet_bytes"] > size and math.isclose(e["useful_pct"]*e["packet_bytes"],100*size))
                if pipeline:
                    width = radio["tx_window"] if name == "science" else 1
                    check(0 < e["acked"] <= e["observed"])
                    check(e["peak_sessions"] == width)
                    if name == "science":
                        check(e["acked"] == e["data"])
                sessions += e["data"]+e["replies"]
        check(radio["packets"] >= sessions and net(r)[2]*8 <= 128000*(r["wall_s"]+3.6))
    check(not expected and not negative)


def checkpoint_table(rows):
    """Compare science exchanges on the fixed lunar profile, including retries."""
    print("| Stack | Window | Launch bps | Runs | Science sessions | Repeats | ACKs after 3.6 s | Max ACK ms |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    groups = {}
    for row in rows:
        if row["mode"] == "negative":
            continue
        radio = row["radio"]
        width = radio["tx_window"]
        bps = radio.get("rust_science_bps", 0)
        check(not bps or (row["build"] == "Rust" and width > 1 and 0 < bps <= radio["bps"]))
        hop = row["flows"]["science"]["links"][0]
        reports, acks = hop["checkpoint_to_report_ms"], hop["checkpoint_to_ack_ms"]
        repeats = hop["first_repeat_ms"]
        check(len(reports) == len(acks) == hop["data"] == hop["acked"])
        check(all(1300 <= t < 120000 for t in reports))
        check(all(r + 1300 <= a < 120000 for r,a in zip(reports,acks)))
        check(0 <= len(repeats) <= hop["checkpoint_repeats"])
        check(bool(repeats) == bool(hop["checkpoint_repeats"]))
        check(all(3590 <= t < 120000 for t in repeats))
        key = row["build"], width, bps
        groups.setdefault(key, []).append(hop)
    for (arm, width, bps), links in sorted(groups.items()):
        acks = [t for link in links for t in link["checkpoint_to_ack_ms"]]
        repeats = sum(link["checkpoint_repeats"] for link in links)
        late = sum(t >= 3600 for t in acks)
        print(f"| {arm} | {width} | {bps or 'off'} | {len(links)} | {len(acks)} | "
              f"{repeats} | {late} | {max(acks):.1f} |")


def report(path=RAW, pipeline=False):
    """Summarize per-run ratios, per-session quantiles and peak rover PSS."""
    rows = [json.loads(s) for s in path.read_text().splitlines()]
    validate(rows, pipeline=pipeline)
    column = "Window" if pipeline else "Queue"
    timing, budget, hops = [], [], []
    for mode in ("live","restart"):
        for lang in ("C","Rust"):
            for option in ((1,2,3) if pipeline else (True,False)):
                group = [r for r in rows if r["mode"] == mode and r["build"] == lang
                         and r["radio"]["tx_window" if pipeline else "fifo"] == option]

                def mid(fn):
                    """Median across matched trials, one observation for restart."""
                    return median(fn(r) for r in group)

                label = option if pipeline else ("FIFO" if option else "Priority")
                prefix = f"| {mode} | {lang} | {label} |"
                rates = [mid(lambda r: r["flows"][f]["mbps"]*1000) for f in HOPS]
                first = mid(lambda r:r["flows"]["command"]["first_ms"])
                burst = mid(lambda r:r["flows"]["command"]["seconds"])
                wait = mid(lambda r:r["radio"]["p95_wait_ms"][2])
                recovery = f'{mid(lambda r:r["recovery_s"]):.2f}' if mode == "restart" else "—"
                timing.append(f"{prefix} {first:.0f} | {burst:.3f} | {wait:.1f} | "
                              f"{rates[0]:.2f} | {rates[1]:.2f} | {rates[2]:.3f} | {recovery} |")
                cpu,radio,all_cpu = [mid(lambda r:100*r[k]/r["wall_s"])
                                     for k in ("cpu_s","radio_cpu_s","all_cpu_s")]
                ready = mid(lambda r:r["idle_kib"]/1024)
                peak = max(r["peak_kib"] for r in group)/1024
                writes = mid(lambda r:(sum(v["writes"] for v in r["flows"].values())+r["radio_writes"])/2**20)
                eff = mid(lambda r:100*net(r)[0]/net(r)[2])
                budget.append(f"{prefix} {cpu:.2f} / {radio:.2f} / {all_cpu:.2f} | "
                              f"{ready:.2f} / {peak:.2f} | {writes:.2f} | {eff:.2f} | "
                              f"{mid(lambda r:r['wall_s']):.2f} |")
                if mode == "live":
                    for f,names in HOPS.items():
                        for i,name in enumerate(names):
                            vals = [r["flows"][f]["links"][i] for r in group]
                            p,q,e = [median(v[k] for v in vals) for k in ("p50_ms","p95_ms","useful_pct")]
                            hops.append(f"| {lang} | {label} | {name} | {p:.1f} | {q:.1f} | {e:.2f} |")
    print(f"| Mode | Stack | {column} | First ms | Burst s | Cmd queue p95 ms | Science kbps | Suit kbps | Command kbps | Recovery s |")
    print("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    print(*timing,sep="\n")
    print(f"\n| Mode | Stack | {column} | CPU % rover / radio / all | PSS MiB ready / peak | Writes MiB | IPv4 useful % | Drain s |")
    print("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |")
    print(*budget,sep="\n")
    print(f"\n| Stack | {column} | IPN link | p50 ms | p95 ms | UDP useful % |")
    print("| --- | --- | --- | ---: | ---: | ---: |")
    print(*hops,sep="\n")
    if pipeline and any("checkpoint_to_ack_ms" in row["flows"]["science"]["links"][0]
                        for row in rows if row["mode"] != "negative"):
        print()
        checkpoint_table(rows)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path)
    parser.add_argument("--pipeline", action="store_true")
    args = parser.parse_args()
    default = RAW.with_name("alma-rover-pipeline.jsonl") if args.pipeline else RAW
    report(args.path or default, pipeline=args.pipeline)
