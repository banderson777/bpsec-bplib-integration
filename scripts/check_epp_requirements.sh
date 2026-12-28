#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Link both real packet libraries into the same test process.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
rust=$(realpath -e "${1:?Rust repository}")
lib=$(realpath -e "${2:?native integration build}")
test -f "$lib/libbplib_epp_cla.so"
tmp=$(mktemp -d)
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$rust/target}
cd "$rust"
cargo build --locked --lib --features epp,ltp
cp Cargo.lock "$tmp/"
python3 - "$rust" "$here" "$lib" "$tmp" <<'PY'
from pathlib import Path
from json import dumps
import sys
rust, here, lib, tmp = map(Path, sys.argv[1:])
(tmp/'Cargo.toml').write_text(f'''[package]
name = "epp-requirements"
version = "0.0.0"
edition = "2021"
[dependencies]
bpsec-bplib-rust = {{path = {dumps(str(rust))}, features = ["epp","ltp"]}}
[[test]]
name = "paired"
path = {dumps(str(here/'epp_requirements.rs'))}
''')
(tmp/'build.rs').write_text('fn main() { println!("cargo:rustc-link-search=native={}", std::env::var("EPP_LIB").unwrap()); }')
PY
export EPP_LIB="$lib" LD_LIBRARY_PATH="$lib:${LD_LIBRARY_PATH:-}"
cargo test --offline --manifest-path "$tmp/Cargo.toml" --test paired
rm -f -- "$tmp/Cargo.lock" "$tmp/Cargo.toml" "$tmp/build.rs"
rmdir "$tmp"
