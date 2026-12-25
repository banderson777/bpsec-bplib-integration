"""Compare native C and Rust CPU over four protected LTP/UDP contacts."""
import argparse
from contextlib import closing
import csv
from math import isclose
import os
from pathlib import Path
import random
import sqlite3
from statistics import median
import subprocess
import sys
import tempfile
import time

from compare_ltp import custody_count, node_command, overlap_enabled, prepare, process_clock, require, verify

NODES = range(1, 6)
CHUNK = 4096
clock = time.monotonic


def reply_policy(spec):
    """Parse a bounded Rust reply count and wait in milliseconds."""
    if spec is None:
        return None
    parts = spec.split(",")
    if len(parts) == 2 and all(p.isascii() and p.isdecimal() for p in parts):
        count, wait = map(int, parts)
        if 1 <= count <= 32 and 0 <= wait <= 100 and (count > 1 or wait == 0):
            return count, wait
    raise ValueError("expected reply count 1..32 and wait 0..100 ms, zero for count 1")


def sql_groups(spec):
    """Parse admission and custody-release caps common to the two sources."""
    if spec is None:
        return None
    parts = spec.split(",")
    if len(parts) == 2 and all(p.isascii() and p.isdecimal() for p in parts):
        a, b = map(int, parts)
        if 1 <= a <= 64 and 1 <= b <= 32:
            return a, b
    raise ValueError("expected admission 1..64 and release 1..32")


def placement(spec):
    """Select one available CPU per endpoint or inherit scheduler placement."""
    if spec is None:
        return None
    ids = spec.split(",")
    available = os.sched_getaffinity(0)
    if len(ids) != 5 or any(not item.isascii() or not item.isdecimal() or int(item) not in available
                           for item in ids):
        raise ValueError("expected five available logical CPU numbers")
    return [str(int(item)) for item in ids]


def profile(node, rust, port, root, count, gap):
    """Pin adjacent engine IDs, custodians and keys independently of the final destination."""
    cmd, env = node_command(root/"run", node, port)
    env = {k: v for k, v in env.items() if not k.startswith(("RUST_BPNODE_", "BPNODE_", "TEST_"))}
    engine = 2097152+node
    if rust:
        def addr(offset):
            """Use the native C mission port convention for data and reverse CCS."""
            return f"127.0.0.1:{port+offset}"

        role = "source" if node == 1 else "destination" if node == 5 else "relay"
        env.update(RUST_BPNODE_LISTEN=addr(5 if node == 5 else 11+node),
                   RUST_BPNODE_PEER=addr(15 if node == 5 else 1+node),
                   RUST_BPNODE_LTP_ROLE=role, RUST_BPNODE_LTP_ENGINE_ID=str(engine),
                   RUST_BPNODE_LTP_PEER_ID=str(engine-1 if node == 5 else engine+1),
                   RUST_BPNODE_LTP_PEER_IP="127.0.0.1", RUST_BPNODE_CUSTODY_RETRY_MS="1000")
        if role == "relay":
            env.update(RUST_BPNODE_LTP_RELAY_NODE=str(10*node),
                       RUST_BPNODE_LTP_UPSTREAM_NODE=str(10*(node-1)),
                       RUST_BPNODE_LTP_DOWNSTREAM_NODE=str(10*(node+1)),
                       RUST_BPNODE_LTP_UPSTREAM_LISTEN=addr(node),
                       RUST_BPNODE_LTP_UPSTREAM_PEER=addr(node+10),
                       RUST_BPNODE_LTP_UPSTREAM_PEER_ID=str(engine-1))
        else:
            env.update(RUST_BPNODE_LTP_RELAY_NODE="20" if node == 1 else "40",
                       RUST_BPNODE_LTP_BCB_KEY_FILE="video.key")
        if node == 1:
            env["TEST_MIXED_RECORDS"] = str(count+1)
            if gap:
                env["TEST_FIVE_GAP"] = "1"
        prefix = timers = "RUST_BPNODE_LTP_"
    else:
        env.update(BPNODE_DEMO_NODE=str(node), BPNODE_DEMO_PORT_BASE=str(port),
                   BPNODE_DEMO_LTP="1", BPNODE_DEMO_SECURITY_PROFILE="bcb")
        if node == 1:
            env["BPNODE_DEMO_FEED_GATE"] = "1"
        timers, prefix = "BPNODE_LTP_", "BPNODE_DEMO_LTP_"
    if node > 1:
        env[prefix+"UPSTREAM_BIB_KEY_FILE"] = str(root/f"key{node-1}")
    if node < 5:
        env[prefix+"DOWNSTREAM_BIB_KEY_FILE"] = str(root/f"key{node}")
    env[timers+"MAX_SEGMENT_BYTES"] = "1024"
    env[timers+"CHECKPOINT_TIMEOUT_MS"] = env[timers+"REPORT_TIMEOUT_MS"] = "1000"
    return cmd, env


