"""One-hop Linux LTP file rates through verified source custody drain."""
import argparse
from collections import Counter
import csv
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


def plan(focus=False):
    """Alternate senders and rotate the receiving configuration each round."""
    if focus:
        yield from [("C", "rust")]*15
        return
    for index in range(3):
        for pos in range(3):
            receiver = RECEIVERS[(index + pos) % 3]
            for sender in SOURCES[::(-1 if (index + pos) % 2 else 1)]:
                yield receiver, sender


def start(build, runtime, node, kind, port, hop):
    """Launch just the two endpoints, metering only the source process."""
    directory = runtime / f"node{node}"
    source = node == 1
    cmd, env = node_command(runtime, node, port)
    env = {k: v for k, v in env.items() if not k.startswith(("RUST_BPNODE_", "BPNODE_", "TEST_MIXED_"))}
    if source:
        env.update(LD_PRELOAD=str(build / "meter.so"), METER_PORT=str(port+2))
    if kind == "C":
        env.update(BPNODE_DEMO_NODE=str(node), BPNODE_DEMO_PORT_BASE=str(port),
                   BPNODE_DEMO_LTP="1", BPNODE_LTP_MAX_SEGMENT_BYTES="1024")
        if source:
            env["BPNODE_DEMO_FEED_GATE"] = "1"
        prefix = "BPNODE_DEMO_LTP_"
    else:
        host = "rust-wide" if kind == RECEIVERS[2] else "rust-host"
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
    with (directory / "log").open("wb") as log:
        return subprocess.Popen(["stdbuf", "-oL", "-eL", *cmd], cwd=directory, env=env,
                                stdout=log, stderr=subprocess.STDOUT)


def phases(rows, begin, syncs=None):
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
    if not len(first) == len(checkpoint) == len(ack) == COUNT+1:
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


def measurement(raw, port, begin, end, blocked, receiver, sender, syncs=None):
    """Account for actual UDP payloads between release and first observed drain."""
    rows = sorted(r for r in struct.iter_unpack("=QQQQ", raw) if begin <= r[0] <= end)
    types = Counter(r[2] for r in rows)
    require(set(types) <= {0, 1, 3, 8, 9}, "unexpected LTP control")
    require(types[3] >= COUNT+1 and types[9] >= COUNT+1 and types[8], "missing LTP traffic")
    require(all(dest == port+2 for _, _, kind, dest in rows if kind != 8), "wrong data path")
    checkpoints = [stamp for stamp, _, kind, _ in rows if kind == 3]
    gaps = [(b-a)/1e6 for a, b in zip(checkpoints, checkpoints[1:])]
    last = max(stamp for stamp, _, kind, _ in rows if kind in (0, 1, 3))
    data_time, total = (last-begin)/1e9, (end-begin)/1e9
    size = sum(length for _, length, _, _ in rows)
    times = dict.fromkeys(PHASES + TAIL, "")
    if syncs is not None:
        times.update(dict.fromkeys(SYNCS, ""))
    times.update(phases(rows, begin, syncs))
    return dict(receiver=receiver, sender=sender, file_bytes=PAYLOAD, record_bytes=CHUNK,
                ltp_segment_max=1024, custody_ms=1000, udp_datagrams=len(rows), udp_payload_bytes=size,
                data_checkpoints=types[3], report_acks=types[9], reports=types[8],
                median_checkpoint_gap_ms=median(gaps), gaps_over_950ms=sum(g > 950 for g in gaps),
                receiver_would_block=blocked, release_to_last_data_s=data_time,
                release_to_custody_drain_s=total, file_to_last_data_Mbps=8e-6*PAYLOAD/data_time,
                file_through_drain_Mbps=8e-6*PAYLOAD/total, udp_payload_through_drain_Mbps=8e-6*size/total,
                ipv4_estimate_through_drain_Mbps=8e-6*(size+28*len(rows))/total, **times)


def trial(build, root, receiver, sender, port):
    """Run a single 512 KiB transfer with fresh encrypted, authenticated state."""
    sys.path.insert(0, str(build / "rust/examples"))
    from check_cfs_epp import drained
    runtime, files = root / "runtime", root / "files"
    files.mkdir()
    rng = random.Random(3245)
    for i in range(COUNT):
        (files / f"segment-{i:06d}.ts").write_bytes(rng.randbytes(CHUNK))
    prepare(runtime, build / "native", files, CHUNK)
    src, sink = runtime / "node1", runtime / "node5"
    gate = src / "input/release"
    gate.unlink()
    hop = root / "hop"
    hop.write_bytes(os.urandom(64))
    children = []

    def wait(condition, timeout=15, interval=.005):
        """Bound each phase and catch early endpoint exits."""
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            for proc in children:
                require(proc.poll() is None, f"node exited with status {proc.returncode}")
            if condition():
                return
            time.sleep(interval)
        raise TimeoutError(f"{sender} to {receiver} timed out")

    def clear():
        """Check signed custody release after submission of all records including EOF."""
        if sender == "rust":
            return drained(src / "rust-bpnode.db", COUNT+1)
        log = (src / "log").read_bytes()
        return (b"DEMO source queued 129 records" in log and b"DEMO LTP verified CCS" in log
                and custody_count(runtime, 1) == 0)

    try:
        for node, kind in ((5, receiver), (1, "C" if sender == "c" else "Rust CPU")):
            children.append(start(build, runtime, node, kind, port, hop))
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
        time.sleep(.2)
        begin = time.monotonic_ns()
        gate.touch()
        trace = src / "tx.bin"
        # Five data segments per record plus EOF. Avoid querying the store during startup.
        wait(lambda: trace.stat().st_size >= (COUNT*5+1)*32, 90)
        wait(clear, 30, .001)
        end = time.monotonic_ns()
        if receiver == "C":
            wait(lambda: (sink / "output/complete").exists() and custody_count(runtime, 5) == 0)
            verify(runtime, 0)
            require(b"DEMO LTP signed CCS" in (sink / "log").read_bytes(), "unsigned response")
        else:
            wait(lambda: (sink / f"record-{COUNT}.adu").exists()
                 and drained(sink / "rust-bpnode-in.db", COUNT+1))
            for i in range(COUNT+1):
                require((sink / f"record-{i}.adu").read_bytes() ==
                        (src / f"input/{i:08d}.adu").read_bytes(), "mismatched record")
        time.sleep(.1)
        require(clear() and not (sink / "file-delivery-error").exists(), "unstable drain")
        require(all(p.poll() is None for p in children), "premature shutdown")
        blocked = (sink / "log").read_bytes().count(b"operation would block")
        sync_file = src / "sync.bin"
        return measurement(trace.read_bytes(), port, begin, end, blocked, receiver, sender,
                           sync_file.read_bytes() if sync_file.exists() else None)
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


