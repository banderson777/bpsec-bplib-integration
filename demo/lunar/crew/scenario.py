# SPDX-License-Identifier: Apache-2.0
"""Independent lunar mission runner using the native C and Rust TCPCL workers."""

import argparse
import sys
from crew import flight
from crew.radio import Radio, profile
from crew.agency_video import View, span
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
    if type(config) != dict or set(config) - {"playout_ms"} != {"seconds","routing","nodes"}:
        raise ValueError("Expected seconds, routing and nodes")
    if "playout_ms" in config and (type(config["playout_ms"])!=int or not 1500<=config["playout_ms"]<=5500):
        raise ValueError("Choose Auto or a playback target of 1500 to 5500 ms")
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
        if type(row) != dict or set(row) - {"radio"} != {"implementation","owner","telemetry","science","video"}:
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
    active = {int(k):v for k,v in nodes.items()}
    links = Radio(active)
    def require(a,b):
        """Reject impossible data or return links before starting any process."""
        for x,y in ((a,b),(b,a)):
            if (x,y) not in links.links:
                raise ValueError(f"No common CLA and band from {NAMES[x]} to {NAMES[y]}")
    for i in ids.intersection(SUITS):
        require(i,2)
    require(2,3)
    for i in ids:
        for a in agencies:
            j = MOC[a]
            if (i in MOC.values() and i!=j and a in active[i]["telemetry"]):
                require(i,j)
            if i in SITES and a in active[i]["telemetry"]:
                require(i,j)
            if not any(a in active[i][field] for field in KINDS.values()):
                continue
            usable = [s for s in ids.intersection(SITES) if links.duplex(s,j)]
            if i in RELAYS and not any(links.duplex(i,s) for s in usable):
                raise ValueError(f"No two-way path from {NAMES[i]} through a station to {a}")
            if i in SURFACE:
                via = any(links.duplex(3,r) and links.duplex(r,s)
                          for r in ids.intersection(RELAYS) for s in usable)
                direct = config["routing"]=="hybrid" and any(links.duplex(3,s) for s in usable)
                if not via and not direct:
                    raise ValueError(f"No data and custody path from Moonbase to {a}")
    return active


def read_process(process):
    """Read cumulative CPU time, resident bytes and thread count from the running worker."""
    raw = Path(f"/proc/{process.pid}/stat").read_text().rsplit(") ",1)[1].split()
    if raw[0] == "Z":
        raise RuntimeError("Native process exited")
    return (round(1000*(int(raw[11])+int(raw[12]))/os.sysconf("SC_CLK_TCK")),
            int(raw[21])*os.sysconf("SC_PAGE_SIZE"),int(raw[17]))


def start_workers(stack, folder, nodes, full):
    """Start one process and one private FULL-sync SQLite store per selected node."""
    from crew.native import rpc
    data = {(i,j):os.urandom(32) for i in nodes for j in MOC.values() if j in nodes}
    signals = {(i,j):os.urandom(32) for i in nodes for j in nodes if i<j}
    processes, channels = {}, {}
    if full:
        flight.prepare(folder, nodes)
    for i,row in nodes.items():
        local, peer = socket.socketpair(type=socket.SOCK_SEQPACKET)
        engine = "rust" if row["implementation"] == "rust" else "c"
        with peer:
            process = flight.boot(stack,folder,i,peer,profile(row)['storage_mib']) if full else stack.enter_context(subprocess.Popen(
                [ROOT/("scenario_"+engine)], stdin=peer, cwd=folder,
                env=dict(os.environ,AGENCY_STORAGE_MIB=str(profile(row)["storage_mib"]))))
        stack.callback(local.close)
        local.settimeout(5)
        processes[i], channels[i] = process,local
    for i,row in nodes.items():
        local = channels[i]
        # Keys for traffic between two MOCs must agree in either direction.
        keys = [data.get((min(i,j),max(i,j)) if i in MOC.values() and j in MOC.values()
                         else (i,j) if j in MOC.values() else (j,i),bytes(32)) for j in range(19)]
        keys += [signals.get(tuple(sorted((i,j))),bytes(32)) for j in range(19)]
        request = struct.pack(">BH",i,2048)+b"".join(keys)+os.fsencode(folder/f"node{i}.db")
        expected = b"S" if row["implementation"]=="rust" else b"K"
        if full:
            expected = b"F"+expected+bytes([flight.EIDS[i]])
            local.settimeout(25)
        try:
            ready = rpc(local,request)
        except Exception:
            if full:
                print((folder/f"node{i}.log").read_text(errors="replace")[-1500:],file=sys.stderr)
            raise
        if full:
            local.settimeout(5)
            flight.verify(processes[i],row["implementation"])
        if ready != expected:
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


