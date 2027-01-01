# SPDX-License-Identifier: Apache-2.0
"""Build and run the BSL security caller using this profile's own compiler and link flags."""
import json
from pathlib import Path
import shlex
import subprocess
import sys
from expand import collect, check, SRC

GROUPS = 'variant_ownership variant_types variant_wire policy_correlation policy_options policy_replacement policy_rejection policy_fallback'.split()


def build(root, work):
    """Keep condition instrumentation inside the production objects and assertions in the caller."""
    folder = root/'bsl'
    work.mkdir(parents=True,exist_ok=True)
    commands = json.loads((folder/'compile_commands.json').read_bytes())
    row, = [r for r in commands if r['file'].endswith('/test_PolicyParser.c')]
    args = shlex.split(row['command'])[1:]
    libs = (folder/'build.ninja').read_text().split('build test/test_PolicyParser:',1)[1]
    options = shlex.split(libs.split('LINK_LIBRARIES = ',1)[1].splitlines()[0])
    subprocess.run(['gcc','-std=c99',*args[:args.index('-O0')],'-UNDEBUG','-I'+str(SRC/'BSL/test'),
                    '-Werror=implicit-function-declaration',Path(__file__).with_name('variant_cases.c'),
                    '-o',work/'variant_cases',*options,'-lcrypto'],cwd=folder,check=True)
    jobs = {name:['variant_cases',name] for name in GROUPS}
    (work/'jobs.json').write_text(json.dumps(jobs,sort_keys=True))


if __name__=='__main__':
    root = Path(sys.argv[1]).resolve()
    work = root/'variant_cases'
    if len(sys.argv)==2:
        build(root,work)
    else:
        check(json.loads((work/'jobs.json').read_bytes())=={n:['variant_cases',n] for n in GROUPS},'groups')
        collect(root,'bsl',work,Path(sys.argv[2]).resolve())
