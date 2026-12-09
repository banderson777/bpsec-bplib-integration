"""Verify BPNode key rotation on a native cFS ES app restart using an isolated five-node lab runtime."""
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import time

from five_node import ROOT, node_command, prepare_stream


def build_probe(build, output):
    """Build the test-only cFS app with the headers and ABI flags of the installed native mission."""
    flags = build / 'cfs/native/default/apps/bpnode/CMakeFiles/bpnode.dir/flags.make'
    options = []
    for line in flags.read_text().splitlines():
        if line.startswith(('C_DEFINES = ', 'C_INCLUDES = ')):
            options.extend(shlex.split(line.split(' = ', 1)[1]))
    subprocess.run(['cc', '-shared', '-fPIC', *options, str(ROOT / 'integration/endpoint_restart_probe.c'),
                    str(build / 'integration/libbplib_bsl_security.so'), '-o', str(output)], check=True)


def wait_for_log(process, log, marker, count=1):
    """Wait for evidence from the current process, reporting its log on failure or timeout."""
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        contents = log.read_text(errors='replace')
        if 'RESTART VERIFY FAIL' in contents or process.poll() is not None:
            break
        if contents.count(marker) >= count:
            return
        time.sleep(0.1)
    raise RuntimeError(f'Missing {marker!r} occurrence {count}. Inspect {log}')


def verify_restart(build, run, port_base):
    """Rotate the test key on disk between startups and check both old- and new-key behavior."""
    prepare_stream(run, build)
    node = run / 'node5'
    build_probe(build, node / 'cf/restartcheck.so')
    with (node / 'cf/cfe_es_startup.scr').open('a') as startup:
        startup.write('CFE_APP, restartcheck, RestartCheck_Main, RESTCHECK, 60, 65536, 0x0, 0;\n')
    command, env = node_command(run, 5, port_base)
    log = run / 'restart.log'
    with log.open('w') as stream:
        process = subprocess.Popen(['stdbuf', '-oL', '-eL', *command], cwd=node, env=env,
                                   stdout=stream, stderr=subprocess.STDOUT)
        try:
            wait_for_log(process, log, 'DEMO node=5 recovered')
            (node / 'video.key').write_bytes(os.urandom(32))
            (node / 'restart.request').touch()
            wait_for_log(process, log, 'DEMO node=5 recovered', 2)
            (node / 'restart.verify').touch()
            wait_for_log(process, log, 'RESTART VERIFY PASS')
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
    contents = log.read_text(errors='replace')
    if 'Unsubscribe Err:' in contents:
        raise RuntimeError(f'Software Bus unsubscribe failed during teardown. Inspect {log}')
    if 'Restart Application BPNODE Success' not in contents:
        raise RuntimeError(f'Missing ES restart confirmation. Inspect {log}')
    print(f'PASS: clean SB teardown and BPNode key rotation in cFS PID {process.pid}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', required=True, type=Path)
    parser.add_argument('--run-dir', required=True, type=Path, help='new directory for test files and logs')
    parser.add_argument('--port-base', type=int, default=4600)
    args = parser.parse_args()
    verify_restart(args.build_dir.resolve(), args.run_dir.resolve(), args.port_base)
