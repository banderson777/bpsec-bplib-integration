# SPDX-License-Identifier: Apache-2.0
"""Sample cFE thread cost on a private lunar pass from the guest host."""

import collections
import json
from pathlib import Path
import sys
import time

root = Path(sys.argv[1]).resolve() / "pass"
started = time.monotonic()
while not (root / "release.time").exists():
    time.sleep(0.05)
    if time.monotonic() - started > 60:
        raise RuntimeError("release timeout")

def snapshot():
    """Take per-thread runtime and scheduling counts, avoiding command lines."""
    counts = {}
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            node = (proc / "cwd").resolve(strict=True)
            if node.parent != root / "runtime" or (proc / "comm").read_text().strip() != "core-cpu1":
                continue
            for task in (proc / "task").iterdir():
                name = (task / "comm").read_text().strip()
                values = (task / "schedstat").read_text().split()
                counts[node.name, name, task.name] = (int(values[0]), int(values[2]))
        except OSError:
            continue
    return counts

a = snapshot()
time.sleep(17)
b = snapshot()
out = collections.defaultdict(lambda: [0, 0])
for k, (ns, num) in b.items():
    if k in a:
        key = ("Rust" if k[0] in ("node2", "node10") else "C") + "/" + k[1]
        out[key][0] += (ns - a[k][0]) / 1e6
        out[key][1] += num - a[k][1]
print(len(a), len(b), len(out))
print(sorted(out.items(), key=lambda r: -r[1][0])[:15])
Path(sys.argv[1] + "-threads.json").write_text(json.dumps(out))
