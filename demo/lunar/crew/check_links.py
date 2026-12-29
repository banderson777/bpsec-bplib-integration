# SPDX-License-Identifier: Apache-2.0
"""Exercise every selectable contact on a private five-node flight."""

import copy
import json
from pathlib import Path
import subprocess
import sys
from crew import flight
from crew.radio import CLAS, DEFAULT
from crew.scenario import default


def check():
    """Include the 50 Mbps X-band input and 5 Mbps S-band bottleneck."""
    results = {}
    for cla in CLAS:
        cfg = default()
        cfg.update(seconds=1,routing="single")
        cfg["nodes"] = {k:v for k,v in cfg["nodes"].items() if int(k) in (2,3,4,7,11)}
        for k,row in cfg["nodes"].items():
            row["implementation"] = "rust" if k in ("3","7") else "c"
            row["radio"] = dict(copy.deepcopy(DEFAULT),send=[cla],receive=[cla],storage_mib=8)
        def radio(node):
            """Return the selected managed interfaces."""
            return cfg["nodes"][str(node)]["radio"]
        radio(3)["tx"]["X-band"] = 50
        radio(4).update(rx={"X-band":50},tx={"Ka-band":500,"S-band":10})
        radio(7).update(tx={"S-band":20,"X-band":50},rx={"S-band":5})
        command = flight.command()+[sys.executable,"-B",Path(__file__).with_name("scenario.py"),"--flight","-"]
        proc = subprocess.run(command,input=json.dumps(cfg),text=True,stdout=subprocess.PIPE,
                              timeout=60,check=True)
        r = json.loads(proc.stdout.splitlines()[-1])
        assert r["generated"]==r["delivered"] and r["integrity"]=="ok"
        assert r["bands"]["4-7"]["S-band"]["mbps"]==5
        assert r["bands"]["3-4"]["X-band"]["mbps"]==50
        assert all(x["cla"]==cla for b in r["bands"].values() for x in b.values())
        for w in r["workers"].values():
            del w["pid"]
        results[cla]=r
        print(cla,sum(r["delivered"].values()),r["confirmations"],flush=True)
    Path("agency-links.json").write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    check()
