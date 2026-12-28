# SPDX-License-Identifier: Apache-2.0
"""Share one live lunar transport among local COSMOS viewers. No media archive."""

import json
import os
import socket
from urllib.parse import parse_qs, urlsplit
import struct
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
RUN = Path(os.environ["XDG_RUNTIME_DIR"]) / "lunar-crew"
PORT = 46881
VIEWER_FPS = int(os.getenv("LUNAR_VIEWER_FPS", "30"))
if not 1 <= VIEWER_FPS <= 30:
    raise ValueError("invalid browser preview rate")


def parse_profile(target):
    """Accept a fixed set of launch choices without evaluating shell expressions."""
    url = urlsplit(target)
    fields = parse_qs(url.query,keep_blank_values=True,strict_parsing=True,max_num_fields=3) if url.query else {}
    if url.path != "/wall" or url.scheme or url.netloc or url.fragment or set(fields)-{"relays","routing","engine"}:
        raise ValueError("invalid wall path")
    count, mode, engine = (fields.get(key,[default]) for key,default in
                           (("relays","3"),("routing","hybrid"),("engine","c")))
    if any(len(v)!=1 for v in (count,mode,engine)) or count[0] not in set("123456") or (
            mode[0] not in ("single","multi","hybrid") or engine[0] not in ("c","rust")):
        raise ValueError("invalid wall configuration")
    return count[0], mode[0], engine[0]


def publication_stats(timing):
    """Summarize server-side playout after shutdown without keeping frame timestamps."""
    times = timing["published"]
    intervals = [1000 * (b - a) for a, b in zip(times, times[1:])]
    result = dict(size=timing["size"], fps=timing["fps"], published=len(times))
    if intervals:
        if min(intervals) < 0:
            raise ValueError("out-of-order publication")
        result.update(interval_ms=[min(intervals), sum(intervals)/len(intervals), max(intervals)],
                      over_100ms=sum(x > 100 for x in intervals))
    # For each slow publication distinguish a starved display from an empty decoder queue.
    if intervals and timing.get("ready"):
        ready, due = timing["ready"], timing["deadlines"]
        if len(ready) != len(times) or len(due) != len(times):
            raise ValueError("missing playback trace")
        result["ready_late"] = sum(r > t for r,t in zip(ready,due))
        result["slow"] = []
        for k, gap in enumerate(intervals, 1):
            if gap > 80:
                result["slow"].append(dict(frame=k+1, gap_ms=gap,
                    ready_after_previous_ms=(ready[k]-times[k-1])*1000,
                    late_ms=(times[k]-due[k])*1000,
                    packet_ms=(timing["ends"][k]-due[k])*1000,
                    decode_ms=(timing["decoded"][k]-timing["ends"][k])*1000,
                    write_ms=timing.get("write_ms", [None]*len(times))[k],
                    wake_ms=timing.get("wake_ms", [None]*len(times))[k],
                    runqueue_ms=timing.get("runqueue_ms", [None]*len(times))[k],
                    jpeg_ms=(ready[k]-timing["decoded"][k])*1000))
        result["slow"] = sorted(result["slow"], key=lambda v: -v["gap_ms"])[:12]
        for key in ("wake_ms", "runqueue_ms", "write_ms"):
            values = timing.get(key)
            if values:
                result[key] = [min(values),sum(values)/len(values),max(values)]
        result["clocks"] = timing.get("clocks", [])
        result["receiver_cpu_s"] = timing["cpu_s"]
        result["receiver_peak_kib"] = timing["peak_kib"]
    return result


class Pass:
    """Run a private DTN network and retire it after verified drain."""

    def __init__(self, profile):
        """Give this campaign a new session, working directory and isolated sockets."""
        self.profile = profile
        self.temp = TemporaryDirectory(dir="/var/tmp", prefix="crew-live-")
        self.path = Path(self.temp.name)
        self.work = self.path / "pass"
        self.started = time.monotonic()
        self.seconds = int(os.getenv("CREW_SECONDS", "180"))
        self.log = (self.path / "mission.log").open("wb")
        self.proc = subprocess.Popen(
            ["bash", ROOT / "pass.sh", self.path],
            env=dict(os.environ, LUNAR_RELAYS=profile[0], LUNAR_ROUTING=profile[1],
                     LUNAR_ENGINE=profile[2]),
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )
        self.close_sent = False

    def ready(self):
        """Require a first authenticated picture on every input before changing passes."""
        return all((self.work / f"view{i}").exists() for i in (1, 2, 3))

    def close(self):
        """End the source feeds but allow the remaining traffic to drain."""
        if not self.close_sent:
            (self.path / "close").touch()
            self.close_sent = True

    def retire(self):
        """Keep aggregate evidence only, with no session keys, logs or cleartext."""
        self.log.close()
        try:
            if self.proc.returncode:
                print(
                    "Pass failed",
                    (self.path / "mission.log").read_text(errors="replace")[-800:],
                    flush=True,
                )
            else:
                result = json.loads((self.work / "metrics.json").read_text())
                result["crew"] = json.loads((self.work / "crew.json").read_text())
                if (self.work / "network.json").exists():
                    result["network"] = json.loads((self.work / "network.json").read_text())
                    result["viewer_fps_limit"] = VIEWER_FPS
                    result["playout"] = dict(bind_views=os.getenv("LUNAR_BIND_VIEWS") == "1",
                                             slots=int(os.getenv("LUNAR_BUFFER_SLOTS","32")),
                                             vp9_threads=int(os.getenv("LUNAR_VP9_THREADS","2")))
                    result["video"] = []
                    for i in (1, 2, 3):
                        timing = json.loads((self.work / f"timing{i}.json").read_text())
                        result["video"].append(publication_stats(timing))
                result["release"] = float((self.work / "release.time").read_text())
                tmp = RUN / "last.tmp"
                tmp.write_text(json.dumps(result, indent=2) + "\n")
                tmp.replace(RUN / "last.json")
                print("Pass verified", result["crew"], flush=True)
        finally:
            self.temp.cleanup()


