# SPDX-License-Identifier: Apache-2.0
"""Audit the Houston reserve and 20/30 fps UHD comparison after the timed runs."""

import hashlib
import json
import os
import subprocess
from bisect import bisect_right
from pathlib import Path

from crew.adaptive import Playout, fixture_names
from crew.compare_adaptive import aggregate
from crew.diagnostics import analyze, fixed_replay, frame_gaps
from crew.uhd_results import stats


def previous_pacing(rx):
    """Replay the original 20 Hz, eight-frame low-water policy on measured arrivals."""
    if rx["fps"] != 20:
        raise ValueError("the previous publisher only supported 20 fps")
    ready = rx["ready"]
    published = []
    writer = Playout(None, 2250, 32, 400)
    try:
        for i, (time, target) in enumerate(zip(ready, rx["deadlines"], strict=True)):
            previous = published[-1] if published else None
            # The writer dequeues immediately following publication, then sleeps.
            now = max(time, previous) if previous is not None else time
            available = bisect_right(ready, now)
            if available == len(ready):
                writer.ending.set()
            published.append(max(now, writer.paced(target, previous, available - i - 1)))
    finally:
        writer.finish()
    gaps = [(b - a) * 1000 for a, b in zip(published, published[1:])]
    return dict(interval_ms=stats(gaps), over_100ms=sum(g > 100 for g in gaps))


