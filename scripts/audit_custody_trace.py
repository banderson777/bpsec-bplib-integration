"""Correlate C custody signals in one private five-node BPTRACE run."""
import argparse
from collections import Counter
import csv
from pathlib import Path
import re
import sys


def audit(root, baseline):
    """Require exact per-node stream/number history for every late acceptance."""
    logs = [(root / "native" / f"node{i}.log").read_text(errors="replace") for i in range(1, 6)]
    result = Counter()
    for node, log in enumerate(logs, 1):
        # Sequence IDs are local. Only the immediate next hop can corroborate
        # this sender's offers on the fixed five-node route.
        peer = logs[node] if node < 5 else ""
        queued = Counter(re.findall(
            r"BPTRACE \d+ signal_queue id=(\d+) contact=\d+ sid=(\d+) seq=(\d+) disp=1 status=0\b", peer))
        offers, committed = {}, set()
        generation = 0
        for line in log.splitlines():
            if re.search(r"DEMO node=\d+ recovered \d+ custody records", line):
                generation += 1
            if "BSC processing encountered an error" in line and "Status = -17" in line:
                result["events"] += 1
            event = re.search(r"BPTRACE \d+ (assignment|release_committed|missing|retired_ack) (.*)", line)
            if not event:
                continue
            kind, body = event.groups()
            fields = dict(re.findall(r"(\w+)=(-?\d+)", body))
            pair = (fields["sid"], fields["seq"])
            if kind == "assignment":
                if pair in offers or not generation:
                    raise ValueError(f"node {node} repeated assignment or missing boot marker")
                offers[pair] = (generation, fields["id"])
                result["assignments"] += 1
            elif kind == "release_committed":
                if offers.get(pair) != (generation, fields["id"]) or pair in committed:
                    raise ValueError(f"node {node} uncorrelated or repeated release {pair}")
                committed.add(pair)
                result["commits"] += 1
            else:
                if kind != ("missing" if baseline else "retired_ack") or fields["disp"] != "1":
                    raise ValueError(f"node {node} unexpected {kind} {pair}")
                boot, identity = offers[pair]
                signals = queued[(identity, *pair)]
                if pair in committed and signals >= 2:
                    result["after_commit"] += 1
                elif boot < generation and signals:
                    result["prior_boot"] += 1
                else:
                    raise ValueError(f"node {node} unexplained acceptance {pair}")
    if not result["commits"] or (result["events"] and not baseline):
        raise ValueError("no traced commits or unexpected C sequence errors")
    return {key: result[key] for key in ("assignments", "commits", "after_commit", "prior_boot", "events")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="private run directory printed by compare_secure.py")
    parser.add_argument("--baseline", action="store_true", help="analyze an instrumented pre-fix run")
    opts = parser.parse_args()
    row = audit(opts.run, opts.baseline)
    writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
    writer.writeheader()
    writer.writerow(row)