def run(build, port, previous=None, focus=False):
    """Run one build or interleave two release trees, switching first build by round."""
    output = "rust-c.csv" if focus else "ltp.csv"
    builds = (previous.resolve(), build) if previous else (build,)
    require(1024 <= port <= 65535 - 20*18*len(builds), "invalid port range")
    require(all(not (d / output).exists() for d in builds), "select fresh builds")
    if previous:
        for name in ("rust.commit", "rust-host", "rust-wide"):
            require((builds[0] / name).read_bytes() != (build / name).read_bytes(),
                    "identical Rust controls")
    for index, _ in enumerate(plan(focus)):
        reverse = index % 2 if focus else index // 6 == 1
        for directory in (builds[::-1] if reverse else builds):
            lib = directory / "src/BSL/build/default/src"
            paths = os.pathsep.join([str(lib), os.environ.get("LD_LIBRARY_PATH", "")]).rstrip(os.pathsep)
            subprocess.run(["unshare", "--user", "--map-current-user", "--ipc", "--", sys.executable,
                            str(Path(__file__).resolve()), "--build", str(directory), "--index", str(index),
                            "--port", str(port)] + (["--rust-to-c"] if focus else []),
                            check=True, env=dict(os.environ, LD_LIBRARY_PATH=paths))
            port += 20
    return build / output


def report(path, focus=False):
    """Validate counters and rates before printing the matched medians."""
    from math import isclose
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(Counter((r["receiver"], r["sender"]) for r in rows) == Counter(plan(focus)), "bad trial set")
    for r in rows:
        require([int(r[k]) for k in ("file_bytes", "record_bytes", "ltp_segment_max", "custody_ms")]
                == [PAYLOAD, CHUNK, 1024, 1000], "unexpected workload")
        seconds = float(r["release_to_custody_drain_s"])
        data = float(r["release_to_last_data_s"])
        size, packets = int(r["udp_payload_bytes"]), int(r["udp_datagrams"])
        checks, acks, replies = [int(r[k]) for k in ("data_checkpoints", "report_acks", "reports")]
        require(0 < data <= seconds < 121 and checks >= acks >= COUNT+1 and replies > 0 and
                size > PAYLOAD and packets >= COUNT*4 + checks + acks + replies, "bad counters")
        require(0 <= int(r["gaps_over_950ms"]) < checks and int(r["receiver_would_block"]) >= 0
                and 0 <= float(r["median_checkpoint_gap_ms"]) <= data*1000, "bad gap evidence")
        if any(k in r for k in PHASES):
            require(all(r.get(k) is not None for k in PHASES), "missing phase column")
            if any(r[k] for k in PHASES):
                require(checks == acks == COUNT+1 and all(r[k] for k in PHASES)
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
                require(0 <= used <= min(COUNT, calls) and bool(used) == bool(calls)
                        and 0 <= longest <= min(total, float(r["ack_next_max_ms"]))
                        and total <= data*1000 and (used or total == 0), "bad sync timing")
        for key, n, elapsed in (("file_to_last_data_Mbps", PAYLOAD, data),
                                ("file_through_drain_Mbps", PAYLOAD, seconds),
                                ("udp_payload_through_drain_Mbps", size, seconds),
                                ("ipv4_estimate_through_drain_Mbps", size+28*packets, seconds)):
            require(isclose(float(r[key]), 8e-6*n/elapsed), "bad rate " + key)
    print("| Receiver | Sender | UDP Mbit/s | File Mbit/s | File range | Last data s | Drain s | "
          "Checkpoint gap ms | Extra checkpoints |")
    print("| --- | --- |" + " ---: |"*7)
    for peer in (RECEIVERS[:1] if focus else RECEIVERS):
        for sender in (SOURCES[1:] if focus else SOURCES):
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
        for sender in (SOURCES[1:] if focus else SOURCES):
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
            for sender in (SOURCES[1:] if focus else SOURCES):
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


def main():
    """Execute the matrix or an isolated child trial, or report an existing CSV."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", type=Path)
    group.add_argument("--csv", type=Path)
    parser.add_argument("--previous", type=Path, help="prior build to interleave or prior CSV to compare")
    parser.add_argument("--port", type=int, default=21400)
    parser.add_argument("--rust-to-c", action="store_true", help="15 Rust source trials to C per build")
    parser.add_argument("--index", type=int, choices=range(18), help=argparse.SUPPRESS)
    args = parser.parse_args()
    focus = args.rust_to_c
    output = "rust-c.csv" if focus else "ltp.csv"
    if args.index is not None and args.index >= len(list(plan(focus))):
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
