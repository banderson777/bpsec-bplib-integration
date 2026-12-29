# SPDX-License-Identifier: Apache-2.0
"""Compare complete 18-node mixed-link trials and their signed-in COSMOS traces."""

from collections import defaultdict
import json
from pathlib import Path
import sys

from crew.agency_video import span


def require(condition, message):
    """Keep all qualification gates enabled even under python -O."""
    if not condition:
        raise ValueError(message)


def audit(path, reference):
    """Verify the fixed workload, all four receive caps and each camera's live draws."""
    r = json.loads(path.read_text())
    require(r["config"] == reference["config"] and r["flight"], "Changed mission")
    require(r["generated"] == r["delivered"] == reference["generated"], "Record mismatch")
    require(sum(r["delivered"].values()) == 5894 and r["integrity"] == "ok", "Workload")
    require(r["flight_check"]["operational"] == len(r["workers"]) == 18, "cFE")
    require(r["flight_check"]["fips"] and r["flight_check"]["enforcing"], "Host mode")
    require(all(w["held"] == 0 for w in r["workers"].values()), "Held custody")
    require(sum(e["count"] for e in r["edges"].values()) == 2*r["confirmations"], "Hop count")
    stations = defaultdict(float)
    totals = defaultdict(lambda:[0,0])
    for edge, bands in r["bands"].items():
        a,b = map(int,edge.split("-"))
        record = r["edges"][edge]
        cla, = {v["cla"] for v in bands.values()}
        require(sum(v["bp_bytes"] for v in bands.values()) == record["bp_bytes"], "Band bytes")
        totals[cla][0] += record["payload"]
        totals[cla][1] += record["bp_bytes"]
        if 7 <= b <= 10 and a in (3,4,5,6,14,15,16):
            require(set(bands) == {"S-band"}, "Unexpected terrestrial ingress")
            band = bands["S-band"]
            require(band["mbps"] == 5 and
                    abs(band["busy_s"] - band["bp_bytes"]*8/5000000)<1e-5, "Rate mismatch")
            stations[b] += band["busy_s"]
    require(len(stations) == 4 and max(stations.values()) <= r["elapsed"], "Station budget")
    require(len(totals) == 8, "Missing CLA")
    r["station_busy_s"] = dict(stations)
    r["cla_share_pct"] = {k:round(x*100/y,3) for k,(x,y) in totals.items()}
    rows = json.loads(path.with_name(path.stem+"-wall.json").read_text())
    last = rows[-1]
    keys = {"1-11","12-17","13-18"}
    require(last["state"]=="complete" and set(r["views"])==set(last["draws"])==keys, "Panels")
    require(any(row["state"]=="running" and len(row["panels"])==3 and
                min(p[2] for p in row["panels"])>3 for row in rows), "No simultaneous playback")
    for key,v in r["views"].items():
        require(v["frames"]==900 and v["size"]==[3840,2160] and v["fps"]==30 and
                v["sha256"]==reference["views"][key]["sha256"], "Changed video")
        times = last["draws"][key]
        gaps = [b-a for a,b in zip(times,times[1:])]
        require(gaps and min(gaps)>=0, "Invalid draw trace")
        v["browser"] = dict(draws=len(times),interval_ms=span(gaps),
                            over_100ms=sum(x>100 for x in gaps),
                            last_frame=dict((k,f) for k,f,_ in last["panels"])[key])
    for worker in r["workers"].values():
        worker.pop("pid",None)
    return r


def main():
    """Write one sanitized JSON report for named trial files and their -wall.json traces."""
    names = [Path(x) for x in sys.argv[1:]]
    ref = json.loads(names[0].read_text())
    results = {name.stem:audit(name,ref) for name in names}
    print(json.dumps(results,indent=1))


if __name__=="__main__":
    main()
