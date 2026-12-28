# SPDX-License-Identifier: Apache-2.0
"""Summarize fresh 13-node pass directories produced by the documented adaptive runs."""

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

from crew.adaptive import Feedback, PreviewGuard
from crew.uhd_results import read_pass


def aggregate(name, full=True, reserve_ms=0, fps=20, all_views=False, triple=False, profile="standard"):
    """Require the recorded monitor preferences to replay correctly with each experiment's settings."""
    root = Path(name)
    m = read_pass(root)
    m["weighted_cpu_pct"] = sum(v["weighted_cpu_pct"] for v in m["usage"].values())
    m["allocated_bytes"] = int(subprocess.check_output(["du", "-sB1", name]).split()[0])
    m["feedback_config"] = dict(low=32, high=56, recovery_s=2) if full else dict(low=24, high=48, recovery_s=3)
    views = m["crew"]["views"]
    for index, v in enumerate(views):
        t = v["measurements"]
        expected = fps if index == 0 or triple else 20
        if t["fps"] != expected or v["frames"] != expected * (180 if full else 20) or t["over_server_limit"]:
            raise ValueError("preview count or size")
        if t["playback"]["target_ms"] != 2250 or t["playback"]["peak_frames"] > 32:
            raise ValueError("unexpected buffering")
        if index == 0 or triple:
            q = t["adaptation"]
            if q["profile"] != profile:
                raise ValueError("unexpected bitrate profile")
            if t["dimensions"] != [3840, 2160] or q["verified_frames"] != v["frames"] or q["fallback_seconds"]:
                raise ValueError("unverified input")
    config = m["feedback_config"]
    with tempfile.TemporaryDirectory() as tmp:
        controller = Feedback(Path(tmp), config["low"], config["high"], config["recovery_s"], profile)
        feedback = (root / "pass/feedback.jsonl").read_text().splitlines()
        guard = None
        if reserve_ms:
            guard = PreviewGuard(Path(tmp), 0, 2250, reserve_ms)
            config["reserve_ms"] = reserve_ms
            history = (root / "pass/monitor.jsonl").read_text().splitlines()
            pressures = [0]
            for line in history:
                row = json.loads(line)
                ages = row[3] if all_views else [row[2]]
                if len(ages) != (3 if all_views else 1) or max(ages) != row[2]:
                    raise ValueError("inconsistent view observations")
                pressures.append(max(map(guard.pressure, ages)))
            if len(pressures) != len(feedback):
                raise ValueError("missing receiver observations")
        for n, line in enumerate(feedback):
            stamp, depth, rate = json.loads(line)
            controller.sample(stamp, depth, pressures[n] if guard else 0)
            if controller.rate != rate:
                raise ValueError("decision does not match configured controller")
    return m


if __name__ == "__main__":
    report = dict(
        os=Path("/etc/almalinux-release").read_text().strip(),
        vcpus=os.cpu_count(),
        fips=int(Path("/proc/sys/crypto/fips_enabled").read_text()),
        selinux=subprocess.check_output(["getenforce"], text=True).strip(),
        settings=dict(fps=20, slots=32, preview=[1920, 1080], rtp_batch_ms=100,
                      rust_pace_ms=0, local_retry_ms=1000, space_retry_ms=6000),
        ivf_sha256={n: hashlib.sha256((Path("with_ct/cameras") / n).read_bytes()).hexdigest()
                    for n in ("1.ivf", "3200.ivf", "2.ivf", "3.ivf")},
        with_ct=aggregate("with_ct"), no_ct=aggregate("no_ct"),
        pilot=aggregate("pilot", False),
    )
    a, b = report["with_ct"], report["no_ct"]
    if not a["custody"] or b["custody"]:
        raise ValueError("wrong modes")
    for x, y in zip(a["crew"]["views"][1:], b["crew"]["views"][1:], strict=True):
        if x["sha256"] != y["sha256"]:
            raise ValueError("background content mismatch")
    print(json.dumps(report, indent=2))
