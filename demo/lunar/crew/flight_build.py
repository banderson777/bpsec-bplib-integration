# SPDX-License-Identifier: Apache-2.0
"""Link the multi-MOC contact driver directly into the native BPNode apps."""

import os
from pathlib import Path
import shlex
import subprocess

here, tmp, out, build, src = [Path(os.environ[k]) for k in ("here","tmp","out","B","C")]
app = build / "cfs/native/default/apps/bpnode"
objects = app / "CMakeFiles/bpnode.dir"


def replace(text, old, new):
    """Refuse a different upstream entry point instead of silently omitting a hook."""
    if text.count(old) != 1:
        raise ValueError("Unexpected mission sources: "+old)
    return text.replace(old, new)


def compile_c():
    """Reuse native cFE flags, BPNode objects and the BPLib TCPCL already in BPNode."""
    flags = []
    for line in (objects/"flags.make").read_text().splitlines():
        if line.startswith(("C_INCLUDES =", "C_DEFINES =", "C_FLAGS =")):
            flags.extend(shlex.split(line.split("=",1)[1]))
    link = shlex.split((objects/"link.txt").read_text())
    link[link.index("-o")+1] = str(out/"bpnode.so")
    link = [x for x in link if "--dependency-file" not in x and not x.startswith("-Wl,-rpath,")]
    for name in ("bpnode_app","bpnode_demo"):
        original = src / "bpnode/fsw/src" / (name+".c")
        text = original.read_text()
        if name == "bpnode_demo":
            text = replace(text, "config->MibPnConfigPtr->InstanceEID = eid(identity, 0);",
                           """const char *local_id = getenv("AGENCY_EID");
    if (!local_id) return CFE_ES_BAD_ARGUMENT;
    identity = (unsigned)strtoul(local_id, NULL, 10);
    config->MibPnConfigPtr->InstanceEID = eid(identity, 0);""")
        else:
            text = replace(text, "Status = BPNode_DemoStart();", "Status = Lunar_Init();")
            text = replace(text, "    BPNode_DemoTick();", "    /* Dynamic contacts run on the mission thread. */")
            text = "extern int Lunar_Init(void);\n"+text+"\n"+(here/"flight_decode.h").read_text()
        modified = tmp / original.name
        modified.write_text(text)
        obj = str(tmp/(name+".o"))
        subprocess.run(["cc",*flags,"-I",str(original.parent),"-c",modified,"-o",obj],cwd=app,check=True)
        link[link.index("CMakeFiles/bpnode.dir/fsw/src/"+name+".c.o")] = obj
    subprocess.run(["cc",*flags,"-I",str(src/"integration"),"-std=gnu11","-O2",
                    "-DSCENARIO","-DFLIGHT","-c",here/"aux.c","-o",tmp/"contact.o"],cwd=app,check=True)
    subprocess.run([*link,tmp/"contact.o","-lsqlite3","-lcrypto"],cwd=app,check=True)


def compile_rust_profile():
    """Build the same mission contact driver with the flight crate's parser and TCPCL."""
    examples = tmp/"examples"
    c = examples/"cfs_bpnode_app.c"
    text = replace(c.read_text(), "if (!RustBpNode_StartEgress())", "if (Lunar_Init() != 0)")
    c.write_text("extern int Lunar_Init(void);\n"+text)
    rust = examples/"cfs_bpnode_app.rs"
    with rust.open("a") as f:
        f.write('\n#[path = "agency/mod.rs"] mod agency;\n')
    module = examples/"agency"
    module.mkdir()
    tcp = (here/"tcp.rs").read_text().split("use std::{net::TcpStream",1)[1]
    (module/"mod.rs").write_text((here/"aux.rs").read_text()+
        "\nuse bpsec_bplib_rust::tcpcl;\nuse std::{net::TcpStream"+tcp+
        "\n"+(here/"flight_decode.rs").read_text())


if __name__ == "__main__":
    compile_c()
    compile_rust_profile()
