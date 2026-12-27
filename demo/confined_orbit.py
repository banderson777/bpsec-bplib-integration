# SPDX-License-Identifier: Apache-2.0
"""Prepare private SELinux-labelled copies for the mixed AlmaLinux lab."""
import os
from pathlib import Path
import secrets
import shutil
import subprocess

from test_ion import require


def check_domain(pid, level):
    """Read the kernel's actual process context, including the run-specific MCS pair."""
    actual = Path(f'/proc/{pid}/attr/current').read_bytes().rstrip(b'\0\n').decode().split(':', 2)
    require(actual[-1] == 'container_t:'+level, f'wrong execution label {actual[-1]}')


def prepare(args, root):
    """Confine the node workers without changing installed files or host policy."""
    require(subprocess.check_output(['getenforce']).strip() == b'Enforcing' and
            Path('/proc/sys/crypto/fips_enabled').read_text().strip() == '1', 'host security')
    require(root.stat().st_mode & 0o077 == 0, 'private directory required')
    a, b = sorted(secrets.SystemRandom().sample(range(1024), 2))
    args.level = f's0:c{a},c{b}'
    subprocess.run(['chcon', '-t', 'container_file_t', '-l', args.level, root], check=True)
    # Only in the fresh mount namespace created by test_ion.isolated.
    private = root/'shm'
    private.mkdir()
    namespace = os.readlink('/proc/self/ns/mnt')
    require(os.environ['ION_LAB_PARENT'].split(',')[1] != namespace, 'private mount required')
    subprocess.run(['mount', '--bind', private, '/dev/shm'], check=True)
    subprocess.run(['mount', '-o', 'remount,bind,nosuid,nodev,noexec', '/dev/shm'], check=True)
    lib = root/'lib'
    lib.mkdir()
    # ldd is only for trusted, freshly built lab programs.
    def libraries(exe, paths):
        """Copy each non-system SONAME into the private tree."""
        env = dict(os.environ, LD_LIBRARY_PATH=paths)
        output = subprocess.check_output(['ldd', exe], env=env, text=True)
        require('not found' not in output, f'missing dependency for {exe}')
        for line in output.splitlines():
            fields = line.split()
            if len(fields) >= 3 and fields[1] == '=>' and fields[2].startswith('/'):
                src = Path(fields[2]).resolve()
                if str(src).startswith(('/lib64/', '/usr/lib64/')):
                    continue
                dest = lib/fields[0]
                if not dest.exists():
                    shutil.copyfile(src, dest)
                    subprocess.run(['patchelf', '--remove-rpath', dest], check=True)

    paths = os.getenv('LD_LIBRARY_PATH', '')
    ion = root/'ion'
    shutil.copytree(args.ion_root/'bin', ion/'bin')
    libraries(args.ion_root/'bin/bpadmin', args.ion_libs+':'+paths)
    for path in (args.ion_root/'lib').glob('*.so.*'):
        if not (lib/path.name).exists():
            shutil.copyfile(path, lib/path.name)
            subprocess.run(['patchelf', '--remove-rpath', lib/path.name], check=True)
    args.ion_root = ion
    args.ion_libs = str(lib)
    hdtn = root/'hdtn'
    binary = Path('build/module/hdtn_one_process/hdtn-one-process')
    (hdtn/binary.parent).mkdir(parents=True)
    shutil.copytree(args.hdtn_root/'config_files', hdtn/'config_files')
    for src, dst in [(args.c_peer, root/'c-peer'), (args.rust_peer, root/'rust-peer'),
                     (args.secure_endpoint, root/'secure'), (args.hdtn_root/binary, hdtn/binary)]:
        libraries(src, paths)
        shutil.copy(src, dst)
        subprocess.run(['patchelf', '--remove-rpath', dst], check=True)
    # copytree may preserve source security xattrs on nested directories.
    subprocess.run(['chcon', '-R', '-t', 'container_file_t', '-l', args.level, ion, hdtn], check=True)
    args.c_peer, args.rust_peer = root/'c-peer', root/'rust-peer'
    args.hdtn_root, args.secure_endpoint = hdtn, root/'secure'
    args.prefix = ['runcon', '-t', 'container_t', '-l', args.level, '--', '/usr/bin/env',
                   'LD_LIBRARY_PATH='+str(lib)]
    # Check both DAC-readable files. Denial must depend on the security categories.
    good, bad = root/'readable', root/'other'
    for path in (good, bad):
        path.write_text('probe')
    subprocess.run(['chcon', '-l', 's0:c'+str(next(i for i in range(3) if i not in (a, b))), bad],
                   check=True)
    require(subprocess.check_output([*args.prefix, 'cat', good]) == b'probe', 'label positive')
    denied = subprocess.run([*args.prefix, 'cat', bad], capture_output=True,
                            env=dict(os.environ, LC_ALL='C'))
    require(denied.returncode != 0 and b'Permission denied' in denied.stderr, 'label isolation')
    os.environ['LD_LIBRARY_PATH'] = str(lib)
