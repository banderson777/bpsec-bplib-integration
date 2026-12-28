# SPDX-License-Identifier: Apache-2.0
"""Audit monitor and per-bundle timing on the 13-node adaptive crew route."""

import json
import statistics
from collections import defaultdict
from pathlib import Path

from crew.uhd_results import stats


def residence(root):
    """Join first observations by BP source, creation timestamp and sequence."""
    messages = defaultdict(dict)
    for line in (root / "pass/stages.jsonl").read_text().splitlines():
        ident, sender, receiver, sent, delay = json.loads(line)
        if receiver == 2:
            stage = 0
        elif sender in (2, 3):
            stage = sender - 1
        elif sender in (4, 5, 6):
            stage = 3
        elif receiver == 11:
            stage = 4
        else:
            raise ValueError("unexpected media path")
        messages[tuple(ident)].setdefault(stage, (sent, sent + delay, sender, receiver))
    names = ["rover", "moonbase", "orbiter", "station"]
    times = {label: [] for label in names}
    stations = defaultdict(list)
    by_second = defaultdict(list)
    for path in messages.values():
        if set(path) != set(range(5)):
            raise ValueError("incomplete media route")
        row = []
        for k, key in enumerate(names):
            delay = 1000 * (path[k + 1][0] - path[k][1])
            if path[k][3] != path[k + 1][2] or delay < 0:
                raise ValueError("inconsistent forwarding trace")
            times[key].append(delay)
            row.append(delay)
        stations[path[4][2]].append((path[4][0], path[3][1]))
        by_second[int(path[0][0])].append(row)
    station_summary = {}
    for station, pairs in stations.items():
        pairs.sort()
        gaps = [
            [round(sent, 4), round(1000 * (sent - previous), 3), round(1000 * (arrived - before), 3)]
            for (previous, before), (sent, arrived) in zip(pairs, pairs[1:])
            if sent - previous > .1 and 0 <= arrived - before <= .05
        ]
        station_summary[station] = dict(
            residence_ms=stats([1000 * (s - a) for s, a in pairs]),
            stalls=len(gaps), worst=sorted(gaps, key=lambda x: x[1], reverse=True)[:5],
        )
    return dict(
        stations=station_summary,
        matched=len(messages), residence_ms={key: stats(v) for key, v in times.items()},
        stage_order=names,
        means_ms_by_source_second={
            str(s): [round(statistics.fmean(col), 3) for col in zip(*rows)]
            for s, rows in sorted(by_second.items())
        },
    )


def analyze(root):
    """Report scan time, per-frame gaps and actual waiting at each relay stage."""
    result = residence(root)
    scans = [json.loads(line) for line in (root / "pass/monitor.jsonl").read_text().splitlines()]
    result["monitor_ms"] = stats([row[1] for row in scans])
    result["monitor_first_last_30_ms"] = [
        stats([row[1] for row in scans if start <= row[0] < start + 30]) for start in (0, 150)
    ]
    if len(scans[0]) > 2:
        result["preview_age_ms"] = [round(row[2], 2) for row in scans]
    rx = json.loads((root / "pass/timing1.json").read_text())
    result.update(frame_gaps(rx))
    return result


def frame_gaps(rx):
    """Locate the worst inter-image intervals in the original camera clock."""
    result = {}
    names = ["ends", "decoded", "ready", "published"]
    gaps = []
    for n in range(1, len(rx["ready"])):
        row = {name: round((rx[name][n] - rx[name][n - 1]) * 1000, 3) for name in names}
        row["source_s"] = n / rx.get("fps", 20)
        row["late_ms"] = round((rx["ready"][n] - rx["deadlines"][n]) * 1000, 3)
        gaps.append(row)
    result["largest_publication_gaps_ms"] = sorted(gaps, key=lambda x: x["published"], reverse=True)[:10]
    result["largest_ready_gaps_ms"] = sorted(gaps, key=lambda x: x["ready"], reverse=True)[:5]
    return result


def trace_summary(root):
    """Relate writer failures to the surrounding offers without exporting identifiers."""
    phases = defaultdict(list)
    offers = []
    lines = (root / "pass/node10.log").read_text().splitlines()
    for idx, line in enumerate(lines):
        if line.startswith("TCPCL_CUSTODY offer "):
            offers.append((int(line.split()[-1]), idx))
        elif line.startswith("TCPCL_TIME "):
            _, phase, result, cost = line.split()
            phases[phase + "_" + result].append(int(cost) / 1000)
    if not offers:
        raise ValueError("TCPCL trace required")
    pauses = []
    for (t, first), (end, last) in zip(offers, offers[1:]):
        between = lines[first:last]
        if not any(r.startswith("TCPCL_TIME arm error ") for r in between):
            continue
        costs = defaultdict(int)
        for row in between:
            if row.startswith("TCPCL_TIME "):
                _, op, result, micros = row.split()
                costs[op + "_" + result] += int(micros)
        pauses.append(dict(
            offer_gap_ms=(end - t) / 1000,
            phase_ms={k: v / 1000 for k, v in costs.items()},
        ))
    return dict(
        offers=len(offers), after_arm_error=pauses,
        phases={k: dict(count=len(v), ms=stats(v)) for k, v in phases.items()},
    )


def fixed_replay(rx):
    """Replay the old publisher on recorded arrivals, ignoring processing time."""
    prior = None
    gaps = []
    for ready, target in zip(rx["ready"], rx["deadlines"], strict=True):
        due = max(ready, target)
        if prior is not None:
            due = max(due, prior + 0.5 / rx.get("fps", 20))
            gaps.append((due - prior) * 1000)
        prior = due
    return dict(interval_ms=stats(gaps), over_100ms=sum(g > 100 for g in gaps))
