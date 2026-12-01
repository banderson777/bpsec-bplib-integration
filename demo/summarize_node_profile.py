"""Summarize inclusive wall-clock call durations by node and processing stage."""
import argparse
import csv
import math
import re
import sys
from collections import defaultdict
from pathlib import Path


def summarize(logs, output):
    """Write call counts and nearest-rank latency percentiles from native node logs."""
    groups = defaultdict(list)
    for path in logs:
        with path.open(errors='replace') as stream:
            for line in stream:
                sample = re.search(r'BP_TIME (\d+) (\w+) (\d+) (\d+)$', line)
                if sample:
                    node, stage, duration, _start = sample.groups()
                    groups[int(node), stage].append(int(duration))
    if not groups:
        raise ValueError('no BP_TIME samples found')
    writer = csv.writer(output)
    writer.writerow(['node', 'stage', 'calls', 'total_ms', 'p50_ms', 'p95_ms', 'max_ms'])
    for (node, stage), samples in sorted(groups.items()):
        samples.sort()
        mid = samples[math.ceil(len(samples) * .50) - 1]
        high = samples[math.ceil(len(samples) * .95) - 1]
        writer.writerow([node, stage, len(samples), *(round(ns / 1e6, 4) for ns in
                         (sum(samples), mid, high, samples[-1]))])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', type=Path, nargs='+')
    summarize(parser.parse_args().logs, sys.stdout)
