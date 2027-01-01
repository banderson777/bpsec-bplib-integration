# SPDX-License-Identifier: Apache-2.0
"""Check extra BSL and BPLib cases on unchanged, GCC-instrumented mission objects."""
import copy
import gzip
import json
from pathlib import Path
import shlex
import subprocess
import sys

from report import acquire, check
from run import SRC, run

HERE = Path(__file__).resolve().parent
MODES = {
    'commit_boundary': ['fill','flush'],
    'storage_error': ('active_release mark_egress egress_retry retry_prepare retry_step '
                      'retry_commit retry_timer load custody_queue lookup refusal_retry '
                      'ccs_ranges ccs_groups custody_update').split(),
    'storage_recovery': 'recovery durability constructed ccs_parse ccs_sender'.split(),
    'custody_parallel': ['', 'filter-failure'],
    **dict.fromkeys(['custody', 'custody_db', 'custody_admission', 'storage_binding',
                     'storage_init', 'storage_parallel'], [''])
}


def policies(work):
    """Write positive and negative policies with independent rule-count oracles."""
    data = SRC/'BSL/test/test_PolicyParser-data'
    samples = [json.loads((data/f'validSC{n}.json').read_text())['policyrule_set'][0]
               for n in ['1', '2', '3-parms-long']]
    groups = {'bits':['bits']}

    def add(group, expected, document):
        """Keep the expected result in the case name, independent of the return code."""
        files = groups.setdefault(group, [])
        name = f'{expected}_{group}_{len(files):03}.json'
        (work/name).write_text(json.dumps(document))
        files.append(name)

    for size in [0, 1, 4, 5, 17, 65, 257]:
        values = []
        for i in range(size):
            rule = copy.deepcopy(samples[0])
            target = rule['policyrule']
            target['filter'].update(rule_id=i+1, tgt=i+1)
            target['correlation'] = (i * 37) % size + 1
            values.append(rule)
        add('tree', size, dict(policyrule_set=values))
    for role in ['s', 'a', 'v', 'verifier', 'acceptor']:
        for loc in ['clin', 'clout', 'appin', 'appout']:
            rule = copy.deepcopy(samples[0])
            rule['policyrule']['filter'].update(role=role, loc=loc)
            add('roles', 1, dict(policyrule_set=[rule], policy_action_no_rules={loc:'nothing'}))
    for document in [{}, {'policyrule_set':{}}, {'policyrule_set':[], 'policy_action_no_rules':[]},
                     {'policyrule_set':[], 'policy_action_no_rules':{'invalid':'nothing'}},
                     {'policyrule_set':[], 'policy_action_no_rules':{'clin':'invalid'}}]:
        add('schema', -1, document)
    for invalid in [False, {}, {'policyrule':False}]:
        add('schema', -2, dict(policyrule_set=[samples[0], invalid]))
    for scope, fields in [
        ('', {'filter':[], 'spec':[], 'correlation':0, 'policy_action_on_fail':'invalid'}),
        ('filter', {'rule_id':{}, 'role':'unknown', 'tgt':'payload', 'loc':'unknown'}),
        ('spec', {'svc':'unknown', 'sc_id':'1', 'sc_parms':[{}]})]:
        for field, value in fields.items():
            for omit in [False, True]:
                if omit and field in ('correlation', 'policy_action_on_fail', 'sc_parms'):
                    continue
                rule = copy.deepcopy(samples[0])
                target = rule['policyrule']
                if scope:
                    target = target[scope]
                if omit:
                    del target[field]
                else:
                    target[field] = value
                add('fields', -1, dict(policyrule_set=[rule]))
    for sample in samples:
        for params in [[1], [dict(id=0, value=1)], [dict(id='key_name')], [dict(value=3)]]:
            rule = copy.deepcopy(sample)
            rule['policyrule']['spec']['sc_parms'] = params
            add('params', -1, dict(policyrule_set=[rule]))
    return groups


