"""Run the C and Rust five-node STCP executables serially on the same host."""
import argparse
import csv
import re
import statistics
import subprocess
import sys


def rate(binary, count, size):
    """Return the delivered rate reported by a successful benchmark."""
    output = subprocess.check_output([binary, str(count), str(size)],
                                     stderr=subprocess.STDOUT, text=True, timeout=180)
    match = re.search(r'([0-9.]+) MiB/s', output)
    if not match:
        raise ValueError(output)
    return float(match.group(1))


def main():
    """Warm up both binaries, alternate trial order and report sample ranges."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('c_binary')
    parser.add_argument('rust_binary')
    args = parser.parse_args()
    binaries = [('C', args.c_binary), ('Rust', args.rust_binary)]
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(['frame_bytes', 'frames', 'trial', 'implementation', 'MiB_per_s'])
    for size, count in [(1024, 100000), (8192, 50000), (65536, 10000)]:
        samples = {'C': [], 'Rust': []}
        for _, binary in binaries:
            rate(binary, 1000, size)
        for trial in range(1, 7):
            for name, binary in binaries if trial % 2 else reversed(binaries):
                speed = rate(binary, count, size)
                writer.writerow([size, count, trial, name, speed])
                sys.stdout.flush()
                samples[name].append(speed)
        for name, values in samples.items():
            print(size, name, statistics.median(values), min(values), max(values), file=sys.stderr)


if __name__ == '__main__':
    main()
