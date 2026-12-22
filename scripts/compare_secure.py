"""Run the Ubuntu WSL encrypted five-node custody benchmark, one trial per process."""
import argparse
import csv
import hashlib
import os
import re
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "demo"))
import test_custody_edges as edges
from five_node import prepare, verify


def require(condition, message):
    """Reject invalid measurements even with optimized Python."""
    if not condition:
        raise RuntimeError(message)


def cpu_seconds(proc):
    """Return Linux process user plus system time across all its threads."""
    fields = Path(f"/proc/{proc.pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def sink_cpu(proc):
    """Sample Linux sink workers without tracing individual data or CUDA operations."""
    fields = dict(sink_main_s=0, sink_open_s=0, sink_admit_s=0, sink_sync_s=0)
    names = {"sink-open": "sink_open_s", "sink-admit": "sink_admit_s",
             "sink-sync": "sink_sync_s", "sink-stage": "sink_stage_s"}
    for task in Path(f"/proc/{proc.pid}/task").iterdir():
        try:
            stat = (task / "stat").read_text()
        except (ProcessLookupError, FileNotFoundError):
            continue
        prefix, rest = stat.rsplit(")", 1)
        key = "sink_main_s" if task.name == str(proc.pid) else names.get(prefix.split("(", 1)[1])
        if key:
            ticks = rest.split()
            fields[key] = fields.get(key, 0) + int(ticks[11]) + int(ticks[12])
    return {k: v / os.sysconf("SC_CLK_TCK") for k, v in fields.items()}


def evidence(root, arm, count, cuda_gcm, batched, gap, window, batch_size, size, dual):
    """Check private runtime evidence and return only non-secret counters."""
    run = root / "native"
    if arm == "c":
        events = {}
        for n in range(1, 6):
            log = (run / f"node{n}.log").read_text(errors="replace")
            expected = "loaded" if n in (1, 5) else "absent"
            require(f"configured; payload key={expected}" in log, "C endpoint key configuration")
            require("WSL retransmit_ms=1000" in log, "unverified C timer")
            events[f"missing_seq{n}"] = sum("BSC processing encountered an error" in line
                                            and "Status = -17" in line for line in log.splitlines())
        return dict(archived_frames="", window=0, gcm_tx=0, launches_tx=0, gcm_rx=0,
                    launches_rx=0, ack0_replays=0, **events)
    splits = {}
    counts = {"window": 16 if window else 1}
    for n, direction in ((1, "tx"), (5, "rx")):
        log = (run / f"node{n}.log").read_text(errors="replace")
        if size != 4096 or batch_size != 16:
            limit = batch_size if batched and cuda_gcm else 0
            require(log.splitlines().count(f"MISSION segment_bytes={size} batch_size={limit}") == 1,
                    "endpoint configuration mismatch")
        values = re.findall(rf"^CUDA_GCM {direction}=(\d+)$", log, re.MULTILINE)
        # Each authenticated record (including EOF) has two encrypted targets.
        expected = 2*(count+1) if cuda_gcm else 0
        # A successful write does not guarantee relay 4 recorded the first ACK.
        if n == 5:
            replay = log.splitlines().count("CUDA_GCM replay=0")
            require(replay <= int(gap and cuda_gcm), "unexpected first-record replay")
            expected += 2 * replay
        require(values == ([str(expected)] if cuda_gcm else []), f"unexpected GCM {direction} evidence")
        counts[f"gcm_{direction}"] = int(values[0]) if values else 0
        kernels = re.findall(rf"^CUDA_LAUNCHES {direction}=(\d+)$", log, re.MULTILINE)
        require(len(kernels) == int(cuda_gcm), "missing or unexpected launch evidence")
        launches = int(kernels[0]) if kernels else 0
        split_log = re.findall(rf"^CUDA_SPLITS {direction}=(\d+)$", log, re.MULTILINE)
        require(len(split_log) == int(dual) and log.splitlines().count("CUDA_STREAMS=2") == int(dual),
                "incorrect stream configuration")
        split = int(split_log[0]) if dual else 0
        if dual:
            splits[direction] = split
        counts[f"launches_{direction}"] = launches
        # A split batch launches once per stream but is still one logical group.
        launches -= split
        require(0 <= split <= launches, "invalid split count")
        if batched and cuda_gcm:
            records = expected // 2
            require((records+batch_size-1)//batch_size <= launches <= records,
                    "invalid CUDA batch count")
            if direction == "tx":
                groups = int(gap) + (count+batch_size-int(gap))//batch_size
                require(launches == groups, "source did not group ready bundles")
        else:
            require(launches == expected, "unexpected CUDA batching")
    counts["ack0_replays"] = int(replay)
    sink = run / "runtime/node5"
    session = (sink / "session").read_bytes()
    require(len(session) == 16, "bad session ID")
    with closing(sqlite3.connect((sink / "store.db").as_uri() + "?mode=ro", uri=True)) as db:
        frames = 0
        for (frame,) in db.execute("SELECT frame FROM records WHERE frame IS NOT NULL"):
            require(frame[:8] == session[:8], "archive session mismatch")
            require(b"BPD1" + session not in frame and b"BPE1" + session not in frame,
                    "plaintext record header visible in stored frame")
            frames += 1
    require(frames == count + 1, "archive size")
    result = dict(archived_frames=frames, **counts, **{f"missing_seq{n}": "" for n in range(1, 6)})
    if dual:
        result.update(streams=2, splits_tx=splits["tx"], splits_rx=splits["rx"])
    return result


def check_pipeline(log, offsets, generations, enabled, node):
    """Validate each launch independently even if termination left a partial last line."""
    require(len(offsets) == generations, f"wrong process count for node {node}")
    for generation, (start, stop) in enumerate(zip(offsets, offsets[1:] + [len(log)]), 1):
        lines = log[start:stop].splitlines()
        require(lines.count(b"STCP_PIPELINE=16") == int(enabled),
                f"node {node} generation {generation} did not confirm the pipeline")


def trial(args, root, data):
    """Measure release through verified EOF, retaining stopped relay CPU time."""
    rust = args.arm != "c"
    cuda_gcm = args.arm == "gpu" and (args.build / "gpu/gcm.enabled").is_file()
    window = rust and (args.build / "gpu/batch.enabled").is_file()
    require(not args.scalar_control or (window and cuda_gcm), "control requires a batched GPU build")
    batched = window and not args.scalar_control
    stream_profile = (args.build / "gpu/streams.enabled").is_file()
    pipeline_profile = (args.build / "gpu/pipeline.enabled").is_file()
    final_only = getattr(args, "final_hop_only", False)
    require(not final_only or (pipeline_profile and cuda_gcm), "control requires a GPU pipeline build")
    pipeline = pipeline_profile and not final_only
    require(not pipeline or stream_profile, "pipeline requires the streams build")
    single = getattr(args, "single_stream", False)
    require(not single or (cuda_gcm and stream_profile and batched),
            "single-stream control requires a GPU streams build")
    dual = cuda_gcm and stream_profile and not single
    require(not dual or batched, "two streams require batched GPU protection")
    size = 1024 * getattr(args, "segment_kib", 4)
    batch_size = getattr(args, "batch_size", 16)
    require(batch_size in (1, 2, 4, 8, 16), "batch limit must divide the 16-frame window")
    require(batch_size == 16 or (batched and cuda_gcm), "batch limit requires GPU_GCM=batch")
    large = size != 4096
    require(not large or (args.build / "large.enabled").is_file(), "use LARGE_SEGMENTS=1")
    require(len(data) % size == 0 and 4096 <= size <= 1048576, "invalid segment layout")
    count = len(data) // size
    port = args.port
    gap = args.mode == "gap"
    clock = time.monotonic

    def fixture(directory, build, segments, chunk):
        """Keep each mission segment in exactly one protected data record."""
        for i in range(count):
            (segments / f"segment-{i:06}.ts").write_bytes(data[i*size:(i+1)*size])
        prepare(directory, build, segments, size, large_mission=large)

    edges.prepare = fixture
    lab = edges.Lab(root / "native", args.build / "native", port, 180)
    lab.output.mkdir(exist_ok=True)
    expected = [p.read_bytes() for p in sorted(lab.inputs.glob("*.adu"))]
    require(len(expected) == count + 1, "wrong input count")
    totals = [0.] * 6
    bases = {}
    started = False

    def wait(test, seconds=180):
        """Watch all running processes while polling an observable milestone."""
        until = clock() + seconds
        while True:
            for n, proc in lab.nodes.items():
                require(proc.poll() is None, f"node {n} exited {proc.returncode}")
            if test():
                return clock()
            if clock() >= until:
                raise TimeoutError(f"milestone timeout at {test.__code__.co_firstlineno}")
            time.sleep(0.005)

    def folder(n):
        """Return the runtime reused across process restarts."""
        return lab.runtime / f"node{n}"

    def database(n):
        """Open the node store read-only without creating missing databases."""
        path = folder(n) / ("store.db" if rust else "bplib-storage.db")
        return closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True))

    def held(n):
        """Return durable pending identities, including the Rust sink archive if queried."""
        if not rust:
            return lab.held(n)
        with database(n) as db:
            return {x[0] for x in db.execute("select id from records where frame is not null")}

    def drained():
        """The Rust destination archives records and never forwards them."""
        return all(not held(n) for n in range(1, 5 if rust else 6))

    offsets = {n: [] for n in range(1, 6)}

    def start(n):
        """Launch a single node with the same directory and key scope after restart."""
        log = lab.run / f"node{n}.log"
        if rust:
            def addr(i):
                """Address a single loopback contact."""
                return f"127.0.0.1:{port+i}"
            base = args.build / args.arm
            if n in (1, 5):
                cmd = [base / "full_endpoint", "source" if n == 1 else "sink",
                       addr(2 if n == 1 else 5), str(count+1)]
            else:
                cmd = [base / "custody_node", "run", "store.db", addr(n), addr(n+1)]
            env = os.environ.copy()
            if large and n in (1, 5):
                env["BPNODE_SEGMENT_BYTES"] = str(size)
            if pipeline:
                env["BPNODE_STCP_PIPELINE"] = "1"
            if window and (pipeline or n in (4, 5)):
                env["BPNODE_STCP_WINDOW"] = "16"
            if cuda_gcm and n in (1, 5):
                env["BPNODE_CUDA_GCM"] = "1"
                if batched:
                    if dual:
                        env["BPNODE_GCM_STREAMS"] = "2"
                    env["BPNODE_GCM_BATCH"] = "1"
                    env["BPNODE_GCM_BATCH_SIZE"] = str(batch_size)
            with log.open("ab") as stream:
                offsets[n].append(stream.tell())
                lab.nodes[n] = subprocess.Popen(cmd, cwd=folder(n), env=env, stdout=stream,
                                                stderr=subprocess.STDOUT)
            marker = folder(n) / ("ready" if n in (1, 5) else "store.db")
            wait(marker.exists, 15)
            time.sleep(.06)
        else:
            lab.start(n)
            offset = lab.nodes[n].log_offset
            wait(lambda: b"WSL retransmit_ms=1000" in log.read_bytes()[offset:], 15)
        if started:
            bases[n] = 0.

    def stop(n):
        """Include all generations of a node in CPU cost through EOF."""
        if started:
            totals[n] += cpu_seconds(lab.nodes[n]) - bases[n]
        lab.stop(n)

    def received(i):
        """Detect atomic segment publication by the authenticated receiver."""
        return (lab.output / f"ground-{i:06}.ts").is_file()

    try:
        if gap:
            (lab.inputs / "stream").touch()
            for path in sorted(lab.inputs.glob("*.adu"))[1:]:
                path.rename(path.with_suffix(".hold"))
        for n in range(5, 0, -1):
            start(n)
        if not rust:
            wait(lambda: all(any(f"contact={k} started" in (lab.run / f"node{n}.log").read_text(
                errors="replace") for k in (0, 1)) for n in range(1, 6)), 30)
        time.sleep(1)
        sample_sink = os.environ.get("DTN_SINK_CPU") == "1"
        baseline = sink_cpu(lab.nodes[5]) if sample_sink and rust else {}
        bases = {n: cpu_seconds(proc) for n, proc in lab.nodes.items()}
        started = True
        begin = clock()
        lab.gate.touch()
        first = wait(lambda: received(0))
        offline = survived = 0
        restore = None
        if gap:
            stop(4)
            down = clock()
            for path in sorted(lab.inputs.glob("*.hold")):
                path.rename(path.with_suffix(".adu"))
            (lab.inputs / "eof").touch()
            wait(lambda: len(held(3)) >= 4, 30)
            stop(3)
            ids = held(3)
            require(ids and not received(1), "missing offline custody")
            start(3)
            require(ids <= held(3), "durable IDs lost at relay restart")
            survived = len(ids)
            time.sleep(max(0, down + 10 - clock()))
            require(not received(1), "traffic crossed stopped relay")
            restore = clock()
            offline = restore - down
            start(4)
        end = wait((lab.output / "complete").exists)
        for n, proc in lab.nodes.items():
            totals[n] += cpu_seconds(proc) - bases[n]
        started = False
        workers = sink_cpu(lab.nodes[5]) if baseline else {}
        quiet = None
        deadline = clock() + 90
        while clock() < deadline:
            require(all(p.poll() is None for p in lab.nodes.values()), "node exited during drain")
            if not drained():
                quiet = None
            elif quiet is None:
                quiet = clock()
            elif clock() - quiet >= 6:
                break
            time.sleep(.1)
        else:
            raise TimeoutError("custody did not stay empty for six seconds")
        verify(lab.runtime, 0)
        require(len(list(lab.output.glob("ground-*.ts"))) == count, "wrong output count")
        require([p.read_bytes() for p in sorted(lab.receipts.glob("*.adu"))] == expected[:-1],
                "authenticated receipts differ")
        if rust:
            require(len(held(5)) == count + 1, "sink archive count")
            require((lab.output / "complete").read_bytes() == expected[-1], "invalid EOF")
        for n in list(lab.nodes):
            stop(n)
        require(drained(), "custody returned after shutdown")
        for n in range(1, 6):
            with database(n) as db:
                require(db.execute("pragma quick_check").fetchall() == [("ok",)], "SQLite check")
            if 1 < n < 5:
                require(not (folder(n) / "video.key").exists(), "key on relay")
        elapsed = end - begin
        row = dict(trial=args.trial, arm=args.arm, mode=args.mode, segments=count,
                   sha256=hashlib.sha256(data).hexdigest(), seconds=elapsed,
                   kib_s=len(data)/1024/elapsed, first_ms=1000*(first-begin), drain_s=quiet-begin,
                   offline_s=offline, survived=survived, recovery_s=end-restore if gap else "",
                   cpu_pct=100*sum(totals)/elapsed, cpu_s_mib=sum(totals)*1048576/len(data),
                   **{f"cpu{n}_s": totals[n] for n in range(1, 6)})
        row.update(segment_bytes=size, batch_size=batch_size if batched and cuda_gcm else 0)
        row.update(evidence(root, args.arm, count, cuda_gcm, batched, gap, window, batch_size, size, dual))
        if stream_profile and not dual:
            row.update(streams=int(single), splits_tx=0, splits_rx=0)
        if pipeline_profile:
            if rust:
                for n in range(1, 6):
                    log = (lab.run / f"node{n}.log").read_bytes()
                    generations = 2 if gap and n in (3, 4) else 1
                    check_pipeline(log, offsets[n], generations, pipeline, n)
            row.update(pipeline_hops=(4 if pipeline else 1) if rust else 0)
        if sample_sink:
            for k in ("sink_main_s", "sink_open_s", "sink_admit_s", "sink_sync_s"):
                row[k] = workers[k] - baseline[k] if rust else ""
            # Distinguish absent stagers from active ones below tick resolution.
            row["sink_stage_s"] = (workers["sink_stage_s"] - baseline.get("sink_stage_s", 0)
                                   if "sink_stage_s" in workers else "")
            row["sync_backoff"] = ""
            if "sink_stage_s" in workers:
                log = (lab.run / "node5.log").read_bytes()
                limits = re.findall(rb"^SINK_SYNC_LIMIT=(\d+)$", log, re.MULTILINE)
                require(limits in ([], [b"8"], [b"8", b"4"]), "unexpected sync limits")
                row["sync_backoff"] = len(limits)
        return {k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()}
    finally:
        for n in list(lab.nodes):
            lab.stop(n)


