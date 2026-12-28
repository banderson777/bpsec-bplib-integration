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


def playback(src, rx, schedule):
    """Separate first availability from intentional playout delay and catch-up."""
    fps = src.get("fps", 20)
    ready = rx["ready"]
    deadlines = rx["deadlines"]
    published = rx["published"]
    delay = round(1000 * (deadlines[0] - schedule[0]))
    if any(abs(t - s - delay / 1000) > 1e-6 for t, s in zip(deadlines, schedule, strict=True)):
        raise ValueError("deadline drift")
    if not 1 <= delay <= 5000:
        raise ValueError("unexpected deadline")
    gaps = delta(ready[:-1], ready[1:])
    latency = delta(src["times"], ready)
    late = delta(deadlines, published)
    return dict(
        target_ms=delay, peak_frames=rx["peak"],
        stretch_ms=rx.get("stretch_ms", 0), reserve_ms=rx.get("reserve_ms", 0),
        source_to_ready_ms=stats(latency),
        decode_to_ready_ms=stats(delta(rx["decoded"], ready)),
        ready_to_publication_ms=stats(delta(ready, published)),
        ready_interval_ms=stats(gaps),
        ready_over_100ms=sum(t > 100 for t in gaps),
        ready_over_250ms=sum(t > 250 for t in gaps),
        ready_over_500ms=sum(t > 500 for t in gaps),
        ready_after_deadline=sum(t > d for t, d in zip(ready, deadlines, strict=True)),
        publication_lateness_ms=stats(late),
        published_over_50ms_late=sum(t > 50 for t in late),
        ready_one_second_means_ms=[
            round(statistics.fmean(latency[n:n + fps]), 3) for n in range(0, len(ready), fps)
        ],
    )


def adaptation(root, src):
    """Reconcile decisions with the live monitor log and publish relative times."""
    fps = src.get("fps", 20)
    from crew.adaptive import bitrate_pair

    profile = src.get("profile", "standard")
    slow, fast = bitrate_pair(profile)
    decisions = src["decisions"]
    samples = [json.loads(row) for row in (root / "pass/feedback.jsonl").read_text().splitlines()]
    lookup = {stamp: (depth, rate) for stamp, depth, rate in samples}
    if len(samples) != len(lookup) or len(decisions) != math.ceil(len(src["times"]) / fps):
        raise ValueError("incomplete feedback history")
    rates = []
    ages = []
    fallback = 0
    for t, (stamp, depth, rate) in zip(src["times"][::fps], decisions, strict=True):
        if stamp is None or not 0 <= t - stamp <= 2:
            if rate != slow:
                raise ValueError("unsafe stale rate")
            fallback += 1
        else:
            if lookup.get(stamp) != (depth, rate):
                raise ValueError("unverified rate")
            ages.append(1000 * (t - stamp))
        rates.append(rate)
    return dict(
        profile=profile, kbps_by_second=rates, high_seconds=rates.count(fast), low_seconds=rates.count(slow),
        switches=sum(x != y for x, y in zip(rates, rates[1:])),
        fallback_seconds=fallback, feedback_age_ms=stats(ages) if ages else None,
        rover_depth=stats([depth for _, depth, _ in samples]),
        rover_seconds_records_preference=[
            [round(t - src["start"], 4), depth, rate] for t, depth, rate in samples
        ],
    )


def measure(root, i, view):
    """Measure in the VM monotonic time domain from encoded input to local preview."""
    src = json.loads((root / f"capture{i}.json").read_text())
    rx = json.loads((root / f"pass/timing{i}.json").read_text())
    from crew.adaptive import camera_size

    triple = src.get("all_uhd", False)
    fps = src.get("fps", 20)
    if fps != rx.get("fps", 20) or fps not in (20, 30) or (i != 1 and not triple and fps != 20):
        raise ValueError("mismatched camera clocks")
    times = src["times"]
    frames = view["frames"]
    if frames != len(times) or rx["size"] != list(camera_size(i, True, triple)):
        raise ValueError("camera input or decoder mismatch")
    ends, raw, published = rx["ends"], rx["decoded"], rx["published"]
    schedule = [src["start"] + k / fps for k in range(frames)]
    latency = delta(times, published)
    gaps = delta(published[:-1], published[1:])
    jpeg = rx["jpeg_bytes"]
    if len(jpeg) != frames:
        raise ValueError("missing preview sizes")
    scheduled = delta(schedule, published)
    result = dict(
        late_at_deadline_ms={
            str(ms): sum(t > ms for t in scheduled)
            for ms in (1500, 1750, 2000, 2250, 2500, 3000, 3500, 4000)
        },
        dimensions=rx["size"], frames=frames, fps=fps,
        offered_mbps=view["octets"] * 8e-6 * fps / frames,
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
        ten_second_means_ms=[round(statistics.fmean(latency[k:k + 10 * fps]), 3)
                             for k in range(0, frames, 10 * fps)],
        one_second_means_ms=[round(statistics.fmean(latency[k:k + fps]), 3)
                             for k in range(0, frames, fps)],
    )
    if rx.get("deadlines"):
        result["playback"] = playback(src, rx, schedule)
    if src.get("decisions"):
        result["adaptation"] = adaptation(root, src)
    return result


