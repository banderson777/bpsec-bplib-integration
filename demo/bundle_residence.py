"""Correlate native relay ingress with the first egress call for each primary fingerprint."""
import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path


def summarize(logs, stream):
    """Report first-to-first latency, repeated observations and unmatched boundaries."""
    records = defaultdict(lambda: {'ingress': [], 'egress': []})
    for path in logs:
        with path.open(errors='replace') as lines:
            for line in lines:
                match = re.search(r'BP_BUNDLE (\d+) (ingress|egress) ([0-9a-f]{16}) (\d+)$', line)
                if match:
                    node, stage, key, stamp = match.groups()
                    records[int(node), key][stage].append(int(stamp))
    if not records:
        raise ValueError('no correlated data probes found')
    writer = csv.writer(stream)
    writer.writerow(['node', 'primary_fingerprint', 'ingress_calls', 'egress_attempts',
                     'first_ingress_to_first_egress_ms'])
    for (node, key), events in sorted(records.items()):
        incoming, outgoing = events['ingress'], events['egress']
        elapsed = ''
        if incoming and outgoing and min(outgoing) >= min(incoming):
            elapsed = round((min(outgoing) - min(incoming)) / 1e6, 4)
        writer.writerow([node, key, len(incoming), len(outgoing), elapsed])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', type=Path, nargs='+')
    summarize(parser.parse_args().logs, sys.stdout)
