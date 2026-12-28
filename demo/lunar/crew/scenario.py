# SPDX-License-Identifier: Apache-2.0
"""Independent lunar mission runner using the native C and Rust TCPCL workers."""

import argparse
import sys
from collections import Counter, defaultdict, deque
from contextlib import ExitStack, closing
import hashlib
import heapq
import itertools
import json
import math
import os
from pathlib import Path
import socket
import sqlite3
import struct
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
MOC = {"NASA": 11, "ESA": 17, "JAXA": 18}
SUITS = (1,12,13)
RELAYS = (4,5,6,14,15,16)
SITES = (7,8,9,10)
SURFACE = (*SUITS,2,3)
NAMES = {1:"Suit 1",12:"Suit 2",13:"Suit 3",2:"Rover",3:"Moonbase",
         7:"White Sands",8:"Germany",9:"Spain",10:"Canberra",
         **{n:f"Orbiter {i+1}" for i,n in enumerate(RELAYS)},
         **{n:a+" MOC" for a,n in MOC.items()}}
KINDS = {"T":"telemetry", "S":"science", "V":"video"}


def default():
    """All-C starting point with explicit agency and payload subscriptions."""
    nodes = {}
    for i in (*SURFACE,*RELAYS[:3],*SITES,11):
        nodes[str(i)] = dict(implementation="c", owner="NASA", telemetry=["NASA"],
                             science=["NASA"] if i in SURFACE else [], video=[])
    return dict(seconds=10, routing="hybrid", nodes=nodes)


def validate(config):
    """Accept only a bounded topology and a fixed executable allowlist."""
    if type(config) != dict or set(config) != {"seconds","routing","nodes"}:
        raise ValueError("Expected seconds, routing and nodes")
    if type(config["seconds"]) != int or not 1 <= config["seconds"] <= 60:
        raise ValueError("Duration must be 1 to 60 seconds")
    if config["routing"] not in ("single","multi","hybrid"):
        raise ValueError("Unknown routing mode")
    nodes = config["nodes"]
    if type(nodes) != dict or not set(nodes) <= {str(i) for i in NAMES}:
        raise ValueError("Unknown node")
    ids = set(map(int,nodes))
    agencies = {a for a,n in MOC.items() if n in ids}
    if not {2,3} <= ids or not ids.intersection(SITES) or not agencies:
        raise ValueError("Include rover, Moonbase, a ground station and a MOC")
    for order in (SUITS, RELAYS):
        count = len(ids.intersection(order))
        if (order == RELAYS and not count) or not set(order[:count]) <= ids:
            raise ValueError("Use contiguous suits and at least one relay")
    for key,row in nodes.items():
        i = int(key)
        if type(row) != dict or set(row) != {"implementation","owner","telemetry","science","video"}:
            raise ValueError("Invalid fields at "+NAMES[i])
        choices = ("c","rust","hdtn","ion","ud3tn") if i in (2,3,*SITES,*RELAYS) else ("c","rust")
        if row["implementation"] not in choices:
            raise ValueError("Unsupported worker at "+NAMES[i])
        owner = row["owner"]
        if not isinstance(owner,str) or owner not in MOC or (i in MOC.values() and MOC[owner] != i):
            raise ValueError("Invalid owner at "+NAMES[i])
        for name in ("telemetry","science","video"):
            values = row[name]
            if (type(values) != list or any(type(x)!=str or x not in agencies for x in values)
                    or len(values)!=len(set(values))):
                raise ValueError("Invalid or inactive recipient at "+NAMES[i])
        if not row["telemetry"] or (row["science"] and i not in SURFACE) or (row["video"] and i not in SUITS):
            raise ValueError("Each node needs telemetry. Only surface nodes send science and suits send video.")
    return {int(k):v for k,v in nodes.items()}


def read_process(process):
    """Read cumulative CPU time, resident bytes and thread count from the running worker."""
    raw = Path(f"/proc/{process.pid}/stat").read_text().rsplit(") ",1)[1].split()
    if raw[0] == "Z":
        raise RuntimeError("Native process exited")
    return (round(1000*(int(raw[11])+int(raw[12]))/os.sysconf("SC_CLK_TCK")),
            int(raw[21])*os.sysconf("SC_PAGE_SIZE"),int(raw[17]))


