# SPDX-License-Identifier: Apache-2.0
"""Validate the 229-case matrix and fresh-process HDTN startup regressions."""
import argparse
import json
from pathlib import Path
from statistics import median

from collect_secure_relays import collect
from report_ion_cteb import summary, validate
from report_secure_relays import protected, write_csv
from test_ion import require

PAIR = ['udp', 'HDTN', 'ION']
READY = 'Ingress sending bundles to egress for outductArrayIndex=0'
INITIAL = 'Ingress received initial 1 outduct telemetries'
FORCE = 'LAB forcing router before initial capabilities'
LOST = 'link up message received with out of bounds outductArrayIndex 0'


def inspect(folder, row, kind):
    """Keep only startup ordering and bounded evidence from each private HDTN log."""
    evidence = []
    for node, name in enumerate(row['case'][1:], 16):
        if name != 'HDTN':
            continue
        log = (folder/'-'.join(row['case'])/str(node)/'console.log').read_text(errors='replace')
        installed = log.index(INITIAL)
        witness = log.find(FORCE)
        ready = log.find(READY)
        require((witness >= 0) == (kind in ('before', 'after')), 'unexpected fault injection')
        if kind == 'before':
            require(witness < log.index(LOST) < installed and ready == -1, 'missing failure')
            state = 'lost'
        else:
            require(witness < installed < ready, 'outduct enabled before capability install')
            require(all(msg not in log for msg in ('out of bounds outductArrayIndex',
                        'out of order outductArrayIndex', 'unknown startup outduct',
                        'startup link change with unknown')), 'unexpected link error')
            state = 'ready'
        evidence.append(dict(node=node, forced=witness >= 0, state=state))
    return evidence


def read_case(folder, kind):
    """Read one independent UDP HDTN-to-ION run without copying endpoint data."""
    row, = map(json.loads, (folder/'results.jsonl').read_text().splitlines())
    evidence = inspect(folder, row, kind)
    if kind == 'before':
        require(row.get('error') == 'RuntimeError node 16 startup failed (status None)',
                'wrong baseline outcome')
        return dict(kind=kind, case=row['case'], startup=evidence, license='Apache-2.0')
    return dict(row, kind=kind, startup=evidence, license='Apache-2.0', run='middle-1-1')


def verify_start(row, kind):
    """Require one matching startup record per HDTN process and the correct schedule."""
    expected = [dict(node=i, forced=kind in ('before', 'after'),
                     state='lost' if kind == 'before' else 'ready')
                for i, name in enumerate(row['case'][1:], 16) if name == 'HDTN']
    require(row['startup'] == expected and row['license'] == 'Apache-2.0', 'startup evidence')


def verify_trials(trials):
    """Keep the expected failure out of the delivery totals and verify every recovery."""
    require(len(trials) == 14, 'missing startup trials')
    recovered = []
    for trial, kind in zip(trials, ['before', 'after'] + list(range(1, 13)), strict=True):
        require(trial['case'] == PAIR and trial['kind'] == kind, 'wrong startup trial')
        verify_start(trial, kind)
        if kind == 'before':
            continue
        require('error' not in trial and trial['window'] == 4 and trial['run'] == 'middle-1-1',
                'startup trial failure')
        phases = list(protected(trial, ion_forwarding=True))
        require(all(p.get('publish_ns', 0) > 0 for p in trial['phases'][1:]), 'missing publication')
        if kind != 'after':
            recovered.append(phases[-1]['recovery_ms'])
    return recovered


def verify(rows):
    """Apply the existing custody, security and resource gates to every phase."""
    for row in rows:
        verify_start(row, 'matrix')
    return validate(rows)


def main():
    """Rebuild public CSV files offline, or first export from a private AlmaLinux lab."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--collect', type=Path)
    args = parser.parse_args()
    data = args.folder/'alma-hdtn-startup.jsonl'
    evidence = args.folder/'alma-hdtn-probe.jsonl'
    if args.collect:
        lab = args.collect
        rows = [dict(row, arm='newgrid', startup=inspect(lab/'final'/row['run'], row, 'matrix'))
                for row in collect(lab/'final', ion_forwarding=True)]
        trials = [read_case(lab/k, k) for k in ('before', 'after')]
        trials += [read_case(lab/'restarts'/str(i), i) for i in range(1, 13)]
        verify(rows)
        verify_trials(trials)
        for path, items in ((data, rows), (evidence, trials)):
            with path.open('x') as stream:
                for item in items:
                    print(json.dumps(item, allow_nan=False, separators=(',', ':')), file=stream)
    rows = [json.loads(line) for line in data.read_text().splitlines()]
    times = verify_trials([json.loads(line) for line in evidence.read_text().splitlines()])
    stats, cells = verify(rows)
    write_csv(args.folder/'alma-hdtn-startup.csv', stats)
    write_csv(args.folder/'alma-hdtn-map.csv', cells)
    print('runs', len(rows), 'phases', len(stats), 'HDTN processes', sum(len(r['startup']) for r in rows))
    print('repeat recovery ms', min(times), median(times), max(times))
    summary(stats)


if __name__ == '__main__':
    main()
