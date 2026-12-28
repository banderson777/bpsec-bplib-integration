# SPDX-License-Identifier: Apache-2.0
"""Gate the local replay on the completed transfer and browser observations."""

import hashlib
import json
import sys
from pathlib import Path


def validate(work, automated=True):
    """Fail closed on packet changes, missing custody drain, missing routes or stalled playback."""
    metrics, src, sink = [
        json.loads((work / name).read_text())
        for name in ("metrics.json", "rtp.json", "playout.json")
    ]
    if (
        src["packets"] != sink["udp_packets"]
        or src["frames"] != sink["frames"]
        or sink["frames"] != 900
        or metrics["sha256"] != sink["udp_sha256"]
        or len(metrics["usage"]) != 11
        or not metrics["cosmos"]
        or not metrics["drain_s"] >= metrics["delivery_s"] > 0
        or {c["station"] for c in metrics["contacts"]} != {7, 8, 9, 10}
        or {c["orbiter"] for c in metrics["contacts"]} != {4, 5, 6}
        or not any(c["in_flight"] for c in metrics["contacts"][1:])
    ):
        raise ValueError("stream integrity or path coverage")
    if automated:
        b = json.loads((work / "browser.json").read_text())
        if (
            b["waits"]
            or b["dropped"]
            or b["frames"] != 900
            or b["first_s"] >= src["source_end_s"]
            or not 29.5 < b["end_s"] - b["first_s"] < 30.5
            or not 29.9 < b["media_s"] < 30.1
        ):
            raise ValueError("browser playback failed")
    print(
        "PASS",
        src["packets"],
        "packets, WebM SHA-256",
        hashlib.sha256((work / "received.webm").read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    validate(Path(sys.argv[1]), "--manual" not in sys.argv)
