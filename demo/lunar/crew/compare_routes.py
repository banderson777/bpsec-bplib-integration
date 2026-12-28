# SPDX-License-Identifier: Apache-2.0
"""Verify each variable-topology campaign before exporting reduced evidence."""

import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

from crew.compare_downlink import reduce_case


def check(path):
    """Require active spacecraft, actual payload forwarding and verified custody."""
    os.environ.update(LUNAR_NATIVE_AUX="1", LUNAR_REQUIRE_AUX_CUSTODY="1")
    run = reduce_case(path / "both_1")
    raw = json.loads((path / "both_1/pass/metrics.json").read_text())
    run["events"] = raw["events"]
    run["extra_media"] = sum(row["repeated_media"] for row in raw["links"].values())
    if "serializer" in raw:
        run["serializer"] = raw["serializer"]
    routes = run["routing"]
    relays = set(routes["relays"])
    engine, mode, count = path.name.split("-")[:3]
    if (routes["engine"], routes["mode"], len(relays)) != (engine,mode,int(count)):
        raise ValueError("wrong campaign profile")
    if set(run["usage"]) != {str(n) for n in relays | {1,2,3,7,8,9,10,11,12,13}}:
        raise ValueError("missing or extra native processes")
    contacts = {r["slot"]: r for r in run["contacts"]}
    if routes.get("continuous"):
        dt = routes["tick_s"]
        if list(contacts) != list(range(len(run["contacts"]))):
            raise ValueError("skipped or repeated contact tick")
        if any(abs(row["epoch_s"] - k*dt*routes["time_scale"]) > .001
               or row["earth_min_deg"] < 10 for k,row in contacts.items()):
            raise ValueError("invalid epoch or station")
        if min(routes["min_elevation"].values()) < 10:
            raise ValueError("transmission below mask")
        outages = [k for k,row in contacts.items() if not row["relays"] and not row["direct"]]
        routes["blocked_ticks"] = len(outages)
        if len(relays) <= 2 and mode != "hybrid" and not outages:
            raise ValueError("expected a break in contact")
    charged, total, by_slot = Counter(), Counter(), {}
    for slot, source, via, site, size in routes["station_paths"]:
        contact = contacts[slot]
        if site != contact["station"] or source not in (10,11,12) or size <= 0:
            raise ValueError("unexpected source or station")
        allowed = set(contact["relays"])
        if mode == "hybrid":
            allowed.add(site)
        if via not in allowed:
            raise ValueError("unreserved route")
        charged[via] += size
        total["direct" if via == site else "relayed"] += size
        by_slot.setdefault(slot,set()).add(via)
    if not relays.issubset(charged) or bool(total["direct"]) != (mode == "hybrid"):
        raise ValueError("missing relay or wrong direct coverage")
    for via, size in charged.items():
        link = run["links"][f"3-{via}"]
        if not link["media"] or link["bp"] != size:
            raise ValueError("Moonbase offer/arrival mismatch")
    width = (1 if mode == "single" or (routes.get("continuous") and len(relays) <= 2)
             else min(2,len(relays))) + int(mode == "hybrid")
    if max(map(len,by_slot.values())) != width:
        raise ValueError("missing concurrent paths")
    routes.update(bytes_by_next_hop=charged, totals=total, concurrent=width,
                  full_width_slots=sum(len(v) == width for v in by_slot.values()))
    return run


if __name__ == "__main__":
    if not sys.argv[1:] or len(set(sys.argv[1:])) != len(sys.argv)-1:
        raise SystemExit("supply distinct ENGINE-MODE-COUNT[-TAG] directories")
    print(json.dumps(dict(platform=Path("/etc/almalinux-release").read_text().strip(),
                          vcpus=os.cpu_count(), fips=int(Path("/proc/sys/crypto/fips_enabled").read_text()),
                          selinux=subprocess.check_output(["getenforce"],text=True).strip(),
                          runs={name: check(Path(name)) for name in sys.argv[1:]}),indent=2))
