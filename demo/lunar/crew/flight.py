# SPDX-License-Identifier: Apache-2.0
"""Provision a private cFE instance and the chosen mission app for every active node."""

import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent.parent
EIDS = (0,10,20,30,40,41,42,70,80,43,44,50,11,12,45,46,47,51,52)


def isolate():
    """Separate PSP segments and loopback contacts from other missions."""
    if os.getpid() != 1:
        raise RuntimeError("Flight requires the private PID, network and IPC namespaces")
    if not os.getuid():
        raise RuntimeError("Use a mapped non-root crew uid")


def command():
    """Start a bounded namespace whose processes die with their owning supervisor."""
    return ["unshare","--user","--map-root-user","--net","bash","-ec",
            'ip link set lo up; exec unshare --user --map-user=1001 --map-group=1001 '
            '--ipc --pid --fork --mount-proc --kill-child "$@"', "--"]


def prepare(folder, nodes):
    """Use one fresh mission tree per node, with collision-free Linux PSP keys."""
    from mission import reserve_ipc
    cpu = ROOT/"runtime/src/build/native/install/cpu1"
    paths = {i:folder/f"node{i}" for i in nodes}
    for i,path in paths.items():
        shutil.copytree(cpu,path)
        (path/"session").write_bytes(os.urandom(16))
        if nodes[i]["implementation"] == "rust":
            shutil.copy2(ROOT/"flight/rust_bpnode_app.so",path/"cf")
            shutil.copy2(ROOT/"flight/cfs_bpnode_app.scr",path/"cf/cfe_es_startup.scr")
        else:
            shutil.copy2(ROOT/"flight/bpnode.so",path/"cf")
    reserve_ipc(paths)


def terminate(process):
    """Stop this instance only, even if cFE lost a worker."""
    if process.poll() is None:
        process.kill()
    process.wait()


def boot(stack, folder, node, peer, storage):
    """Use the selected BPNode app startup script. No standalone fallback."""
    runtime = ROOT/"runtime"
    base = runtime/"src"
    libs = [base/"build/native/integration",base/"BSL/build/default/src",runtime/"qcbor/lib",
            Path.home()/"dtn-8c1c832/deps/usr/lib64",Path.home()/"dtn-8c1c832/update92/prefix/usr/lib64"]
    env = dict(os.environ,AGENCY_STORAGE_MIB=str(storage),LD_LIBRARY_PATH=":".join(map(str,libs)),CFE_RAM_MOUNT=f"/ram{node}",
               BPNODE_DEMO_NODE="3", BPNODE_DEMO_PORT_BASE=str(21000+node*10),
               BPNODE_DEMO_SECURITY_PROFILE="experimental-combined", BPNODE_DEMO_PQ="1",
               LAB_STATIC_CREW="1", AGENCY_EID=str(EIDS[node]),LUNAR_AUX_FD=str(peer.fileno()),
               RUST_BPNODE_PEER="127.0.0.1:21111")
    with (folder/f"node{node}.log").open("wb") as log:
        p = subprocess.Popen(["stdbuf","-oL","-eL","./core-cpu1","-C",str(node),"-N",f"node{node}"],
                             pass_fds=(peer.fileno(),),cwd=folder/f"node{node}",env=env,
                             stdout=log,stderr=log,stdin=subprocess.DEVNULL)
    stack.callback(terminate,p)
    return p


def verify(p, engine):
    """Confirm the actual application file mapped into this live cFE process."""
    module = "rust_bpnode_app.so" if engine=="rust" else "bpnode.so"
    if not any(line.endswith("/cf/"+module) for line in Path(f"/proc/{p.pid}/maps").read_text().splitlines()):
        raise RuntimeError("Missing flight module "+module)
    return module


def check(folder, processes):
    """Check the PSP boot log and report actual host security labels for each node."""
    labels = {}
    for i,p in processes.items():
        text = (folder/f"node{i}.log").read_text(errors="replace")
        if "entering OPERATIONAL state" not in text or "ErrExit Application" in text:
            raise RuntimeError(f"cFE node {i} not operational")
        label = Path(f"/proc/{p.pid}/attr/current").read_text().strip().split(":")
        labels[i] = label[2] if len(label)>2 else "unknown"
    return dict(operational=len(processes),selinux_types=labels,
                fips=int(Path("/proc/sys/crypto/fips_enabled").read_text()),
                enforcing=int(Path("/sys/fs/selinux/enforce").read_text()))
