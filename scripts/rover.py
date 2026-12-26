# SPDX-License-Identifier: Apache-2.0
"""Run one IPN rover as three concurrent native LTP workers with disjoint authority."""
import argparse
from collections import defaultdict
from contextlib import closing
import json
import math
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time

from compare_ltp_five import profile, process_clock, custody_count, prepare, require, verify

# The rover is always node 20. Slots select local cFS workspaces only.
PATHS = {"science": (20, 50), "suit": (10, 20, 40), "command": (50, 20)}
SLOTS = {name: (1, 2, 5) if len(path) == 3 else (1, 5) for name, path in PATHS.items()}
ROVER = {name: SLOTS[name][path.index(20)] for name, path in PATHS.items()}
clock = time.monotonic_ns


def configure(root, build, meter, rust, flow, i, base, count):
    """Bind one directed worker to its BP identity, immediate engines and private store."""
    route, slots = PATHS[flow], SLOTS[flow]
    j = slots.index(i)
    cmd, env = profile(i, rust, base, root, count, False)
    engine = 2100000 + 10*list(PATHS).index(flow) + j
    prefix = "RUST_BPNODE_" if rust else "BPNODE_"
    env[prefix+"ROVER_FLOW"] = flow
    env.update(LD_PRELOAD=str(meter), CLA_METER="1", LTP_HOPS="1")
    env[prefix+"LTP_ENGINE_ID"] = str(engine)
    if i == 5:
        key = "RUST_BPNODE_LTP_" if rust else "BPNODE_DEMO_LTP_"
        env[key+"UPSTREAM_BIB_KEY_FILE"] = str(root/f"key{j}")
    if i == 1:
        sql = "RUST_BPNODE_SQL_" if rust else "BPLIB_SQL_"
        env[sql+"ADMIT_GROUP"] = "1" if flow == "command" else "8"
        env[sql+"RELEASE_GROUP"] = "8"
    if rust:
        cmd = [build/"rust-host", "--ignored", "--exact", "secure_epp::tests::mixed_file_node",
               "--nocapture"]
        env["RUST_BPNODE_LTP_PEER_ID"] = str(engine+(-1 if i == 5 else 1))
        if len(route) == 2:
            env.pop("RUST_BPNODE_LTP_RELAY_NODE")
        if i == 5:
            env["RUST_BPNODE_LISTEN"] = f"127.0.0.1:{base+j+1}"
            env["RUST_BPNODE_PEER"] = f"127.0.0.1:{base+j+11}"
            if j == 2:
                env["RUST_BPNODE_LTP_RELAY_NODE"] = "20"
        if i == 2:
            env.update(RUST_BPNODE_LTP_DOWNSTREAM_NODE=str(route[-1]),
                       RUST_BPNODE_LTP_UPSTREAM_PEER_ID=str(engine-1))
        if i != 1 and flow != "command":
            env.update(RUST_BPNODE_LTP_REPLY_BATCH="8", RUST_BPNODE_LTP_REPLY_WAIT_MS="25")
    else:
        env["BPNODE_LTP_PEER_0"] = str(engine+(1 if i == 1 else -1))
        if i == 2:
            env["BPNODE_LTP_PEER_1"] = str(engine+1)
    return ["unshare", "--user", "--map-current-user", "--ipc", "--", "stdbuf", "-oL", "-eL", *cmd], env


def counters(pid):
    """Return process CPU ns, charged storage bytes and current proportional resident KiB."""
    proc = Path(f"/proc/{pid}")
    writes = next(int(s.split()[1]) for s in (proc/"io").read_text().splitlines()
                  if s.startswith("write_bytes:"))
    pss = next(int(s.split()[1]) for s in (proc/"smaps_rollup").read_text().splitlines()
               if s.startswith("Pss:"))
    return time.clock_gettime_ns(process_clock(pid)), writes, pss


