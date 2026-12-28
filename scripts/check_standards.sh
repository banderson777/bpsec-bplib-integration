#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Use fresh builds. Keep logs outside the publication tree.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd)
rust=$(realpath -e "${1:?Rust checkout}")
native=$(realpath -e "${2:?C native build root}")
default=$(realpath -e "${3:?default component CTest directory}")
packet=$(realpath -e "${4:?LTP/EPP component CTest directory}")
out=${5:?new evidence directory}
mkdir "$out"
out=$(realpath "$out")
trap 'echo "Stopped at line $LINENO. See $out" >&2' ERR
test "$default" != "$packet"
for name in default packet; do
    ctest --test-dir "${!name}" -V --no-tests=error -R '^coverage-(bpnode|bplib)' > "$out/$name.log" 2>&1
done
ctest --test-dir "$native/integration" --no-tests=error --timeout 120 --output-on-failure > "$out/c.log" 2>&1
cd "$rust"
cargo test --locked --workspace --all-targets --features epp,ltp,pq --no-fail-fast > "$out/rust.log" 2>&1
cargo test --locked --workspace --doc --features epp,ltp,pq > "$out/doc.log" 2>&1
cargo test --locked --no-default-features --lib > "$out/minimal.log" 2>&1
cargo build --locked --example lab_bpsec --message-format=json > "$out/build.jsonl"
cli=$(python3 - "$out/build.jsonl" <<'PY'
import json, sys
exe, = [m['executable'] for m in map(json.loads, open(sys.argv[1]))
        if m.get('executable') and m['target']['name'] == 'lab_bpsec']
print(exe)
PY
)
python3 "$root/demo/bsl_reference_peer.py" > "$out/vectors"
cmp "$out/vectors" tests/fixtures/ccsds-vectors.txt
python3 examples/check_standard_profiles.py "$root" "$native/integration/libbplib_bsl_security.so" "$cli" > "$out/security.log" 2>&1
cd "$root"
bash scripts/check_epp_requirements.sh "$rust" "$native/integration" > "$out/paired.log" 2>&1
python3 scripts/standards_gates.py "$out/c.log" "$out/rust.log" "$out/default.log" "$out/packet.log" "$out/summary"
echo "Core suites passed. See $out/summary. Inspect BSL, ignored drivers and mission tests separately."
