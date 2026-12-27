# SPDX-License-Identifier: Apache-2.0
"""Verify the publication trials and render a directional four-stack CLA map."""
import argparse
import json
from pathlib import Path
from statistics import median

from compare_relays import MODES, NAMES
from report_custody_windows import export_experiments, matrix, summary
from report_secure_relays import coverage, write_csv
from test_ion import require


def checked(rows, *, ion_forwarding=False):
    """Require publication in every successful new durable phase and nowhere else."""
    result = matrix(rows, ion_forwarding=ion_forwarding)
    phases = [p for row in rows for p in row['phases']]
    for entry, phase in zip(result, phases, strict=True):
        value = phase.get('publish_ns')
        active = entry['arm'] == 'newgrid' and entry['phase'] != 'encrypted'
        if active:
            require(type(value) is int and 0 < value <= phase['elapsed_ns'], 'publication clock')
        else:
            require(value is None, 'unexpected publication')
        entry['publish_ms'] = round(value/1e6, 4) if active else ''
    return result


def mapping(results):
    """Check each directional cell against observations before rendering adapter coverage."""
    seen = {(r['cla'], r['tx'], r['rx'], r['phase'], r['run'].split('-')[0], r['path'])
            for r in results if r['arm'] == 'newgrid'}
    for row in coverage():
        key = row['cla'], row['tx'], row['rx']
        if row['missing_lab_adapter']:
            require(not any(k[:3] == key for k in seen), 'unexpected observation')
        else:
            path = row['custody_pass']
            native = path == 'direct'
            run = 'native' if native else 'tunnel'
            require(key+('encrypted', 'native' if native else 'iondirect', 'direct') in seen,
                    'missing encryption')
            for phase in ('custody', 'interrupted'):
                require(key+(phase, run, path) in seen, 'missing durable transfer')
            require((key+('interrupted', 'middle', path) in seen) == bool(row['link_loss_pass']),
                    'loss test discrepancy')
        yield row


def display(cells):
    """Print a compact matrix ordered by sender then receiver."""
    print('| CLA | ' + ' | '.join(a[0]+'→'+b[0] for a in NAMES for b in NAMES) + ' |')
    print('|---|' + '---:|'*16)
    for mode in MODES:
        row = [cell for cell in cells if cell['cla'] == mode]
        codes = [('D' if c['custody_pass'] == 'direct' else 'W') +
                 ('' if c['link_loss_pass'] else '*') if c['encrypted'] else '–' for c in row]
        print('| ' + mode + ' | ' + ' | '.join(codes) + ' |')


def main():
    """Export reviewed results and retain the separate unmodified control."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--collect', type=Path)
    args = parser.parse_args()
    source = args.folder/'alma-delivery.jsonl'
    if args.collect:
        export_experiments(args.collect, source)
    results = checked([json.loads(line) for line in source.read_text().splitlines()])
    cells = list(mapping(results))
    write_csv(args.folder/'alma-delivery.csv', results)
    write_csv(args.folder/'alma-delivery-map.csv', cells)
    summary(results)
    for name, match in [('continuous', ('native', 'tunnel')), ('interrupted', ('native', 'tunnel')),
                        ('middle', ('middle-',))]:
        rows = [r for r in results if r['arm'] == 'newgrid' and r['run'].startswith(match)
                and r['phase'] == ('custody' if name == 'continuous' else 'interrupted')]
        print(name, 'median publication ms', median(r['publish_ms'] for r in rows))
    display(cells)


if __name__ == '__main__':
    main()
