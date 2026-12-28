# SPDX-License-Identifier: Apache-2.0
"""Signed lunar transfers across cFE hosts, HDTN and µD3TN."""

import asyncio as aio
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import struct
import subprocess as sp
import sys
from contextlib import ExitStack, closing
from pathlib import Path
from types import SimpleNamespace

import five_node as f
import routing as rt
from test_ion import require

from contact import CUSTODY, EID, INDEPENDENT, SUITS, Switch, clock, downstream, span


def path(k):
    """Get an absolute configured lab path."""
    return Path(os.environ[k])


base = int(os.getenv("CONTACT_BASE", "39500"))


def addr(i):
    """Return a loopback endpoint."""
    return ("127.0.0.1", base + i)


def ep(i):
    """Format a cFE peer."""
    return "127.0.0.1:" + str(base + i)


def stop(p):
    """Terminate only children owned by this run."""
    if p.poll() == None:
        p.terminate()
        try:
            p.wait(3)
        except sp.TimeoutExpired:
            p.kill()
            p.wait()


def ground(stack, work, procs):
    """Start the two forwarding-only stations on separate native ports."""
    from compare_relays import hdtn_node
    from expanded_relays import collect, external

    hd = work / "WhiteSands"
    hd.mkdir()
    de = work / "Weilheim"
    de.mkdir()
    rx = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
    rx.bind(addr(300))
    rx.settimeout(5)
    args = SimpleNamespace(hdtn_root=path("H"), uncapped=True, secure_endpoint=True)
    procs[7] = hdtn_node(args, stack, hd, 17, "udp", "udp", base + 200)

    def udp(wire):
        """Use the genuine HDTN UDP induct and outduct."""
        rx.sendto(wire, addr(234))
        return rx.recv(65535)

    listener = stack.enter_context(socket.create_server(addr(500)))
    listener.settimeout(7)
    external(stack, de, "ud3tn", 17, base + 400, "mtcp", "ud3tn")
    children = Path("/proc/self/task/" + str(os.getpid()) + "/children").read_text().split()
    ids = [int(i) for i in children if Path("/proc/" + i + "/cwd").resolve() == de]
    require(len(ids) == 1, "unique µD3TN child")
    procs[8] = SimpleNamespace(pid=ids[0])
    outgoing = stack.enter_context(socket.create_connection(addr(434), timeout=5))
    outgoing.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    incoming = stack.enter_context(listener.accept()[0])
    incoming.settimeout(5)

    def mtcp(wire):
        """Use the genuine µD3TN contact and MTCP outduct."""
        import cbor2

        outgoing.sendall(cbor2.dumps(wire))
        return collect(incoming, True)

    return {7: udp, 8: mtcp}


def provision(work, data):
    """Use distinct PSP files and one signed session per source."""
    runtime = work / "runtime"
    session, inputs = f.initialize_run(runtime, path("B"))
    (runtime / "node5").rename(runtime / "node11")
    nodes = {i: runtime / f"node{i}" for i in EID}
    for node in nodes.values():
        if not node.exists():
            shutil.copytree(path("B") / "install/cpu1", node)
            (node / "session").write_bytes(session)
    for i in (1, 11):
        (nodes[i] / "video.key").unlink()
    for i in SUITS:
        sender = nodes[i]
        sink = nodes[11]
        if INDEPENDENT:
            slot = f"suit{EID[i]}"
            sink = sink / slot
            sink.mkdir()
            (sink / "receipts").mkdir()
            (sink / "output").mkdir()
            (sender / "input").mkdir(exist_ok=True)
            (sender / "input/stream").touch()
            (sender / "session").write_bytes(os.urandom(16))
            shutil.copy2(sender / "session", sink)
        for alg, owner, peer, name in [
            ("ML-KEM-768", sink, sender, "kem"),
            ("ML-DSA-65", sender, sink, "sign"),
        ]:
            key = owner / (name + ".pem")
            sp.run(["openssl", "genpkey", "-algorithm", alg, "-out", key], check=True)
            sp.run(
                ["openssl", "pkey", "-in", key, "-pubout", "-out", peer / (name + ".pub")],
                check=True,
            )
        if INDEPENDENT:
            for relay in (2, 10):
                pins = nodes[relay] / slot
                pins.mkdir()
                for item in (sender / "session", sender / "kem.pub", sink / "sign.pub"):
                    shutil.copy2(item, pins)
    (runtime / "manifest.json").write_text(json.dumps({"build": str(path("B"))}))
    if os.getenv("LUNAR_RTP"):
        (inputs / "stream").touch()
        (inputs / "release").unlink()
        return nodes, 0
    size = 7680
    count = (len(data) + size - 1) // size
    for j in range(count + 1):
        piece = data[j * size : (j + 1) * size]
        fields = (0, j, count, 1, len(piece)) if piece else (1, 0, 0, 1, 0)
        (inputs / f"{j:08}.adu").write_bytes(
            (b"BPD1" if piece else b"BPE1") + session + struct.pack("!IIIII", *fields) + piece
        )
    (inputs / "release").unlink()
    return nodes, count