def start_workers(stack, folder, nodes):
    """Start one process and one private FULL-sync SQLite store per selected node."""
    from crew.native import rpc
    data = {(i,j):os.urandom(32) for i in nodes for j in MOC.values() if j in nodes}
    signals = {(i,j):os.urandom(32) for i in nodes for j in nodes if i<j}
    processes, channels = {}, {}
    for i,row in nodes.items():
        local, peer = socket.socketpair(type=socket.SOCK_SEQPACKET)
        engine = "rust" if row["implementation"] == "rust" else "c"
        with peer:
            process = stack.enter_context(subprocess.Popen(
                [ROOT/("scenario_"+engine)], stdin=peer, cwd=folder))
        stack.callback(local.close)
        local.settimeout(5)
        processes[i], channels[i] = process,local
        # Keys for traffic between two MOCs must agree in either direction.
        keys = [data.get((min(i,j),max(i,j)) if i in MOC.values() and j in MOC.values()
                         else (i,j) if j in MOC.values() else (j,i),bytes(32)) for j in range(19)]
        keys += [signals.get(tuple(sorted((i,j))),bytes(32)) for j in range(19)]
        request = struct.pack(">BH",i,2048)+b"".join(keys)+os.fsencode(folder/f"node{i}.db")
        if rpc(local,request) != (b"S" if row["implementation"]=="rust" else b"K"):
            raise RuntimeError("Worker identity mismatch")
    return processes,channels


class Forwarder:
    """Carry the sealed bundle through an isolated BPv7 router before the next custody hop."""

    def __init__(self, stack, folder, name):
        folder.mkdir()
        self.name=name
        self.count=0
        self.local,peer=socket.socketpair(type=socket.SOCK_SEQPACKET)
        self.local.settimeout(45)
        with peer:
            self.process=stack.enter_context(subprocess.Popen(
                ["unshare","--user","--map-root-user","--net","--ipc","--pid","--fork","--mount-proc",
                 "--kill-child",sys.executable,"-B",ROOT/"crew"/"scenario_bridge.py",name,str(peer.fileno())],
                pass_fds=(peer.fileno(),),cwd=folder,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL))
        stack.callback(self.local.close)
        if self.local.recv(64)!=b"ready":
            raise RuntimeError(f"{name} startup failed")
        self.local.settimeout(8)

    def send(self, net, i, j, ticket, digest):
        """Pass only actual bridge output to TCPCL and verify it against the sealed offer."""
        src,dst=net.sockets[i],net.sockets[j]
        request=bytes([j])+ticket.identity
        wire=net.rpc(src,b"W"+request)
        carried=net.rpc(self.local,wire)
        if not carried or hashlib.sha256(carried).digest()!=digest:
            raise RuntimeError("Forwarder returned the wrong data")
        dst.sendall(b"I"+bytes([i])+ticket.meta+digest)
        if net.rpc(src,b"E"+request+carried)!=b"K":
            raise RuntimeError("TCPCL bridge send failed")
        self.count+=1
        return dst.recv(16384)


