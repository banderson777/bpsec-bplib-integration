# SPDX-License-Identifier: Apache-2.0
"""Check the protected matrix and export coverage, measurements and tuning comparisons."""
import argparse
from collections import defaultdict
import csv
from itertools import product
import json
from pathlib import Path
from statistics import median

from compare_relays import COUNT, MODES, NAMES, cases
from relay_metrics import boundary
from report_relay_metrics import PAYLOAD, natural, node, summarize
from test_ion import require

LICENSE = 'Apache-2.0'
PHASES = ('encrypted', 'custody', 'interrupted')
ROLES = ('tx', 'rx', 'origin', 'destination')


def expected():
    """Enumerate exact ordered pairs and independent option arms, including controls."""
    keys = set()
    for i, case in enumerate(cases()):
        ion = 'ION' in case
        keys.add(('iondirect' if ion else 'native', case))
        if ion:
            keys.add(('tunnel', case))
        if boundary(case[0]) == 'IPv4':
            keys.add((f'middle-{int(ion)}-{i%2}', case))
    arms = dict(stock='ltp-Rust-Rust ltp-Rust-C ltp-C-Rust ltpepp-Rust-Rust v4-Rust-Rust tls-Rust-Rust',
                controls='ltp-C-C v4-C-C ltp-HDTN-HDTN v4-HDTN-HDTN tls-HDTN-HDTN',
                paired='ltp-Rust-Rust ltp-C-C')
    arms['tuned'] = arms['stock']
    for i in range(1, 6):
        for arm, items in arms.items():
            for label in items.split():
                keys.add((f'ab/{i}-{arm}', tuple(label.split('-'))))
    for label in 'ltp-Rust-HDTN ltp-Rust-ION tls-Rust-HDTN v4-Rust-C v4-Rust-HDTN'.split():
        keys.add(('ab/5-external', tuple(label.split('-'))))
    for i, arm, mode in product(range(1, 4), ('stock', 'tuned'), ('ltp', 'tls', 'v4')):
        keys.add((f'secure-ab/{i}-{arm}', (mode, 'Rust', 'Rust')))
    return keys


def protected(row, *, ion_forwarding=False):
    """Verify custody outcomes and account across process replacement."""
    mode, tx, rx = row['case']
    run = row['run']
    middle = run.startswith('middle-')
    gap = run == 'iondirect' and not ion_forwarding
    opaque = run == 'tunnel' or (middle and 'ION' in row['case'] and
                                 (not ion_forwarding or run.startswith('middle-opaque-')))
    if ion_forwarding:
        require(row.get('cteb_checks') == 32 and 'changed_cteb' not in row and
                'rewritten_admin' not in row and 'pending' not in row, 'CTEB equality')
    require(row['opaque'] is opaque and row.get('interrupt_link', False) is middle, 'profile')
    require(row['boundary'] == boundary(mode) and row['tamper'] is True, 'boundary or tamper check')
    phases = row['phases']
    if gap:
        offered = row.get('window', 1)
        require(row['changed_cteb'] is True and row['pending'] == [offered, offered, 0, 0]
                and len(phases) == 1 and 'samples' not in row, 'silent custody release')
    else:
        require(row['verified_ccs'] == 32 and row['wrong_ccs_rejected'] is True
                and len(phases) == 3 and row['samples'] == [p['elapsed_ns'] for p in phases],
                'acceptance validation')
    for index, phase in enumerate(phases):
        name = PHASES[index]
        restart = index == 2 and (not middle or mode in ('udp', 'epp', 'bibe'))
        require(phase['name'] == name and phase['retained'] == COUNT*index, 'persistent receipt')
        require(('old_source' in phase) == restart and ('retry_ns' in phase) == restart, 'restart')
        if index == 2:
            # The first option trials asserted exact access loss at runtime
            # before the driver also retained the raw nftables counter.
            if 'dropped' in phase or not run.startswith('secure-ab/'):
                loss = phase['dropped']
                require(loss['packets'] > 0 and loss['bytes'] > 28, 'loss counter')
            require(phase['pause_ns'] >= 600000000 and phase['resume_ns'] > 0 and
                    phase['recovery_ns'] == phase['pause_ns']+phase['resume_ns'] <= phase['elapsed_ns'],
                    'loss or recovery')
            if restart:
                require(phase['pause_ns'] <= phase['retry_ns'] <= phase['recovery_ns'], 'retry order')
        lat = phase['lat_ns']
        length = phase['adjacent_bytes']
        elapsed = phase['elapsed_ns']
        wall, *cpu = phase['cpu_ns']
        require(len(cpu) == 4 and all(natural(x) for x in cpu) and wall >= elapsed > 0, 'cpu sample')
        require(len(lat) == COUNT and all(natural(x) and x > 0 for x in lat) and sum(lat) <= elapsed,
                'latency coverage')
        require(length >= PAYLOAD and (phase['return_bytes'] > 0 if index else phase['return_bytes'] == 0),
                'link coverage')
        stats = dict(run=run, cla=mode, tx=tx, rx=rx, phase=name,
                     path='opaque' if opaque and index else 'direct',
                     outage=('link' if middle else 'access') if index == 2 else 'none',
                     restart=restart, mbps=round(8000*PAYLOAD/elapsed, 4),
                     p50_ms=round(median(lat)/1e6, 4), p95_ms=round(max(lat)/1e6, 4),
                     boundary=boundary(mode), link_bytes=length, useful_pct=round(100*PAYLOAD/length, 3),
                     ccs_ipv4_bytes=phase['return_bytes'], retained=phase['retained'],
                     dropped_packets=phase.get('dropped', {}).get('packets', '' if index == 2 else 0),
                     tamper_rejected=True, verified_ccs=COUNT if index else 0,
                     modified_ccs_rejected=True if index else '', load1=round(row['load1'], 3))
        for field in ('pause', 'retry', 'recovery', 'resume'):
            value = phase.get(field+'_ns')
            stats[field+'_ms'] = round(value/1e6, 3) if value else ''
        for i, role in enumerate(ROLES):
            readings = [s[i] for s in (row['ready'], phase['before'], phase['after'])]
            if role == 'origin' and restart:
                old = phase['old_source']
                readings.insert(2, old)
                readings[-1] = dict(readings[-1], writes=readings[-1]['writes']+old['writes'])
            node(stats, role, readings, cpu[i], wall)
            stats[role+'_cpu_us_per_bundle'] = round(cpu[i]/1000/COUNT, 2)
        signals = [role+' CPU' for role, used in zip(ROLES, cpu) if used >= .8*wall]
        if max(cpu) < .25*wall:
            signals.append('low CPU')
        if stats['useful_pct'] < 85:
            signals.append('overhead')
        if index == 2:
            signals.append('outage')
        stats.update(signals=', '.join(signals) or 'none', license=LICENSE)
        yield stats