def reserve_ipc(nodes):
    """Allocate distinct ftok inputs for the three Linux PSP segments per cFE instance."""
    import tempfile

    used = set()
    with tempfile.TemporaryDirectory(dir=next(iter(nodes.values())).parent) as temp:
        for node in nodes.values():
            for key in (".cdskeyfile",".resetkeyfile",".reservedkeyfile"):
                path = node / key
                for attempt in range(1024):
                    path.touch(mode=0o600, exist_ok=True)
                    st = path.stat()
                    token = (st.st_dev & 255, st.st_ino & 65535)
                    if token not in used:
                        used.add(token)
                        break
                    # Keep colliding inodes allocated until every input is reserved.
                    path.rename(Path(temp) / f"{node.name}-{key}-{attempt}")
                else:
                    raise RuntimeError("no distinct cFE IPC token")


def boot(stack, work, nodes, i, native=None):
    """Boot the native lab role with a distinct local TCPCL access pair."""
    role = 1 if i in SUITS else 5 if i == 11 else min(i, 4)
    cmd, env = f.node_command(work / "runtime", i, base + 10 * i - role)
    node = nodes[i]
    env.pop("LAB_CREW_NO_CUSTODY", None)
    if rt.DIRECT:
        env["LAB_DIRECT_EARTH"] = "1"
    if INDEPENDENT:
        if not CUSTODY:
            env["LAB_CREW_NO_CUSTODY"] = "1"
        if i in (2, 10):
            env["BPNODE_WORKER_SLEEP_MS"] = os.getenv("LUNAR_RUST_PACE_MS", "3")
        else:
            env["LAB_STATIC_CREW"] = "1"
            env["BPNODE_WORKER_SLEEP_MS"] = "0"
    if i == 11 and os.getenv("LIVE_COSMOS"):
        shutil.copy2(path("T") / "moc.so", node / "cf/moc.so")
        with (node / "cf/cfe_es_startup.scr").open("a") as sf:
            sf.write("CFE_APP, moc, Moc_Main, MOC, 65, 65536, 0x0, 0;\n")
    if i in (2, 10):
        shutil.copy2(path("CARGO_TARGET_DIR") / "rust_bpnode_app.so", node / "cf")
        shutil.copy2(path("R") / "examples/cfs_bpnode_app.scr", node / "cf/cfe_es_startup.scr")
        if INDEPENDENT:
            env["RUST_BPNODE_INDEPENDENT"] = "1"
            if i == 2:
                env.update(
                    RUST_BPNODE_TCPCL_EXTRA_IN_PEER_EIDS="ipn:11.0,ipn:12.0",
                    RUST_BPNODE_INGRESS_WORKERS="6",
                    RUST_BPNODE_TCPCL_FAIR_INBOX=os.getenv("LUNAR_FAIR_INBOX", "0"),
                )
            if i == 10 and rt.ACTIVE:
                env["RUST_BPNODE_INGRESS_WORKERS"] = str(len(rt.INGRESS)+2)
                if len(rt.INGRESS) > 1:
                    env["RUST_BPNODE_TCPCL_EXTRA_IN_PEER_EIDS"] = ",".join(
                        f"ipn:{EID[n]}.0" for n in rt.INGRESS[1:])
        else:
            shutil.copy2(nodes[1] / "kem.pub", node)
            shutil.copy2(nodes[11] / "sign.pub", node)
        env.update(
            RUST_BPNODE_SIGNED_SETUP="1",
            RUST_BPNODE_ACCEPT_TRANSIT_CUSTODY=str(int(CUSTODY)),
            RUST_BPNODE_TRANSIT_DUPLEX_CCS=str(int(CUSTODY)),
            RUST_BPNODE_CCS_FORMAT="ccsds",
            RUST_BPNODE_LISTEN=ep(10 * i),
            RUST_BPNODE_PEER=ep(10 * i + 1),
            RUST_BPNODE_RELAY_NODE="50",
            RUST_BPNODE_TCPCL_LOCAL_EID=f"ipn:{EID[i]}.0",
            RUST_BPNODE_TCPCL_IN_PEER_EID="ipn:10.0" if i == 2 else (f"ipn:{EID[rt.RELAYS[0]]}.0" if rt.ACTIVE else "ipn:42.0"),
            RUST_BPNODE_TCPCL_PEER_EID="ipn:30.0" if i == 2 else "ipn:50.0",
            RUST_BPNODE_TCPCL_SESSION_BUNDLES="32",
            RUST_BPNODE_TCPCL_TIMEOUT_MS="5000",
            RUST_BPNODE_TCPCL_INGRESS_TIMEOUT_MS="120000",
            RUST_BPNODE_TCPCL_CUSTODY_WINDOW=os.getenv("LUNAR_CUSTODY_WINDOW", "32"),
            RUST_BPNODE_TCPCL_INGRESS_BUNDLES="4096",
            RUST_BPNODE_CUSTODY_RETRY_MS="1000",
        )
    else:
        env.update(
            BPNODE_DEMO_NODE=str(role),
            BPNODE_DEMO_SECURITY_PROFILE="experimental-combined",
            BPNODE_DEMO_PQ="1",
            BPNODE_DEMO_FEED_GATE="1",
            BPNODE_DEMO_SOURCE_CUSTODY_WINDOW="64",
            BPNODE_DEMO_FEED_BATCH="12",
        )
        if INDEPENDENT and i in SUITS:
            env["LAB_SUIT"] = str(EID[i])
        if INDEPENDENT and i == 11:
            env["LAB_HOUSTON"] = "1"
        if INDEPENDENT and i == 4 and os.getenv("LUNAR_DROP_FIRST_ORBITAL_CCS") == "1":
            env["BPNODE_DEMO_DROP_CCS"] = "1"
        if role == 4:
            env["LAB_EID"] = str(EID[i])
        if i in (9, 11):
            env["LAB_PREVIOUS"] = "40"
    peer = native.connect(i, node, env) if native else None
    with (work / f"node{i}.log").open("wb") as output:
        p = sp.Popen(
            ["stdbuf", "-oL", "-eL", *cmd], cwd=node, env=env, stdout=output, stderr=sp.STDOUT,
            pass_fds=(peer.fileno(),) if peer else (),
        )
    if peer:
        peer.close()
    stack.callback(stop, p)
    return p


