# SPDX-License-Identifier: Apache-2.0
"""Audit the four finite video passes, then publish only reduced evidence."""

import json
import os
import subprocess
from pathlib import Path

from crew.uhd_results import read_pass


def reduce_case(path):
    """Require the 13-node transport checks and isolate auxiliary traffic costs."""
    m = read_pass(path)
    d = m["downlink"]
    relays = set(m.get("routing",{}).get("relays",[4,5,6]))
    nodes = {1,2,3,7,8,9,10,11,12,13} | relays
    if not m["custody"] or d["mode"] != path.name.split("_")[0] or d["mbps"] != 20:
        raise ValueError("wrong profile")
    if m["records"] != m["orbital_custody"]["accepted"] or set(map(int,m["usage"])) != nodes:
        raise ValueError("incomplete custody")
    if {c["station"] for c in m["contacts"]} != {7,8,9,10}:
        raise ValueError("station coverage")
    for kind, counts in d["counts"].items():
        if counts["generated"] != sum(counts[k] for k in ("queued","delivered","in_flight","dropped")):
            raise ValueError("missing auxiliary traffic")
        if bool(counts["delivered"]) != (d["mode"] == "both"):
            raise ValueError("unexpected delivery")
    if os.getenv("LUNAR_NATIVE_AUX") == "1" and d["mode"] != "off":
        if "confirmations" in d:
            from crew.audit_custody import audit
            d["audit"] = audit(path/"pass/aux",d)
        elif os.getenv("LUNAR_REQUIRE_AUX_CUSTODY") == "1":
            raise ValueError("missing TCPCL custody evidence")
        if d.get("engine") != "native" or d["workers"] != len(nodes):
            raise ValueError("expected native downlink")
        if set(d["admissions"]) != set(map(str,nodes)):
            raise ValueError("missing native node")
        for kind, counts in d["counts"].items():
            sources = {int(k.split("-")[0]):v for k,v in d["receipts"].items()
                       if k.endswith("-"+kind)}
            expected = nodes - ({11} if kind == "telemetry" else {1,11,12,13})
            if set(sources) != expected or sum(sources.values()) != counts["delivered"]:
                raise ValueError("Houston receipt mismatch")
            if counts["dropped"] or max(d["queue_peak"].values()) > d["slots"]:
                raise ValueError("auxiliary capacity exceeded")
    result = {k:m[k] for k in ("contacts","intervals","peak_flight","links","usage","selinux_types","downlink","storage_check","final_pending",
                                "distinct_sessions_and_keys","orbital_custody","load","cpu_pct","nodes_rss_mib",
                                "mbps","octets","sqlite_bytes","delivery_s","drain_s","records","custody")}
    result["routing"] = m.get("routing")
    result["node_cpu_pct"] = sum(n["weighted_cpu_pct"] for n in m["usage"].values())
    result["traffic_bytes"] = {k:sum(v.get(k,0) for v in d["links"].values())
                               for k in ("native","report","telemetry","aux_ccs")}
    if result["traffic_bytes"]["native"] != sum(x["bp"] for x in m["links"].values()):
        raise ValueError("wire accounting")
    total = sum(result["traffic_bytes"].values())
    useful = sum(row["useful_bytes"] for row in m["links"].values())
    result["all_hops_efficiency_pct"] = 100*useful/total
    for edge, row in m["links"].items():
        if "efficiency_pct" in row:
            reverse = "-".join(reversed(edge.split("-")))
            charged = sum(sum(d["links"].get(e, {}).values()) for e in (edge, reverse))
            row["shared_efficiency_pct"] = 100*row["useful_bytes"]/charged
    result["views"] = []
    for v in m["crew"]["views"]:
        t=v["measurements"]
        if (t["frames"] != 1200 or t["adaptation"]["verified_frames"] != 1200
                or t["dimensions"] != [3840,2160] or t["fps"] != 30 or t["over_server_limit"]
                or t["adaptation"]["profile"] != "shared"):
            raise ValueError("unexpected camera configuration")
        result["views"].append(dict(
            source=v["source"], frames=t["frames"], high_s=t["adaptation"]["high_seconds"],
            receiver_cpu_s=t["receiver_cpu_s"], receiver_peak_kib=t["receiver_peak_kib"],
            latency_ms=t["source_to_preview_ms"], interval_ms=t["publication_interval_ms"],
            gaps=t["gaps_over_100ms"], late=t["playback"]["ready_after_deadline"],
            output_fps=t["output_fps"], first_picture_s=v["first_picture_s"],
        ))
    return result


if __name__ == "__main__":
    cases = ["both_1","off_1","off_2","both_2"]
    print(json.dumps(dict(platform=Path("/etc/almalinux-release").read_text().strip(),
                          vcpus=os.cpu_count(), fips=int(Path("/proc/sys/crypto/fips_enabled").read_text()),
                          selinux=subprocess.check_output(["getenforce"], text=True).strip(),
                          runs={n:reduce_case(Path(n)) for n in cases}), indent=2))
