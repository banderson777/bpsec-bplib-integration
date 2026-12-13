"""Measure C3 through C5 on a single-host compare_native_relay run.

Only analyze normal data-plus-EOF runs. Check delivery and stopped stores
with audit_drain.py separately. The C clocks share a monotonic time base.
Rust phase durations are independent and overlap the C intervals.
"""
import json
import math
from pathlib import Path
import re
import sys


def events(path):
    """Yield C monotonic nanoseconds, event names and attributes in clock order."""
    records = []
    with path.open(errors="replace") as log:
        for line in log:
            m = re.search(r"BPTRACE (\d+) (accept|signal_queue|signal_received|ground_read|orb_ack|close) (.*)", line)
            if m:
                records.append((int(m[1]), m[2], dict(re.findall(r"(\w+)=(\S+)", m[3]))))
    return sorted(records, key=lambda row: row[0])


def by_id(records, name, count):
    """Match first observations and reject missing or ambiguous subject sets."""
    times = {}
    for t, kind, fields in records:
        if kind == name:
            if name != "accept" and (fields["disp"] != "1" or fields.get("status", "0") != "0"):
                raise ValueError("unexpected custody disposition")
            times.setdefault(fields["id"], t)
    if len(times) != count:
        raise ValueError(f"{name}: {len(times)} IDs, expected {count}")
    return times


def summarize(pair, row):
    """Partition sink time at data reads and reverse ACKs, excluding final teardown."""
    work = pair / row["relay"]
    n = row["segments"] + 1
    upstream = events(work / "node3.log")
    sink = events(work / "node5.log")
    accept = by_id(upstream, "accept", n)
    response = by_id(upstream, "signal_received", n)
    queued = by_id(sink, "signal_queue", n)
    if not accept.keys() == response.keys() == queued.keys():
        raise ValueError("bundle sets differ")
    if any(min(response[k], queued[k]) < accept[k] for k in accept):
        raise ValueError("inconsistent host clocks or trace")
    sessions = []
    reads, acks = [], []
    for t, kind, fields in sink:
        if kind == "ground_read":
            reads.append(t)
        elif kind == "orb_ack":
            acks.append(t)
        elif kind == "close" and (reads or acks):
            if not reads or not acks or reads[-1] > acks[-1]:
                raise ValueError("incomplete C5 session")
            sessions.append((reads, acks, t))
            reads, acks = [], []
    if reads or acks or sum(len(x) for x, _, _ in sessions) != n:
        raise ValueError("unclosed contact or unexpected transfer count")
    gaps = [b[0][0] - a[1][-1] for a, b in zip(sessions, sessions[1:])]
    span = sum(x[-1] - x[0] for x, _, _ in sessions)
    tail = sum(y[-1] - x[-1] for x, y, _ in sessions)
    total = sessions[-1][1][-1] - sessions[0][0][0]
    if total != span + tail + sum(gaps):
        raise ValueError("sink time accounting error")

    def seconds(ns):
        """Convert a C monotonic interval to seconds for display."""
        return round(ns / 1e9, 4)

    def p95(times):
        """Use nearest rank over all data and EOF observations."""
        return seconds(sorted(times)[math.ceil(n * .95) - 1])

    stats = dict(case=pair.name, relay=row["relay"], contacts=len(sessions),
                 c3_span_s=seconds(max(accept.values()) - min(accept.values())),
                 c3_response_p95_s=p95(response[k] - accept[k] for k in accept),
                 c3_to_c5_p95_s=p95(queued[k] - accept[k] for k in accept),
                 c5_span_s=seconds(total), within_s=seconds(span), tail_s=seconds(tail),
                 gaps_s=seconds(sum(gaps)), early_acks=sum(t < x[-1] for x, y, _ in sessions for t in y),
                 reverse_acks=sum(len(y) for _, y, _ in sessions))
    if row["relay"] == "rust":
        trace = row["rust_tcpcl_trace"]
        phases = trace["phases"]
        if (trace["distinct_offered"] != n or trace["repeat_offer_gaps_us"]
                or phases["egress_ack"]["ok"]["count"] != n
                or phases["egress_negotiate"]["ok"]["count"] != len(sessions)
                or phases["egress_wait_ccs"].get("error", {}).get("count")):
            raise ValueError("expected normal delivery without custody retries")
        for phase in ("dial", "egress_negotiate", "egress_wait_ccs", "egress_ack", "arm"):
            key = "error" if phase in ("dial", "egress_negotiate") else "ok"
            stat = phases[phase].get(key, {})
            stats[phase + ("_errors" if key == "error" else "_s")] = (
                stat.get("count", 0) if key == "error" else round(stat["total_us"] / 1e6, 4))
    return stats


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        pair = Path(arg)
        rows = json.loads((pair / "results.json").read_text())
        if sorted(row["relay"] for row in rows) != ["c", "rust"]:
            raise ValueError("expected both relays")
        for row in rows:
            print(json.dumps(summarize(pair, row)))
