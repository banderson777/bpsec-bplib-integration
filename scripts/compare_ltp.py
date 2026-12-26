"""One-hop Linux LTP file rates through verified source custody drain."""
import argparse
from collections import Counter
import csv
import ctypes
import os
from math import ceil
from pathlib import Path
import random
from statistics import median
import struct
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "demo"))
from five_node import node_command, prepare, verify
from test_five_node import custody_count

COUNT, CHUNK = 128, 4096
PAYLOAD = COUNT * CHUNK
RECEIVERS = ("C", "Rust CPU", "Rust CPU enlarged reply queue")
SOURCES = ("c", "rust")
PHASES = ("first_send_ms", "checkpoint_ack_ms", "ack_next_ms")
TAIL = ("ack_next_p95_ms", "ack_next_max_ms")
SYNCS = ("sync_gaps", "sync_calls", "sync_total_ms", "longest_gap_sync_ms")


def require(ok, message):
    """Make validation independent of Python optimization flags."""
    if not ok:
        raise RuntimeError(message)


def senders(focus):
    """Keep the earlier Rust focus flag compatible with archived runs."""
    if not focus:
        return SOURCES
    return ("c",) if focus == "c" else ("rust",)


def dataset(focus):
    """Keep each independent series in a separate file."""
    return f"{senders(focus)[0]}-c.csv" if focus else "ltp.csv"


def plan(focus=False):
    """Alternate senders and rotate the receiving configuration each round."""
    if focus:
        yield from [("C", senders(focus)[0])]*15
        return
    for index in range(3):
        for pos in range(3):
            receiver = RECEIVERS[(index + pos) % 3]
            for sender in SOURCES[::(-1 if (index + pos) % 2 else 1)]:
                yield receiver, sender


def start(build, runtime, node, kind, port, hop, records=COUNT+1, cpu=None, reply_slots=None, groups=None):
    """Meter the source and timestamp the separate custody response path."""
    directory = runtime / f"node{node}"
    source = node == 1
    cmd, env = node_command(runtime, node, port)
    env = {k: v for k, v in env.items() if not k.startswith(("RUST_BPNODE_", "BPNODE_", "TEST_MIXED_"))}
    env.update(LD_PRELOAD=str(build / "meter.so"), METER_PORT=str(port + (2 if source else 12)))
    env.pop("METER_GROUP_SYNC", None)
    if groups is not None:
        admission, release, replies, wait_ms, meter = groups
        env["METER_GROUP_SYNC"] = str(meter/str(node))
        if source and admission:
            prefix = "BPLIB_SQL_" if kind == "C" else "RUST_BPNODE_SQL_"
            env[prefix+"ADMIT_GROUP"] = str(admission)
            env[prefix+"RELEASE_GROUP"] = str(release)
        if not source and replies:
            env["RUST_BPNODE_LTP_REPLY_BATCH"] = str(replies)
            env["RUST_BPNODE_LTP_REPLY_WAIT_MS"] = str(wait_ms)
    if reply_slots is not None:
        require(not source and kind == "Rust CPU" and 1 <= reply_slots <= 1024, "bad reply profile")
        env["RUST_BPNODE_LTP_REPLY_QUEUE"] = str(reply_slots)
    if kind == "C":
        env.update(BPNODE_DEMO_NODE=str(node), BPNODE_DEMO_PORT_BASE=str(port),
                   BPNODE_DEMO_LTP="1", BPNODE_LTP_MAX_SEGMENT_BYTES="1024")
        if source:
            env["BPNODE_DEMO_FEED_GATE"] = "1"
        prefix = "BPNODE_DEMO_LTP_"
    else:
        if not source and os.getenv("LAB_FILE_GROUP"):
            env["RUST_BPNODE_FILE_GROUP"] = os.environ["LAB_FILE_GROUP"]
        host = "rust-wide" if kind == RECEIVERS[2] else "rust-host"
        # Older output trees have a separately compiled 256-slot control.
        if host == "rust-wide" and (build / host).samefile(build / "rust-host"):
            env["RUST_BPNODE_LTP_REPLY_QUEUE"] = "256"
        cmd = [str(build / host), "--ignored", "--exact", "secure_epp::tests::mixed_file_node",
               "--nocapture"]
        env.update(RUST_BPNODE_LTP_ROLE="source" if source else "destination",
                   RUST_BPNODE_LISTEN=f"127.0.0.1:{port + (12 if source else 2)}",
                   RUST_BPNODE_PEER=f"127.0.0.1:{port + (2 if source else 12)}",
                   RUST_BPNODE_LTP_BCB_KEY_FILE=str(directory / "video.key"),
                   RUST_BPNODE_LTP_ENGINE_ID=str(2097153 if source else 2097154),
                   RUST_BPNODE_LTP_PEER_ID=str(2097154 if source else 2097153),
                   RUST_BPNODE_LTP_PEER_IP="127.0.0.1", RUST_BPNODE_LTP_MAX_SEGMENT_BYTES="1024",
                   RUST_BPNODE_CUSTODY_RETRY_MS="1000")
        prefix = "RUST_BPNODE_LTP_"
    env[prefix + ("DOWNSTREAM" if source else "UPSTREAM") + "_BIB_KEY_FILE"] = str(hop)
    timers = "BPNODE_LTP_" if kind == "C" else "RUST_BPNODE_LTP_"
    env[timers + "CHECKPOINT_TIMEOUT_MS"] = "1000"
    env[timers + "REPORT_TIMEOUT_MS"] = "1000"
    if source and kind != "C":
        env["TEST_MIXED_RECORDS"] = str(records)
    placement = []
    if cpu is not None:
        require(cpu in os.sched_getaffinity(0), "CPU outside inherited mask")
        placement = ["taskset", "-c", str(cpu)]
    with (directory / "log").open("wb") as log:
        return subprocess.Popen([*placement, "stdbuf", "-oL", "-eL", *cmd], cwd=directory, env=env,
                                stdout=log, stderr=subprocess.STDOUT)


