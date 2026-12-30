# SPDX-License-Identifier: Apache-2.0
# Run with bash, passing the Rust checkout and the C CMake build directory.
set -euo pipefail
umask 077
rust=$(realpath "${1:?Rust checkout}")
build=$(realpath "${2:?integration build}")
test -f "$build/libbplib_bsl_security.so"
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
# Build the helper as an example in a private tree so Cargo uses the project's lockfile.
(cd "$rust"; tar --exclude=target -cf - Cargo.toml Cargo.lock src tests examples crypto cuda-gcm bpsec-kem) | tar xf - -C "$out"
cp "$(dirname "$0")/flow_wire.rs" "$out/examples/flow_wire.rs"
export LD_LIBRARY_PATH="$build${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
cargo rustc --manifest-path "$out/Cargo.toml" --locked --offline --example flow_wire \
    --features epp,ltp,spp,pq -- -L "native=$build"
"${CARGO_TARGET_DIR:-$out/target}/debug/examples/flow_wire"
