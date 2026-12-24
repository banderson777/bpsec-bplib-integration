"""Isolate native LTP and BP security costs with a common BP codec and store."""
import argparse
import csv
from itertools import product
import os
from pathlib import Path
import random
from statistics import median
import subprocess
import tempfile
import time

COUNT = 1024
SIZE = COUNT * 4096
MEDIA = ("none", "memory", "xfs")
KEYS = "begin end cpu_ns bcb_ns ccs_ns store_ns storage_bytes udp_bytes packets".split()


def plan():
    """Shuffle cells reproducibly and alternate which implementation runs first."""
    for cycle in range(1, 4):
        cases = list(product(MEDIA, (0, 1), (0, 1)))
        random.Random(20261224+cycle).shuffle(cases)
        for n, (medium, encrypted, custody) in enumerate(cases):
            for lang in (("C", "Rust") if (cycle+n) % 2 else ("Rust", "C")):
                yield cycle, lang, medium, encrypted, custody


def require(ok, message):
    """Never publish a failed or incomplete cell."""
    if not ok:
        raise ValueError(message)


def pss(proc):
    """Read proportional memory in KiB, allowing a just-exited child."""
    try:
        lines = Path(f"/proc/{proc.pid}/smaps_rollup").read_text().splitlines()
        return next((int(s.split()[1]) for s in lines if s.startswith("Pss:")), 0)
    except (FileNotFoundError, ProcessLookupError):
        return 0


def result(path):
    """Read the endpoint summary and per-record send or admission times."""
    ready, totals, *records = path.read_text().splitlines()
    require(ready == "READY" and len(records) == COUNT, "incomplete run")
    return dict(zip(KEYS, map(int, totals.split()), strict=True)), list(map(int, records))


def measure(worker, directory, case, port, *, pages=None):
    """Run a pair of independent processes and retain no keys, stores or payloads."""
    cycle, lang, medium, encrypted, custody = case
    row = dict(cycle=cycle, stack=lang, medium=medium, encrypted=encrypted,
               custody=custody, payload=SIZE, timer_ms=1000, load1=os.getloadavg()[0])
    for key, size in (("aes", 32), ("mac", 64)):
        (directory/key).write_bytes(os.urandom(size))
    (directory/"payload").write_bytes(random.Random(3245).randbytes(SIZE))
    epoch = str(time.time_ns()//1_000_000-946684800000)
    processes = {}
    deadline = time.monotonic()+100
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("RUST_BPNODE_", "BPNODE_", "METER_"))}
    if pages is not None:
        require(medium == "xfs" and pages in (1024, 2048, 4096), "page profile")
        env["RUST_BPNODE_DB_CREATE_PAGE_BYTES"] = str(pages)
        row["page_bytes"] = pages
    try:
        for role in ("rx", "tx"):
            args = [worker, lang, role, str(encrypted), str(custody), medium,
                    str(port), str(COUNT), epoch]
            with (directory/role).open("wb") as stream:
                proc = subprocess.Popen(args, cwd=directory, env=env, stdin=subprocess.PIPE,
                                        stdout=stream)
            processes[role] = proc
            while (directory/role).stat().st_size < 6:
                require(proc.poll() is None and time.monotonic() < deadline, "startup failure")
                time.sleep(.002)
        for role, proc in processes.items():
            row[role+"_idle_kib"] = row[role+"_peak_kib"] = pss(proc)
        for proc in processes.values():
            proc.stdin.write(b"GO\n")
            proc.stdin.close()
        samples = 0
        while any(p.poll() is None for p in processes.values()):
            require(time.monotonic() < deadline, "transfer timeout")
            for role, proc in processes.items():
                require(proc.poll() in (None, 0), f"{role} failed")
                row[role+"_peak_kib"] = max(row[role+"_peak_kib"], pss(proc))
            samples += 1
            time.sleep(.01)
        require(all(proc.returncode == 0 for proc in processes.values()), "final check failed")
        row["samples"] = samples
    finally:
        for proc in processes.values():
            if proc.poll() is None:
                proc.kill()
            proc.wait()
    if pages is not None:
        for name in ("source.db", "sink.db"):
            with (directory/name).open("rb") as db:
                header = db.read(20)
            require(header[:16] == b"SQLite format 3\0" and
                    int.from_bytes(header[16:18], "big") == pages and
                    header[18:20] == b"\x02\x02", "unexpected component database")
    tx, sent = result(directory/"tx")
    rx, accepted = result(directory/"rx")
    latencies = sorted(b-a for a, b in zip(sent, accepted, strict=True))
    require(latencies[0] > 0 and sent == sorted(sent) and accepted == sorted(accepted),
            "invalid record timing")
    row.update(elapsed_ns=max(tx["end"], rx["end"])-tx["begin"],
               p50_ns=median(latencies), p95_ns=latencies[(95*COUNT-1)//100])
    for name, totals in (("tx", tx), ("rx", rx)):
        row.update({name+"_"+k: v for k, v in totals.items() if k not in ("begin", "end")})
    validate(row)
    return row


def validate(row):
    """Check timing and both directions of the 1024-byte LTP segment exchange."""
    for field in ("samples", "elapsed_ns", "p50_ns"):
        require(float(row[field]) > 0, field)
    require(float(row["p50_ns"]) <= float(row["p95_ns"]) <= int(row["elapsed_ns"]), "latency")
    require(int(row["payload"]) == SIZE and int(row["timer_ms"]) == 1000, "workload")
    custody = int(row["custody"])
    for side, minimum in (("tx", 6+custody), ("rx", 1+2*custody)):
        require(int(row[side+"_packets"]) >= COUNT*minimum, "missing datagrams")
        require(int(row[side+"_peak_kib"]) >= int(row[side+"_idle_kib"]) > 0, "PSS")
        require(int(row[side+"_cpu_ns"]) > 0 and int(row[side+"_udp_bytes"]) > 0, "counters")
        require((int(row[side+"_ccs_ns"]) > 0) == bool(custody), "custody path")
        if row["medium"] == "xfs":
            require(int(row[side+"_storage_bytes"]) > 0, "missing storage writes")
    require(int(row["tx_udp_bytes"]) > SIZE, "missing transfer")


def main():
    """Collect fresh trials on a local XFS build volume."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    args = parser.parse_args()
    build = args.build.resolve(strict=True)
    require(subprocess.check_output(["stat", "-f", "-c", "%T", build], text=True).strip() == "xfs",
            "use an XFS build root")
    with (build/"isolation.csv").open("x", newline="") as stream:
        for index, case in enumerate(plan()):
            with tempfile.TemporaryDirectory(dir=build) as tmp:
                row = measure(build/"ltp-cost", Path(tmp), case, 26000+4*index)
            if not index:
                writer = csv.DictWriter(stream, fieldnames=row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            stream.flush()
            print(index+1, *case, round(SIZE*8000/row["elapsed_ns"], 3), flush=True)


if __name__ == "__main__":
    main()