def snapshot(procs, native=None):
    """Read CPU seconds, RSS and task count for every live station."""
    sample = {}
    for i, p in procs.items():
        cols = Path(f"/proc/{p.pid}/stat").read_text().split(") ", 1)[1].split()
        require(cols[0] != "Z", f"process exited {i}")
        sample[i] = [
            (int(cols[11]) + int(cols[12])) / os.sysconf("SC_CLK_TCK"),
            int(cols[21]) * os.sysconf("SC_PAGE_SIZE"),
            int(cols[17]),
        ]
    if native:
        for i, extra in snapshot(native.companions)[1].items():
            sample[i] = [a+b for a,b in zip(sample[i], extra)]
    return clock(), sample


def held(work, nodes, check=False):
    """Inspect actual pending state. Failed queries cannot count as drain."""
    counts = {}
    for i, node in nodes.items():
        rust = i in (2, 10)
        total = 0
        for name in ["rust-bpnode.db", "rust-bpnode-in.db"] if rust else ["bplib-storage.db"]:
            with closing(
                sqlite3.connect((node / name).as_uri() + "?mode=ro", uri=True, timeout=0.15)
            ) as db:
                total += db.execute(
                    "SELECT count(*)+(SELECT count(*) FROM report_handoff) "
                    "FROM records WHERE frame IS NOT NULL"
                    if rust
                    else "SELECT count(*) FROM bundle_data WHERE is_custodial=1"
                ).fetchone()[0]
                if check:
                    require(
                        db.execute("pragma quick_check").fetchall() == [("ok",)], "store integrity"
                    )
        counts[i] = total
    return counts