def phases(rows, begin, syncs=None, count=COUNT):
    """Split ordered, unrepeated data sessions at the type 3 and type 9 sends."""
    # Reverse custody reports (type 8) can interleave anywhere on this socket trace.
    first, checkpoint, ack = [], [], []
    for stamp, _, kind, _ in rows:
        if kind == 8:
            continue
        if kind in (0, 3) and len(checkpoint) != len(ack):
            return {}
        if kind in (0, 3) and len(first) == len(ack):
            first.append(stamp)
        if kind == 3:
            checkpoint.append(stamp)
        elif kind == 9:
            ack.append(stamp)
        if kind not in (0, 3, 9) or not len(ack) <= len(checkpoint) <= len(first) <= len(ack)+1:
            return {}
    if not len(first) == len(checkpoint) == len(ack) == count+1:
        return {}
    gaps = sorted(b-a for a, b in zip(ack, first[1:]))
    times = dict(first_send_ms=(first[0]-begin)/1e6,
                checkpoint_ack_ms=median(b-a for a, b in zip(checkpoint, ack))/1e6,
                ack_next_ms=median(gaps)/1e6,
                ack_next_p95_ms=gaps[ceil(len(gaps)*0.95)-1]/1e6,
                ack_next_max_ms=gaps[-1]/1e6)
    if syncs is not None:
        # Exclude syncs after the last ACK and calls spanning different sessions.
        ends = dict(zip(ack, first[1:]))
        longest = max(ends, key=lambda a: ends[a]-a)
        elapsed = Counter()
        calls = 0
        for a, start, stop in struct.iter_unpack("=QQQ", syncs):
            require(a <= start <= stop, "invalid sync interval")
            if a in ends and stop <= ends[a]:
                calls += 1
                elapsed[a] += stop-start
        require(all(t <= ends[a]-a for a, t in elapsed.items()), "overlapping sync durations")
        times.update(sync_gaps=len(elapsed), sync_calls=calls,
                     sync_total_ms=sum(elapsed.values())/1e6, longest_gap_sync_ms=elapsed[longest]/1e6)
    return times


def complete_sessions(raw, count):
    """Require complete trace rows and evidence for each data session including EOF."""
    if len(raw) % 32:
        return False
    kinds = Counter(r[2] for r in struct.iter_unpack("=4Q", raw))
    return kinds[3] >= count+1 and kinds[9] >= count+1 and kinds[8] > 0


def measurement(raw, port, begin, end, blocked, receiver, sender, syncs=None, count=COUNT, chunk=CHUNK):
    """Account for actual UDP payloads between release and first observed drain."""
    rows = sorted(r for r in struct.iter_unpack("=QQQQ", raw) if begin <= r[0] <= end)
    types = Counter(r[2] for r in rows)
    require(set(types) <= {0, 1, 3, 8, 9}, "unexpected LTP control")
    require(types[3] >= count+1 and types[9] >= count+1 and types[8], "missing LTP traffic")
    require(all(dest == port+2 for _, _, kind, dest in rows if kind != 8), "wrong data path")
    checkpoints = [stamp for stamp, _, kind, _ in rows if kind == 3]
    gaps = [(b-a)/1e6 for a, b in zip(checkpoints, checkpoints[1:])]
    last = max(stamp for stamp, _, kind, _ in rows if kind in (0, 1, 3))
    data_time, total = (last-begin)/1e9, (end-begin)/1e9
    size = sum(length for _, length, _, _ in rows)
    times = dict.fromkeys(PHASES + TAIL, "")
    if syncs is not None:
        times.update(dict.fromkeys(SYNCS, ""))
    times.update(phases(rows, begin, syncs, count))
    payload = count*chunk
    return dict(receiver=receiver, sender=sender, file_bytes=payload, record_bytes=chunk,
                ltp_segment_max=1024, custody_ms=1000, udp_datagrams=len(rows), udp_payload_bytes=size,
                data_checkpoints=types[3], report_acks=types[9], reports=types[8],
                median_checkpoint_gap_ms=median(gaps), gaps_over_950ms=sum(g > 950 for g in gaps),
                receiver_would_block=blocked, release_to_last_data_s=data_time,
                release_to_custody_drain_s=total, file_to_last_data_Mbps=8e-6*payload/data_time,
                file_through_drain_Mbps=8e-6*payload/total, udp_payload_through_drain_Mbps=8e-6*size/total,
                ipv4_estimate_through_drain_Mbps=8e-6*(size+28*len(rows))/total, **times)


