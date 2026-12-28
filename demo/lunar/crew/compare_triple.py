# SPDX-License-Identifier: Apache-2.0
"""Reduce two full three-camera passes and retain any standard-rate overload trials."""

import json
import os
import subprocess
from pathlib import Path

from crew.adaptive import bitrate_pair, fixture_names
from crew.compare_fps import digest, reduce_pass
from crew.uhd_results import stats


def full_pass(path, custody, profile):
    """Require the three intended views, complete VP9 verification and all five hops."""
    m = reduce_pass(path, 30, custody, triple=True, profile=profile)
    m["profile"] = profile
    views = m["crew"]["views"]
    if len(set(m["ivf_sha256"].values())) != 6 or len({v["sha256"] for v in views}) != 3:
        raise ValueError("duplicate camera material")
    for i, v in enumerate(views, 1):
        t = v["measurements"]
        selection = t["adaptation"]
        if (v["source"] != f"ipn:{9 + i}.1" or v["frames"] != 5400
                or not 0 < v["first_picture_s"] < v["source_end_s"]
                or t["dimensions"] != [3840, 2160] or t["fps"] != 30
                or selection["verified_frames"] != 5400
                or len(selection["kbps_by_second"]) != 180
                or not set(selection["kbps_by_second"]).issubset(bitrate_pair(profile))):
            raise ValueError("incomplete UHD pass")
    m["receiver_cpu_s"] = sum(v["measurements"]["receiver_cpu_s"] for v in views)
    m["capture_cpu_s"] = sum(v["measurements"]["camera_cpu_s"] for v in views)
    m["receiver_peak_sum_mib"] = sum(v["measurements"]["receiver_peak_kib"] for v in views) / 1024
    m["repeated_media"] = sum(x["repeated_media"] for x in m["links"].values())
    return m


def trial(path, custody):
    """Distinguish a completed high-rate run from a bounded-queue failure."""
    if (path / "pass/metrics.json").is_file():
        return dict(status="passed", result=full_pass(path, custody, "standard"))
    log = path.with_suffix(".log").read_text()
    if "asyncio.queues.QueueFull" not in log:
        raise ValueError(f"missing or incomplete trial {path}")
    scans = [json.loads(line) for line in (path / "pass/monitor.jsonl").read_text().splitlines()]
    feedback = [json.loads(line) for line in (path / "pass/feedback.jsonl").read_text().splitlines()]
    return dict(
        status="failed", reason="asyncio.queues.QueueFull", custody=custody,
        last_sample_s=scans[-1][0], last_age_ms=scans[-1][3],
        first_low_s=next((t - feedback[0][0] for t, _, rate in feedback if rate == 3200), None),
        rover_depth=stats([x[1] for x in feedback]),
        ivf_sha256={name: digest(path / "cameras" / name) for i in (1, 2, 3)
                    for name in fixture_names(i).values()},
    )


def comparison():
    """Check paired payloads, native builds, FIPS and SELinux before publishing."""
    report = dict(
        os=Path("/etc/almalinux-release").read_text().strip(),
        vcpus=os.cpu_count(), fips=int(Path("/proc/sys/crypto/fips_enabled").read_text()),
        selinux=subprocess.check_output(["getenforce"], text=True).strip(),
        settings=dict(seconds=180, fps=30, slots=32, preview=[1920, 1080], rtp_batch_ms=100,
                      rust_pace_ms=0, local_retry_ms=1000, space_retry_ms=6000, fifo=True),
    )
    if report["fips"] != 1 or report["selinux"] != "Enforcing":
        raise ValueError("guest security configuration")
    a = report["with_ct"] = full_pass(Path("shared_on"), True, "shared")
    b = report["no_ct"] = full_pass(Path("shared_off"), False, "shared")
    if a["modules"] != b["modules"] or a["ivf_sha256"] != b["ivf_sha256"]:
        raise ValueError("mismatched builds or fixtures")
    if Path("triple_on").exists() or Path("triple_off").exists():
        trials = report["standard"] = {}
        for flag in ("on", "off"):
            entry = trials[flag] = trial(Path("triple_" + flag), flag == "on")
            if entry["status"] == "passed" and entry["result"]["modules"] != a["modules"]:
                raise ValueError("unexpected standard build")
        if any(trials["on"].get("result", trials["on"])["ivf_sha256"][name] != value
               for name, value in trials["off"].get("result", trials["off"])["ivf_sha256"].items()):
            raise ValueError("mismatched standard fixtures")
    return report


if __name__ == "__main__":
    print(json.dumps(comparison(), indent=2))
