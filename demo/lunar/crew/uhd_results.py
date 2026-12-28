# SPDX-License-Identifier: Apache-2.0
"""Reduce one isolated three-camera pass to validated, publishable measurements."""

import json
import math
import statistics
import sys
from pathlib import Path


def stats(values):
    """Use nearest-rank p95 and retain range and arithmetic mean."""
    data = sorted(values)
    return dict(
        minimum=data[0], mean=statistics.fmean(data),
        median=statistics.median(data), p95=data[math.ceil(len(data) * .95) - 1],
        maximum=data[-1],
    )


def delta(start, end):
    """Match observations by frame order after the packet and decode gates."""
    values = [(b - a) * 1000 for a, b in zip(start, end, strict=True)]
    if min(values) < 0:
        raise ValueError("invalid observation order")
    return values


def measure(root, i, view):
    """Measure in the VM monotonic time domain from encoded input to local preview."""
    src = json.loads((root / f"capture{i}.json").read_text())
    rx = json.loads((root / f"pass/timing{i}.json").read_text())
    times = src["times"]
    frames = view["frames"]
    if frames != len(times) or rx["size"] != ([3840, 2160] if i == 1 else [512, 384]):
        raise ValueError("camera input or decoder mismatch")
    ends, raw, published = rx["ends"], rx["decoded"], rx["published"]
    schedule = [src["start"] + k / 20 for k in range(frames)]
    latency = delta(times, published)
    gaps = delta(published[:-1], published[1:])
    jpeg = rx["jpeg_bytes"]
    if len(jpeg) != frames:
        raise ValueError("missing preview sizes")
    scheduled = delta(schedule, published)
    return dict(
        late_at_deadline_ms={
            str(ms): sum(t > ms for t in scheduled)
            for ms in (1500, 1750, 2000, 2250, 2500, 3000, 3500, 4000)
        },
        dimensions=rx["size"], frames=frames, offered_mbps=view["octets"] * 8e-6 * 20 / frames,
        source_late_ms=stats(delta(schedule, times)),
        rtp_complete_ms=stats(delta(times, ends)),
        decode_after_marker_ms=stats(delta(ends, raw)),
        preview_after_decode_ms=stats(delta(raw, published)),
        source_to_decode_ms=stats(delta(times, raw)),
        source_to_preview_ms=stats(latency),
        scheduled_to_preview_ms=stats(scheduled),
        publication_interval_ms=stats(gaps),
        gaps_over_100ms=sum(g > 100 for g in gaps),
        gaps_over_250ms=sum(g > 250 for g in gaps),
        gaps_over_500ms=sum(g > 500 for g in gaps),
        output_fps=(frames - 1) / (published[-1] - published[0]),
        preview_record_bytes=stats(jpeg),
        over_server_limit=sum(n >= 524288 for n in jpeg),
        camera_cpu_s=src["cpu_s"], camera_peak_kib=src["peak_kib"],
        receiver_cpu_s=rx["cpu_s"], receiver_peak_kib=rx["peak_kib"],
        ten_second_means_ms=[round(statistics.fmean(latency[k:k + 200]), 3)
                             for k in range(0, frames, 200)],
        one_second_means_ms=[round(statistics.fmean(latency[k:k + 20]), 3)
                             for k in range(0, frames, 20)],
    )


def read_pass(root):
    """Require successful end-to-end validation before emitting any results."""
    p = root / "pass"
    metrics = json.loads((p / "metrics.json").read_text())
    crew = json.loads((p / "crew.json").read_text())
    if (
        len(metrics["usage"]) != 13 or len(crew["views"]) != 3
        or metrics["sha256"] != crew["sha256"]
        or metrics["storage_check"] != "ok" or any(metrics["final_pending"].values())
        or not metrics["distinct_sessions_and_keys"]
        or bool(metrics["reverse_bp_packets"]) != metrics["custody"]
    ):
        raise ValueError("incomplete or inconsistent pass")
    for i, view in enumerate(crew["views"], 1):
        view["measurements"] = measure(root, i, view)
    metrics["crew"] = crew
    return metrics


if __name__ == "__main__":
    print(json.dumps(read_pass(Path(sys.argv[1])), indent=2))