def playback_target(config, video, nodes, radio):
    """Use the constrained profile if a single visible station may saturate."""
    if "playout_ms" in config:
        return config["playout_ms"]
    # Measured fixture rate per subscription. Reserve 10% for BP and ancillary data.
    offered=sum(sum(map(len,frames))*8e-6*30/len(frames)*len(nodes[i]["video"])
                for i,frames in video.items())
    sources=set(RELAYS)
    if config["routing"]=="hybrid":
        sources.add(3)
    rates=[max(bands.values()) for (i,j),(_,bands) in radio.links.items()
           if i in sources and j in SITES and radio.duplex(i,j)]
    return 2500 if rates and offered>0.9*min(rates) else 2250


class Receipts:
    """Follow accepted data by record identity, separately from link reservations."""

    def __init__(self):
        self.active = {}
        self.links = defaultdict(Counter)
        self.routes = Counter()
        self.latest = {}

    def accept(self, ticket, sender, receiver, delivered):
        """Advance a chain only after the receiving application accepts the record."""
        path = self.active.pop(ticket.identity, (ticket.source,))
        if path[-1]!=sender or receiver in path or delivered!=(receiver==ticket.meta[19]):
            raise RuntimeError("Discontinuous bundle route")
        path += (receiver,)
        kind = KINDS[ticket.kind]
        self.links[f"{sender}-{receiver}"][kind] += 1
        if not delivered:
            self.active[ticket.identity] = path
            return
        route = "-".join(map(str,path))
        self.routes[kind+"/"+route] += 1
        if ticket.kind=="V":
            self.latest[f"{ticket.source}-{receiver}"] = path

    def release(self, sender, receiver):
        """Count the return only when the prior holder authenticates it."""
        self.links[f"{sender}-{receiver}"]["custody"] += 1

    def check(self, edges, records):
        """Reconcile complete routes, actual exchanges and reverse custody totals."""
        if self.active or sum(self.routes.values())!=records or set(self.links)!=set(edges):
            raise RuntimeError("Incomplete hop receipts")
        for edge,row in self.links.items():
            a,b=edge.split("-")
            if (edges[edge]["count"]!=sum(row.values()) or
                    sum(row.values())-row["custody"]!=self.links[f"{b}-{a}"]["custody"]):
                raise RuntimeError("Inconsistent reverse custody counts")


