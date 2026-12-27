# SPDX-License-Identifier: Apache-2.0
"""Run uncapped C and Rust CLA pairs on a private Linux loopback network."""
import argparse
import json
import os
from pathlib import Path
import random
import select
import subprocess
import tempfile

from cla_certs import certificates
from compare_cla import modes, PAIRS
from relay_metrics import command, private_network, rules
from test_ion import require


def plan():
    """Shuffle the stream sweep, then repeat the self-pairs with larger records."""
    specs = [(a, b, cla, width, size) for a, b in PAIRS for cla in modes((a, b))
             for width in ((1, 4) if cla in ('ltp', 'ltpepp') else (1,))
             for size in ((4096, 16384) if a == b else (4096,))]
    random.Random(3801).shuffle(specs)
    return specs


def counters(chain):
    """Keep forward and return IP traffic separate, including transport ACKs."""
    entries = json.loads(command('nft', '-j', 'list', 'chain', *chain))['nftables']
    counts = [e['counter']['bytes'] for row in entries if 'rule' in row
              for e in row['rule']['expr'] if 'counter' in e]
    require(len(counts) == 3, 'counter layout')
    return counts[0], counts[1]+counts[2]


def trial(binary, work, network, spec, base, seconds, diagnostic=None, intervals=False):
    """Measure after negotiation, through drain, before closing either endpoint."""
    src, dst, cla, width, size = spec
    chain = rules(cla, base, network)
    args = [binary, src, dst, cla, 'stream', str(base+34), str(size), str(seconds), str(width)]
    env = dict(os.environ, PAIR_STREAM='1')
    for key in ('PAIR_ACTIVE', 'PAIR_VECTOR', 'PAIR_WIDE', 'PAIR_DIAG', 'PAIR_INTERVALS'):
        env.pop(key, None)
    if intervals:
        env['PAIR_INTERVALS'] = '1'
    if diagnostic is not None:
        require(diagnostic in ('sleep', 'active', 'vector', 'vector-active', 'wide'), 'diagnostic')
        env['PAIR_DIAG'] = '1'
        if 'active' in diagnostic:
            env['PAIR_ACTIVE'] = '1'
        if 'vector' in diagnostic:
            require(src == 'Rust' and cla == 'epp', 'vector sender')
            env['PAIR_VECTOR'] = '1'
        if diagnostic == 'wide':
            require(cla in ('v4', 'tls'), 'segment sensitivity')
            env['PAIR_WIDE'] = '1'
    with subprocess.Popen(args, cwd=work, env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
        try:
            def read(timeout):
                """Do not let an endpoint failure strand a peer at a barrier."""
                require(select.select([child.stdout], [], [], timeout)[0], 'stream timeout')
                return child.stdout.readline().strip()

            require(read(12) == 'ready', 'endpoint startup')
            before = counters(chain)
            load = os.getloadavg()[0]
            child.stdin.write('go\n')
            child.stdin.flush()
            result = json.loads(read(seconds+10))
            after = counters(chain)
            child.stdin.write('go\n')
            child.stdin.flush()
            require(child.wait(timeout=5) == 0, 'endpoint exit')
        finally:
            if child.poll() is None:
                child.kill()
            command('nft', 'delete', 'chain', *chain)
    if intervals:
        require(len(result['latency_ns']) == seconds and result['samples'], 'missing timeline')
    result.update(src=src, dst=dst, cla=cla, width=width, size=size, seconds=seconds,
                  load1=load, forward=after[0]-before[0], reverse=after[1]-before[1])
    return result


def run(binary, specs, seconds, output, wide=False, intervals=False):
    """Keep secrets ephemeral and output only verified measurements."""
    network = private_network()
    with tempfile.TemporaryDirectory() as tmp, output.open('x') as out:
        root = Path(tmp)
        for node in ('10', '50', 'run'):
            (root/node).mkdir()
        certificates(root, (10, 50))
        for i, spec in enumerate(specs):
            print(i+1, *spec, flush=True)
            row = trial(binary, root/'run', network, spec, 25000+100*i, seconds, 'wide' if wide else None, intervals)
            print(json.dumps(row), file=out, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--seconds', type=int, default=5)
    parser.add_argument('--intervals', action='store_true', help='record per-second resources and latency')
    parser.add_argument('--wide', action='store_true', help='17,000 byte TCPCLv4 segments')
    parser.add_argument('--select', nargs='+')
    args = parser.parse_args()
    require(1 <= args.seconds <= 3600, 'duration')
    cases = plan()
    if args.select:
        cases = [s for s in cases if '-'.join(map(str, s)) in args.select]
        require(len(cases) == len(args.select), 'selection')
    require(not args.wide or all(s[2] in ('v4', 'tls') for s in cases), 'wide needs TCPCLv4 selection')
    run(args.binary.resolve(), cases, args.seconds, args.output, args.wide, args.intervals)
