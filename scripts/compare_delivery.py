# SPDX-License-Identifier: Apache-2.0
"""Compare file delivery on matched one-hop encrypted XFS builds."""
import argparse
from pathlib import Path
import os
import subprocess
import sys

from compare_ltp import require
import compare_ltp_groups as groups


def plan():
    """Rotate the two builds and both durable Rust limits over three rounds."""
    cases = [('old', 'C', 0), ('opt', 'Rust', 8), ('old', 'Rust', 0),
             ('opt', 'C', 0), ('opt', 'Rust', 1)]
    for i in range(3):
        for build, lang, limit in cases[i*2:] + cases[:i*2]:
            rust = lang == 'Rust'
            yield build, (i+1, lang, 8, 8, 8 if rust else 0, 25 if rust else 0), limit


def main():
    """Run one isolated endpoint pair at a time, always timing through both drains."""
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--index', type=int, choices=range(15), help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root/'delivery.csv'
    if args.index is not None:
        os.environ['LAB_DURABLE_DRAIN'] = '1'
        os.environ.pop('LAB_FILE_GROUP', None)
        config = list(plan())[args.index]
        if config[2]:
            os.environ['LAB_FILE_GROUP'] = str(config[2])
        return groups.run(root, target, args.index, paired=True, delivery=config)
    require(not target.exists(), 'use a new output directory')
    for index, _ in enumerate(plan()):
        subprocess.run(['unshare', '--user', '--map-current-user', '--ipc', '--', sys.executable,
                        str(Path(__file__).resolve()), str(root), '--index', str(index)], check=True)


if __name__ == '__main__':
    main()
