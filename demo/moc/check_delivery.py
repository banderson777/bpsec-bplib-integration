#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Deliver a prepared transfer to a live node 5 via the four upstream nodes."""
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import five_node
from test_five_node import custody_count


def verify(root):
    """Require fresh delivery and durable custody drain, leaving the MOC running."""
    runtime = root / 'run'
    if (runtime / 'node5/output/complete').exists():
        raise RuntimeError('Use a freshly prepared transfer')
    nodes = []
    try:
        for index in range(4, 0, -1):
            cmd, env = five_node.node_command(runtime, index, 35100)
            env['LD_LIBRARY_PATH'] = str(root / 'lib')
            with (root / f'node{index}.log').open('wb') as log:
                nodes.append(subprocess.Popen(cmd, env=env, cwd=runtime / f'node{index}',
                                              stdout=log, stderr=subprocess.STDOUT))
        end = time.monotonic() + 90
        while time.monotonic() < end:
            if any(p.poll() is not None for p in nodes):
                raise RuntimeError('upstream node exited')
            if (runtime / 'node5/output/complete').exists() and all(
                    custody_count(runtime, i) == 0 for i in range(1, 6)):
                import json
                five_node.verify_outputs(runtime / 'node5/output', json.loads((runtime / 'manifest.json').read_text()))
                print('PASS live MOC delivery, zero outstanding custody on five nodes')
                return
            time.sleep(.2)
        raise TimeoutError('MOC delivery or custody drain')
    finally:
        for p in nodes:
            p.terminate()
        for p in nodes:
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


if __name__ == '__main__':
    verify(Path(os.environ['MOC_HOME']))