def links(root, flow, port, size, start, end):
    """Account for all UDP bytes and correlate reports by engine and session."""
    sessions = defaultdict(list)
    for slot in SLOTS[flow]:
        data = (root/"run"/f"node{slot}"/"socket.bin").read_bytes()
        for n, ns, dest, kind, engine, seq in struct.iter_unpack("=6Q", data):
            sessions[engine, seq].append((ns, slot, dest, kind, n))
    rows = []
    for edge, (a, b) in enumerate(zip(SLOTS[flow], SLOTS[flow][1:])):
        times, intervals = [], []
        total = forward = reverse = during = 0
        checkpoint_repeats = repair_checkpoints = 0
        report_delays, ack_delays, repeat_delays = [], [], []
        for packets in sessions.values():
            t, sender, dest, kind, _ = min(packets)
            if dest not in (port+2+edge, port+12+edge):
                continue
            require(kind in (0, 3), "missing first segment")
            total += sum(p[-1] for p in packets)
            if dest == port+12+edge:
                require(sender == b, "reverse route")
                reverse += 1
                continue
            require(sender == a, "forward route")
            forward += 1
            # One initial end-of-block checkpoint per all-red session.
            # Repeating it is distinct from opening another BP retry session.
            kinds = [k for _, slot, _, k, _ in packets if slot == a]
            checkpoint_repeats += max(0, kinds.count(3)-1)
            repair_checkpoints += kinds.count(1)
            during += int(start <= t <= end)
            reports = [ns for ns, slot, _, k, _ in packets if k == 8 and slot == b]
            if reports:
                times.append((min(reports)-t)/1e6)
            # Count sessions with a source-side report ACK. The receiver
            # starts its report before the return propagation delay.
            acks = [ns for ns, slot, _, k, _ in packets if k == 9 and slot == a]
            checkpoints = sorted(ns for ns, slot, _, k, _ in packets if k == 3 and slot == a)
            if checkpoints and reports:
                report_delays.append((min(reports)-checkpoints[0])/1e6)
            if len(checkpoints) > 1:
                repeat_delays.append((checkpoints[1]-checkpoints[0])/1e6)
            if acks and checkpoints:
                ack_delays.append((min(acks)-checkpoints[0])/1e6)
            if acks:
                intervals.extend([(t, 1), (min(acks), -1)])
        require(reverse and times and min(times) > 0, "missing reports")
        times.sort()
        active = peak = 0
        for _, delta in sorted(intervals):
            active += delta
            peak = max(active, peak)
        rows.append(dict(peak_sessions=peak, acked=len(intervals)//2, edge=edge+1, data=forward, replies=reverse, observed=len(times),
                         checkpoint_to_report_ms=report_delays, checkpoint_to_ack_ms=ack_delays,
                         first_repeat_ms=repeat_delays,
                         checkpoint_repeats=checkpoint_repeats, repair_checkpoints=repair_checkpoints,
                         packet_bytes=total, useful_pct=size*100/total, overlapping=during,
                         p50_ms=times[(len(times)-1)//2], p95_ms=times[math.ceil(.95*len(times))-1]))
    require(sum(r["packet_bytes"] for r in rows) ==
            sum(p[-1] for group in sessions.values() for p in group), "unattributed bytes")
    return rows


def trial(lab, build, meter, lang, port, count, mode, suit_window=None, contact=None):
    """Start the full mission, release bulk inputs then inject a command burst under load."""
    sys.path.insert(0, str(build/"rust/examples"))
    from check_cfs_epp import drained
    rust = lang == "Rust"
    dirs, expected, sources, processes, began, first, done = {}, {}, {}, {}, {}, {}, {}
    prior, baseline, totals = defaultdict(str), {}, defaultdict(lambda: [0, 0])
    ports = {f: port+20*n for n, f in enumerate(PATHS)}
    sizes = {f: (64, 256) if f == "command" else (count, 4096) for f in PATHS}
    if contact:
        sizes = {"science": (6, 4096), "suit": (48, 4096), "command": (2, 256)}
        if "tx_window" in contact.config:
            sizes["science"] = (12, 4096)
    keys = [(f, i) for f in PATHS for i in SLOTS[f]]
    for flow, (n, width) in sizes.items():
        root = lab/flow
        files = root/"files"
        files.mkdir(parents=True)
        for index in range(n):
            (files/f"segment-{index:06}.ts").write_bytes(os.urandom(width))
        prepare(root/"run", build/"native", files, 4096)
        for i in SLOTS[flow]:
            dirs[flow, i] = root/"run"/f"node{i}"
        src = sources[flow] = dirs[flow, 1]/"input"
        (src/"release").unlink()
        expected[flow] = [p.read_bytes() for p in sorted(src.glob("*.adu"))]
        require(len(expected[flow]) == n+1, "record count")
        for j in range(1, len(PATHS[flow])):
            (root/f"key{j}").write_bytes(os.urandom(64))
    require(not (dirs["suit", 2]/"video.key").exists(), "router has payload key")

    if mode == "negative":
        (dirs["command", 5]/"video.key").write_bytes(os.urandom(32))
        (lab/"science"/"wrong").write_bytes(os.urandom(64))

    def log(k):
        """Read diagnostics for the current generation."""
        return (dirs[k]/"log").read_text(errors="replace")

    def wait(test, label, timeout=35):
        """Bound every phase and check all children for unexpected exits."""
        until = clock()+timeout*10**9
        while clock() < until:
            for k, p in processes.items():
                require(p.poll() is None, f"exit {k} during {label}")
            if test():
                return clock()
            time.sleep(.002)
        raise TimeoutError(label)

    def launch(k):
        """Reject identity or key profile errors before releasing any application input."""
        f, i = k
        cmd, env = configure(lab/f, build, meter, rust, f, i, ports[f], sizes[f][0])
        if contact:
            contact.configure(env, f, rust, ports[f])
            if "tx_window" in contact.config and f == "science":
                prefix = "RUST_BPNODE_LTP_" if rust else "BPNODE_LTP_"
                env[prefix+"MAX_ACTIVE_SESSIONS"] = "16"
                if i == 1:
                    env[prefix+"TX_WINDOW"] = str(contact.config["tx_window"])
                    if rust and contact.config.get("rust_science_bps"):
                        env[prefix+"TX_BPS"] = str(contact.config["rust_science_bps"])
        if suit_window and k == ("suit", 1):
            env["BPNODE_DEMO_SOURCE_CUSTODY_WINDOW"] = str(suit_window)
        if mode == "negative" and k == ("science", 1):
            prefix = "RUST_BPNODE_LTP_" if rust else "BPNODE_DEMO_LTP_"
            env[prefix+"DOWNSTREAM_BIB_KEY_FILE"] = str(lab/"science"/"wrong")
        ready = dirs[k]/("source-ready" if i == 1 else "endpoint-ready")
        ready.unlink(missing_ok=True)
        with (dirs[k]/"log").open("wb") as out:
            processes[k] = subprocess.Popen(cmd, env=env, cwd=dirs[k], stdout=out, stderr=subprocess.STDOUT)
        wait(ready.exists if rust else lambda: f"DEMO node={i} contact=0 started" in log(k),
             f"ready {k}", 15)
        ids = PATHS[f]
        require(f"ROVER flow={f} local={ids[SLOTS[f].index(i)]} source={ids[0]} destination={ids[-1]}"
                in log(k), f"identity {k}")
        if not rust:
            if contact:
                ms = contact.config["timers"][f][1]
                require(f"ROVER contact_base={ports[f]+100} custody_ms={ms}" in log(k), "radio settings")
            require((contact or "WSL retransmit_ms=1000" in log(k)) and "LTP authenticated custody enabled" in log(k),
                    "C timer or security")
        if suit_window and k == ("suit", 1):
            require(any(line.endswith(f"source_custody_window={suit_window}") for line in log(k).splitlines()),
                    "suit admission window")
        baseline[k] = counters(processes[k].pid)

    def stop(k):
        """Reap a single worker without disturbing other services."""
        proc = processes.pop(k)
        proc.kill()
        proc.wait(5)

    def published(f, j):
        """Require full application bytes, including the outstanding completion record."""
        dest = dirs[f, 5]
        if rust:
            path = dest/f"record-{j}.adu"
            length = len(expected[f][j])
        elif j == sizes[f][0]:
            return (dest/"output/complete").is_file()
        else:
            path = dest/f"output/ground-{j:06}.ts"
            length = sizes[f][1]
        return path.is_file() and path.stat().st_size == length

    def complete():
        """Track each flow independently even if EOF overtakes missing records."""
        for f in began:
            if f not in first and published(f, 0):
                first[f] = clock()
            if f in first and f not in done and published(f, sizes[f][0]):
                if all(published(f, j) for j in range(sizes[f][0])):
                    done[f] = clock()
        return len(done) == len(PATHS)

    def empty():
        """Inspect all seven workers for unfulfilled custody and delivery obligations."""
        for f, i in keys:
            if rust:
                n = sizes[f][0]+1
                if not (drained(dirs[f, i]/"rust-bpnode.db", n if i < 5 else 0)
                        and drained(dirs[f, i]/"rust-bpnode-in.db", n if i > 1 else 0)):
                    return False
            elif custody_count(lab/f/"run", i):
                return False
        return True

    def delta(k):
        """Charge CPU and writes once per worker generation."""
        cpu, writes, _ = counters(processes[k].pid)
        totals[k][0] += cpu-baseline[k][0]
        totals[k][1] += writes-baseline[k][1]

    def sample():
        """Sample aggregate rover memory during the active window."""
        nonlocal peak, due
        if clock() >= due:
            peak = max(peak, sum(counters(processes[k].pid)[2] for k in rover if k in processes))
            due = clock()+25_000_000
        return complete()

    rover = list(ROVER.items())
    if contact:
        processes["radio"] = contact.proc
        rover.append("radio")
    try:
        for k in reversed(keys):
            launch(k)
        time.sleep(.3)
        baseline = {k: counters(p.pid) for k, p in processes.items()}
        threads = sum(len(list(Path(f"/proc/{processes[k].pid}/task").iterdir())) for k in rover)
        peak = idle = sum(baseline[k][2] for k in rover)
        due = retained = 0
        for f in ("science", "suit"):
            began[f] = clock()
            (sources[f]/"release").touch()
        if mode == "negative":
            # Wrong command payload key and wrong science CCS verifier.
            # Positive suit traffic is a liveness control in the same window.
            (sources["command"]/"release").touch()
            wait(lambda: published("science", 3) and published("suit", 3),
                 "positive controls")
            time.sleep(2.2)
            require(all(p.poll() is None for p in processes.values()), "worker failed closed by exit")
            require(not any(published("command", j) for j in range(sizes["command"][0]+1)), "unauthenticated command")
            require(not list(dirs["command", 5].glob("record-*.adu")) and
                    not list((dirs["command", 5]/"receipts").glob("*.adu")), "command receipt")
            for f in ("science", "command"):
                if rust:
                    db = dirs[f, 1]/"rust-bpnode.db"
                    with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)) as con:
                        held_count = con.execute("SELECT count(*) FROM records WHERE frame IS NOT NULL").fetchone()[0]
                else:
                    held_count = custody_count(lab/f/"run", 1)
                require(held_count > 0, f"unauthorized release {f}")
            # The command sender completed a checkpoint and the science
            # receiver returned a CCS over separate sockets.
            for k in (("command", 1), ("science", 5)):
                events = struct.iter_unpack("=6Q", (dirs[k]/"socket.bin").read_bytes())
                require(any(event[3] == 3 for event in events), "no negative traffic")
            payload_error = ("packet custody offer: payload authentication failed" if rust else
                             "DEMO security rejected bundle at node=5")
            reply_error = ("packet custody response: BIB payload authentication failed" if rust else
                           "DEMO LTP rejected inbound CCS at node=1")
            require(payload_error in log(("command", 5)) and reply_error in log(("science", 1)),
                    "missing authentication rejection evidence")
            return dict(build=lang, mode=mode, command_delivered=0, custody_retained=True,
                        tx_window=contact.config.get("tx_window") if contact else None,
                        bad_command_rejected=True, bad_ccs_rejected=True)
        wait(lambda: sample() or all(published(f, 0 if contact else 7) for f in began), "bulk progress")
        began["command"] = clock()
        (sources["command"]/"release").touch()
        wait(lambda: sample() or "command" in done, "commands")
        require(len(done) == 1, "command did not finish during both bulk transfers")
        offline = recovery = 0
        if mode == "restart":
            # Orbiter offline, crash just the rover transit service. The
            # science and command workers retain their processes and keys.
            orb, relay = ("suit", 5), ("suit", 2)
            path = dirs[relay]/("rust-bpnode.db" if rust else "bplib-storage.db")

            def held():
                """Observe committed outbound offers using a separate reader."""
                query = ("SELECT id FROM records WHERE frame IS NOT NULL" if rust else
                         "SELECT bundle_id FROM bundle_data WHERE is_custodial=1")
                with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
                    return {v for v, in db.execute(query)}

            def interrupt(k):
                """Crash a worker while preserving its data and packet trace."""
                delta(k)
                stop(k)
                prior[k] += log(k)

            interrupt(orb)
            down = clock()
            def return_quiet():
                """Drain the delayed orbiter return path before snapshotting the router.

                An acceptance emitted just before the receiver stops remains valid
                during the outage. Compare both socket traces for the reverse link
                with gateway dispatches and allow serialization plus propagation.
                """
                sent = 0
                for key in (orb, relay):
                    raw = (dirs[key]/"socket.bin").read_bytes()
                    if len(raw) % 48:
                        return False
                    sent += sum(dst == ports["suit"]+113 for _, _, dst, *_ in
                                struct.iter_unpack("=6Q", raw))
                records = [line.split() for line in contact.path.read_text().splitlines()
                           if line.startswith("tx 5 ")]
                if not records or len(records) != sent or len(records[-1]) != 8:
                    return False
                _, _, size, dispatch, *_ = records[-1]
                wire_ns = math.ceil(int(size)*8e9/contact.config["bps"])
                settle = wire_ns + contact.config["delay_ms"][2]*1_000_000 + 150_000_000
                return clock() >= int(dispatch) + settle

            def ready_to_crash():
                """Keep the original retention test after all valid replies in flight."""
                sample()
                return (clock()-down > 300_000_000 and len(held()) >= 4
                        and (not contact or return_quiet()))

            wait(ready_to_crash, "custody backlog and reverse drain", 10)
            interrupt(relay)
            pending = held()
            retained = len(pending)
            require(retained >= 4, "missing durable custody")
            launch(relay)
            wait(lambda: sample() or clock()-down >= 2_000_000_000, "outage")
            if contact:
                require(return_quiet(), "unexpected return traffic during outage")
            require(pending <= held(), "lost offers on restart")
            restore = clock()
            offline = (restore-down)/1e9
            launch(orb)
        wait(sample, "bulk completion", 65)
        if mode == "restart":
            recovery = (done["suit"]-restore)/1e9
            require(recovery > 0, "unexpected delivery during outage")
        end = wait(empty, "durable drain", 30)
        for k in processes:
            delta(k)
        for _ in range(36 if contact else 20):
            time.sleep(.1)
            require(empty() and all(p.poll() is None for p in processes.values()), "unstable drain")
        flows = {}
        for f, (n, width) in sizes.items():
            dest = dirs[f, 5]
            if rust:
                require(not (dest/"file-delivery-error").exists() and
                        len(list(dest.glob("record-*.adu"))) == n+1 and
                        all((dest/f"record-{j}.adu").read_bytes() == data
                            for j, data in enumerate(expected[f])), "delivery mismatch")
            else:
                verify(lab/f/"run", 0)
                require([p.read_bytes() for p in sorted((dest/"receipts").glob("*.adu"))]
                        == expected[f][:-1], "C record mismatch")
                for i in SLOTS[f]:
                    history = prior[f, i]+log((f, i))
                    require((i == 1 or "DEMO LTP signed CCS" in history) and
                            (i == 5 or "DEMO LTP verified CCS" in history), "C hop security")
            hops = links(lab/f, f, ports[f]+(100 if contact else 0), n*width, began["command"], done["command"])
            require(all(r["overlapping"] > 0 and r["observed"] >= n+1 for r in hops),
                    "no concurrent packet evidence or incomplete exchanges")
            elapsed = (done[f]-began[f])/1e9
            cpu, writes = totals[f, ROVER[f]]
            flows[f] = dict(bytes=n*width, first_ms=(first[f]-began[f])/1e6, seconds=elapsed,
                            mbps=n*width*8e-6/elapsed, cpu_s=cpu/1e9, writes=writes, links=hops)
        result = dict(build=lang, mode=mode, threads=threads,
                    blocked=sum((prior[k]+log(k)).count("operation would block") for k in keys),
                    busy=sum((prior[k]+log(k)).count("database is locked") for k in keys),
                    refused=sum((prior[k]+log(k)).count("Connection refused") for k in keys),
                    offline_s=offline, recovery_s=recovery, flows=flows, retained=retained,
                    wall_s=(end-min(began.values()))/1e9, idle_kib=idle, peak_kib=peak,
                    timers_ms=[1000]*3, cpu_s=sum(totals[k][0] for k in rover)/1e9,
                    all_cpu_s=sum(v[0] for v in totals.values())/1e9,
                    load=os.getloadavg()[0])
        if contact:
            del result["timers_ms"]
            result["radio"] = contact.verify(flows)
            if "tx_window" in contact.config:
                width = contact.config["tx_window"]
                link = flows["science"]["links"][0]
                require(link["acked"] == link["data"] and
                        min(width, 2) <= link["peak_sessions"] <= width,
                        f"science session overlap {link} vs window {width}")
            result["radio_cpu_s"] = totals["radio"][0]/1e9
            result["radio_writes"] = totals["radio"][1]
        return result
    except Exception:
        for k in processes:
            if k == "radio":
                print(contact.path.read_text()[-550:], file=sys.stderr)
                continue
            print(k, log(k)[-470:], file=sys.stderr)
        raise
    finally:
        processes.pop("radio", None)
        for k in list(processes):
            stop(k)


def main():
    """Record only verified trials in a new evidence file."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("meter", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--port", type=int, default=33000)
    parser.add_argument("--count", type=int, default=1024)
    parser.add_argument("--arms", nargs="+", choices=["C", "Rust"], default=["C", "Rust"])
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--modes", nargs="+", choices=["live", "restart", "negative"], default=["live", "restart"])
    parser.add_argument("--suit-window", type=int, help="C-only suit source custody window")
    parser.add_argument("--radio", action="store_true")
    parser.add_argument("--tx-window", type=int, choices=range(1, 9),
                        help="run the 12-record science pipeline profile at this width")
    parser.add_argument("--rust-science-bps", type=int,
                        help="pace protected Rust science session launches at this bit rate")
    parser.add_argument("--fifo", action="store_true")
    parser.add_argument("--weights", type=int, nargs=3, default=[1,1,4])
    parser.add_argument("--bps", type=int, default=128000)
    parser.add_argument("--slots", type=int, default=128)
    parser.add_argument("--reserve", type=int, help="minimum command percentage, default 25")
    args = parser.parse_args()
    if args.rust_science_bps is not None:
        require(args.radio and args.tx_window and args.tx_window > 1 and "Rust" in args.arms
                and 1 <= args.rust_science_bps <= args.bps, "invalid Rust launch rate")
    if args.radio:
        import rover_radio
        require(args.port <= 65380 and args.count == 1024, "radio uses a fixed lunar workload")
        if args.reserve is None:
            args.reserve = 0 if args.fifo else 25
        require(0 <= args.reserve <= 95 and not (args.fifo and args.reserve)
                and all(1 <= n <= 100 for n in args.weights) and 8 <= args.slots <= 4096
                and 8000 <= args.bps <= 1000000000, "invalid radio policy")
    elif args.tx_window or args.fifo or args.reserve is not None or args.weights != [1,1,4] or args.bps != 128000 or args.slots != 128:
        parser.error("contact options require --radio")
    if args.suit_window is not None:
        require(args.arms == ["C"] and 1 <= args.suit_window <= 1024 and
                "negative" not in args.modes, "window requires a C positive-control run")
    require(128 <= args.count <= 4095 and 1 <= args.rounds <= 10 and
            1024 <= args.port <= 65480, "unsafe size or port")
    build = args.build.resolve(strict=True)
    require((build/"five.enabled").is_file(), "need LTP five-node build")
    with args.output.open("x") as out:
        for index in range(args.rounds):
            for arm in (args.arms if index % 2 == 0 else args.arms[::-1]):
                for mode in args.modes:
                    if mode == "negative" and index:
                        continue
                    with tempfile.TemporaryDirectory(dir=build) as tmp:
                        radio = (rover_radio.Contact(build, Path(tmp), arm, args.port,
                                                     rover_radio.profile(args)) if args.radio else None)
                        if args.tx_window:
                            radio.config['tx_window'] = args.tx_window
                            if arm == "Rust" and args.rust_science_bps:
                                radio.config["rust_science_bps"] = args.rust_science_bps
                        try:
                            result = trial(Path(tmp), build, args.meter.resolve(strict=True), arm,
                                           args.port, args.count, mode, args.suit_window, radio)
                        finally:
                            if radio:
                                radio.close()
                    if args.suit_window:
                        result["suit_window"] = args.suit_window
                    print(json.dumps(dict(result, cycle=index+1)), file=out, flush=True)
                    print(index+1, arm, mode, [round(v["mbps"], 3) for v in result.get("flows", {}).values()],
                          flush=True)


if __name__ == "__main__":
    main()