def reverse_checkpoints(raw, port, begin, end):
    """Restrict receiver telemetry to reverse CCS checkpoints in the measured interval."""
    replies = [t for t, _, kind, dest in struct.iter_unpack("=QQQQ", raw)
               if begin <= t <= end and dest == port+12 and kind == 3]
    require(replies, "missing reverse custody checkpoint")
    return replies


def process_clock(pid):
    """Resolve a live Linux process CPU clock including all endpoint threads."""
    clock = ctypes.c_int()
    error = ctypes.CDLL(None).clock_getcpuclockid(pid, ctypes.byref(clock))
    if error:
        raise OSError(error, os.strerror(error))
    return clock.value


def rx_sample(pid):
    """Snapshot the Linux scheduling statistics of the direct C input worker."""
    tasks = Path(f"/proc/{pid}/task")
    workers = [task for task in tasks.iterdir() if (task / "comm").read_text().strip() == "BPNODE.CLA_RX_0"]
    require(len(workers) == 1, "expected one C contact zero input worker")
    runtime, _, slices = map(int, (workers[0] / "schedstat").read_text().split())
    return workers[0], runtime, slices


def trial(build, root, receiver, sender, port, workers=False, *, count=COUNT, chunk=CHUNK,
          cpus=(None, None, None), reply_slots=None, memory=None, publication=False, groups=None):
    """Run one bounded file transfer with fresh encrypted, authenticated state."""
    require(1 <= count <= 4095 and 1 <= chunk <= 8192-40, "direct fixture bounds")
    allowed = os.sched_getaffinity(0)
    require(len(cpus) == 3 and all(c is None or c in allowed for c in cpus), "invalid CPU plan")
    sys.path.insert(0, str(build / "rust/examples"))
    from check_cfs_epp import drained
    runtime, files = root / "runtime", root / "files"
    files.mkdir()
    rng = random.Random(3245)
    for i in range(count):
        (files / f"segment-{i:06d}.ts").write_bytes(rng.randbytes(chunk))
    prepare(runtime, build / "native", files, chunk, large_mission=chunk > CHUNK)
    src, sink = runtime / "node1", runtime / "node5"
    gate = src / "input/release"
    gate.unlink()
    hop = root / "hop"
    hop.write_bytes(os.urandom(64))
    children = []

    # Optionally time publication separately from release of source custody.
    # Walk only the new prefix, so a slow subscriber does not force repeated
    # scans of a thousand already published records.
    timing = False
    published = next_record = 0
    if publication:
        record_lengths = [p.stat().st_size for p in sorted((src/"input").glob("*.adu"))]
        require(len(record_lengths) == count+1, "unexpected application fixture")

    def delivered():
        """Stop at the last expected file length and EOF, before byte verification."""
        nonlocal next_record, published
        while next_record <= count:
            if receiver == "C":
                if next_record == count:
                    if not (sink/"output/complete").exists():
                        return False
                    break
                path = sink/"output"/f"ground-{next_record:06d}.ts"
                length = chunk
            else:
                path = sink/f"record-{next_record}.adu"
                length = record_lengths[next_record]
            try:
                if path.stat().st_size != length:
                    return False
            except FileNotFoundError:
                return False
            next_record += 1
        published = time.monotonic_ns()
        return True

    def wait(condition, timeout=15, interval=.005):
        """Bound each phase and catch early endpoint exits."""
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            for proc in children:
                require(proc.poll() is None, f"node exited with status {proc.returncode}")
            if memory is not None:
                memory.poll()
            if publication and timing and not published:
                delivered()
            if condition():
                return
            time.sleep(interval)
        raise TimeoutError(f"{sender} to {receiver} timed out")

    def clear():
        """Check signed custody release after submission of all records including EOF."""
        if sender == "rust":
            return drained(src / "rust-bpnode.db", count+1)
        log = (src / "log").read_bytes()
        return (f"DEMO source queued {count+1} records".encode() in log and b"DEMO LTP verified CCS" in log
                and custody_count(runtime, 1) == 0)

    try:
        for node, kind in ((5, receiver), (1, "C" if sender == "c" else "Rust CPU")):
            target = cpus[0 if node == 1 else 1]
            children.append(start(build, runtime, node, kind, port, hop, count+1, target,
                                  reply_slots if node == 5 else None, groups))
            directory = runtime / f"node{node}"
            if kind == "C":
                log = directory / "log"
                wait(lambda: f"DEMO node={node} contact=0 started".encode() in log.read_bytes())
                require(all(marker in log.read_bytes() for marker in
                            (b"WSL retransmit_ms=1000", b"LTP authenticated custody enabled",
                             b"LTP/UDP enabled")), "C profile")
            else:
                marker = "source-ready" if node == 1 else "endpoint-ready"
                wait((directory / marker).exists)
        if cpus[2] is not None:
            os.sched_setaffinity(0, {cpus[2]})
        time.sleep(.2)
        for proc, target in zip(reversed(children), cpus):
            expected = allowed if target is None else {target}
            require(os.sched_getaffinity(proc.pid) == expected, "endpoint affinity")
        # Launch order is receiver, then sender. Exclude startup and verification.
        if reply_slots is not None:
            marker = f"BPNode LTP custody reply slots={reply_slots}"
            # The single-threaded test runner may prefix the first stderr line.
            lines = (sink / "log").read_text().splitlines()
            require(any(line.endswith(marker) for line in lines), "wrong reply queue capacity")
        if memory is not None:
            memory.ready([p.pid for p in reversed(children)])
        clocks = [process_clock(p.pid) for p in reversed(children)]
        if workers:
            initial = [rx_sample(p.pid) for p in reversed(children)]
        cpu = [time.clock_gettime_ns(clock) for clock in clocks]
        begin = time.monotonic_ns()
        timing = True
        gate.touch()
        trace = src / "tx.bin"
        # Lower bound from the record plus its application header, and EOF.
        minimum = count * ceil((chunk+40)/1024) + 1
        wait(lambda: trace.stat().st_size >= minimum*32, 90)
        # The source may transiently have zero custody rows before EOF
        # admission, or get custody acceptance ahead of its final LTP ACK.
        # Avoid scanning the trace on each poll while the queue is busy.
        def finished():
            """Confirm the full file exchange before stopping a publication run."""
            if not clear() or (publication and not complete_sessions(trace.read_bytes(), count)):
                return False
            if publication and os.getenv("LAB_DURABLE_DRAIN"):
                if not published:
                    return False
                if receiver == "C":
                    return b"DEMO complete:" in (sink / "log").read_bytes()
                return drained(sink / "rust-bpnode-in.db", count+1)
            return True

        wait(finished, 30, .001)
        end = time.monotonic_ns()
        usage = [time.clock_gettime_ns(clock)-t for clock, t in zip(clocks, cpu)]
        if memory is not None:
            memory.stop()
        if workers:
            final = [rx_sample(p.pid) for p in reversed(children)]
        if publication:
            wait(lambda: published > 0, 30, .001)
        if receiver == "C":
            wait(lambda: (sink / "output/complete").exists() and custody_count(runtime, 5) == 0)
            verify(runtime, 0)
            require(b"DEMO LTP signed CCS" in (sink / "log").read_bytes(), "unsigned response")
        else:
            wait(lambda: (sink / f"record-{count}.adu").exists()
                 and drained(sink / "rust-bpnode-in.db", count+1))
            for i in range(count+1):
                require((sink / f"record-{i}.adu").read_bytes() ==
                        (src / f"input/{i:08d}.adu").read_bytes(), "mismatched record")
        time.sleep(.1)
        require(clear() and not (sink / "file-delivery-error").exists(), "unstable drain")
        require(all(p.poll() is None for p in children), "premature shutdown")
        blocked = (sink / "log").read_bytes().count(b"operation would block")
        sync_file = src / "sync.bin"
        replies = reverse_checkpoints((sink / "tx.bin").read_bytes(), port, begin, end)
        raw = trace.read_bytes()
        result = measurement(raw, port, begin, end, blocked, receiver, sender,
                             sync_file.read_bytes() if sync_file.exists() else None, count, chunk)
        if publication:
            result.update(publication_s=(published-begin)/1e9, through_both_s=(max(published,end)-begin)/1e9)
        result.update(reverse_checkpoints=len(replies), release_to_last_ccs_s=(max(replies)-begin)/1e9)
        reports = [t for t, _, k, _ in struct.iter_unpack("=QQQQ", raw) if begin <= t <= end and k == 8]
        result["ccs_to_report_ms"] = ((max(reports)-max(replies))/1e6
                                      if len(reports) == len(replies) and max(reports) >= max(replies) else "")
        for role, elapsed in zip(("sender", "receiver"), usage):
            require(elapsed > 0, "missing CPU sample")
            result[role + "_cpu_ms"] = elapsed/1e6
            result[role + "_cpu_pct"] = 100*elapsed/(end-begin)
        if workers:
            for role, before, after in zip(("sender", "receiver"), initial, final):
                require(before[0] == after[0], "worker replaced")
                result[role + "_rx_ms"] = (after[1]-before[1])/1e6
                result[role + "_slices"] = after[2]-before[2]
        return result
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        if cpus[2] is not None:
            os.sched_setaffinity(0, allowed)