class Network:
    """Keep plaintext out of the relays and use the pass clock for propagation."""

    def __init__(self, config, folder, stack):
        self.nodes = validate(config)
        self.folder = folder
        self.relays = [i for i in RELAYS if i in self.nodes]
        self.sites = [i for i in SITES if i in self.nodes]
        self.mode = config["routing"]
        os.environ.update(LUNAR_ROUTING=self.mode,LUNAR_RELAYS=str(len(self.relays)),
                          LUNAR_CONTINUOUS="1",LUNAR_TIME_SCALE="3600")
        import routing as rt
        from contact import geometry
        from crew.native import exchange,pair,rpc,Ticket
        self.rt, self.geometry = rt,geometry
        self.exchange,self.pair,self.rpc,self.Ticket = exchange,pair,rpc,Ticket
        if rt.RELAYS != tuple(self.relays) or rt.MODE != self.mode:
            raise ValueError("Start each campaign in a fresh process")
        self.forwarders={i:Forwarder(stack,folder/f"router{i}",row["implementation"])
                         for i,row in self.nodes.items() if row["implementation"] not in ("c","rust")}
        self.processes,self.sockets = start_workers(stack,folder,self.nodes)
        self.sessions = set()
        self.pending = defaultdict(deque)
        self.events = []
        self.counter = itertools.count()
        self.free = defaultdict(float)
        self.used = Counter()
        self.generated,self.delivered,self.traffic = Counter(),Counter(),Counter()
        self.received = {}
        self.confirmed = 0
        self.high = Counter()
        self.latency = defaultdict(list)
        self.video = {}
        self.initial = {i:read_process(p) for i,p in self.processes.items()}
        self.peak = Counter()
        for i,row in self.nodes.items():
            if row["video"]:
                from crew.camera import read_ivf
                self.video[i] = read_ivf(ROOT / "cameras" / f"{SUITS.index(i)+1}-1600.ivf",3840,2160,30)
        self.start = time.monotonic()

    def create(self, i, kind, payload, now):
        """The selected worker seals one destination-specific copy per subscribed MOC."""
        for agency in self.nodes[i][KINDS[kind]]:
            j = MOC[agency]
            key = f"{i}/{agency}/{KINDS[kind]}"
            result = self.rpc(self.sockets[i],(b"M" if kind=="V" else kind.encode())+bytes([j])+payload)
            if result[:1] != (b"D" if i==j else b"Q") or len(result)<=23:
                raise RuntimeError("Source failed durable admission")
            meta,body = result[3:23],result[23:]
            if meta[19]!=j or meta[10]!=i or meta[0]!=ord(kind):
                raise RuntimeError("Unexpected native address")
            if kind=="T":
                import cbor2
                if cbor2.loads(body) != [i,*struct.unpack(">5Q",payload)]:
                    raise RuntimeError("Telemetry encoding mismatch")
            elif payload!=body:
                raise RuntimeError("Source byte mismatch")
            self.generated[key]+=1
            if i==j:
                self.delivered[key]+=1
                self.latency[key].append(0)
                continue
            ticket=self.Ticket(meta,i,kind,now,int.from_bytes(result[1:3],"big"))
            self.received[ticket.identity]=(key,hashlib.sha256(body).digest())
            self.pending[i].append(ticket)
            self.used[i]+=1

    def next_hop(self, i, t, now):
        """Choose only participating nodes with a usable forward path."""
        rt=self.rt
        if i in SUITS:
            return 2,1/299792.458
        if i==2:
            return 3,18/299792.458
        dest=t.meta[19]
        if i in MOC.values() or i in SITES:
            return dest,.03
        k=int((now-self.start)/rt.TICK)
        epoch=(now-self.start)*rt.SCALE
        if i==3:
            choices=list(rt.visible(k))
            if self.mode=="hybrid" and self.station(epoch):
                choices.append(self.station(epoch))
            if not choices:
                return None
            choice=choices[int.from_bytes(t.identity,"big")%len(choices)]
            if choice in SITES:
                return choice,rt.direct_delay(epoch,choice)
            return choice,self.geometry(epoch,choice,self.sites[0])[2]/299792.458
        site=self.station(epoch)
        if not site or not all(rt.earth_clear(e,i) for e in (epoch,epoch+20)):
            return None
        return site,self.geometry(epoch,i,site)[3]/299792.458

    def station(self, epoch):
        """Check the selected ground subset independently of the four-site preset."""
        def height(s):
            return min(self.geometry(e,4,s)[1] for e in (epoch,epoch+20))
        best=max(self.sites,key=height)
        return best if height(best)>=10 else None

    def schedule(self, now):
        """Bound outstanding work, serialize each directed link and pin the exact peer."""
        for i in self.nodes:
            q=self.pending[i]
            if not q:
                continue
            t=q[0]
            route=self.next_hop(i,t,now)
            if not route:
                continue
            j,delay=route
            if self.free[i,j]>now or self.used[j]>=2000 or self.used[i]>2048:
                continue
            if tuple(sorted((i,j))) not in self.sessions:
                self.pair(self.sockets,i,j)
                self.sessions.add(tuple(sorted((i,j))))
            digest=self.rpc(self.sockets[i],b"P"+bytes([j])+t.identity)
            if len(digest)!=32:
                raise RuntimeError("Missing committed payload")
            q.popleft()
            self.used[j]+=1
            self.free[i,j]=now+t.size*8e-6/20
            self.traffic[f"{i}-{j}"]+=t.size
            heapq.heappush(self.events,(self.free[i,j]+delay,next(self.counter),i,j,t,digest,delay))

    def receive(self, now):
        """Forward native TCPCL data and return only authenticated durable custody signals."""
        for _ in range(64):
            if not self.events or self.events[0][0]>now:
                break
            _,_,i,j,t,digest,delay=heapq.heappop(self.events)
            if digest is not None and i in self.forwarders:
                r=self.forwarders[i].send(self,i,j,t,digest)
            else:
                r=self.exchange(self.sockets,i,j,t,digest)
            if digest is None:
                if r!=b"K":
                    raise RuntimeError("Rejected custody signal")
                self.used[j]-=1
                self.confirmed+=1
                continue
            state,size,ack=struct.unpack(">cHH",r[:5])
            if state==b"D" and j==t.meta[19]:
                key,expected=self.received.pop(t.identity)
                if hashlib.sha256(r[5:]).digest()!=expected:
                    raise RuntimeError("MOC byte mismatch")
                self.delivered[key]+=1
                self.latency[key].append(round((time.monotonic()-t.created)*1000,3))
                self.used[j]-=1
            elif state==b"Q" and j!=t.meta[19]:
                self.pending[j].append(t._replace(size=size))
            else:
                raise RuntimeError("Invalid native handoff")
            self.traffic[f"{j}-{i}"]+=ack
            self.free[j,i]=max(now,self.free[j,i])+ack*8e-6/20
            heapq.heappush(self.events,(self.free[j,i]+delay,next(self.counter),j,i,t,None,delay))

    def stats(self):
        """Collect actual worker resource counters and MOC delivery progress."""
        elapsed=time.monotonic()-self.start
        nodes={}
        for i,p in self.processes.items():
            cpu,rss,threads=read_process(p)
            self.peak[i]=max(rss,self.peak[i])
            self.high[i]=max(self.high[i],self.used[i])
            nodes[i]=dict(pid=p.pid,binary=p.args[0].name,cpu_pct=round((cpu-self.initial[i][0])*.1/max(.001,elapsed),2),
                          rss=rss,peak_rss=self.peak[i],threads=threads,held=self.used[i],peak_held=self.high[i])
        for i,router in self.forwarders.items():
            nodes[i].update(transit=router.name,forwarded=router.count)
        return dict(elapsed=round(elapsed,3),workers=nodes,generated=self.generated,delivered=self.delivered,
                    hop_bytes=self.traffic,confirmations=self.confirmed)

    def run(self, seconds, progress):
        """Issue 1 Hz samples and optional 30 Hz video, then require complete drain."""
        tick=frame=0
        report=0
        while True:
            now=time.monotonic()
            elapsed=now-self.start
            if elapsed>seconds+120:
                raise RuntimeError("Contact drain timed out")
            self.receive(now)
            if tick<seconds and elapsed>=tick:
                for i,p in self.processes.items():
                    sample=struct.pack(">5Q",round(elapsed*1000),*read_process(p),self.used[i])
                    self.create(i,"T",sample,now)
                    if self.nodes[i]["science"]:
                        # Simulated instrument sample with timestamp and calibrated test ramp.
                        self.create(i,"S",struct.pack(">II",i,tick)+bytes(range(256))*4,now)
                tick+=1
            if self.video and frame<seconds*30 and elapsed>=frame/30:
                for i,frames in self.video.items():
                    data=frames[frame%len(frames)]
                    for pos in range(0,len(data),12000):
                        self.create(i,"V",struct.pack(">III",frame,pos,len(data))+data[pos:pos+12000],now)
                frame+=1
            self.schedule(now)
            if elapsed>=report:
                progress(self.stats())
                report=elapsed+.4
            if elapsed>=seconds and tick==seconds and (not self.video or frame==seconds*30) and not self.events and not any(self.pending.values()):
                break
            time.sleep(.0004 if self.video else .003)
        if any(not r.count for r in self.forwarders.values()):
            raise RuntimeError("Unused transit router")
        if self.received or any(self.used.values()) or self.delivered!=self.generated:
            raise RuntimeError("Incomplete scenario")
        count=receipts=0
        for i in self.nodes:
            with closing(sqlite3.connect(f"file:{self.folder}/node{i}.db?mode=ro",uri=True)) as db:
                if db.execute("pragma quick_check").fetchall()!=[("ok",)]:
                    raise RuntimeError("Database integrity failure")
                held,done,sent=db.execute("select sum(state=0),sum(state=1),sum(state=2) from bundles").fetchone()
                if held:
                    raise RuntimeError("Outstanding native custody")
                count+=sent or 0
                receipts+=done or 0
        if count!=self.confirmed or receipts!=sum(self.delivered.values()):
            raise RuntimeError("Disposition mismatch")
        return dict(self.stats(),integrity="ok",video_frames_per_suit=frame,
                    latency_ms={k:[min(v),round(sum(v)/len(v),3),max(v)] for k,v in self.latency.items()})


def main():
    """Read JSON from disk or stdin. Emit machine-readable progress and final totals."""
    parser=argparse.ArgumentParser()
    parser.add_argument("path",nargs="?",type=argparse.FileType("r"))
    args=parser.parse_args()
    if args.path is None:
        print(json.dumps(default(),indent=2))
        return
    config=json.load(args.path)
    validate(config)
    os.umask(0o077)
    def emit(state):
        print(json.dumps(state),flush=True)
    with tempfile.TemporaryDirectory(prefix="lunar-scenario-") as tmp,ExitStack() as stack:
        network=Network(config,Path(tmp),stack)
        result=network.run(config["seconds"],emit)
    if any(r.process.returncode for r in network.forwarders.values()):
        raise RuntimeError("Transit router failed during shutdown")
    emit(dict(result,config=config))


if __name__=="__main__":
    main()