async def probe(work, label):
    """Use the external COSMOS observer on the operator network."""
    if os.getenv("LIVE_COSMOS"):
        (work / label).touch()
        until = clock() + 22
        while not (work / (label + ".ok")).is_file():
            require(clock() < until, "MOC probe " + label)
            await aio.sleep(0.1)


async def transfer(work, data, slot):
    """Require every process alive at release, delivery, and final custody drain."""
    work.mkdir(mode=0o700)
    nodes, count = provision(work, data)
    reserve_ipc(nodes)
    procs = {}
    with ExitStack() as stack:
        sw = Switch(base, slot, ground(stack, work, procs))
        await sw.start()
        try:
            native = None
            if os.getenv("LUNAR_NATIVE_AUX") == "1" and os.getenv("LUNAR_AUX", "off") != "off":
                from crew.native import Native

                require(INDEPENDENT and os.getenv("LUNAR_TRACKER") == "1", "native crew profile")
                native = Native(sw, os.environ["LUNAR_AUX"], float(os.environ["LUNAR_LINK_MBPS"]),
                                int(os.getenv("LUNAR_AUX_SLOTS", "128")), stack, work)
            for i in reversed(nodes):
                procs[i] = boot(stack, work, nodes, i, native)
                await aio.sleep(0.15)
            deadline = clock() + 20
            while len(sw.live | {(2, False), (10, False)}) < 8 + 2 * len(rt.RELAYS) + 2 * len(SUITS) + (len(rt.INGRESS)-1 if rt.ACTIVE else 0):
                if sw.errors:
                    raise sw.errors[0]
                require(clock() < deadline, f"unready {sw.live}")
                await aio.sleep(0.05)
            if native:
                native.start()
            await probe(work, "before")
            samples = [snapshot(procs, native)]
            domains = {
                str(i): Path(f"/proc/{p.pid}/attr/current").read_text().strip().split(":")[2]
                for i, p in procs.items()
            }
            peak = held(work, nodes)
            print("release", len(procs), clock(), flush=True)
            t = sw.t0 = clock()
            if rt.CONTINUOUS:
                sw.task(sw.dispatch())
            tracker = None
            if os.getenv("LUNAR_TRACKER") == "1":
                from crew.tracker import Tracker

                tracker = Tracker()
                if os.getenv("LUNAR_LINK_MBPS"):
                    from crew.downlink import Downlink

                    sw.downlink = native or Downlink(sw, os.getenv("LUNAR_AUX", "off"),
                                           float(os.environ["LUNAR_LINK_MBPS"]),
                                           int(os.getenv("LUNAR_AUX_SLOTS", "128")))
                    if sw.downlink.mode != "off":
                        sw.task(sw.downlink.run())
            feedback = None
            guard = None
            if os.getenv("LUNAR_ADAPTIVE") == "1":
                from crew.adaptive import Feedback, PreviewGuard

                require(os.getenv("LUNAR_UHD") == "1", "adaptive mode requires UHD")
                feedback = Feedback(
                    work, int(os.getenv("LUNAR_QUEUE_LOW", "24")),
                    int(os.getenv("LUNAR_QUEUE_HIGH", "48")),
                    int(os.getenv("LUNAR_RECOVERY_S", "3")),
                    os.getenv("LUNAR_BITRATE_PROFILE", "standard"),
                )
                guard = PreviewGuard.configured(work, t)
                feedback.sample(t, peak[2])
            capture = None
            if os.getenv("LUNAR_RTP"):
                if os.getenv("LUNAR_CREW") == "3":
                    from crew.channel import Capture
                else:
                    from rtp import Capture

                (work / "release.time").write_text(str(t))
                capture = Capture(stack, work, nodes, t)
            for i in SUITS:
                (nodes[i] / "input/release").touch()
            out = nodes[11] / "output"
            sinks = {i: nodes[11] / f"suit{EID[i]}" if INDEPENDENT else nodes[11] for i in SUITS}
            done = clear = None
            last_poll = t
            while True:
                await aio.sleep(0.1)
                samples.append(snapshot(procs, native))
                if sw.errors:
                    raise sw.errors[0]
                if capture:
                    capture.poll()
                if not done and all(
                    (sink / "output/complete").is_file() for sink in sinks.values()
                ):
                    done = clock()
                if clock() - last_poll > 0.45:
                    last_poll = clock()
                    # SQLite reads must not suspend all TCPCL and propagation callbacks.
                    h = await aio.to_thread(held, work, nodes)
                    if feedback:
                        now = clock()
                        ages = guard.observations(now) if guard else []
                        age = max(ages) if ages else None
                        with (work / "monitor.jsonl").open("a") as log:
                            print(json.dumps([last_poll - t, (now - last_poll) * 1000, age, ages]), file=log)
                        feedback.sample(now, h[2], max(map(guard.pressure, ages)) if guard else 0)
                    if tracker:
                        rate = feedback.rate if feedback else None
                        if native:
                            await native.observe(tracker, work, h, rate, samples[-1][1])
                        else:
                            tracker.sample(work, sw, clock(), h, rate, samples[-1][1])
                        if done and sw.downlink:
                            sw.downlink.generating = False
                    for i in peak:
                        peak[i] = max(h[i], peak[i])
                    if len(samples) % 50 < 5:
                        print(round(clock() - t, 1), h, len(sw.live), sw.events, flush=True)
                    if (
                        done
                        and sum(h.values()) == 0
                        and not sw.pending and not sw.unconfirmed
                        and not any(q.qsize() for q in [*sw.out.values(), *sw.ground.values()])
                    ):
                        if clear is None:
                            clear = clock()
                        if clock() - clear > 2 and (not native or native.drained()):
                            break
                    else:
                        clear = None
                require(
                    clock() - t
                    < max(80, len(data) / 120000, int(os.getenv("CREW_SECONDS", "0")) + 45),
                    "transfer expired",
                )
            require(not sum(held(work, nodes, True).values()), "late custody")
            await probe(work, "after")
            if capture:
                count, data = capture.verify(out)
            else:
                require((out / "ground-000000.ts").read_bytes() == data, "Houston file mismatch")
            distinct = [set() for _ in range(5)]
            for i, sink in sinks.items():
                pkg = (sink / "pq.package").read_bytes()
                saved = (nodes[i] / "pq.source").read_bytes()
                require(
                    len(saved) == 4485 + 96
                    and saved[:4485] == pkg
                    and pkg[:8] == b"BPK1" + bytes([EID[i], 1, 50, 1])
                    and pkg[8:24] == (nodes[i] / "session").read_bytes(),
                    "setup mismatch",
                )
                for group, value in zip(
                    distinct, (pkg[8:24], pkg[24:56], pkg[56:88], saved[4485:4517], saved[4517:])
                ):
                    group.add(value)
                require(
                    not CUSTODY or (sw.links[2, i] and all(row[0] == "control" for row in sw.links[2, i])),
                    "missing return",
                )
            require(
                all(len(group) == len(SUITS) for group in distinct),
                "reused session, pin or traffic key",
            )
            for n, node in nodes.items():
                for file in node.rglob("*"):
                    if file.name in ("video.key", "sign.pem", "kem.pem", "pq.source"):
                        require(
                            (n in SUITS and file.name in ("sign.pem", "pq.source"))
                            or (n == 11 and file.name == "kem.pem"),
                            "key leak",
                        )
            report(work, sw, data, samples, peak, done - t, clear - t, count, domains)
        finally:
            print(
                "end",
                [(k, len(v)) for k, v in sw.links.items()],
                sw.live,
                sw.events,
                sw.errors[:3],
                flush=True,
            )
            await sw.close()