def overlap_enabled(directory):
    """Check the native CMake option and the flag actually passed to BPNode."""
    arch = directory / "native/cfs/native/default"
    key = "BPNODE_LTP_OVERLAP_SYNC"
    values = [line.split("=", 1)[1] for line in (arch / "CMakeCache.txt").read_text().splitlines()
              if line.startswith(key + ":BOOL=")]
    flags = (arch / "apps/bpnode/CMakeFiles/bpnode.dir/flags.make").read_text().split()
    require(values in ([], ["ON"], ["OFF"]) and (values == ["ON"]) == ("-D" + key in flags),
            "inconsistent receiver sync option")
    return values == ["ON"]


def run(build, port, previous=None, focus=False):
    """Run one build or interleave two release trees, switching first build by round."""
    output = dataset(focus)
    builds = (previous.resolve(), build) if previous else (build,)
    require(1024 <= port <= 65535 - 20*18*len(builds), "invalid port range")
    require(all(not (d / output).exists() for d in builds), "select fresh builds")
    if previous:
        def changed(name):
            """Compare actual artifacts before admitting a paired run."""
            return (builds[0] / name).read_bytes() != (build / name).read_bytes()

        if changed("rust.commit"):
            require(changed("rust-host") and changed("rust-wide"), "identical Rust controls")
        else:
            bridge = "src/integration/bplib_bsl_security.c"
            require(not changed(bridge) and "wire_source = sign ? epp_node : 50;" in
                    (build / bridge).read_text(), "inconsistent direct-route security fixtures")
            for directory in builds:
                library = directory / "native/integration/libbplib_bsl_security.so"
                require(library.stat().st_mtime_ns >= (directory / bridge).stat().st_mtime_ns,
                        "stale security adapter")
            require(not changed("rust-host") and not changed("rust-wide"),
                    "Rust controls differ at the same commit")
            modules = ("bpa/ct/src/bplib_ct_ccs.c", "bpa/ct/src/bplib_ct.c",
                       "bpa/stor/src/bplib_stor.c", "bpa/stor/src/bplib_stor_sql_cust.c",
                       "ci/qm/src/bplib_qm.c",
                       "ci/qm/src/bplib_qm_waitqueue.c")
            library_changed = any(changed("src/bplib/" + name) for name in modules)
            node_changed = any(changed("src/bpnode/fsw/src/" + name) for name in
                               ("bpnode_demo.c", "bpnode_app.c", "bpnode_ltp.c", "bpnode_cla_in.c"))
            if not library_changed and not node_changed:
                node_changed = overlap_enabled(builds[0]) != overlap_enabled(builds[1])
            require(library_changed or node_changed, "identical custody controls")
            if library_changed:
                require(changed("native/install/cpu1/cf/bplib.so"), "identical BPLib binaries")
            if node_changed:
                require(changed("native/install/cpu1/cf/bpnode.so"), "identical BPNode binaries")
    for index, _ in enumerate(plan(focus)):
        reverse = index % 2 if focus else index // 6 == 1
        for directory in (builds[::-1] if reverse else builds):
            lib = directory / "src/BSL/build/default/src"
            paths = os.pathsep.join([str(lib), os.environ.get("LD_LIBRARY_PATH", "")]).rstrip(os.pathsep)
            subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--", sys.executable,
                            str(Path(__file__).resolve()), "--build", str(directory), "--index", str(index),
                            "--port", str(port)] + (["--c-to-c" if focus == "c" else "--rust-to-c"] if focus else []),
                            check=True, env=dict(os.environ, LD_LIBRARY_PATH=paths))
            port += 20
    return build / output


