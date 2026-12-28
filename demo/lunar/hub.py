# SPDX-License-Identifier: Apache-2.0
"""One public test clip, one loopback WebM stream, no file browsing."""

import hashlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
from statistics import mean

from gi.repository import Gst

ORIGIN = "http://127.0.0.1:2900"


class Player(BaseHTTPRequestHandler):
    """Permit only the explicitly targeted COSMOS iframe."""

    def do_GET(self):
        """Send a non-seekable growing stream after the initial jitter buffer fills."""
        if (
            self.headers.get("Host") != "127.0.0.1:46880"
            or self.headers.get("Origin") != ORIGIN
            or self.path != "/live.webm"
        ):
            self.send_error(403)
            return
        self.send_response(200)
        self.send_header("Content-Type", "video/webm")
        self.send_header("Access-Control-Allow-Origin", ORIGIN)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.server.joined.set()
        if not self.server.preroll.wait(75):
            return
        with open(self.server.movie, "rb") as stream:
            while True:
                buf = stream.read(32768)
                if buf:
                    self.wfile.write(buf)
                elif self.server.complete.is_set():
                    self.wfile.write(stream.read())
                    break
                else:
                    time.sleep(0.02)


def receive(t, work, srv):
    """Depayload the C output using RTP time rather than burst arrival time."""
    Gst.init(None)
    pipeline = Gst.parse_launch(
        "appsrc name=live format=time block=true max-bytes=262144 ! rtpvp9depay ! vp9parse ! webmmux streamable=true max-cluster-duration=250000000 ! filesink name=movie sync=false buffer-mode=unbuffered"
    )
    pipeline.get_by_name("movie").set_property("location", str(srv.movie))
    src = pipeline.get_by_name("live")
    src.set_property(
        "caps",
        Gst.Caps.from_string(
            "application/x-rtp,media=video,encoding-name=VP9,clock-rate=90000,payload=96"
        ),
    )
    out = work / "runtime/node11/output"
    start = time.monotonic()
    while not out.exists():
        if time.monotonic() - start > 100:
            raise TimeoutError("MOC startup")
        time.sleep(0.03)
    if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
        raise RuntimeError("cannot open playback pipeline")
    summary = []
    frames = packets = 0
    digest = hashlib.sha256()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 46721))
        sock.settimeout(0.12)
        with subprocess.Popen([t / "rtp_output"], cwd=out) as child:
            try:
                while True:
                    try:
                        pkt = sock.recv(65536)
                    except TimeoutError:
                        if child.poll() is not None:
                            break
                        if time.monotonic() - start > 150:
                            raise TimeoutError("RTP delivery")
                        continue
                    if (
                        len(pkt) < 13
                        or pkt[:1] != b"\x80"
                        or pkt[1] & 127 != 96
                        or int.from_bytes(pkt[2:4], "big") != (64000 + packets) % 65536
                        or int.from_bytes(pkt[8:12], "big") != 1001
                    ):
                        raise ValueError("unexpected RTP")
                    digest.update(len(pkt).to_bytes(2, "big") + pkt)
                    pts = int.from_bytes(pkt[4:8], "big") * Gst.SECOND // 90000
                    buf = Gst.Buffer.new_wrapped(pkt)
                    buf.pts = buf.dts = pts
                    if src.emit("push-buffer", buf) != Gst.FlowReturn.OK:
                        raise ValueError("mux failed")
                    packets += 1
                    if pkt[1] & 128:
                        frames += 1
                        summary.append([time.monotonic(), pts / 1e9])
                        if pts >= int(float(os.getenv("PREROLL_S", "2.5")) * 1e9):
                            srv.preroll.set()
                if child.returncode or frames != 900:
                    raise ValueError((child.returncode, frames))
            finally:
                if child.poll() is None:
                    child.terminate()
    src.emit("end-of-stream")
    msg = pipeline.get_bus().timed_pop_filtered(
        4 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS
    )
    pipeline.set_state(Gst.State.NULL)
    if not msg or msg.type != Gst.MessageType.EOS:
        raise ValueError("WebM EOS")
    srv.complete.set()
    release = float((work / "release.time").read_text())
    lag = [a - release - b for a, b in summary]
    result = dict(
        udp_sha256=digest.hexdigest(),
        udp_packets=packets,
        frames=frames,
        frame_delay_s=[min(lag), mean(lag), max(lag)],
        first_frame_s=lag[0],
        last_frame_s=summary[-1][0] - release,
        webm_bytes=srv.movie.stat().st_size,
    )
    (work / "playout.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result, flush=True)


def main():
    """Wait for the browser before launching the controlled live experiment."""
    t = Path(os.environ["T"])
    work = t / sys.argv[1]
    with ThreadingHTTPServer(("127.0.0.1", 46880), Player) as srv:
        srv.movie = work / "received.webm"
        srv.preroll = threading.Event()
        srv.complete = threading.Event()
        srv.joined = threading.Event()
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        if not srv.joined.wait(70):
            raise TimeoutError("waiting for COSMOS")
        (t / (work.name + ".joined")).touch()
        try:
            receive(t, work, srv)
            until = time.monotonic() + 40
            while (
                not (work / "manual.done").exists()
                and not (work / "browser.json").is_file()
                and time.monotonic() < until
            ):
                time.sleep(0.2)
        finally:
            srv.shutdown()


if __name__ == "__main__":
    main()
