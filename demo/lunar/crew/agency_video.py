# SPDX-License-Identifier: Apache-2.0
"""Only authenticated deliveries are eligible for live playback."""

from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import resource
import struct
import queue
import threading
import subprocess
import sys
import time


def span(values):
    """Minimum, arithmetic mean and maximum."""
    return [round(x,3) for x in (min(values),sum(values)/len(values),max(values))] if values else []


class View:
    """Reassemble verified chunks by destination and frame before passing them to VP9."""

    def __init__(self, stack, path, camera, playout_ms, contact_cpu):
        self.camera = camera
        self.path = path
        self.next = 0
        self.frames = defaultdict(dict)
        self.high = 0
        self.arrivals = []
        self.decoder = stack.enter_context(subprocess.Popen(
            [sys.executable,"-B",__file__,str(path),str(playout_ms),str(contact_cpu)], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,bufsize=262144))

        self.pipe = queue.Queue(maxsize=120)
        self.writer = threading.Thread(target=self.write, daemon=True)
        self.writer.start()
        stack.callback(self.stop)

    def write(self):
        """Keep decoder timing independent of custody and forwarding."""
        try:
            while packet := self.pipe.get():
                self.decoder.stdin.write(packet)
                self.decoder.stdin.flush()
        except (BrokenPipeError,OSError):
            pass

    def stop(self):
        """Unblock a pending consumer on a failed mission."""
        if self.writer.is_alive():
            self.decoder.kill()
            try:
                self.pipe.put_nowait(None)
            except queue.Full:
                pass
            self.writer.join(3)

    def receive(self, record, start):
        """Deliver only complete, sequential frames identical to the original fixture."""
        frame, offset, length = struct.unpack(">III",record[:12])
        data = record[12:]
        original = self.camera[frame%len(self.camera)]
        if (len(original)!=length or offset%7000 or not data or frame < self.next or
                data!=original[offset:offset+7000] or offset in self.frames[frame]):
            raise ValueError("Invalid delivered video chunk")
        self.frames[frame][offset] = data
        self.high = max(self.high,len(self.frames))
        if self.high > 512:
            raise RuntimeError("Playback reorder queue exhausted")
        while self.next in self.frames:
            parts = self.frames[self.next]
            expected = self.camera[self.next%len(self.camera)]
            if len(parts) != (len(expected)+6999)//7000:
                break
            packet = b"".join(parts[i] for i in sorted(parts))
            if packet != expected:
                raise RuntimeError("Frame mismatch")
            self.arrivals.append(1000*(time.monotonic()-start-self.next/30))
            self.pipe.put(struct.pack(">Id",len(packet),start)+packet,timeout=3)
            del self.frames[self.next]
            self.next += 1

    def finish(self, count):
        """Reject incomplete streams and require every frame to decode."""
        if self.frames or self.next!=count:
            raise RuntimeError("Missing camera records")
        self.pipe.put(None,timeout=5)
        self.writer.join(10)
        if self.writer.is_alive():
            raise TimeoutError("Decoder backlog")
        data,_ = self.decoder.communicate(timeout=30)
        result = json.loads(data)
        if self.decoder.returncode or result["frames"]!=count:
            raise RuntimeError("Decode failed")
        return dict(result,reorder_peak=self.high,arrival_ms=span(self.arrivals))


def publish(path, frame, image, start, delay):
    """Stage one verified preview off the decode thread and swap at its deadline."""
    pending = path.with_suffix(".tmp")
    pending.write_bytes(struct.pack(">I",frame+1)+image)
    target = start + frame/30
    time.sleep(max(0,target+delay-time.monotonic()))
    pending.replace(path)
    now = time.monotonic()
    return now-start,(now-target)*1000


def decode(path, playout_ms, contact_cpu):
    """Run one independent MOC decoder with atomic 1080p publication."""
    import gi
    gi.require_version("Gst","1.0")
    from gi.repository import Gst
    Gst.init(None)
    pipeline = Gst.parse_launch(
        "appsrc name=inlet format=time block=true max-bytes=1048576 caps=video/x-vp9 "
        "! vp9dec name=decoder threads=1 ! videoscale method=nearest-neighbour "
        "! video/x-raw,width=1920,height=1080 ! videoconvert ! jpegenc quality=80 "
        "! appsink name=screen sync=false async=false max-buffers=3")
    source = pipeline.get_by_name("inlet")
    screen = pipeline.get_by_name("screen")
    published, latency, ready = [], [], []
    jobs = deque()

    def collect():
        """Propagate write failures and keep no more than eight pending previews."""
        timestamp, lag = jobs.popleft().result()
        published.append(timestamp)
        latency.append(lag)

    digest = hashlib.sha256()
    pipeline.set_state(Gst.State.PLAYING)
    try:
        # A single publisher maintains FIFO order and owns the temporary file.
        # Decode ahead only while there is room, without adding startup delay.
        # Keep deadline waits off the busy VP9 cores. Only this writer thread
        # shares the contact CPU, using the runner's original permitted set.
        def place_writer():
            """Apply mission affinity only to the timing and publication thread."""
            if contact_cpu is not None:
                os.sched_setaffinity(0,{contact_cpu})

        with ThreadPoolExecutor(max_workers=1,initializer=place_writer) as output:
            while header := sys.stdin.buffer.read(12):
                n,start = struct.unpack(">Id",header)
                if not 0 < n < 200000:
                    raise ValueError("Invalid frame length")
                packet = sys.stdin.buffer.read(n)
                if len(packet)!=n:
                    raise EOFError("Truncated VP9 frame")
                digest.update(packet)
                frame = len(ready)
                buf = Gst.Buffer.new_wrapped(packet)
                buf.pts = buf.dts = frame*Gst.SECOND//30
                buf.duration = Gst.SECOND//30
                if source.emit("push-buffer",buf)!=Gst.FlowReturn.OK:
                    raise RuntimeError("VP9 input")
                sample = screen.emit("try-pull-sample",3*Gst.SECOND)
                if not sample:
                    raise RuntimeError("No decoded sample")
                if not frame:
                    pad = pipeline.get_by_name("decoder").get_static_pad("src")
                    info = pad.get_current_caps().get_structure(0)
                    if (info.get_value("width"),info.get_value("height")) != (3840,2160):
                        raise ValueError("Expected UHD")
                jpeg = sample.get_buffer()
                image = jpeg.extract_dup(0,jpeg.get_size())
                ready.append(1000*(time.monotonic()-start-frame/30))
                jobs.append(output.submit(publish,path,frame,image,start,playout_ms/1000))
                if len(jobs)>=8:
                    collect()
            while jobs:
                collect()
    finally:
        pipeline.set_state(Gst.State.NULL)
    use = resource.getrusage(resource.RUSAGE_SELF)
    gaps = [1000*(b-a) for a,b in zip(published,published[1:])]
    print(json.dumps(dict(frames=len(published),size=[3840,2160],fps=30,sha256=digest.hexdigest(),
                          first_s=published[0],last_s=published[-1],interval_ms=span(gaps),
                          playout_ms=playout_ms,ready_ms=span(ready),over_100ms=sum(g>100 for g in gaps),latency_ms=span(latency),
                          cpu_s=use.ru_utime+use.ru_stime,peak_kib=use.ru_maxrss)))


if __name__=="__main__":
    decode(Path(sys.argv[1]),int(sys.argv[2]),None if sys.argv[3]=="None" else int(sys.argv[3]))
