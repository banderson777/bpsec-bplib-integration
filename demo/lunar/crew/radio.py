# SPDX-License-Identifier: Apache-2.0
"""Directed CLA provisioning and shared per-band transmit and receive calendars."""

import array
from collections import defaultdict
from contextlib import ExitStack
import math
import socket

CLAS = ("TCPCLv4","UDPCL","STCP","MTCP","SPP","EPP","LTP/UDP","LTP/EPP")
BANDS = ("WiFi","S-band","X-band","Ka-band","Optical/Laser","Fiber")
DEFAULT = dict(send=["TCPCLv4"],receive=["TCPCLv4"],tx={"S-band":20},rx={"S-band":20},
               storage_mib=256)


def profile(row):
    """Old JSON has a single 20 Mbps full-duplex band."""
    return row.get("radio",DEFAULT)


def check(row):
    """Require explicit directions, finite rates, bounded storage and supported CLAs."""
    radio = profile(row)
    if type(radio)!=dict or set(radio)!=set(DEFAULT):
        raise ValueError("Expected send, receive, tx, rx and storage_mib")
    for field in ("send","receive"):
        keys = radio[field]
        if (type(keys)!=list or not keys or any(k not in CLAS for k in keys)
                or len(set(keys))!=len(keys)):
            raise ValueError("Select supported CLAs for "+field)
    for field in ("tx","rx"):
        rates = radio[field]
        if (type(rates)!=dict or not rates or any(b not in BANDS or type(r) not in (int,float)
                or not .001<=r<=1000000 or not math.isfinite(r) for b,r in rates.items())):
            raise ValueError("Select bands and specify 0.001 to 1,000,000 Mbps for "+field)
    if type(radio["storage_mib"])!=int or not 1<=radio["storage_mib"]<=1048576:
        raise ValueError("Storage must be 1 to 1,048,576 whole MiB")


def connect(channels, i, j, kind):
    """Pass a dedicated directional socket, or the receiver's ephemeral LTP port."""
    src,dst = channels[i],channels[j]
    code = CLAS.index(kind)
    tx,rx = bytes([90,j,0,code]),bytes([90,i,1,code])
    if code>=6:
        dst.sendall(rx+bytes(2))
        port = dst.recv(8)
        if len(port)!=2 or port==bytes(2):
            raise RuntimeError("LTP induct failed")
        src.sendall(tx+port)
        if src.recv(8)!=b"K":
            raise RuntimeError("LTP outduct failed")
        return
    with ExitStack() as stack:
        if kind in ("STCP","MTCP"):
            listener = stack.enter_context(socket.create_server(("127.0.0.1",0)))
            a = stack.enter_context(socket.create_connection(listener.getsockname()))
            b = stack.enter_context(listener.accept()[0])
            a.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        else:
            a,b = [stack.enter_context(socket.socket(socket.AF_INET,socket.SOCK_DGRAM))
                   for _ in range(2)]
            for sock in (a,b):
                sock.bind(("127.0.0.1",0))
            a.connect(b.getsockname())
            b.connect(a.getsockname())
        for channel,request,sock in ((src,tx,a),(dst,rx,b)):
            channel.sendall(request+bytes(2))
            channel.sendmsg([b"F"],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,
                                     array.array("i",[sock.fileno()]))])
            if channel.recv(8)!=b"K":
                raise RuntimeError("Link startup failed for "+kind)


class Radio:
    """A band's local Tx and Rx calendars are independent and shared across peers."""

    def __init__(self, nodes):
        self.links = {}
        self.tx,self.rx = defaultdict(float),defaultdict(float)
        self.stats = defaultdict(dict)
        for i,row in nodes.items():
            check(row)
            a = profile(row)
            for j,other in nodes.items():
                if i==j:
                    continue
                check(other)
                b = profile(other)
                cla = next((c for c in a["send"] if c in b["receive"]),None)
                rates = {k:min(r,b["rx"][k]) for k,r in a["tx"].items() if k in b["rx"]}
                if cla and rates:
                    self.links[i,j] = cla,rates

    def duplex(self, i, j):
        """A custody edge requires a real return path, possibly a different CLA and band."""
        return (i,j) in self.links and (j,i) in self.links

    def attach(self, channels, i, j, pair):
        """Negotiate TCPCL only where requested. Keep each directional choice fixed."""
        if not self.duplex(i,j):
            raise ValueError(f"Missing data or custody route between nodes {i} and {j}")
        if "TCPCLv4" in (self.links[i,j][0],self.links[j,i][0]):
            pair(channels,i,j)
        for a,b in ((i,j),(j,i)):
            kind = self.links[a,b][0]
            if kind!="TCPCLv4":
                connect(channels,a,b,kind)

    def quote(self, i, j, size, now):
        """Choose the earliest finish across common bands at the slower endpoint rate."""
        _,rates = self.links[i,j]
        def window(band):
            start = max(now,self.tx[i,band],self.rx[j,band])
            return start+size*8e-6/rates[band],start,band
        return min(map(window,rates))

    def book(self, i, j, size, window):
        """Charge the selected interfaces only. Other bands can overlap."""
        finish,start,band = window
        self.tx[i,band]=self.rx[j,band]=finish
        cla,rates = self.links[i,j]
        row = self.stats[f"{i}-{j}"].setdefault(band,dict(cla=cla,mbps=rates[band],
                                                       bp_bytes=0,busy_s=0,count=0))
        row["bp_bytes"]+=size
        row["busy_s"]+=finish-start
        row["count"]+=1
        return finish