def report(work, sw, data, samples, peak, delivery, drain, count, domains):
    """Summarize process samples and observed propagation through the switch."""
    duration = samples[-1][0] - samples[0][0]
    usage = {}
    for i in samples[0][1]:
        cpu = [100 * (v[i][0] - u[i][0]) / (t - s) for (s, u), (t, v) in zip(samples, samples[1:])]
        usage[i] = dict(
            cpu_pct=span(cpu),
            weighted_cpu_pct=100 * (samples[-1][1][i][0] - samples[0][1][i][0]) / duration,
            rss_mib=span([v[i][1] / 1048576 for s, v in samples]),
            initial_rss=samples[0][1][i][1],
            threads=span([v[i][2] for s, v in samples]),
            peak_pending=peak.get(i),
        )
    if (work / "monitor.jsonl").exists():
        with (work / "stages.jsonl").open("w") as log:
            for (i, j), rows in sw.links.items():
                media = (row for row in rows if row[0] == "media")
                for (identity, _), row in zip(sw.readings[i, j], media, strict=True):
                    print(json.dumps([identity, i, j, row[5], row[4]]), file=log)
    links = {}
    for (i, j), rows in sorted(sw.links.items()):
        links[f"{i}-{j}"] = dict(
            packets=len(rows),
            setup=sum(r[0] == "setup" for r in rows),
            media=sum(r[0] == "media" for r in rows),
            repeated_media=sum(r[0] == "media" for r in rows) - len(dict(sw.readings[i, j])),
            payload=sum(r[1] for r in rows if r[0] == "media"),
            bp=sum(r[2] for r in rows),
            delay_ms=span([1000 * r[3] for r in rows]),
            observed_ms=span([1000 * r[4] for r in rows]),
            active_s=rows[-1][5] - rows[0][5],
            ack_ms=span(sw.ack_times[i, j]),
            useful_bytes=sum(dict(sw.readings[i, j]).values()),
        )
    for (i, j), rows in sw.links.items():
        if downstream(i, j):
            stats = links[f"{i}-{j}"]
            stats["efficiency_pct"] = (
                100 * stats["useful_bytes"] / (stats["bp"] + links.get(f"{j}-{i}", {}).get("bp", 0))
            )
            by_second = [0] * int(delivery + 1)
            for row in rows:
                by_second[min(len(by_second) - 1, int(row[5]))] += row[2] * 8e-6
            stats["rate_mbps"] = span(by_second[:-1])
    require(
        ((set(SUITS) | {2, 3} if rt.CONTINUOUS else set(EID) - {11})
         <= set(i for i, j in sw.links if downstream(i, j)))
        and all(sw.handled[i] for i in (7, 8) if not rt.CONTINUOUS or any(j == i and downstream(a, j) for a,j in sw.links)),
        "unused path",
    )
    result = dict(
        bridge_ms={i: span(v) for i, v in sw.handled.items()},
        load=os.getloadavg(),
        intervals=len(samples) - 1,
        octets=len(data),
        records=count + 2 * len(SUITS),
        custody=CUSTODY,
        cte_mode="required" if CUSTODY else "forbidden",
        reverse_bp_packets=sum(len(rows) for (i,j), rows in sw.links.items() if not downstream(i,j)),
        independent_sources=len(SUITS),
        selinux_types=domains,
        nodes_rss_mib=span([sum(x[1] for x in row.values()) / 1048576 for _, row in samples]),
        cpu_pct=span(
            [
                100 * sum(v[i][0] - u[i][0] for i in u) / (t - s)
                for (s, u), (t, v) in zip(samples, samples[1:])
            ]
        ),
        final_pending=held(work, {i: work / "runtime" / f"node{i}" for i in EID}, True),
        storage_check="ok",
        distinct_sessions_and_keys=True,
        sqlite_bytes=sum(p.stat().st_size for p in (work / "runtime").glob("node*/*.db*")),
        delivery_s=delivery,
        drain_s=drain,
        mbps=len(data) * 8e-6 / delivery,
        sha256=hashlib.sha256(data).hexdigest(),
        usage=usage,
        links=links,
        events=sw.events,
        peak_flight=sw.peak,
        serializer=dict(window=sw.credits, budget_ms=sw.local_ms, peak_ms=sw.local_peak,
                        wait_ms=sw.local_wait, repeat_ms={k:span(v) for k,v in sw.repeat_ms.items()}),
        contacts=sw.log,
        routing=dict(mode=rt.MODE, engine=rt.ENGINE, relays=rt.RELAYS, radius_km=rt.RADIUS,
                     continuous=rt.CONTINUOUS, time_scale=rt.SCALE if rt.CONTINUOUS else None,
                     tick_s=sw.slot, coverage_ticks=sw.coverage,
                     min_elevation=sw.min_elevation, max_serializer_ms=sw.max_queue_ms,
                     station_paths=[[*k,v] for k,v in sorted(sw.path_counts.items())]),
        cosmos=bool(os.getenv("LIVE_COSMOS")),
    )
    if sw.downlink:
        result["downlink"] = sw.downlink.summary()
    if not CUSTODY:
        require(result["reverse_bp_packets"] == 0, "unexpected reverse path")
        require(not sw.events["unconfirmed_local"], "no-custody transfer unconfirmed")
    if os.getenv("LUNAR_DROP_SUIT_CCS") == "1":
        require(sw.events["dropped_suit_ccs"] == 1 and links["13-2"]["repeated_media"] > 0,
                "missing suit recovery")
    if sw.orbital:
        result["orbital_custody"] = audit = sw.orbital.summary()
        result["drop_first_orbital_ccs"] = os.getenv("LUNAR_DROP_FIRST_ORBITAL_CCS") == "1"
        require(audit["unique"] == audit["accepted"] == result["records"], "orbital coverage")
        require(
            sum(len(rows) for (i,j),rows in sw.links.items() if i == 3 and downstream(i,j))
            == audit["unique"] + audit["repeats"],
            "orbital transmission accounting",
        )
        if result["drop_first_orbital_ccs"]:
            require(audit["repeats"] > 0, "missing retry after dropped custody signal")
    (work / "metrics.json").write_text(json.dumps(result, indent=2) + "\n")
    print("PASS", delivery, drain, flush=True)


if __name__ == "__main__":
    aio.run(
        transfer(
            path("T") / sys.argv[1],
            path("VIDEO").read_bytes()[: int(sys.argv[2])],
            float(sys.argv[3]),
        )
    )
