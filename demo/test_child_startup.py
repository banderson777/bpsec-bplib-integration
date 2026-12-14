"""Verify every child identity across cold native five-node starts, including delayed ID publication."""
import argparse
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
import re
import subprocess
import time

from five_node import node_command, prepare_stream

WORKERS = {f'{role} {index}' for role, count in
           [('ADU In', 2), ('ADU Out', 2), ('CLA In', 3), ('CLA Out', 3), ('Generic Worker', 1)]
           for index in range(count)} | {'Maintenance Task'}
INITIALIZED = re.compile(r'\bBPNODE \d+: \[([^\]]+)\]: Child Task Initialized\.')
FAULT = 'startup regression: holding CLA Out 1 publication'


def stop(processes):
    """Signal the whole cohort before waiting and reap every child on failure."""
    for process in processes.values():
        if process.poll() is None:
            process.terminate()
    for process in processes.values():
        try:
            process.wait(timeout=6)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def await_start(processes, directory, delayed_node):
    """Require exactly one ready event per expected identity, the recovery marker, and a live host."""
    deadline = time.monotonic() + 20
    while True:
        pending = {}
        for node, process in processes.items():
            log = (directory / f'node{node}.log').read_text(errors='replace')
            found = Counter(INITIALIZED.findall(log))
            missing = sorted(WORKERS - found.keys())
            extra = {name: n for name, n in found.items() if n != 1 or name not in WORKERS}
            fatal = re.search(r'Only \d+ child tasks detected[^\n]*|Terminating unknown child task|Application BPNODE called CFE_ES_ExitApp', log)
            if process.poll() is not None or fatal or extra:
                raise RuntimeError(f'{directory} node {node}: exit={process.poll()} '
                                   f'event={fatal and fatal.group()} missing={missing} unexpected={extra}')
            ready = f'DEMO node={node} recovered ' in log
            if missing or not ready or log.count(FAULT) != int(node == delayed_node):
                pending[node] = dict(missing=missing, recovered=ready, injected=log.count(FAULT))
        if not pending:
            return
        if time.monotonic() >= deadline:
            raise TimeoutError(f'{directory} startup incomplete: {pending}')
        time.sleep(0.05)


def run_round(directory, build, probe, port, first, delayed_node):
    """Start five isolated nodes, validate their registrations, and stop all processes."""
    directory.mkdir()
    runtime = directory / 'runtime'
    prepare_stream(runtime, build)
    with ExitStack() as resources:
        processes = {}
        try:
            for node in range(5, 0, -1):
                command, env = node_command(runtime, node, port)
                if node == delayed_node:
                    # Ubuntu 26.04 uutils stdbuf replaces LD_PRELOAD. Prepend
                    # the probe after stdbuf has installed its own library.
                    # Keep paths out of shell source and exec the real host
                    # so stop() still signals and reaps the correct process.
                    command = ['sh', '-c',
                               'export LD_PRELOAD="$1${LD_PRELOAD:+:$LD_PRELOAD}"; shift; exec "$@"',
                               'bpnode-probe', str(probe), *command]
                log = resources.enter_context((directory / f'node{node}.log').open('wb'))
                processes[node] = subprocess.Popen(['stdbuf', '-oL', '-eL', *command], env=env,
                                                   cwd=runtime / f'node{node}', stdout=log,
                                                   stderr=subprocess.STDOUT)
                if first and node == 5:
                    # The first OSAL host creates the shared RAM mount directory.
                    await_start(processes, directory, delayed_node)
            await_start(processes, directory, delayed_node)
        finally:
            stop(processes)


def main():
    """Alternate ordinary and forced-order rounds and record completed startup counts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--rounds', type=int, default=20)
    parser.add_argument('--port-base', type=int, default=35600)
    args = parser.parse_args()
    if args.rounds < 2:
        parser.error('at least two rounds are required to exercise both startup modes')
    out = args.run_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    probe = out / 'delay-publication.so'
    source = Path(__file__).resolve().with_name('delay_task_publication.c')
    subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                    str(source), '-o', str(probe), '-ldl', '-pthread'], check=True)
    for i in range(args.rounds):
        run_round(out / f'round-{i + 1:02d}', args.build_dir.resolve(), probe, args.port_base,
                  first=i == 0, delayed_node=2 if i % 2 == 0 else None)
        print(f'Round {i + 1}: all five nodes registered all twelve workers.', flush=True)
    result = dict(rounds=args.rounds, nodes_ready=5 * args.rounds,
                  child_registrations=5 * args.rounds * len(WORKERS),
                  delayed_publications=(args.rounds + 1) // 2, workers=sorted(WORKERS))
    (out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
