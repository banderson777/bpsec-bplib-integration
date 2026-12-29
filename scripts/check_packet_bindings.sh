#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run on Linux with Rust, GCC, Python 3 and locked Cargo dependencies.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd)
rust=$(realpath -e "${1:?Rust checkout}")
out=${2:?new output directory}
mkdir "$out"
out=$(realpath "$out")
unset BPNODE_LTP_CLIENT_SERVICE
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$rust/target}"
export PYTHONDONTWRITEBYTECODE=1
cd "$rust"
features=ltp,epp,spp
cargo test --locked --features "$features" --lib -- ltp:: epp:: spp::
cargo test --locked --features "$features" --test ltp_window
cargo build --locked --features "$features" --example spp_peer --example lunar_ltp_peer
cd "$root/integration"
flags=(-O2 -Wall -Wextra -Werror -std=gnu11 -pthread)
cc "${flags[@]}" -DBPNODE_ENABLE_EPP -shared -fPIC bplib_ltp_cla.c bplib_epp_cla.c -o "$out/ltp.so"
cc "${flags[@]}" -DBPNODE_ENABLE_SPP spp_api_test.c bplib_spp_cla.c bplib_epp_cla.c -o "$out/spp-api"
cc "${flags[@]}" spp_peer.c bplib_spp_cla.c -o "$out/spp-peer"
timeout 15 "$out/spp-api"
python3 test_ltp.py "$out/ltp.so" -v
cd "$root"
peer="$CARGO_TARGET_DIR/debug/examples/lunar_ltp_peer"
python3 demo/check_spp.py --peer "$out/spp-peer" --peer "$CARGO_TARGET_DIR/debug/examples/spp_peer"
python3 demo/test_ltp_requirements.py "$out/ltp.so" "$peer" >"$out/wire.json"
python3 -u demo/test_lunar_ltp.py "$out/ltp.so" "$peer" --lunar | tee "$out/lunar.log"
test "$(grep -c '^PASS ' "$out/lunar.log")" -eq 28
echo "Packet profile passed. Evidence in $out"
