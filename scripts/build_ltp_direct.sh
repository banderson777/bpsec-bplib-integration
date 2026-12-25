#!/usr/bin/env bash
# Called from build_secure.sh after BSL setup, inside the disposable copy.
set -euo pipefail
[[ "$PWD" == "$OUT/src" && ! -e .git && ! -e "$OUT/rust" ]]
[[ ${LARGE_SEGMENTS:-0} = 0 && ${GPU_GCM:-0} = 0 ]]
mkdir "$OUT/rust"
git -C "$RUST_REPO" archive HEAD | tar -xf - -C "$OUT/rust"
git -C "$RUST_REPO" rev-parse HEAD > "$OUT/rust.commit"
python3 - <<'PY'
from pathlib import Path
import os

def change(path, old, new):
    """Refuse to benchmark a changed fixture without reviewing it first."""
    file = Path(path)
    text = file.read_text()
    if text.count(old) != 1:
        raise SystemExit(f"review direct LTP fixture in {file}")
    file.write_text(text.replace(old, new))

five = os.environ.get("LTP_FIVE") == "1"
# Opt in for a direct or five-node file application. Preserve
# the historical single callback and existing two-node fixtures by default.
burst = os.environ.get("LTP_FIVE_DELIVERY", "1")
if burst not in ("1", "8"):
    raise SystemExit("LTP_FIVE_DELIVERY must be 1 or 8")
if burst == "8":
    fixture = '../rust/examples/support/secure_epp_tests.rs'
    dest = 'p.dest.0' if 'RustBpNode_Deliver(p.dest.0, file_delivery)' in Path(fixture).read_text() else '50'
    change(fixture,
           f'            assert!(RustBpNode_Deliver({dest}, file_delivery) >= 0);',
           """            for _ in 0..8 {
                let delivered=RustBpNode_Deliver(50, file_delivery);
                assert!(delivered>=0);
                if delivered==0 {break;}
            }""".replace("Deliver(50,", "Deliver("+dest+","))
    Path('../five.delivery8').touch()

if not five:
    # Replace the linear lab's adjacent-neighbor map with a reciprocal direct
    # route. Both CCS endpoints remain pinned and verification stays enabled.
    bridge = 'integration/bplib_bsl_security.c'
    change(bridge, 'wire_source = sign ? epp_node : epp_node + 10;',
           'wire_source = sign ? epp_node : 50;')
    if 'receiver = wire_source - 10;' in Path(bridge).read_text():
        change(bridge, 'receiver = wire_source - 10;', 'receiver = 10;')
    else:
        change(bridge, 'wire_source - 10, 0))', '10, 0))')
    demo = 'bpnode/fsw/src/bpnode_demo.c'
    change(demo, 'pattern((node - 1) * 10, (node - 1) * 10, 0, 0)', 'pattern(10, 10, 0, 0)')
    change(demo, 'entry->ClaInPort = base + node;', 'entry->ClaInPort = base + 2;')
    change('bpnode/fsw/src/bpnode_ltp.c', 'local = 2097152 + node;',
           'local = 2097152 + (node == 5 ? 2 : node);')

# Use the native Rust workers. Only expand the file fixture and give it
# a release gate after startup, equivalent to the C demo feed gate.
fixture = '../rust/examples/support/secure_epp_tests.rs'
if 'admit_files(p.role, 4);' in Path(fixture).read_text():
    change(fixture, '        admit_files(p.role, 4);',
           """        fs::write("source-ready", []).unwrap();
        while !Path::new("input/release").exists() {
            thread::sleep(Duration::from_micros(100));
        }
        let count = env::var("TEST_MIXED_RECORDS").unwrap_or_else(|_| "129".into())
            .parse::<usize>().unwrap();
        assert!((2..=4096).contains(&count));
        admit_files(p.role, count);""")
else:
    change('../rust/examples/support/secure_epp_tests.rs',
       '        for i in 0..4 {\n            let bytes = fs::read(format!("input/',
       '''        fs::write("source-ready", []).unwrap();
        while !Path::new("input/release").exists() {
            thread::sleep(Duration::from_micros(100));
        }
        let count = env::var("TEST_MIXED_RECORDS").unwrap_or_else(|_| "129".into())
            .parse::<usize>().unwrap();
        assert!((2..=4096).contains(&count));
        for i in 0..count {
            let bytes = fs::read(format!("input/''')
    if five:
        change('../rust/examples/support/secure_epp_tests.rs',
           '        for i in 0..count {\n            let bytes = fs::read(format!("input/',
           """        for i in 0..count {
            if i == 1 && env::var_os("TEST_FIVE_GAP").is_some() {
                while !Path::new("input/continue").exists() {
                    thread::sleep(Duration::from_millis(1));
                }
            }
            let bytes = fs::read(format!("input/""")
PY
CFLAGS='-O2 -Wno-error=maybe-uninitialized -Wno-error=array-bounds -Wno-error=stringop-overread' \
    GIT_DIR=/dev/null python3 demo/five_node.py build --ltp --build-dir "$OUT/native"
cc -std=gnu11 -shared -fPIC -O2 -Wall -Wextra -Werror scripts/ltp_meter.c -o "$OUT/meter.so"
cd "$OUT/rust"
build_file_host()
{
cargo test --release --locked --no-default-features --features software,epp,ltp \
    --example cfs_bpnode_app --no-run --message-format=json > "$OUT/rust-build.jsonl"
python3 - "$1" <<'PY'
import sys
import json
from pathlib import Path
import shutil

build = Path('..')
with (build / 'rust-build.jsonl').open() as stream:
    host, = [r['executable'] for r in map(json.loads, stream)
             if r.get('executable') and r['target']['name'] == 'cfs_bpnode_app']
shutil.copy2(host, build / sys.argv[1])
PY

}

build_file_host rust-host
if [[ ${LTP_FIVE:-0} == 1 ]]; then
    touch "$OUT/five.enabled"
    exit 0
fi
# Current receivers choose capacity at startup. Keep the legacy name as
# an alias so historical paired runs can still locate both controls.
if grep -q RUST_BPNODE_LTP_REPLY_QUEUE examples/support/secure_epp.rs; then
    ln -s rust-host "$OUT/rust-wide"
    exit 0
fi
# Secondary control only. Use the larger reply queue at the receiver
# and continue to use the original worker binary for all Rust senders.
python3 - <<'PY'
from pathlib import Path
p = Path('examples/support/secure_epp.rs')
s = p.read_text()
old = 'memory::Lease)>(8);'
if s.count(old) != 1:
    raise SystemExit('review custody reply queue control')
p.write_text(s.replace(old, 'memory::Lease)>(256);'))
PY
build_file_host rust-wide