def main():
    """Keep the test data and key-bearing run tree outside the published CSV."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("arm", choices=("c", "cpu", "gpu"))
    parser.add_argument("mode", choices=("live", "gap"))
    parser.add_argument("csv", type=Path)
    parser.add_argument("--segments", type=int, default=1024)
    parser.add_argument("--trial", type=int, default=1)
    parser.add_argument("--port", type=int, default=28500)
    parser.add_argument("--final-hop-only", action="store_true",
                        help="control with only the last hop windowed and per-record publication")
    parser.add_argument("--single-stream", action="store_true",
                        help="keep batching but disable the second CUDA stream")
    parser.add_argument("--scalar-control", action="store_true",
                        help="retain the same STCP window but run one CUDA launch per target")
    parser.add_argument("--segment-kib", choices=(4, 16, 64, 256, 1024), type=int, default=4)
    parser.add_argument("--batch-size", choices=(1, 2, 4, 8, 16), type=int, default=16)
    args = parser.parse_args()
    args.build = args.build.resolve()
    require(8 <= args.segments <= 100000 and 1024 <= args.port <= 65530, "invalid trial limits")
    require(__debug__, "enable Python assertions")
    require(not any(k.startswith("BPNODE_") for k in os.environ), "use a clean benchmark shell")
    os.umask(0o077)
    size = args.segment_kib*1024
    require(size == 4096 or size*args.segments <= 128*1024**2, "large trial exceeds storage budget")
    if size == 4096:
        data = b"".join(hashlib.shake_256(str(i).encode()).digest(size) for i in range(args.segments))
    else:
        data = hashlib.shake_256(b"five-node-large-v1").digest(size*args.segments)
    root = Path(tempfile.mkdtemp(prefix="run-", dir=args.build))
    print(root, flush=True)
    row = trial(args, root, data)
    with args.csv.open("a", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=row, lineterminator="\n")
        if output.tell() == 0:
            writer.writeheader()
        writer.writerow(row)
    print(row, flush=True)


if __name__ == "__main__":
    main()