def digest(path):
    """Identify the actual staged cameras and native modules."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def marker_paths(root):
    """Join the five legs of each lab media sequence. Keep first arrivals on retry."""
    paths = {}
    for line in (root / "pass/stages.jsonl").read_text().splitlines():
        (source, epoch, seq), a, b, sent, delay = json.loads(line)
        if epoch != 0 or source not in (10, 11, 12):
            raise ValueError("unexpected lab identity")
        stage = 0 if b == 2 else 1 if a == 2 else 2 if a == 3 else 4 if b == 11 else 3
        route = paths.setdefault((source, seq), {})
        route.setdefault(stage, []).append((sent, sent + delay, a, b))
    return paths


def markers(folder, count, fps, ssrc):
    """Find the authenticated application record containing each frame's final packet."""
    index = 0
    for record in range(count):
        data = (folder / f"ground-{record:06}.ts").read_bytes()
        pos = 0
        while pos < len(data):
            size = int.from_bytes(data[pos:pos + 2], "big")
            packet = data[pos + 2:pos + 2 + size]
            pos += 2 + size
            if (size < 13 or len(packet) != size or int.from_bytes(packet[8:12], "big") != ssrc
                    or int.from_bytes(packet[4:8], "big") != index * (90000 // fps)):
                raise ValueError("invalid stream marker")
            if packet[1] & 128:
                # The lab emits one setup before the first zero-based data record.
                yield record + 1
                index += 1


def locate_pause(root, paths, i, rx, view):
    """Decompose the largest readiness gap into changes in marker arrival time."""
    work = root / "pass"
    start = float((work / "release.time").read_text())
    capture = json.loads((root / f"capture{i}.json").read_text())
    folder = work / f"runtime/node11/suit{i + 9}/output"
    records = list(markers(folder, view["records"], rx["fps"], 1000 + i))
    if len(records) != view["frames"]:
        raise ValueError("marker count")
    for k, seq in enumerate(records):
        route = paths[i + 9, seq]
        if (start + min(route[0])[0] < capture["times"][k]
                or start + min(route[4])[1] > rx["ends"][k]):
            raise ValueError("inconsistent marker route")
    ready = rx["ready"]
    worst = max(range(1, len(ready)), key=lambda k: ready[k] - ready[k - 1])
    pair = []
    for k in (worst - 1, worst):
        route = paths[i + 9, records[k]]
        first = [min(route[stage]) for stage in range(5)]
        pair.append(dict(
            marker_record=records[k] - 1, source_transmissions=len(route[0]),
            orbiter=first[3][2], station=first[4][2],
            observations=[capture["times"][k] - start, *[row[0] for row in first],
                          first[-1][1], rx["ends"][k] - start, rx["decoded"][k] - start,
                          ready[k] - start, rx["published"][k] - start],
        ))
    labels = ("source", "suit_dispatch", "rover_dispatch", "base_dispatch", "orbiter_dispatch",
              "station_dispatch", "houston_queue", "rtp_complete", "decode", "ready", "publish")
    gaps = {key: round(1000 * (b - a), 3)
            for key, a, b in zip(labels, pair[0].pop("observations"), pair[1].pop("observations"), strict=True)}
    return dict(second=worst / rx["fps"], markers=pair, intervals_ms=gaps)


def reduce_pass(root, fps, custody, triple=False, profile="standard"):
    """Reconcile every source, receiver, custody direction, handover and release."""
    m = aggregate(str(root), reserve_ms=400, fps=fps, all_views=True, triple=triple, profile=profile)
    if m["custody"] != custody or m["cte_mode"] != ("required" if custody else "forbidden"):
        raise ValueError("wrong custody mode")
    if custody and m["orbital_custody"]["accepted"] != m["records"]:
        raise ValueError("incomplete orbital custody")
    if {c["station"] for c in m["contacts"]} != {7, 8, 9, 10} or {c["orbiter"] for c in m["contacts"]} != {4, 5, 6}:
        raise ValueError("incomplete ground station or orbital coverage")
    m["timing"] = analyze(root)
    if m["timing"]["matched"] != m["records"] - 3:
        raise ValueError("media route mismatch")
    m["ivf_sha256"] = {
        name: digest(root / "cameras" / name)
        for i in (1, 2, 3)
        for rate, name in fixture_names(i, profile).items()
        if triple or i == 1 or rate == 5000
    }
    m["modules"] = {
        i: digest(root / f"pass/runtime/node{i}/cf" / ("rust_bpnode_app.so" if i in (2, 10) else "bpnode.so"))
        for i in (1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13)
    }
    m["feedback_config"].update(all_views=True)
    # Trim initial acquisition and EOS, where there is no ongoing camera stream.
    rows = [json.loads(line) for line in (root / "pass/monitor.jsonl").read_text().splitlines()]
    live = [ages for t, _, _, ages in rows if 3 <= t < 180]
    m["timing"]["age_by_view_ms"] = [stats(list(col)) for col in zip(*live, strict=True)]
    m["timing"]["background_only_pressure"] = sum(
        ages[0] < 1850 <= max(ages[1:]) for ages in live
    )
    paths = marker_paths(root)
    for i, v in enumerate(m["crew"]["views"], 1):
        rx = json.loads((root / f"pass/timing{i}.json").read_text())
        if rx["stretch_ms"] != 400 or rx["reserve_ms"] != 550:
            raise ValueError("unexpected buffer settings")
        v["timing"] = frame_gaps(rx)
        v["timing"]["worst_arrival"] = locate_pause(root, paths, i, rx, v)
        v["timing"]["fixed"] = fixed_replay(rx)
        if rx["fps"] == 20:
            v["timing"]["old_pacing"] = previous_pacing(rx)
        v["timing"]["max_interval_per_second_ms"] = [
            round(1000 * max(pub[j] - pub[j - 1] for j in range(max(1, k), k + rx["fps"])), 3)
            for pub in [rx["published"]] for k in range(0, len(pub), rx["fps"])
        ]
    return m


def series(prefix):
    """Check the four combinations within a single native build."""
    runs = {}
    for fps in (20, 30):
        for flag in ("on", "off"):
            key = f"hz{fps}_{flag}"
            runs[key] = reduce_pass(Path(f"{prefix}{fps}_{flag}"), fps, flag == "on")
        if runs[f"hz{fps}_on"]["ivf_sha256"] != runs[f"hz{fps}_off"]["ivf_sha256"]:
            raise ValueError("mismatched comparison inputs")
    if any(m["modules"] != runs["hz20_on"]["modules"] for m in runs.values()):
        raise ValueError("mismatched module builds")
    return runs


def comparison():
    """Require actual deployment settings and matching inputs within each custody pair."""
    report = dict(
        os=Path("/etc/almalinux-release").read_text().strip(),
        vcpus=os.cpu_count(),
        fips=int(Path("/proc/sys/crypto/fips_enabled").read_text()),
        selinux=subprocess.check_output(["getenforce"], text=True).strip(),
        settings=dict(seconds=180, slots=32, preview=[1920, 1080], rtp_batch_ms=100,
                      rust_pace_ms=0, local_retry_ms=1000, space_retry_ms=6000),
    )
    if report["fips"] != 1 or report["selinux"] != "Enforcing":
        raise ValueError("unexpected guest security configuration")
    report["before_fifo"] = prior = series("hz")
    report["runs"] = revised = series("fair")
    for key, m in revised.items():
        if prior[key]["ivf_sha256"] != m["ivf_sha256"]:
            raise ValueError("fixture change across builds")
        for node, image in m["modules"].items():
            if (image != prior[key]["modules"][node]) != (node in (2, 10)):
                raise ValueError("expected only the Rust module to change")
    for i in (1, 2):
        if len({m["crew"]["views"][i]["sha256"]
                for m in (*prior.values(), *revised.values())}) != 1:
            raise ValueError("background stream changed")
    return report


if __name__ == "__main__":
    print(json.dumps(comparison(), indent=2))