def verify_media(root, count, rates, fps=20, i=1, profile="standard"):
    """Depayload the authenticated UHD receipts and compare each encoded VP9 frame."""
    import gi

    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    from crew.adaptive import bitrate_pair, fixture_names, validate_ladder
    from crew.camera import read_ivf

    Gst.init(None)
    fixtures = {
        rate: read_ivf(root / "cameras" / name, 3840, 2160, fps)
        for rate, name in fixture_names(i, profile).items()
    }
    slow, fast = bitrate_pair(profile)
    validate_ladder(fixtures[fast], fixtures[slow], fps)
    pipeline = Gst.parse_launch(
        "appsrc name=input format=time block=true max-bytes=262144 "
        "! rtpvp9depay ! appsink name=frames sync=false async=false max-buffers=2"
    )
    src = pipeline.get_by_name("input")
    src.set_property("caps", Gst.Caps.from_string(
        "application/x-rtp,media=video,encoding-name=VP9,clock-rate=90000,payload=96"
    ))
    sink = pipeline.get_by_name("frames")
    folder = root / f"pass/runtime/node11/suit{i + 9}/output"
    pipeline.set_state(Gst.State.PLAYING)
    index = 0
    try:
        for segment in range(count):
            data = (folder / f"ground-{segment:06}.ts").read_bytes()
            pos = 0
            while pos < len(data):
                n = int.from_bytes(data[pos:pos + 2], "big")
                packet = data[pos + 2:pos + 2 + n]
                pos += n + 2
                if (len(packet) != n or n < 13 or int.from_bytes(packet[8:12], "big") != 1000 + i
                        or int.from_bytes(packet[4:8], "big") != (90000 // fps) * index):
                    raise ValueError("invalid RTP timeline")
                buf = Gst.Buffer.new_wrapped(packet)
                buf.pts = buf.dts = index * 1_000_000_000 // fps
                if src.emit("push-buffer", buf) != Gst.FlowReturn.OK:
                    raise ValueError("unable to verify RTP")
                if packet[1] & 128:
                    sample = sink.emit("try-pull-sample", Gst.SECOND)
                    if not sample:
                        raise ValueError("missing frame")
                    frame = sample.get_buffer()
                    source = fixtures[rates[index // fps]]
                    if frame.extract_dup(0, frame.get_size()) != source[index % len(source)]:
                        raise ValueError(f"rate selection mismatch on frame {index}")
                    index += 1
        src.emit("end-of-stream")
        message = pipeline.get_bus().timed_pop_filtered(
            2 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS
        )
        if not message or message.type != Gst.MessageType.EOS:
            raise ValueError("incomplete depayload")
    finally:
        pipeline.set_state(Gst.State.NULL)
    return index


def read_pass(root):
    """Require successful end-to-end validation before emitting any results."""
    p = root / "pass"
    metrics = json.loads((p / "metrics.json").read_text())
    crew = json.loads((p / "crew.json").read_text())
    if (
        len(metrics["usage"]) != 10+len(metrics.get("routing",{}).get("relays",[4,5,6])) or len(crew["views"]) != 3
        or metrics["sha256"] != crew["sha256"]
        or metrics["storage_check"] != "ok" or any(metrics["final_pending"].values())
        or not metrics["distinct_sessions_and_keys"]
        or bool(metrics["reverse_bp_packets"]) != metrics["custody"]
    ):
        raise ValueError("incomplete or inconsistent pass")
    for i, view in enumerate(crew["views"], 1):
        view["measurements"] = m = measure(root, i, view)
        if "adaptation" in m:
            selection = m["adaptation"]
            verified = verify_media(root, view["records"], selection["kbps_by_second"],
                                    m["fps"], i, selection["profile"])
            if verified != view["frames"]:
                raise ValueError("incomplete adaptive media")
            m["adaptation"]["verified_frames"] = verified
    metrics["crew"] = crew
    return metrics


if __name__ == "__main__":
    print(json.dumps(read_pass(Path(sys.argv[1])), indent=2))