class Network:
    """Keep plaintext out of the relays and use the pass clock for propagation."""

    def __init__(self, config, folder, stack, full=False):
        self.full = full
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
        # Keep the synchronous controller and its cFE peers on one permitted
        # CPU. Avoid migrating on every request while three decoders compete.
        self.contact_cpu = None
        if full and any(n["video"] for n in self.nodes.values()):
            allowed = os.sched_getaffinity(0)
            if len(allowed)>=4 and os.getenv("AGENCY_AFFINITY","auto")!="off":
                self.contact_cpu = max(allowed)
                os.sched_setaffinity(0,{self.contact_cpu})
                stack.callback(os.sched_setaffinity,0,allowed)
        self.processes,self.sockets = start_workers(stack,folder,self.nodes,full)
        self.sessions = set()
        self.pending = defaultdict(deque)
        self.events = []
        self.counter = itertools.count()
        self.radio = Radio(self.nodes)
        self.downlinks = Counter()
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
        self.views = {}
        self.publications = []
        self.dirty = set()
        self.commits = []
        self.hops = defaultdict(list)
        self.receipts = Receipts()
        self.useful = Counter()
        self.sent = Counter()
        self.samples = defaultdict(list)
        self.process_samples = defaultdict(list)
        self.source_lag = []
        self.offer_bytes = 0
        self.load = os.getloadavg()
        self.cpu_start = time.process_time()
        self.start = time.monotonic()
        self.previous = self.start,self.initial
        if full:
            if self.contact_cpu is not None:
                os.sched_setaffinity(0,allowed-{self.contact_cpu})
            target = playback_target(config,self.video,self.nodes,self.radio)
            for i,frames in self.video.items():
                for agency in self.nodes[i]["video"]:
                    dest = MOC[agency]
                    directory = Path(os.environ.get("AGENCY_VIDEO",str(folder)))
                    self.views[i,dest] = View(stack,directory/f"{i}-{dest}.frame",frames,target,self.contact_cpu)

            if self.contact_cpu is not None:
                os.sched_setaffinity(0,{self.contact_cpu})

    def flush(self):
        """Commit each touched node in parallel before exposing data or ACKs."""
        if self.full and self.dirty:
            before = time.monotonic()
            for node in self.dirty:
                self.sockets[node].sendall(b"G")
            for node in self.dirty:
                if self.sockets[node].recv(8) != b"K":
                    raise RuntimeError("Flight commit failed")
            self.commits.append(1000*(time.monotonic()-before))
        self.dirty.clear()
        for view,record in self.publications:
            view.receive(record,self.start)
        self.publications.clear()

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
            self.dirty.add(i)
            self.generated[key]+=1
            if i==j:
                self.delivered[key]+=1
                self.latency[key].append(0)
                continue
            ticket=self.Ticket(meta,i,kind,now,int.from_bytes(result[1:3],"big"))
            self.received[ticket.identity]=(key,hashlib.sha256(body).digest())
            self.offer_bytes += len(body)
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
            choices=[r for r in rt.visible(k) if self.radio.duplex(i,r) and
                     any(self.radio.duplex(r,s) and self.radio.duplex(s,dest) for s in self.sites)]
            direct=self.station(now,i,dest,t.size) if self.mode=="hybrid" else None
            if direct:
                choices.append(direct)
            if not choices:
                return None
            choice=choices[int.from_bytes(t.identity,"big")%len(choices)]
            if choice in SITES:
                return choice,rt.direct_delay(epoch,choice)
            return choice,self.geometry(epoch,choice,self.sites[0])[2]/299792.458
        site=self.station(now,i,dest,t.size)
        if not site:
            return None
        return site,self.geometry(epoch,i,site)[3]/299792.458

    def station(self, now, origin, dest, size):
        """Compare legal receive windows without reserving the unselected antennas."""
        options=[]
        epoch=(now-self.start)*self.rt.SCALE
        for site in self.sites:
            if (self.used[site]>=2000 or not self.radio.duplex(origin,site)
                    or not self.radio.duplex(site,dest)):
                continue
            finish,_,_=self.radio.quote(origin,site,size,now)
            # Require visibility through serialization, including any queued time.
            end=max(epoch+20,(finish-self.start)*self.rt.SCALE)
            height=min(self.geometry(e,4,site)[1] for e in (epoch,end))
            if height<10:
                continue
            if origin!=3 and not all(self.rt.earth_clear(e,origin) for e in (epoch,end)):
                continue
            options.append((finish,-height,site))
        if not options:
            return None
        return min(options)[2]

    def schedule(self, now):
        """Bound outstanding work, serialize each directed link and pin the exact peer."""
        # A shared receiver must not always serve the first relay in the
        # configuration. Offer oldest records first, one per sender per round.
        candidates = [i for i in self.nodes if self.pending[i]]
        for _ in range(16 if self.full else 1):
            candidates.sort(key=lambda i:self.pending[i][0].created)
            candidates = [i for i in candidates if self.reserve(i,now) and self.pending[i]]
            if not candidates:
                break

    def reserve(self, i, now):
        """Bound the work reserved in one contact tick."""
        q=self.pending[i]
        if not q:
            return False
        t=q[0]
        route=self.next_hop(i,t,now)
        if not route:
            return False
        j,delay=route
        window=self.radio.quote(i,j,t.size,now)
        # Keep the Earth downlink busy over variable database commit times.
        # station() has checked the entire reservation against the contact mask.
        horizon=.072 if j in SITES else .024
        if window[1]>now+(horizon if self.full else 0) or self.used[j]>=2000 or self.used[i]>2048:
            return False
        if tuple(sorted((i,j))) not in self.sessions:
            self.radio.attach(self.sockets,i,j,self.pair)
            self.sessions.add(tuple(sorted((i,j))))
        digest=self.rpc(self.sockets[i],b"P"+bytes([j])+t.identity)
        if len(digest)!=32:
            raise RuntimeError("Missing committed payload")
        q.popleft()
        self.used[j]+=1
        self.dirty.add(i)
        if j in SITES and (i==3 or i in RELAYS):
            self.downlinks["records"]+=1
            if self.radio.rx[j,window[2]]>now:
                self.downlinks["queued"]+=1
            if any(self.radio.rx[s,window[2]]>window[1] for s in self.sites if s!=j):
                self.downlinks["parallel"]+=1
        finish=self.radio.book(i,j,t.size,window)
        self.useful[f"{i}-{j}"]+=int.from_bytes(t.meta[17:19],"big")
        self.sent[i,j,t.identity,True]=now
        self.traffic[f"{i}-{j}"]+=t.size
        heapq.heappush(self.events,(finish+delay,next(self.counter),i,j,t,digest,delay))
        return True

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
            self.dirty.add(j)
            start=self.sent.pop((i,j,t.identity,digest is not None))
            self.hops[f"{i}-{j}"].append((time.monotonic()-start)*1000)
            if digest is None:
                if r!=b"K":
                    raise RuntimeError("Rejected custody signal")
                self.used[j]-=1
                self.receipts.release(i,j)
                self.confirmed+=1
                continue
            state,size,ack=struct.unpack(">cHH",r[:5])
            if state==b"D" and j==t.meta[19]:
                key,expected=self.received.pop(t.identity)
                if hashlib.sha256(r[5:]).digest()!=expected:
                    raise RuntimeError("MOC byte mismatch")
                if self.full and t.kind=="V":
                    self.publications.append((self.views[t.source,j],r[5:]))
                self.delivered[key]+=1
                self.latency[key].append(round((time.monotonic()-t.created)*1000,3))
                self.used[j]-=1
            elif state==b"Q" and j!=t.meta[19]:
                self.pending[j].append(t._replace(size=size))
            else:
                raise RuntimeError("Invalid native handoff")
            self.receipts.accept(t,i,j,state==b"D")
            self.traffic[f"{j}-{i}"]+=ack
            finish=self.radio.book(j,i,ack,self.radio.quote(j,i,ack,now))
            self.sent[j,i,t.identity,False]=now
            heapq.heappush(self.events,(finish+delay,next(self.counter),j,i,t,None,delay))

    def stats(self):
        """Collect actual worker resource counters and MOC delivery progress."""
        elapsed=time.monotonic()-self.start
        nodes={}
        stamp,prev = self.previous
        sample = {i:read_process(p) for i,p in self.processes.items()}
        now = time.monotonic()
        for i,p in self.processes.items():
            cpu,rss,threads=sample[i]
            if now-stamp>=.1:
                self.process_samples[i].append([(cpu-prev[i][0])*.1/(now-stamp),rss/1048576])
            self.peak[i]=max(rss,self.peak[i])
            self.high[i]=max(self.high[i],self.used[i])
            nodes[i]=dict(pid=p.pid,binary=flight.verify(p,self.nodes[i]['implementation']) if self.full else p.args[0].name,cpu_pct=round((cpu-self.initial[i][0])*.1/max(.001,elapsed),2),
                          rss=rss,peak_rss=self.peak[i],threads=threads,held=self.used[i],peak_held=self.high[i])
        if now-stamp>=.1:
            self.previous = now,sample
            for k,name in enumerate(("cpu_pct","rss_mib")):
                self.samples[name].append(sum(x[-1][k] for x in self.process_samples.values()))
        for i,router in self.forwarders.items():
            nodes[i].update(transit=router.name,forwarded=router.count)
        return dict(elapsed=round(elapsed,3),workers=nodes,generated=self.generated,delivered=self.delivered,
                    receipts=self.receipts.links,latest_video=self.receipts.latest,
                    bands=self.radio.stats,hop_bytes=self.traffic,confirmations=self.confirmed)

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
            end = min(frame+4,seconds*30)
            while self.video and frame<end and elapsed>=frame/30:
                self.source_lag.append(1000*(elapsed-frame/30))
                for i,frames in self.video.items():
                    data=frames[frame%len(frames)]
                    for pos in range(0,len(data),7000):
                        self.create(i,"V",struct.pack(">III",frame,pos,len(data))+data[pos:pos+7000],now)
                frame+=1
            self.schedule(now)
            self.flush()
            if elapsed>=report:
                progress(self.stats())
                report=elapsed+.4
            if elapsed>=seconds and tick==seconds and (not self.video or frame==seconds*30) and not self.events and not any(self.pending.values()):
                break
            time.sleep(.001 if self.full else .0004 if self.video else .003)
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
        result=self.stats()
        for i,w in result["workers"].items():
            with closing(sqlite3.connect(f"file:{self.folder}/node{i}.db?mode=ro",uri=True)) as db:
                size=db.execute("pragma page_count").fetchone()[0]*db.execute("pragma page_size").fetchone()[0]
            limit=profile(self.nodes[i])["storage_mib"]
            if size>limit*1048576:
                raise RuntimeError("Custody store quota violation")
            w.update(storage_mib=limit,db_bytes=size)
        elapsed=result["elapsed"]
        for i,rows in self.process_samples.items():
            result["workers"][i].update(cpu_samples=span([v[0] for v in rows]),
                                        rss_mib=span([v[1] for v in rows]))
        playback={f"{i}-{j}":v.finish(frame) for (i,j),v in self.views.items()}
        edges={}
        for (i,j) in self.sessions:
            for a,b in ((i,j),(j,i)):
                edge,rev=f"{a}-{b}",f"{b}-{a}"
                edges[edge]=dict(bp_bytes=self.traffic[edge],payload=self.useful[edge],
                                 delay_ms=span(self.hops[edge]),count=len(self.hops[edge]),
                                 efficiency_pct=round(self.useful[edge]*100/
                                     (self.traffic[edge]+self.traffic[rev]),3))
        local=sum(self.delivered[f"{i}/{name}/telemetry"] for name,i in MOC.items())
        self.receipts.check(edges,sum(self.delivered.values())-local)
        result["routes"]=self.receipts.routes
        if self.sent or self.dirty or sum(map(len,self.hops.values()))!=2*self.confirmed:
            raise RuntimeError("Incomplete hop accounting")
        if self.full:
            result["flight_check"] = flight.check(self.folder,self.processes)
        return dict(result,contact_cpu=self.contact_cpu,downlinks=self.downlinks,views=playback,source_lag_ms=span(self.source_lag),commits_ms=span(self.commits),edges=edges,
                    controller_cpu_s=time.process_time()-self.cpu_start,
                    mbps=self.offer_bytes*8e-6/elapsed,offered_bytes=self.offer_bytes,
                    efficiency_pct=sum(self.useful.values())*100/sum(self.traffic.values()),
                    cpu_pct=span(self.samples["cpu_pct"]),rss_mib=span(self.samples["rss_mib"]),
                    load=[self.load,os.getloadavg()],
                    database_bytes=sum(p.stat().st_size for p in self.folder.glob("node*.db*")),
                    integrity="ok",video_frames_per_suit=frame,
                    latency_ms={k:[min(v),round(sum(v)/len(v),3),max(v)] for k,v in self.latency.items()})


def main():
    """Read JSON from disk or stdin. Emit machine-readable progress and final totals."""
    parser=argparse.ArgumentParser()
    parser.add_argument("--flight",action="store_true")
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
        if args.flight:
            flight.isolate()
        network=Network(config,Path(tmp),stack,args.flight)
        result=network.run(config["seconds"],emit)
    if any(r.process.returncode for r in network.forwarders.values()):
        raise RuntimeError("Transit router failed during shutdown")
    emit(dict(result,config=config,flight=args.flight))


if __name__=="__main__":
    main()