def validate_row(r, count, chunk):
    """Recompute rates and validate evidence with the actual file and record sizes."""
    from math import isclose
    payload = count*chunk
    require([int(r[k]) for k in ("file_bytes", "record_bytes", "ltp_segment_max", "custody_ms")]
            == [payload, chunk, 1024, 1000], "unexpected workload")
    seconds = float(r["release_to_custody_drain_s"])
    if any("_cpu_" in k for k in r):
        for role in ("sender", "receiver"):
            cpu = float(r.get(role + "_cpu_ms", "nan"))
            pct = float(r.get(role + "_cpu_pct", "nan"))
            require(0 < cpu < float("inf") and seconds > 0 and
                    isclose(pct, cpu/(10*seconds)), "bad CPU evidence")
    data = float(r["release_to_last_data_s"])
    size, packets = int(r["udp_payload_bytes"]), int(r["udp_datagrams"])
    checks, acks, replies = [int(r[k]) for k in ("data_checkpoints", "report_acks", "reports")]
    require(0 < data <= seconds < 121 and checks >= acks >= count+1 and replies > 0 and
            size > payload and packets >= count*((chunk+39)//1024) + checks + acks + replies, "bad counters")
    require(0 <= int(r["gaps_over_950ms"]) < checks and int(r["receiver_would_block"]) >= 0
            and 0 <= float(r["median_checkpoint_gap_ms"]) <= data*1000, "bad gap evidence")
    if "release_to_last_ccs_s" in r or "reverse_checkpoints" in r:
        require(0 < float(r["release_to_last_ccs_s"]) <= seconds
                and int(r["reverse_checkpoints"]) > 0, "bad reverse evidence")
    if r.get("ccs_to_report_ms"):
        require(replies == int(r["reverse_checkpoints"]) and
                0 <= float(r["ccs_to_report_ms"]) <= 1000*(seconds-float(r["release_to_last_ccs_s"]))+1e-6,
                "bad report timing")
    if any(k in r for k in PHASES):
        require(all(r.get(k) is not None for k in PHASES), "missing phase column")
        if any(r[k] for k in PHASES):
            require(checks == acks == count+1 and all(r[k] for k in PHASES)
                    and 0 <= float(r[PHASES[0]]) <= data*1000
                    and all(0 <= float(r[k]) <= seconds*1000 for k in PHASES[1:]),
                    "bad phase evidence")
    if any(k in r for k in TAIL):
        require(all(r.get(k) is not None for k in PHASES + TAIL), "missing timing column")
        if any(r[k] for k in PHASES + TAIL):
            require(all(r[k] for k in PHASES + TAIL)
                    and float(r["ack_next_ms"]) <= float(r["ack_next_p95_ms"])
                    <= float(r["ack_next_max_ms"]) <= data*1000, "bad inter-session tail")
    if any(k in r for k in SYNCS):
        require(all(r.get(k) is not None for k in SYNCS + TAIL), "missing sync column")
        if any(r[k] for k in SYNCS + TAIL):
            require(all(r[k] for k in SYNCS + TAIL), "incomplete sync timing")
            used, calls = int(r["sync_gaps"]), int(r["sync_calls"])
            longest, total = float(r["longest_gap_sync_ms"]), float(r["sync_total_ms"])
            require(0 <= used <= min(count, calls) and bool(used) == bool(calls)
                    and 0 <= longest <= min(total, float(r["ack_next_max_ms"]))
                    and total <= data*1000 and (used or total == 0), "bad sync timing")
    for key, n, elapsed in (("file_to_last_data_Mbps", payload, data),
                            ("file_through_drain_Mbps", payload, seconds),
                            ("udp_payload_through_drain_Mbps", size, seconds),
                            ("ipv4_estimate_through_drain_Mbps", size+28*packets, seconds)):
        require(isclose(float(r[key]), 8e-6*n/elapsed), "bad rate " + key)


def report(path, focus=False):
    """Validate counters and rates before printing the matched medians."""
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(Counter((r["receiver"], r["sender"]) for r in rows) == Counter(plan(focus)), "bad trial set")
    for r in rows:
        validate_row(r, COUNT, CHUNK)
    print("| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | "
          "Checkpoint gap ms | Extra checkpoints |")
    print("| --- | --- |" + " ---: |"*7)
    for peer in (RECEIVERS[:1] if focus else RECEIVERS):
        for sender in senders(focus):
            group = [r for r in rows if (r["receiver"], r["sender"]) == (peer, sender)]
            rate = [float(r["file_through_drain_Mbps"]) for r in group]
            udp, last, drain, gap, cp = [median(float(r[k]) for r in group) for k in
                                         ("udp_payload_through_drain_Mbps", "release_to_last_data_s",
                                          "release_to_custody_drain_s", "median_checkpoint_gap_ms",
                                          "data_checkpoints")]
            print(f"| {peer} | {'C' if sender == 'c' else 'Rust CPU'} | {udp:.3f} | "
                  f"{median(rate):.3f} | {min(rate):.3f}–{max(rate):.3f} | {last:.3f} | {drain:.3f} | "
                  f"{gap:.2f} | {int(cp)-COUNT-1} |")
    return rows


def compare(before, after, focus=False):
    """Match the round and endpoint roles before comparing rates and phase medians."""
    for rows in (before, after):
        require([(r["receiver"], r["sender"]) for r in rows] == list(plan(focus)), "bad trial order")
    tail = all(k in rows[0] for rows in (before, after) for k in TAIL)
    extra = " ACK to next p95 ms | ACK to next max ms |" if tail else ""
    print("| Receiver | Sender | File change | Faster pairs | First data ms | Checkpoint to ACK ms | "
          "ACK to next data ms |" + extra)
    print("| --- | --- |" + " ---: |"*(7 if tail else 5))
    for peer in (RECEIVERS[:1] if focus else RECEIVERS):
        for sender in senders(focus):
            groups = [[r for r in rows if (r["receiver"], r["sender"]) == (peer, sender)]
                      for rows in (before, after)]
            old, new = [[float(r["file_through_drain_Mbps"]) for r in group] for group in groups]
            change = 100*(median(new)/median(old)-1)
            wins = sum(b > a for a, b in zip(old, new))
            intervals = []
            for key in PHASES + (TAIL if tail else ()):
                # Avoid silently comparing different sets of trials after repairs.
                if all(r.get(key) for group in groups for r in group):
                    intervals.append(" → ".join(f"{median(float(r[key]) for r in g):.2f}" for g in groups))
                else:
                    intervals.append("—")
            print(f"| {peer} | {'C' if sender == 'c' else 'Rust CPU'} | {change:+.1f}% | "
                  f"{wins}/{len(old)} | " + " | ".join(intervals) + " |")

    if all(k in rows[0] for rows in (before, after) for k in SYNCS):
        print()
        print("| Receiver | Sender | Gaps with sync | Sync calls | Total sync ms | Sync in longest gap ms |")
        print("| --- | --- |" + " ---: |"*4)
        for peer in (RECEIVERS[:1] if focus else RECEIVERS):
            for sender in senders(focus):
                groups = [[r for r in rows if (r["receiver"], r["sender"]) == (peer, sender)]
                          for rows in (before, after)]
                cells = []
                for key in SYNCS:
                    if all(r[key] for group in groups for r in group):
                        fmt = ".0f" if key in SYNCS[:2] else ".2f"
                        cells.append(" → ".join(format(median(float(r[key]) for r in g), fmt) for g in groups))
                    else:
                        cells.append("—")
                print(f"| {peer} | {'C' if sender == 'c' else 'Rust CPU'} | " + " | ".join(cells) + " |")

    if all("reverse_checkpoints" in rows[0] for rows in (before, after)):
        print()
        print("| Receiver | Sender | CCS checkpoints | Data to CCS ms | CCS to drain ms | "
              "Data to drain ms | Max data to drain ms |")
        print("| --- | --- |" + " ---: |"*5)
        for peer in (RECEIVERS[:1] if focus else RECEIVERS):
            for sender in senders(focus):
                stats = []
                for rows in (before, after):
                    group = [r for r in rows if (r["receiver"], r["sender"]) == (peer, sender)]
                    intervals = [(float(r["release_to_last_data_s"]), float(r["release_to_last_ccs_s"]),
                                  float(r["release_to_custody_drain_s"])) for r in group]
                    tail_ms = [(z-x)*1000 for x, _, z in intervals]
                    stats.append((median(int(r["reverse_checkpoints"]) for r in group),
                                  median((y-x)*1000 for x, y, _ in intervals),
                                  median((z-y)*1000 for _, y, z in intervals),
                                  median(tail_ms), max(tail_ms)))
                cells = [f"{prior:.2f} → {current:.2f}" for prior, current in zip(*stats)]
                print(f"| {peer} | {'C' if sender == 'c' else 'Rust CPU'} | " + " | ".join(cells) + " |")


def large_report(path, layouts, trials, count, chunk):
    """Check the entire series, then report file goodput and time-weighted CPU percentages."""
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(1 <= count <= 4095 and 1 <= chunk <= 8152 and 1 <= trials <= 30
            and 1 <= len(layouts) <= 8 and len(set(layouts)) == len(layouts), "series bounds")
    # Preserve launch order in the CSV, but allow historical and rotated plans.
    actual = Counter((int(r["cycle"]), r["receiver"], r["sender"], r["layout"]) for r in rows)
    require(actual == Counter(series_plan(layouts, trials)), "incomplete or duplicate large series")
    for r in rows:
        require(int(r["checkpoint_ms"]) == int(r["report_ms"]) == 1000
                and float(r["load1"]) >= 0 and int(r["reverse_checkpoints"]) > 0
                and "sender_cpu_ms" in r, "missing large series evidence")
        validate_row(r, count, chunk)
    print("| Sender | Receiver | CPUs | Median Mbit/s | Range | Drain s | Tx CPU % | Rx CPU % | "
          "CPU ms/MiB | Extra CP | Blocked |")
    print("| --- | --- | --- |" + " ---: |"*8)
    for receiver in RECEIVERS:
        for sender in SOURCES:
            for layout in layouts:
                group = [r for r in rows if (r["receiver"], r["sender"], r["layout"])
                         == (receiver, sender, layout)]
                rates = [float(r["file_through_drain_Mbps"]) for r in group]
                seconds = [float(r["release_to_custody_drain_s"]) for r in group]
                tx, rx = (sum(float(r[k+"_cpu_ms"]) for r in group) for k in ("sender", "receiver"))
                extra = sum(int(r["data_checkpoints"])-count-1 for r in group)
                blocked = sum(int(r["receiver_would_block"]) for r in group)
                cost = (tx+rx)*2**20/(trials*count*chunk)
                print(f"| {sender} | {receiver} | {layout} | {median(rates):.2f} | "
                      f"{min(rates):.2f}–{max(rates):.2f} | {median(seconds):.3f} | "
                      f"{tx/(10*sum(seconds)):.1f} | {rx/(10*sum(seconds)):.1f} | "
                      f"{cost:.2f} | {extra} | {blocked} |")
    return rows


def cpu_plan(layout):
    """Parse sender, receiver and controller CPUs within the current Linux mask."""
    if layout == "inherit":
        return (None, None, None)
    allowed = os.sched_getaffinity(0)
    fields = layout.split(",")
    require(len(fields) == 3 and all(s.isascii() and s.isdecimal() and len(s) <= 5
                                    and int(s) in allowed for s in fields), "invalid CPU layout")
    return tuple(map(int, fields))


def series_plan(layouts, trials):
    """Rotate layouts independently of the receiver position in each round."""
    for cycle in range(trials):
        for pos in range(len(RECEIVERS)):
            peer = (cycle+pos) % len(RECEIVERS)
            receiver = RECEIVERS[peer]
            for sender in SOURCES[::(-1 if (cycle+pos) % 2 else 1)]:
                shift = (cycle+peer+(sender == "rust")) % len(layouts)
                for layout in layouts[shift:]+layouts[:shift]:
                    yield cycle+1, receiver, sender, layout


def large_series(args):
    """Run the direct protected workload in separate IPC namespaces, one file at a time."""
    build = args.build.resolve()
    require(overlap_enabled(build), "enable LTP_OVERLAP_SYNC for this series")
    require(1 <= args.trials <= 30 and 1 <= args.records <= 4095
            and 1 <= args.record_bytes <= 8152, "workload bounds")
    require(1 <= len(args.layouts) <= 8 and len(set(args.layouts)) == len(args.layouts),
            "expected distinct layouts")
    for layout in args.layouts:
        cpu_plan(layout)
    jobs = list(series_plan(args.layouts, args.trials))
    require(1024 <= args.port <= 65535-20*len(jobs), "invalid port range")
    output = build/"large.csv"
    if args.index is None:
        require(not output.exists(), "select a fresh build directory")
        paths = os.pathsep.join([str(build/"src/BSL/build/default/src"),
                                 os.environ.get("LD_LIBRARY_PATH", "")]).rstrip(os.pathsep)
        for i in range(len(jobs)):
            subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--", sys.executable,
                            str(Path(__file__).resolve()), *sys.argv[1:], "--index", str(i)],
                           check=True, env=dict(os.environ, LD_LIBRARY_PATH=paths))
        return output
    require(0 <= args.index < len(jobs), "bad trial index")
    cycle, receiver, sender, layout = jobs[args.index]
    load = os.getloadavg()[0]
    with tempfile.TemporaryDirectory(dir=build) as directory:
        row = trial(build, Path(directory), receiver, sender, args.port+20*args.index,
                    count=args.records, chunk=args.record_bytes, cpus=cpu_plan(layout))
    row.update(cycle=cycle, layout=layout, load1=load, checkpoint_ms=1000, report_ms=1000)
    with output.open("a", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row, lineterminator="\n")
        if stream.tell() == 0:
            writer.writeheader()
        writer.writerow(row)
    print(args.index+1, sender, receiver, layout, round(row["file_through_drain_Mbps"], 3),
          row["data_checkpoints"], row["receiver_would_block"], flush=True)


