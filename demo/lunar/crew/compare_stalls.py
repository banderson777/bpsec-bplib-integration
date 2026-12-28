# SPDX-License-Identifier: Apache-2.0
"""Verify seven lunar passes and summarize traces without exporting payloads or keys."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from time import perf_counter

from crew.uhd_results import stats


def benchmark(root, rounds=30):
    """Interleave warm reads with new read-only connections as in the live monitor."""
    queries = [
        "SELECT COUNT(frame)+(SELECT count(*) FROM report_handoff) FROM records",
        "SELECT count(*)+(SELECT count(*) FROM report_handoff) FROM records WHERE frame IS NOT NULL",
    ]
    samples = [[], []]
    plans = {}
    files = [root / "pass/runtime/node2" / name for name in ("rust-bpnode.db", "rust-bpnode-in.db")]
    for path in files:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            plans[path.name] = dict(
                records=db.execute("SELECT count(*) FROM records").fetchone()[0],
                access=[[r[3] for r in db.execute("EXPLAIN QUERY PLAN " + q)] for q in queries],
            )
    for i in range(rounds):
        for k in (i % 2, 1 - i % 2):
            start = perf_counter()
            for path in files:
                with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                    if db.execute(queries[k]).fetchone() != (0,):
                        raise ValueError("benchmark requires drained snapshots")
            samples[k].append(1000 * (perf_counter() - start))
    return dict(rounds=rounds, plans=plans, previous_ms=stats(samples[0]), indexed_ms=stats(samples[1]))


if __name__ == "__main__":
    from crew.compare_adaptive import aggregate
    from crew.diagnostics import analyze, fixed_replay, trace_summary
    import hashlib
    import os
    import subprocess

    report = dict(
        os=Path("/etc/almalinux-release").read_text().strip(),
        vcpus=os.cpu_count(),
        fips=int(Path("/proc/sys/crypto/fips_enabled").read_text()),
        selinux=subprocess.check_output(["getenforce"], text=True).strip(),
        settings=dict(fps=20, slots=32, preview=[1920, 1080], rtp_batch_ms=100,
                      rust_pace_ms=0, local_retry_ms=1000, space_retry_ms=6000),
        ivf_sha256={n: hashlib.sha256((Path("with_ct/cameras") / n).read_bytes()).hexdigest()
                    for n in ("1.ivf", "3200.ivf", "2.ivf", "3.ivf")},
        query_benchmark=benchmark(Path("control")),
    )
    cases = {"control": "control", "guard_on": "with_ct", "guard_off": "no_ct",
             "retry_on": "final_on", "retry_off": "final_off",
             "with_ct": "steady_on", "no_ct": "steady_off"}
    for key, name in cases.items():
        m = aggregate(name, reserve_ms=0 if name == "control" else 400)
        m["timing"] = analyze(Path(name))
        expect_ct = key not in ("guard_off", "retry_off", "no_ct")
        stretch = 400 if name.startswith("steady_") else 0
        for v in m["crew"]["views"]:
            if v["measurements"]["playback"].get("stretch_ms", 0) != stretch:
                raise ValueError("unexpected pacing configuration")
        m["timing"]["fixed_replay"] = [
            fixed_replay(json.loads((Path(name) / f"pass/timing{i}.json").read_text()))
            for i in (1, 2, 3)
        ]
        modules = {
            hashlib.sha256((Path(name) / f"pass/runtime/node{i}/cf/rust_bpnode_app.so").read_bytes()).hexdigest()
            for i in (2, 10)
        }
        if len(modules) != 1:
            raise ValueError("different rover and station binaries")
        m["rust_module_sha256"] = modules.pop()
        if m["timing"]["matched"] != m["records"] - 3 or m["custody"] != expect_ct:
            raise ValueError("media or custody mismatch")
        report[key] = m
    for left, right in (("guard_on", "guard_off"), ("retry_on", "retry_off"), ("with_ct", "no_ct")):
        if report[left]["rust_module_sha256"] != report[right]["rust_module_sha256"]:
            raise ValueError("mismatched custody pair")
    report["canberra_trace"] = {
        n: trace_summary(Path(n)) for n in ("trace", "trace120", "tracefix")
    }
    for i in (1, 2):
        if len({report[n]["crew"]["views"][i]["sha256"] for n in cases}) != 1:
            raise ValueError("background content mismatch")
    print(json.dumps(report, indent=2))