def trial(root, build, port, count, arm, mode, *, wrong_peer=False, meter=None, counters=None, cpus=None, replies=None, direct=False, groups=None):
    """Release one file, optionally break the route, then verify each durable store."""
    sys.path.insert(0, str(build/"rust/examples"))
    from check_cfs_epp import drained
    rust, gap = arm == "Rust", mode == "gap"
    require(not direct or (rust and not gap and not wrong_peer), "direct control needs Rust live")
    route = (1, 5) if direct else NODES
    run, files = root/"run", root/"files"
    files.mkdir()
    rng = random.Random(3245)
    for i in range(count):
        (files/f"segment-{i:06}.ts").write_bytes(rng.randbytes(CHUNK))
    prepare(run, build/"native", files, CHUNK)
    dirs = {i: run/f"node{i}" for i in route}
    inputs = dirs[1]/"input"
    (inputs/"release").unlink()
    expected = [p.read_bytes() for p in sorted(inputs.glob("*.adu"))]
    require(len(expected) == count+1, "unexpected fixture")
    if gap and not rust:
        (inputs/"stream").touch()
        for p in sorted(inputs.glob("*.adu"))[1:]:
            p.rename(p.with_suffix(".hold"))
    for i in range(1, 5):
        (root/f"key{i}").write_bytes(os.urandom(64))
    nodes, clocks, bases = {}, {}, {}
    cpu = dict.fromkeys(route, 0)
    started = False
    peak = samples = 0
    due = 0
    verified_slots = 0
    prior = dict.fromkeys(route, "")

    def snapshot():
        """Collect process I/O and sum context switches across live threads."""
        from collections import Counter
        result = {}
        for i, proc in nodes.items():
            root = Path(f"/proc/{proc.pid}")
            stats = Counter()
            for line in (root/"io").read_text().splitlines():
                key, value = line.split()
                stats[key.rstrip(":")] = int(value)
            for task in (root/"task").iterdir():
                for line in (task/"status").read_text().splitlines():
                    key, _, value = line.partition(":")
                    if key.endswith("_ctxt_switches"):
                        stats[key] += int(value)
            result[i] = stats
        return result

    def log(i):
        """Return the current node log."""
        return (dirs[i]/"log").read_text(errors="replace")

    def memory():
        """Sum proportional resident memory of all currently running nodes."""
        return sum(int(line.split()[1]) for proc in nodes.values()
                   for line in Path(f"/proc/{proc.pid}/smaps_rollup").read_text().splitlines()
                   if line.startswith("Pss:"))

    def wait(test, label, timeout=90, interval=.005):
        """Check liveness throughout a bounded wait and sample memory during delivery."""
        nonlocal peak, samples, due
        deadline = clock()+timeout
        while clock() < deadline:
            for i, proc in nodes.items():
                require(proc.poll() is None, f"node {i} exited during {label}")
            if started and clock() >= due:
                peak = max(peak, memory())
                samples += 1
                due = clock()+.05
            if test():
                return clock()
            time.sleep(interval)
        raise TimeoutError(label)

    def start(i):
        """Wait for a fresh ready notification and check the effective default on restart."""
        nonlocal verified_slots
        cmd, env = profile(i, rust, port, root, count, gap)
        if direct:
            # Keep both application endpoints, remove only the three transit nodes.
            env.pop("RUST_BPNODE_LTP_RELAY_NODE")
            env["RUST_BPNODE_LTP_PEER_ID"] = str(2097152+(5 if i == 1 else 1))
            env["RUST_BPNODE_PEER"] = f"127.0.0.1:{port+(5 if i == 1 else 12)}"
            if i == 5:
                env["RUST_BPNODE_LTP_UPSTREAM_BIB_KEY_FILE"] = str(root/"key1")
        if groups and i == 1:
            prefix = "RUST_BPNODE_SQL_" if rust else "BPLIB_SQL_"
            env[prefix+"ADMIT_GROUP"] = str(groups[0])
            env[prefix+"RELEASE_GROUP"] = str(groups[1])
        if rust and i > 1 and replies:
            env.update(RUST_BPNODE_LTP_REPLY_BATCH=str(replies[0]),
                       RUST_BPNODE_LTP_REPLY_WAIT_MS=str(replies[1]))
        if meter:
            env.update(LD_PRELOAD=str(meter), CLA_METER="1", LTP_HOPS="1")
        if wrong_peer and i == 2:
            # Leave the correct key, socket and LTP peer in place. Only the
            # identity authorized to release custody is deliberately different.
            env["RUST_BPNODE_LTP_DOWNSTREAM_NODE"] = "40"
        ready = dirs[i]/("source-ready" if i == 1 else "endpoint-ready")
        ready.unlink(missing_ok=True)
        if rust:
            cmd = [build/"rust-host", "--ignored", "--exact", "secure_epp::tests::mixed_file_node",
                   "--nocapture"]
        if cpus:
            cmd = ["taskset", "-c", cpus[i-1], *cmd]
        if (dirs[i]/"log").exists():
            prior[i] += log(i)
        with (dirs[i]/"log").open("wb") as stream:
            nodes[i] = subprocess.Popen(["stdbuf", "-oL", "-eL", *cmd], cwd=dirs[i],
                                        stdout=stream, stderr=subprocess.STDOUT, env=env)
        clocks[i] = process_clock(nodes[i].pid)
        bases[i] = 0
        if rust:
            wait(ready.exists, f"ready {i}", 20)
            if i > 1:
                require(any(s.endswith("BPNode LTP custody reply slots=64") for s in log(i).splitlines()),
                        f"wrong queue on {i}")
                if replies:
                    expected = f"BPNode LTP custody batch={replies[0]} wait_ms={replies[1]}"
                    require(any(line.endswith(expected) for line in log(i).splitlines()),
                            f"wrong reply settings on {i}")
                verified_slots += 1
        else:
            wait(lambda: f"DEMO node={i} contact=0 started" in log(i), f"ready {i}", 20)
            require(all(s in log(i) for s in ("WSL retransmit_ms=1000", "LTP/UDP enabled",
                                              "LTP authenticated custody enabled")), "C startup")

    def stop(i):
        """Count CPU of the old generation before terminating a lab node."""
        if started:
            cpu[i] += time.clock_gettime_ns(clocks[i])-bases[i]
        p = nodes.pop(i)
        p.terminate()
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()

    def held():
        """Take a read-only snapshot of committed outbound custody identities at relay 30."""
        db = dirs[3]/("rust-bpnode.db" if rust else "bplib-storage.db")
        sql = ("SELECT id FROM records WHERE frame IS NOT NULL" if rust else
               "SELECT bundle_id FROM bundle_data WHERE is_custodial=1")
        with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True, timeout=2)) as con:
            return {r[0] for r in con.execute(sql)}

    def received(j):
        """Check the receiver's actual application record publication."""
        if rust:
            return (dirs[5]/f"record-{j}.adu").is_file()
        return (dirs[5]/"output"/("complete" if j == count else f"ground-{j:06}.ts")).is_file()

    def empty(n):
        """Require zero outstanding obligations on both Rust stores or the C custody store."""
        if not rust:
            return all(custody_count(run, i) == 0 for i in route)
        return all(drained(dirs[i]/"rust-bpnode.db", n if i < 5 else 0) and
                   drained(dirs[i]/"rust-bpnode-in.db", n if i > 1 else 0) for i in route)

    try:
        for i in reversed(route):
            start(i)
        time.sleep(.25)
        idle = memory()
        bases = {i: time.clock_gettime_ns(clocks[i]) for i in nodes}
        started = True
        if counters is not None:
            require(not gap and not wrong_peer, "counter probe requires a continuous transfer")
            initial = snapshot()
        begin = clock()
        (inputs/"release").touch()
        first = wait(lambda: received(0), "first record")
        offline = survived = restore = 0
        if gap:
            wait(lambda: empty(1), "first custody drain", 30, .025)
            stop(4)
            down = clock()
            if rust:
                (inputs/"continue").touch()
            else:
                for p in sorted(inputs.glob("*.hold")):
                    p.rename(p.with_suffix(".adu"))
                (inputs/"eof").touch()
            wait(lambda: len(held()) >= 4, "relay backlog", 25, .02)
            stop(3)
            ids = held()
            require(ids and not received(1), "missing custody or unexpected progress")
            start(3)
            require(ids <= held(), "lost persistent custody")
            survived = len(ids)
            wait(lambda: clock()-down >= 10, "outage", 15, .02)
            require(ids <= held() and not received(1), "premature release")
            # Include stopped generations once. Node 4's replacement starts
            # from CPU time zero and belongs entirely to recovery.
            before_restore = sum(cpu.values()) + sum(
                time.clock_gettime_ns(clocks[i])-bases[i] for i in nodes)
            restore = clock()
            offline = restore-down
            start(4)
        marker = wait(lambda: received(count), "EOF")
        # The Rust file callback publishes individual ADUs. EOF can overtake
        # older records during recovery. Never credit bytes still in transit.
        pending = {i: len(data) if rust else len(data)-40 for i, data in enumerate(expected)
                   if rust or i < count}

        def complete():
            """Retire each expected file only after all its bytes are visible."""
            for j, length in list(pending.items()):
                path = (dirs[5]/f"record-{j}.adu" if rust else
                        dirs[5]/"output"/f"ground-{j:06}.ts")
                try:
                    if path.stat().st_size == length:
                        del pending[j]
                except FileNotFoundError:
                    pass
            return not pending

        complete()
        late = len(pending)
        end = wait(complete, "complete file")
        for i in nodes:
            cpu[i] += time.clock_gettime_ns(clocks[i])-bases[i]
        started = False
        if counters is not None:
            for i, stats in snapshot().items():
                stats.subtract(initial[i])
                counters[i] = stats
        if groups:
            stack_name = "BPNode" if rust else "BPLib"
            require(f"{stack_name} SQL admit={groups[0]} release={groups[1]}" in log(1), "SQL source profile")
        if wrong_peer:
            wait(lambda: "packet custody response:" in log(2), "peer rejection", 10)
            db = dirs[2]/"rust-bpnode.db"
            for attempt in range(2):
                with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)) as con:
                    pinned = con.execute("""SELECT count(*) FROM records JOIN custody_offer_peers
                        USING(id) JOIN custody_retry USING(id)
                        WHERE frame IS NOT NULL AND peer='ipn:40.0'""").fetchone()[0]
                require(pinned == count+1, "unexpected custody release")
                if attempt == 0:
                    time.sleep(1.2)
            require(all(p.poll() is None for p in nodes.values())
                    and not (dirs[5]/"file-delivery-error").exists()
                    and all((dirs[5]/f"record-{j}.adu").read_bytes() == data
                            for j, data in enumerate(expected)), "negative control delivery")
            print(f"Verified exact delivery and retention of {pinned} offers at relay 20")
            return
        drained_at = wait(lambda: empty(count+1), "custody drain", 90, .05)
        until = drained_at+6
        while clock() < until:
            time.sleep(.15)
            require(all(p.poll() is None for p in nodes.values()) and empty(count+1), "unstable drain")
        if rust:
            require(not (dirs[5]/"file-delivery-error").exists(), "duplicate delivery")
            require(len(list(dirs[5].glob("record-*.adu"))) == count+1 and
                    all((dirs[5]/f"record-{j}.adu").read_bytes() == data
                        for j, data in enumerate(expected)), "Rust output mismatch")
        else:
            verify(run, 0)
            require([p.read_bytes() for p in sorted((dirs[5]/"receipts").glob("*.adu"))]
                    == expected[:-1], "C receipt mismatch")
            for i in route:
                history = prior[i]+log(i)
                require((i == 1 or "DEMO LTP signed CCS" in history) and
                        (i == 5 or "DEMO LTP verified CCS" in history), f"C custody {i}")
        elapsed = end-begin
        return dict(arm=arm, mode=mode, file_bytes=count*CHUNK, custody_ms=1000,
                    checkpoint_ms=1000, report_ms=1000, default_checks=verified_slots,
                    first_ms=1000*(first-begin), eof_s=marker-begin, missing_at_eof=late,
                    complete_s=elapsed, drain_s=drained_at-begin,
                    drain_mbps=count*CHUNK*8e-6/(drained_at-begin),
                    blocked=sum((prior[i]+log(i)).count("operation would block") for i in route),
                    db_busy=sum((prior[i]+log(i)).count("database is locked") for i in route),
                    offline_s=offline, retained=survived, recovery_s=end-restore if gap else "",
                    mbps=count*CHUNK*8e-6/elapsed, cpu_s=sum(cpu.values())/1e9,
                    cpu_pct=sum(cpu.values())/1e7/elapsed, idle_kib=idle, peak_kib=peak, samples=samples,
                    recovery_cpu_s=(sum(cpu.values())-before_restore)/1e9 if gap else "",
                    refused=sum((prior[i]+log(i)).count("Connection refused") for i in route))
    except Exception:
        for i in route:
            if (dirs[i]/"log").exists():
                print(i, log(i)[-650:], file=sys.stderr)
        raise
    finally:
        started = False
        for i in list(nodes):
            stop(i)


