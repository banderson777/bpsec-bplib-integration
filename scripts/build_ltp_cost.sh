#!/usr/bin/env bash
# Linux-only component experiment in a private direct LTP export.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
: "${OUT:?absolute direct LTP build directory}"
test -f "$OUT/meter.so" && test ! -e "$OUT/five.enabled" || exit 1
test -d "$OUT/rust" && test ! -e "$OUT/rust/.git" || exit 1
test ! -e "$OUT/rust/examples/ltp_cost.rs" || exit 1
export CARGO_TARGET_DIR="$OUT/target"
cc -std=gnu11 -Wall -Wextra -Werror -O3 -DBPNODE_ENABLE_LTP -Iintegration \
    -fPIC -shared scripts/ltp_cost.c integration/bplib_ltp_cla.c \
    -L"$OUT/native/integration" -lbplib_bsl_security -Wl,-z,defs -o "$OUT/libltpcost.so"
cp scripts/ltp_cost.rs "$OUT/rust/examples/"
cd "$OUT/rust"
cargo rustc --locked --release --no-default-features --features software,ltp --example ltp_cost -- \
    -Lnative="$OUT" -ldylib=ltpcost -Lnative="$OUT/native/integration" -ldylib=bplib_bsl_security
cp "$OUT/target/release/examples/ltp_cost" "$OUT/ltp-cost"
