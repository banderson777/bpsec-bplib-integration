# SPDX-License-Identifier: Apache-2.0
"""Collect only numeric observations, case names and known outcomes. Never copy private lab trees."""
from contextlib import closing
import argparse
import json
from pathlib import Path
import sqlite3

from compare_relays import cases
from test_ion import require


def outstanding(folder, offered=1):
    """Independently verify persistence after rejecting a rewritten custody request."""
    counts = []
    for role in ('source', 'sink'):
        path = (folder/role/'custody.db').resolve(strict=True)
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
            counts.append(db.execute('SELECT count(*) FROM records WHERE frame IS NOT NULL').fetchone()[0])
            counts.append(db.execute('SELECT count(*) FROM custody_retry').fetchone()[0])
    require(counts == [offered, offered, 0, 0], 'unexpected pending state')
    return counts


def collect(root, *, ion_forwarding=False):
    """Export reviewed measurement fields and refuse unknown failures."""
    files = [root/name/'results.jsonl' for name in ('native', 'iondirect', 'tunnel')]
    for pattern in ('middle-*/results.jsonl', 'ab/*/results.jsonl', 'secure-ab/*/results.jsonl'):
        files.extend(sorted(root.glob(pattern)))
    valid = set(map(tuple, cases()))
    for path in files:
        run = str(path.parent.relative_to(root))
        for line in path.read_text().splitlines():
            row = json.loads(line)
            case = tuple(row['case'])
            require(case in valid, 'unexpected case')
            if run == 'iondirect' and not ion_forwarding:
                require(row.get('changed_cteb') and row.pop('error') ==
                        'ValueError custody transfer block changed in transit', 'unrecognized gap')
                row['pending'] = outstanding(path.parent/'-'.join(case), row.get('window', 1))
            require('error' not in row, f"{run} {case} failed")
            if ion_forwarding:
                counts = []
                for node, peer in enumerate(case[1:], 16):
                    if peer != 'ION':
                        continue
                    log = (path.parent/'-'.join(case)/str(node)/'ion.log').read_bytes()
                    refused = log.count(b'CTEB: Custody refused by policy, custodian: ipn:10.0')
                    require(b'CTEB: Accepting custody' not in log and
                            log.count(b'CTEB: Custody refused') == refused, 'unexpected policy decision')
                    counts.append(refused)
                row['ion_refusals'] = counts
            yield dict(row, run=run, license='Apache-2.0')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lab', type=Path)
    for observation in collect(parser.parse_args().lab):
        print(json.dumps(observation, separators=(',', ':'), allow_nan=False))
