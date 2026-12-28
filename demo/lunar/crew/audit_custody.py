# SPDX-License-Identifier: Apache-2.0
"""Independent post-run verification of every durable BP and CCS in a lunar pass."""

import hashlib
import io
import sqlite3
from contextlib import closing

import cbor2
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from crew.downlink import checked

EIDS = {1:10,2:20,3:30,4:40,5:41,6:42,7:70,8:80,9:43,10:44,11:50,12:11,13:12,14:45,15:46,16:47}


def unseal(wire, key):
    """Verify block structure and decrypt independently of the worker implementation."""
    if not __debug__:
        raise RuntimeError("verification requires enabled assertions")
    primary, *blocks, payload = cbor2.loads(wire)
    assert wire == b"\x9f"+b"".join(map(cbor2.dumps,[primary,*blocks,payload]))+b"\xff"
    security = blocks.pop()
    assert checked(primary[:-1]) == cbor2.dumps(primary)
    assert payload[:4] == [1,1,0,0]
    if blocks:
        assert len(blocks) == 1 and blocks[0][:4] == [13,2,0,1]
        assert checked(blocks[0][:-1]) == cbor2.dumps(blocks[0])
    assert security[:4] == [12,3 if blocks else 2,1,0]
    stream = io.BytesIO(security[4])
    targets, context, flags, source, params, results = [cbor2.load(stream) for _ in range(6)]
    assert not stream.read() and (targets,context,flags) == ([1],2,1)
    assert source == [2,[primary[4][1][0],0]] and params[1:] == [[2,3],[4,7]]
    assert params[0][0] == 1 and len(params[0][1]) == 12
    assert results[0][0][0] == 1 and len(results[0][0][1]) == 16
    aad = b"\x07"+cbor2.dumps(primary)+bytes(payload[:3]+security[:3])
    return AESGCM(key).decrypt(params[0][1], payload[4]+results[0][0][1], aad)


def audit(folder, summary):
    """Check the stored custody chain, authenticated payloads and all release decisions."""
    if not __debug__:
        raise RuntimeError("verification requires enabled assertions")
    raw = (folder/"mission.keys").read_bytes()
    width = 14 if len(raw) == 32*(14+14*14) else 17
    assert len(raw) == 32*(width+width*width)
    keys = [raw[i:i+32] for i in range(0,len(raw),32)]
    origins, sinks, sent, received = {}, {}, {}, {}
    counts = {82:0,84:0}
    checks = 0
    nodes = set(map(int,summary["held"]))
    for node in nodes:
        file = folder/f"aux{node}.db"
        with closing(sqlite3.connect(file.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            for row in db.execute("SELECT id,meta,wire,ack,digest,upstream,peer,state FROM bundles"):
                uid,meta,wire,ack,digest,up,peer,state = row
                src = uid >> 48
                assert uid == int.from_bytes(meta[9:17],"big")
                primary,cte,bcb,payload = cbor2.loads(wire)
                service = 0 if meta[0] == 82 else 2
                assert primary[3] == [2,[50,service]] and primary[4] == [2,[EIDS[src],service]]
                assert primary[6] == [int.from_bytes(meta[1:9],"big"),uid]
                owner = up if node == 11 else node
                assert cbor2.loads(cte[4]) == [uid,EIDS[src],[2,[EIDS[owner],0]]]
                body = unseal(wire,keys[src])
                assert len(body) == int.from_bytes(meta[17:],"big")
                value = cbor2.loads(body)
                if service:
                    assert len(value) == 6 and value[0] == src
                else:
                    assert value[0] == 14 and set(value[1]) == {0}
                immutable = cbor2.dumps([primary,bcb,payload])
                checks += 1
                if up:
                    signal = unseal(ack, keys[width+width*min(node,up)+max(node,up)])
                    header = cbor2.loads(ack)[0]
                    assert header[3:5] == [[2,[EIDS[up],0]],[2,[EIDS[node],0]]]
                    assert cbor2.loads(signal) == [13,{1:[[EIDS[src],uid,[1]]]}]
                    received[uid,up,node] = digest,immutable
                else:
                    assert node == src and not ack
                    origins[uid] = immutable
                    counts[meta[0]] += 1
                if node == 11:
                    assert state == 1 and not peer
                    sinks[uid] = immutable
                else:
                    assert state == 2 and peer
                    sent[uid,node,peer] = hashlib.sha256(wire).digest(),immutable
    assert sent == received and len(sent) == summary["confirmations"]
    assert origins == sinks and origins
    for code,kind in ((82,"report"),(84,"telemetry")):
        assert counts[code] == summary["counts"][kind]["delivered"]
    return dict(databases=len(nodes), protected_copies=checks, unique_deliveries=len(sinks),
                verified_acceptances=len(sent), immutable_payloads=True)