def coverage():
    """Generate only after every supported case has been verified."""
    for mode, tx, rx in product(MODES, NAMES, NAMES):
        missing = [role for role, name in [('tx', tx), ('rx', rx)] if name not in MODES[mode]]
        ion = 'ION' in (tx, rx)
        path = 'opaque' if ion else 'direct'
        yield dict(cla=mode, tx=tx, rx=rx, missing_lab_adapter='+'.join(missing),
                   encrypted='' if missing else 'pass',
                   direct_custody='' if missing else ('changed CTEB' if ion else 'pass'),
                   custody_pass='' if missing else path, access_restart_pass='' if missing else path,
                   link_loss_pass='' if missing or boundary(mode) != 'IPv4' else path, license=LICENSE)


def validate(rows):
    """Refuse missing, duplicate, unexpected or failed observations."""
    remaining = expected()
    secure, plain = [], []
    for row in rows:
        key = row['run'], tuple(row['case'])
        require(key in remaining and row['license'] == LICENSE and 'error' not in row, str(key))
        remaining.remove(key)
        if row['run'].startswith('ab/'):
            plain.append(dict(run=row['run'], **summarize(row)))
        else:
            secure.extend(protected(row))
    require(not remaining, f'missing {len(remaining)} runs')
    return secure, plain


def write_csv(path, rows):
    """Write deterministic, spreadsheet-readable tables."""
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def report(path, out):
    """Produce one measurement row per completed phase, plus all candidate pairs."""
    with path.open() as stream:
        secure, plain = validate(map(json.loads, stream))
    write_csv(out/'alma-secure-relays.csv', secure)
    write_csv(out/'alma-secure-coverage.csv', list(coverage()))
    write_csv(out/'alma-relay-options.csv', plain)
    groups = defaultdict(list)
    for row in plain:
        groups['plain', row['cla'], row['source'], row['sink'], row['run'].split('-')[-1]].append(row['mbps'])
    for row in secure:
        if row['run'].startswith('secure-ab/'):
            groups[row['phase'], row['cla'], row['tx'], row['rx'], row['run'].split('-')[-1]].append(row['mbps'])
    for key, rates in sorted(groups.items()):
        print(*key, len(rates), round(median(rates), 3))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    report(args.evidence, args.output)