def plan(trials):
    """Alternate builds and contact order by round."""
    for i in range(trials):
        for mode in (("live", "gap") if i%2 == 0 else ("gap", "live")):
            for arm in (("C", "Rust") if (i+(mode == "gap"))%2 == 0 else ("Rust", "C")):
                yield i+1, arm, mode


def validated_rows(path, count, jobs, *, direct=False):
    """Check workload and timing evidence for a specific sequence of transfers."""
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(len(rows) == len(jobs), "missing or duplicate trial")
    policy = None
    for r, (cycle, arm, mode) in zip(rows, jobs):
        if "reply_batch" in r or "reply_wait_ms" in r:
            if arm == "Rust":
                selected = reply_policy(f"{r.get('reply_batch')},{r.get('reply_wait_ms')}")
                require(policy in (None, selected), "mixed aggregation settings")
                policy = selected
            else:
                require(r.get("reply_batch") == r.get("reply_wait_ms") == "", "C aggregation override")
        gap = mode == "gap"
        require((int(r["cycle"]), r["arm"], r["mode"]) == (cycle, arm, mode)
                and int(r["file_bytes"]) == count*CHUNK, "unexpected workload")
        require((direct and arm == "Rust" and not gap and r.get("hops") == "1") or
                (not direct and "hops" not in r), "wrong route")
        checks = 1 if direct else (4+2*gap if arm == "Rust" else 0)
        require(int(r["default_checks"]) == checks
                and all(int(r[k]) == 1000 for k in ("custody_ms", "checkpoint_ms", "report_ms")),
                "wrong queue or timers")
        elapsed = float(r["complete_s"])
        require(0 < float(r["eof_s"]) <= elapsed and 0 <= int(r["missing_at_eof"]) <= count+1
                and min(int(r[k]) for k in ("blocked", "db_busy")) >= 0,
                "invalid delivery evidence")
        cpu = float(r["cpu_s"])
        require(0 < float(r["first_ms"]) <= elapsed*1000 and elapsed <= float(r["drain_s"]) < 240
                and 0 < cpu < float("inf") and isclose(float(r["cpu_pct"]), 100*cpu/elapsed)
                and isclose(float(r["drain_mbps"])*float(r["drain_s"]), 8e-6*count*CHUNK)
                and isclose(float(r["mbps"]), 8e-6*count*CHUNK/elapsed), "bad metrics")
        require(min(int(r[k]) for k in ("idle_kib", "peak_kib", "samples")) > 0
                and 0 <= float(r["load1"]) < float("inf"), "bad memory or load evidence")
        if gap:
            recovery = float(r["recovery_s"])
            require(10 <= float(r["offline_s"]) <= elapsed-recovery and 0 < recovery < elapsed
                    and 4 <= int(r["retained"]) <= count, "invalid outage")
        else:
            require(not r["recovery_s"] and not float(r["offline_s"]) and not int(r["retained"]),
                    "unexpected outage")
        if "recovery_cpu_s" in r or "refused" in r:
            require((r.get("refused") or "").isdecimal(), "invalid refusal count")
            cost = r.get("recovery_cpu_s")
            if gap:
                require(cost and 0 < float(cost) <= cpu, "invalid recovery CPU")
            else:
                require(cost == "", "unexpected recovery CPU")
    return rows


