"""Repeat the encrypted application comparison with 32 MiB of useful data."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median
import subprocess
import sys

from report_segment_sweep import check_row, require

ARMS = (("c", 0), ("cpu", 0), ("gpu", 1), ("gpu", 4), ("gpu", 16))
SIZES = (16, 64, 256, 1024)


def plan():
    """Balance all five positions in each cell and alternate the payload order."""
    for index, segment in enumerate(SIZES):
        for trial in range(1, 6):
            for contact, mode in enumerate(("live", "gap")):
                payloads = (2, 4) if (index + trial + contact) % 2 else (4, 2)
                for payload in payloads:
                    offset = (index + 2*(trial-1) + contact + payload//2) % len(ARMS)
                    for arm, cap in ARMS[offset:] + ARMS[:offset]:
                        yield segment, payload, trial, mode, arm, cap


def read(path, *, partial=False):
    """Check exact trial order, matching wire inputs, audit counts and clock arithmetic."""
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    expected = list(plan())
    require(len(rows) == len(expected) or (partial and len(rows) < len(expected)), "wrong trial count")
    hashes = {}
    for row, spec in zip(rows, expected):
        segment, payload, trial, mode, arm, cap = spec
        require(None not in row and None not in row.values(), "malformed CSV")
        require((int(row["segment_bytes"]), int(row["payload_mib"]), int(row["trial"]),
                 row["mode"], row["arm"], int(row["batch_size"])) ==
                (segment*1024, payload, trial, mode, arm, cap), f"unexpected trial at {spec}")
        require(int(row["bundles"]) == 32//payload and "pipeline_hops" in row, "wrong profile")
        require(all(float(row[k]) > 0 for k in ("app_tx_ms", "app_rx_ms", "app_tx_cpu_ms", "app_rx_cpu_ms")),
                "missing application clock")
        require(int(row["audited"]) == (int(row["segments"])+1 if arm != "c" else 0), "audit count")
        digest = row["sha256"]
        require(len(bytes.fromhex(digest)) == 32 and
                hashes.setdefault((segment, payload), digest) == digest, "different mission input")
        check_row(row, True, app_mib=32, bundles=32//payload)
    return rows


def run(build, rust, port, resume):
    """Use the same pipeline release binaries throughout, auditing before temporary cleanup."""
    require(all((build / marker).is_file() for marker in
                ("large.enabled", "gpu/gcm.enabled", "gpu/batch.enabled", "gpu/streams.enabled",
                 "gpu/pipeline.enabled")), "expected a large pipeline build")
    path = build / "application.csv"
    require(resume or not path.exists(), "select an unused build or --resume")
    skip = len(read(path, partial=True)) if path.exists() else 0
    steps = list(plan())
    require(1024 <= port and port + len(steps)*10 <= 65530, "invalid port range")
    for index, (segment, payload, trial, mode, arm, cap) in enumerate(steps, 1):
        if index <= skip:
            continue
        print(index, segment, payload, trial, mode, arm, cap, flush=True)
        # The cFS PSP retains SysV state across node restarts. Scope that
        # state to one entire trial, including its in-place restarts.
        cmd = ["unshare", "--user", "--map-current-user", "--ipc", "--",
               sys.executable, Path(__file__).with_name("secure_x25.py"), build, build / "apps",
               arm, mode, path, "--segment-kib", str(segment), "--payload-mib", str(payload),
               "--total-mib", "32", "--trial", str(trial), "--port", str(port + 10*index),
               "--audit-temporary", rust]
        if cap:
            cmd.extend(["--batch-size", str(cap)])
        subprocess.run(cmd, check=True)
    return path


def combined_cpu(row):
    """Count the five mission processes and both warmed codec processes in seconds."""
    return (sum(float(row[f"cpu{i}_s"]) for i in range(1, 6)) +
            (float(row["app_tx_cpu_ms"]) + float(row["app_rx_cpu_ms"])) / 1000)


def codec_ms(row):
    """Sum the measured application stages including the codec loopback interface."""
    return float(row["app_tx_ms"]) + float(row["app_rx_ms"])


def report(rows):
    """Print paired comparisons and the full set of independent metric medians."""
    groups = defaultdict(list)
    for row in rows:
        groups[int(row["segment_bytes"])//1024, int(row["payload_mib"]), row["mode"],
               row["arm"], int(row["batch_size"])].append(row)

    def mid(runs, key):
        """Median of a numeric field in one cell."""
        return median(float(r[key]) for r in runs)

    def rate(runs):
        """Useful application MiB per second."""
        return mid(runs, "serial_kib_s") / 1024

    for mode in ("live", "gap"):
        print("### " + ("Continuous contact" if mode == "live" else "Interrupted contact"))
        print()
        print("| Bundle MiB | Segment KiB | C | Rust CPU | GPU 1 | GPU 4 | GPU 16 | Best cap | "
              "vs CPU | Wins | Codec saving ms | Mission cost ms | Net saving ms |")
        print("|" + " ---: |"*13)
        for payload in (2, 4):
            for segment in SIZES:
                runs = [groups[segment, payload, mode, arm, cap] for arm, cap in ARMS]
                cpu = runs[1]
                gpu = max(runs[2:], key=rate)
                cap = gpu[0]["batch_size"]
                savings = [codec_ms(x) - codec_ms(y) for x, y in zip(cpu, gpu)]
                costs = [1000*(float(y["seconds"]) - float(x["seconds"])) for x, y in zip(cpu, gpu)]
                net = [a - b for a, b in zip(savings, costs)]
                rates = " | ".join(f"{rate(v):.3f}" for v in runs)
                print(f"| {payload} | {segment} | {rates} | {cap} | {100*(rate(gpu)/rate(cpu)-1):+.1f}% | "
                      f"{sum(t > 0 for t in net)}/5 | {median(savings):.1f} | "
                      f"{median(costs):+.1f} | {median(net):+.1f} |")
        print()
    print("### GPU wins with a fixed batch cap")
    print()
    print("| Segment KiB | Cap | Live application | Live mission | Gap application | Gap recovery |")
    print("|" + " ---: |"*6)
    for segment in SIZES:
        for _, cap in ARMS[2:]:
            results = []
            for mode in ("live", "gap"):
                keys = ("serial_s", "seconds" if mode == "live" else "recovery_s")
                pairs = [pair for payload in (2, 4)
                         for pair in zip(groups[segment, payload, mode, "cpu", 0],
                                         groups[segment, payload, mode, "gpu", cap])]
                for key in keys:
                    wins = sum(float(cpu[key]) > float(gpu[key]) for cpu, gpu in pairs)
                    results.append(f"{wins}/{len(pairs)}")
            print(f"| {segment} | {cap} | " + " | ".join(results) + " |")
    print()
    print("### All configurations")
    print()
    print("| MiB | KiB | Mode | Build | App MiB/s | Range | Wins | Encode ms | Check ms | Mission MiB/s | "
          "First ms | EOF s | Recovery s | CPU % | CPU s/MiB |")
    print("| ---: | ---: | --- | --- |" + " ---: |"*11)
    for payload in (2, 4):
        for segment in SIZES:
            for mode in ("live", "gap"):
                cpu = groups[segment, payload, mode, "cpu", 0]
                for arm, cap in ARMS:
                    runs = groups[segment, payload, mode, arm, cap]
                    label = {"c": "C", "cpu": "CPU", "gpu": f"GPU {cap}"}[arm]
                    rates = [float(r["serial_kib_s"])/1024 for r in runs]
                    wins = sum(float(a["serial_kib_s"]) > float(b["serial_kib_s"])
                               for a, b in zip(runs, cpu))
                    recovery = f"{mid(runs, 'recovery_s'):.3f}" if mode == "gap" else "-"
                    usage = median(100*combined_cpu(r)/float(r["serial_s"]) for r in runs)
                    cost = median(combined_cpu(r)/32 for r in runs)
                    print(f"| {payload} | {segment} | {mode} | {label} | {rate(runs):.3f} | "
                          f"{min(rates):.3f}–{max(rates):.3f} | {wins if arm != 'cpu' else '-'} | "
                          f"{mid(runs, 'app_tx_ms'):.1f} | {mid(runs, 'app_rx_ms'):.1f} | "
                          f"{mid(runs, 'kib_s')/1024:.3f} | {mid(runs, 'first_ms'):.1f} | "
                          f"{mid(runs, 'seconds'):.3f} | {recovery} | {usage:.1f} | {cost:.4f} |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--build", type=Path)
    source.add_argument("--csv", type=Path)
    parser.add_argument("--rust", type=Path)
    parser.add_argument("--port", type=int, default=23000)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.build:
        require(args.rust and (args.rust / "examples/combined_reference_peer.py").is_file(),
                "supply the trusted Rust checkout with --rust")
        args.csv = run(args.build.resolve(), args.rust.resolve(), args.port, args.resume)
    report(read(args.csv))