def prepare(root, profile, work, *, portable=False):
    """Link test entry points against the actual module with its generated ABI settings."""
    work.mkdir(parents=True)
    jobs = {}
    if profile == 'bsl':
        folder = root/profile
        record, = [r for r in json.loads((folder/'compile_commands.json').read_text())
                   if r['file'].endswith('/test_PolicyParser.c')]
        args = shlex.split(record['command'])[1:]
        args = args[:args.index('-O0')]
        libs = (folder/'build.ninja').read_text().split('build test/test_PolicyParser:',1)[1]
        options = shlex.split(libs.split('LINK_LIBRARIES = ',1)[1].splitlines()[0])
        subprocess.run(['gcc', '-std=c99', *args, '-UNDEBUG', '-I'+str(SRC/'BSL/test'), HERE/'policy_cases.c',
                        '-o', work/'policy', *options], cwd=folder, check=True)
        for group, files in policies(work).items():
            jobs['policy_'+group] = ['policy', *files]
    else:
        path = root/profile/'cfs/native/default/apps/bplib'
        flags = (path/'CMakeFiles/bplib.dir/flags.make').read_text()
        args = [arg for line in flags.splitlines() if line.startswith(('C_DEFINES =','C_INCLUDES ='))
                for arg in shlex.split(line.split('=',1)[1])]
        dirs = ['bpa/ct', 'bpa/stor', 'ci/rbt', 'ci/cbor']
        # Reuse only the entry-point fixtures. The old main assumes a two-slot build.
        fixture = (SRC/'integration/storage_commit_regression.c').read_text()
        prefix, boundary, _ = fixture.partition('/** Exercise one two-bundle transaction')
        check(boundary and 'static BPLib_Bundle_t *make_bundle' in prefix, 'fixture drift')
        (work/'storage_fixture.inc').write_text(prefix)
        args.append('-I'+str(work))
        # The original DSO lacks a SONAME. Give the portable caller a basename
        # dependency so the exact same ELF loads from either private directory.
        module = ['-L'+str(path), '-l:bplib.so'] if portable else [path/'bplib.so']
        for name, modes in MODES.items():
            # Assertions and external test fixtures are part of the caller alone.
            opts = ['-Wl,--wrap=malloc'] if name == 'storage_error' else []
            if name == 'storage_recovery':
                sdk = SRC/'BSL/testroot/usr/lib64'
                opts += ['-L'+str(sdk), '-Wl,-rpath,'+str(sdk), '-lqcbor']
            subprocess.run(['gcc', '-std=gnu11', '-D_GNU_SOURCE', *args, '-UNDEBUG',
                            *['-I'+str(SRC/'bplib'/d/'src') for d in dirs], '-rdynamic',
                            '-Wl,--allow-shlib-undefined', '-Wl,--no-as-needed',
                            (HERE/'commit_boundary.c' if name == 'commit_boundary'
                             else SRC/'integration'/f'{name}_regression.c'), *module, *opts,
                            '-lsqlite3', '-lm', '-pthread', '-Wl,-rpath,'+str(path),
                            '-o', work/name], check=True)
            for mode in modes:
                jobs[name+('_'+mode if mode else '')] = [name, *([mode] if mode else [])]
    (work/'jobs.json').write_text(json.dumps(jobs, sort_keys=True))
    return jobs


def collect(root, profile, work, dest):
    """Use isolated CTest counters and export only the additional case records."""
    jobs = json.loads((work/'jobs.json').read_text())
    lines = []
    for case, (program, *args) in jobs.items():
        lines.append(f'add_test({case} "{work/program}" {" ".join(args)})')
    (work/'CTestTestfile.cmake').write_text('\n'.join(lines)+'\n')
    for case in jobs:
        command = ['ctest', '--test-dir', str(work), '-V', '--no-tests=error',
                   '--timeout', '40', '-R', '^'+case+'$']
        check(run(root, profile, 'security', case, command, {}), case)
    report = acquire(root, profile, 'security')
    report['tests'] = {k:report['tests'][k] for k in jobs}
    for case, record in report['tests'].items():
        check(record['files'] and record['effects'], case)
    dest.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(report, separators=(',',':'), sort_keys=True).encode()
    with (dest/(profile+'.json.gz')).open('xb') as f:
        f.write(gzip.compress(raw, mtime=0))


if __name__ == '__main__':
    action, folder, profile, results = sys.argv[1:]
    root = Path(folder).resolve()
    work = root/'extra'/profile
    if action == 'build':
        prepare(root, profile, work)
    elif action == 'run':
        collect(root, profile, work, Path(results))
    else:
        raise ValueError(action)