class Channel:
    """Share a live edge and overlap two isolated campaigns only during renewal."""

    def __init__(self):
        """Bound concurrent campaigns to two and cap viewers in the request handler."""
        self.lock = threading.Lock()
        self.directory = None
        self.viewers = 0
        self.profile = None
        self.idle_since = time.monotonic()
        self.manager = threading.Thread(target=self.manage, daemon=True)
        self.manager.start()

    def manage(self):
        """Keep serving the previous campaign until its replacement has live pictures."""
        active = []
        retry = 0
        while True:
            time.sleep(0.1)
            now = time.monotonic()
            for run in active.copy():
                if run.proc.poll() is not None:
                    if self.directory == run.work:
                        self.directory = None
                    active.remove(run)
                    run.retire()
                    if run.proc.returncode:
                        retry = now + 4
                elif now - run.started > run.seconds + 120:
                    run.proc.terminate()
            if not self.viewers:
                if now - self.idle_since > 2:
                    for run in active:
                        run.close()
                continue
            with self.lock:
                profile = self.profile
            for run in active:
                if run.profile != profile:
                    run.close()
            matching = [r for r in active if r.profile == profile and not r.close_sent]
            if matching:
                current = matching[-1]
                if self.directory != current.work and current.ready():
                    with self.lock:
                        if self.profile == profile:
                            self.directory = current.work
                    for old in active[:-1]:
                        old.close()
                if not current.close_sent and now - current.started < max(
                    20, current.seconds - 8
                ):
                    continue
            if len(active) < 2 and now >= retry:
                active.append(Pass(profile))
                with self.lock:
                    if self.directory is None and self.profile == profile:
                        self.directory = active[-1].work


class Handler(BaseHTTPRequestHandler):
    """Allow camera subscriptions only from the local COSMOS tool."""

    def do_GET(self):
        """Send lengths and latest camera frames without waiting for the other cameras."""
        origin = self.headers.get("Origin")
        if (
            origin not in ("http://127.0.0.1:2900", "http://localhost:2900")
            or self.headers.get("Host") != f"127.0.0.1:{PORT}"
        ):
            self.send_error(403)
            return
        try:
            profile = parse_profile(self.path)
        except ValueError:
            self.send_error(400)
            return
        channel = self.server.channel
        with channel.lock:
            if channel.viewers and channel.profile != profile:
                self.send_response(409)
                self.send_header("Access-Control-Allow-Origin",origin)
                self.send_header("Content-Type","application/json")
                self.end_headers()
                self.wfile.write(json.dumps(channel.profile).encode())
                return
            if profile != channel.profile:
                channel.directory = None
                channel.profile = profile
            if channel.viewers >= 4:
                self.send_error(503)
                return
            channel.viewers += 1
        try:
            self.connection.settimeout(2)
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            seen = {}
            next_draw = [0.0] * 4
            heartbeat = 0
            while True:
                folder = channel.directory
                if folder:
                    # Tag zero carries network telemetry on the same subscription.
                    for i in range(4):
                        # Keep the full 30 Hz publishers and network snapshots independent
                        # of the cost of decoding three simultaneous 1080p browser previews.
                        if i and time.monotonic() < next_draw[i]:
                            continue
                        path = folder / (f"view{i}" if i else "network.json")
                        try:
                            tag = folder, path.stat().st_mtime_ns
                            if tag == seen.get(i):
                                continue
                            body = path.read_bytes()
                        except FileNotFoundError:
                            continue
                        if not i:
                            body = bytes(1) + body
                        if 9 < len(body) < 524288:
                            self.wfile.write(struct.pack("!I", len(body)) + body)
                            seen[i] = tag
                            if i and VIEWER_FPS < 30:
                                now = time.monotonic()
                                next_draw[i] = max(now - .009, next_draw[i]) + 1/VIEWER_FPS
                if time.monotonic() >= heartbeat:
                    self.wfile.write(bytes(4))
                    heartbeat = time.monotonic() + 0.5
                time.sleep(0.008)
        except (TimeoutError, ConnectionError):
            pass
        finally:
            with channel.lock:
                channel.viewers -= 1
                if not channel.viewers:
                    channel.idle_since = time.monotonic()


if __name__ == "__main__":
    RUN.mkdir(mode=0o700, exist_ok=True)
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as http:
        http.channel = Channel()
        while http.channel.manager.is_alive():
            http.timeout = 1
            http.handle_request()
        raise RuntimeError("camera supervisor stopped")
