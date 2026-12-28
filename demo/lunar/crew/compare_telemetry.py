# SPDX-License-Identifier: Apache-2.0
"""Reduce a completed lunar-video service pass and its matching Firefox test."""

import json
import sys
from pathlib import Path


def reduce_live(path, observations):
    """Reject incomplete, unrelated or stale live results before publishing counters."""
    m = json.loads(path.read_text())
    samples = json.loads(observations.read_text())
    d = m["downlink"]
    p = m["routing"]
    if (len(m["usage"]) != 13 or p["mode"] != "hybrid" or p["engine"] != "rust"
            or p["relays"] != [4, 5, 6] or not m["custody"] or not m["distinct_sessions_and_keys"]
            or m["storage_check"] != "ok" or any(m["final_pending"].values())
            or d["engine"] != "native" or d["mode"] != "both" or any(d["held"].values())
            or m["orbital_custody"]["accepted"] != m["records"]):
        raise ValueError("incomplete live campaign")
    if (not samples or str(m["network"]["pass_id"]) != samples[-1]["pass"] or len(m["video"]) != 3
            or len(m["crew"]["views"]) != 3 or m["crew"]["sha256"] != m["sha256"]):
        raise ValueError("missing or inconsistent media evidence")
    for view, video, displayed in zip(m["crew"]["views"], m["video"], samples[-1]["source"], strict=True):
        if (video["size"] != [3840, 2160] or video["fps"] != 30
                or video["published"] != view["frames"] or not 0 < displayed <= video["published"]):
            raise ValueError("missing live pictures")
    for counts in d["counts"].values():
        if counts["delivered"] != counts["generated"] or not counts["delivered"]:
            raise ValueError("missing auxiliary records")
    if d["confirmations"] != sum(d["released"].values()):
        raise ValueError("custody release count mismatch")
    if not any(r["direct"] and r["rates"] == 3 and r["count"] for r in samples):
        raise ValueError("missing hybrid routes or compressed reports")
    result = {k: m[k] for k in (
        "mbps", "records", "routing", "video", "orbital_custody", "cpu_pct", "nodes_rss_mib",
        "load", "storage_check", "selinux_types", "sqlite_bytes", "final_pending",
        "delivery_s", "drain_s", "usage", "links", "downlink", "distinct_sessions_and_keys",
    )}
    result["node_cpu_pct"] = sum(n["weighted_cpu_pct"] for n in m["usage"].values())
    charged = sum(sum(row.values()) for row in d["links"].values())
    useful = sum(row["useful_bytes"] for row in m["links"].values())
    result["all_hops_efficiency_pct"] = 100 * useful / charged
    result["viewer_fps_limit"] = m.get("viewer_fps_limit",30)
    result["playout"] = m.get("playout")
    result["observations"] = samples
    return result


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("supply last.json and wall-check.json from one completed pass")
    print(json.dumps(reduce_live(*map(Path, sys.argv[1:])), indent=2))
