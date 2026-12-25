"""Shared radio lifecycle, timers and contact accounting for the rover application."""
import math
from pathlib import Path
import subprocess
import time

from compare_ltp import require


class Contact:
    """Serialize complete LTP datagrams over a common half-duplex radio."""

    def __init__(self, build, lab, lang, port, config):
        """Bind one gateway per directed path, retaining separate native inducts."""
        self.config = config
        self.path = lab/"radio.log"
        self.proc = None
        args = [port, port+100, config["bps"], config["slots"], *config["weights"],
                config["reserve"], *config["delay_ms"], int(config["fifo"])]
        with self.path.open("wb") as stream:
            self.proc = subprocess.Popen([build/f"contact-{lang}", *map(str,args)],
                                         stdout=stream, stderr=subprocess.STDOUT)
        try:
            for _ in range(500):
                if self.path.read_text().startswith("ready\n"):
                    return
                require(self.proc.poll() is None, self.path.read_text())
                time.sleep(.005)
            raise TimeoutError("radio startup")
        except BaseException:
            self.close()
            raise

    def close(self):
        """Stop only this trial's radio."""
        if self.proc.poll() is None:
            self.proc.terminate()
        self.proc.wait(5)

    def configure(self, env, flow, rust, base):
        """Route all worker sends via the gateway and account for propagation in deadlines."""
        checkpoint, custody = self.config["timers"][flow]
        prefix = "RUST_BPNODE_LTP_" if rust else "BPNODE_LTP_"
        for kind in ("CHECKPOINT", "REPORT"):
            env[prefix+kind+"_TIMEOUT_MS"] = str(checkpoint)
        if rust:
            env["RUST_BPNODE_CUSTODY_RETRY_MS"] = str(custody)
            for key in ("RUST_BPNODE_PEER", "RUST_BPNODE_LTP_UPSTREAM_PEER"):
                if key in env:
                    host, port = env[key].rsplit(":", 1)
                    env[key] = f"{host}:{int(port)+100}"
        else:
            env["BPNODE_ROVER_CONTACT_BASE"] = str(base+100)
            env["BPNODE_ROVER_CUSTODY_MS"] = str(custody)

    def verify(self, flows):
        """Check non-overlapping serialization and reconcile every byte to the sender traces."""
        require(self.proc.poll() is None, "radio exited")
        traffic = [0]*4
        queues = [[], [], []]
        high = contended = available = 0
        lines = self.path.read_text().splitlines()
        for line in lines[1:]:
            fields = line.split()
            require(fields[0] == "tx", f"radio error {line}")
            link, size, ns, wait, *lengths = map(int,fields[1:])
            require(ns >= available, "exceeded the shared rate")
            bps = self.config["bps"]
            available = ns+(size*8000000000+bps-1)//bps
            high = max(high, sum(lengths))
            traffic[link//2] += size-28
            i = [0,1,1,2][link//2]
            queues[i].append(wait/1e6)
            contended += int(i == 2 and sum(lengths[:2]) > 0)
        links = [e for name in ("science", "suit", "command") for e in flows[name]["links"]]
        require(traffic == [e["packet_bytes"] for e in links], f"radio bytes {traffic} vs {links}")
        return dict(self.config, packets=len(lines)-1, peak_queue=high,
                    cmd_contention=contended, p95_wait_ms=[
                        sorted(q)[math.ceil(len(q)*.95)-1] for q in queues],
                    max_cmd_wait_ms=max(queues[-1]))


def profile(args):
    """Set per-hop delays in milliseconds. The two local links use one-second timers."""
    return dict(fifo=args.fifo, reserve=args.reserve, weights=args.weights, slots=args.slots,
                delay_ms=[1300, 1, 8, 1300], bps=args.bps,
                timers={"science":[3600, 8000], "suit":[1000,1000], "command":[3600,8000]})