def main():
    """Execute the matrix or an isolated child trial, or report an existing CSV."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", type=Path)
    group.add_argument("--csv", type=Path)
    parser.add_argument("--previous", type=Path, help="prior build to interleave or prior CSV to compare")
    parser.add_argument("--port", type=int, default=21400)
    direction = parser.add_mutually_exclusive_group()
    direction.add_argument("--c-to-c", action="store_true", help="15 C source trials to C per build")
    direction.add_argument("--rust-to-c", action="store_true", help="15 Rust source trials to C per build")
    parser.add_argument("--index", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--large", action="store_true", help="protected file and CPU placement series")
    parser.add_argument("--records", type=int, help="1..4095 data records for --large (default 500)")
    parser.add_argument("--record-bytes", type=int, help="1..8152 payload bytes for --large (default 8000)")
    parser.add_argument("--trials", type=int, help="repetitions per configuration for --large (default 3)")
    parser.add_argument("--layouts", nargs="+",
                        help="inherit or sender,receiver,controller CPU indices")
    args = parser.parse_args()
    if not args.large and any(x is not None for x in
                              (args.records, args.record_bytes, args.trials, args.layouts)):
        parser.error("workload and placement options require --large")
    if args.large:
        args.records = 500 if args.records is None else args.records
        args.record_bytes = 8000 if args.record_bytes is None else args.record_bytes
        args.trials = 3 if args.trials is None else args.trials
        args.layouts = args.layouts or ["inherit", "2,2,0", "2,1,0"]
        require(not (args.previous or args.c_to_c or args.rust_to_c), "incompatible large series flags")
        if args.csv:
            require(args.index is None, "index requires a build")
            large_report(args.csv, args.layouts, args.trials, args.records, args.record_bytes)
        else:
            path = large_series(args)
            if path:
                large_report(path, args.layouts, args.trials, args.records, args.record_bytes)
        return
    focus = "c" if args.c_to_c else args.rust_to_c
    output = dataset(focus)
    if args.index is not None and not 0 <= args.index < len(list(plan(focus))):
        parser.error("invalid trial index")
    if args.index is not None and (args.csv or args.previous):
        parser.error("--index requires --build without --previous")
    if args.index is not None:
        build = args.build.resolve()
        receiver, sender = list(plan(focus))[args.index]
        with tempfile.TemporaryDirectory(dir=build) as directory:
            row = trial(build, Path(directory), receiver, sender, args.port)
        with (build / output).open("a", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=row, lineterminator="\n")
            if stream.tell() == 0:
                writer.writeheader()
            writer.writerow(row)
        print(args.index+1, sender, receiver, round(row["file_through_drain_Mbps"], 3), flush=True)
    else:
        path = args.csv or run(args.build.resolve(), args.port, args.previous, focus)
        if args.previous:
            before = report(args.previous if args.csv else args.previous / output, focus)
            print()
            after = report(path, focus)
            print()
            compare(before, after, focus)
        else:
            report(path, focus)


if __name__ == "__main__":
    main()
