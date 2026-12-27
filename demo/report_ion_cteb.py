# SPDX-License-Identifier: Apache-2.0
"""Verify direct ION custody forwarding and independent opaque controls on every adapter."""
import argparse
import json
from pathlib import Path
from statistics import median

from collect_secure_relays import collect, outstanding
from report_delivery import checked, display
from report_secure_relays import coverage, write_csv
from test_ion import require


def diagnostic(root):
    """Require the upstream UDP failures and matching success on the updated binaries."""
    output = []
    for stage in ('before', 'check'):
        folder = root/stage
        for line in (folder/'results.jsonl').read_text().splitlines():
            item = json.loads(line)
            record = dict(stage=stage, case=item['case'], license='Apache-2.0')
            if stage == 'before':
                require(item['error'] == 'ValueError custody transfer block changed in transit'
                        and item['changed_cteb'] and item['tamper'], 'wrong baseline failure')
                record.update(rewritten_admin=item['rewritten_admin'],
                              pending=outstanding(folder/'-'.join(item['case']), 4))
            else:
                require('error' not in item and item['tamper'] and item['wrong_ccs_rejected']
                        and item['verified_ccs'] == 32, 'failed direct reproduction')
                record.update(cteb_checks=item['cteb_checks'])
            output.append(record)
    return output


def verify_control(items):
    """A failure must retain all four frames and retries, and confer no custody."""
    expected = {(name, tx, rx) for name in ('before', 'check')
                for tx, rx in [('C', 'ION'), ('ION', 'Rust'), ('ION', 'ION')]}
    for r in items:
        mode, tx, rx = r['case']
        key = (r['stage'], tx, rx)
        require(mode == 'udp' and key in expected and r['license'] == 'Apache-2.0', 'diagnostic key')
        expected.remove(key)
        if r['stage'] == 'before':
            require(r['pending'] == [4, 4, 0, 0] and r['rewritten_admin'] ==
                    [10, 17 if rx == 'ION' else 16], 'baseline custody')
        else:
            require(r['cteb_checks'] == 32, 'post-fix equality')
    require(not expected, 'missing diagnostic')


def validate(rows):
    """Check exact directed coverage and fail on any missing custody or policy evidence."""
    result = checked(rows, ion_forwarding=True)
    policy = {}
    for row in rows:
        counts = row['ion_refusals']
        require(len(counts) == row['case'].count('ION'), 'missing policy evidence')
        for n in counts:
            # Some transport retries reach the relay twice.
            require(type(n) is int and (n == 0 if row['opaque'] else n >= 32), 'refusal count')
        policy[(row['run'], *row['case'])] = sum(counts)
    seen = set()
    for r in result:
        key = r['cla'], r['tx'], r['rx']
        r['cteb_equal'] = 16 if r['phase'] != 'encrypted' else 0
        r['run_ion_refusals'] = policy[(r['run'], *key)]
        seen.add((*key, r['path'], r['phase'], r['outage']))
    cells = []
    for cell in coverage():
        key = cell['cla'], cell['tx'], cell['rx']
        tested = not cell['missing_lab_adapter']
        link = bool(cell['link_loss_pass'])
        for path in ('direct', 'opaque'):
            available = tested and (path == 'direct' or 'ION' in key)
            for phase, outage in [('custody', 'none'), ('interrupted', 'access'), ('interrupted', 'link')]:
                require(((*key, path, phase, outage) in seen) ==
                        (available and (link or outage != 'link')), 'directional coverage')
        if tested:
            cell.update(direct_custody='pass', custody_pass='direct', access_restart_pass='direct',
                        link_loss_pass='direct' if link else '')
        cell['opaque_control'] = 'pass' if tested and 'ION' in key else ''
        cells.append(cell)
    return result, cells


def summary(rows):
    """Report each ordered direct path once, separating interruption points and controls."""
    for tag, group in [('all', rows), ('ION', [r for r in rows if 'ION' in (r['tx'], r['rx'])])]:
        for phase, outage in [('encrypted', 'none'), ('custody', 'none'),
                              ('interrupted', 'access'), ('interrupted', 'link')]:
            batch = [r for r in group if r['phase'] == phase and r['outage'] == outage
                     and r['path'] == 'direct' and (phase != 'encrypted' or
                     r['run'] in ('native', 'iondirect')) and
                     (phase != 'custody' or r['run'] in ('native', 'iondirect'))]
            print(tag, phase, outage, len(batch))
            for field in ('mbps', 'p50_ms', 'p95_ms', 'useful_pct', 'origin_cpu_pct', 'tx_cpu_pct',
                          'rx_cpu_pct', 'destination_cpu_pct', 'publish_ms', 'origin_store_ms',
                          'dest_store_ms', 'recovery_ms', 'resume_ms', 'load1',
                          'origin_write_bytes', 'destination_write_bytes'):
                values = [r[field] for r in batch if r[field] != '']
                if values:
                    print(field, round(median(values), 4))
            for field in ('ready_pss_kib', 'max_pss_kib', 'high_rss_kib', 'fds', 'threads'):
                totals = [sum(r[k+'_'+field] for k in ('origin', 'tx', 'rx', 'destination'))
                          for r in batch]
                print(field, median(totals), max(totals))


def main():
    """Export only measurements. Validate the baseline separately from the acceptance gate."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--collect', type=Path)
    args = parser.parse_args()
    data = args.folder/'alma-ion-cteb.jsonl'
    control = args.folder/'alma-ion-control.json'
    if args.collect:
        rows = [dict(r, arm='newgrid') for r in collect(args.collect/'final', ion_forwarding=True)]
        diag = diagnostic(args.collect)
        verify_control(diag)
        validate(rows)
        with data.open('x') as stream:
            for row in rows:
                print(json.dumps(row, allow_nan=False, separators=(',', ':')), file=stream)
        with control.open('x') as stream:
            print(json.dumps(diag, indent=2), file=stream)
    verify_control(json.loads(control.read_text()))
    rows = [json.loads(line) for line in data.read_text().splitlines()]
    measures, cells = validate(rows)
    write_csv(args.folder/'alma-ion-cteb.csv', measures)
    write_csv(args.folder/'alma-ion-map.csv', cells)
    summary(measures)
    display(cells)


if __name__ == '__main__':
    main()