def recovery_report(groups):
    """Compute CPU fractions per trial before taking medians across interruptions."""
    print("| Build | Runs | Pre-restore CPU s | Recovery CPU s | Recovery CPU % | Recovery s | Total CPU s |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for name, rows in groups:
        gaps = [r for r in rows if r["mode"] == "gap"]
        total = [float(r["cpu_s"]) for r in gaps]
        cost = [float(r["recovery_cpu_s"]) for r in gaps]
        duration = [float(r["recovery_s"]) for r in gaps]
        pre = median(t-c for t, c in zip(total, cost))
        pct = median(100*c/d for c, d in zip(cost, duration))
        print(f"| {name} | {len(gaps)} | {pre:.3f} | {median(cost):.3f} | {pct:.1f} | "
              f"{median(duration):.3f} | {median(total):.3f} |")


def report(path, count, jobs):
    """Validate a full comparison and print median results by scenario."""
    rows = validated_rows(path, count, jobs)
    print("| Contact | Build | Mbit/s | Range | First ms | Complete s | Drain s | Drain Mbit/s | Recovery s | "
          "CPU % | CPU s/MiB | PSS MiB |")
    print("| --- | --- |" + " ---: |"*10)
    for mode in ("live", "gap"):
        for arm in ("C", "Rust"):
            group = [r for r in rows if r["mode"] == mode and r["arm"] == arm]

            def mid(key):
                """Median of the selected per-transfer measurement."""
                return median(float(r[key]) for r in group)

            rates = [float(r["mbps"]) for r in group]
            recovery = f"{mid('recovery_s'):.3f}" if mode == "gap" else "—"
            peak = max(int(r["peak_kib"]) for r in group)/1024
            cost = mid("cpu_s")*2**20/(count*CHUNK)
            print(f"| {mode} | {arm} | {median(rates):.3f} | {min(rates):.3f}–{max(rates):.3f} | "
                  f"{mid('first_ms'):.1f} | {mid('complete_s'):.3f} | {mid('drain_s'):.3f} | "
                  f"{mid('drain_mbps'):.3f} | {recovery} | {mid('cpu_pct'):.1f} | {cost:.3f} | {mid('idle_kib')/1024:.2f} / {peak:.2f} |")
    if "recovery_cpu_s" in rows[0]:
        print()
        recovery_report([(arm, [r for r in rows if r["arm"] == arm]) for arm in ("C", "Rust")])
    return rows


def direct_report(path, count, jobs):
    """Keep one-hop data out of the five-node series and report matched Rust controls."""
    rows = validated_rows(path, count, jobs, direct=True)
    for key in ("mbps", "first_ms", "complete_s", "drain_s", "cpu_s", "cpu_pct", "idle_kib", "peak_kib"):
        print(key, median(float(row[key]) for row in rows))
    return rows


def main():
    """Run isolated children in a fresh output directory or regenerate a report."""
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--build", type=Path)
    g.add_argument("--csv", type=Path)
    p.add_argument("--rust-direct", action="store_true", help="matched Rust one-hop live controls")
    p.add_argument("--groups", type=sql_groups, help="source admission,release caps")
    p.add_argument("--replies", type=reply_policy, help="Rust reply count,wait_ms (e.g. 8,25)")
    p.add_argument("--cpus", type=placement, help="pin the five processes, e.g. 1,1,2,2,3")
    p.add_argument("--port", type=int, default=31000)
    p.add_argument("--records", type=int, default=1024)
    p.add_argument("--trials", type=int, default=3)
    p.add_argument("--check-peer", action="store_true", help="isolated Rust wrong-neighbor control")
    p.add_argument("--index", type=int, help=argparse.SUPPRESS)
    args = p.parse_args()
    require(1 <= args.trials <= 30 and 8 <= args.records <= 4095, "invalid workload")
    jobs = list(plan(args.trials))
    if args.rust_direct:
        require(not args.check_peer, "wrong-peer test requires a relay")
        jobs = [(n+1, "Rust", "live") for n in range(args.trials)]
    summarize = direct_report if args.rust_direct else report
    if args.csv:
        require(not args.check_peer and args.index is None, "test mode requires --build")
        return summarize(args.csv, args.records, jobs)
    build = args.build.resolve()
    require((build/"five.enabled").exists() and overlap_enabled(build), "five-node build needed")
    path = build/("direct.csv" if args.rust_direct else "five.csv")
    require(1024 <= args.port <= 65535-20*len(jobs), "invalid ports")
    if args.check_peer and args.index is not None:
        require(args.index == 0, "peer control index")
        with tempfile.TemporaryDirectory(dir=build) as tmp:
            return trial(Path(tmp), build, args.port, 8, "Rust", "live", wrong_peer=True, cpus=args.cpus, replies=args.replies, groups=args.groups)
    if args.index is None:
        require(args.check_peer or not path.exists(), "select a fresh directory")
        libs = os.pathsep.join([str(build/"src/BSL/build/default/src"),
                                os.environ.get("LD_LIBRARY_PATH", "")]).rstrip(os.pathsep)
        for i in range(1 if args.check_peer else len(jobs)):
            subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--", sys.executable,
                            str(Path(__file__).resolve()), *sys.argv[1:], "--index", str(i)],
                           check=True, env=dict(os.environ, LD_LIBRARY_PATH=libs))
        if not args.check_peer:
            return summarize(path, args.records, jobs)
        return
    require(0 <= args.index < len(jobs), "index")
    cycle, arm, mode = jobs[args.index]
    load = os.getloadavg()[0]
    print("Starting", cycle, arm, mode, flush=True)
    with tempfile.TemporaryDirectory(dir=build) as tmp:
        row = trial(Path(tmp), build, args.port+20*args.index, args.records, arm, mode, cpus=args.cpus,
                    replies=args.replies, direct=args.rust_direct, groups=args.groups)
    row.update(cycle=cycle, load1=load)
    if args.groups:
        row.update(admit=args.groups[0], release=args.groups[1])
    if args.rust_direct:
        row["hops"] = 1
    if args.replies:
        limit, wait = args.replies if arm == "Rust" else ("", "")
        row.update(reply_batch=limit, reply_wait_ms=wait)
    with path.open("a", newline="") as f:
        out = csv.DictWriter(f, fieldnames=row, lineterminator="\n")
        if not f.tell():
            out.writeheader()
        out.writerow(row)
    print(row, flush=True)


if __name__ == "__main__":
    main()
