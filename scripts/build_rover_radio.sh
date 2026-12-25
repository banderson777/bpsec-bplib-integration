#!/usr/bin/env bash
# Linux rover contact service with C and Rust scheduling backends.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
: "${OUT:?absolute build directory}" "${RUST_REPO:?Rust checkout}"
[[ $OUT = /* && $RUST_REPO = /* ]]
mkdir -p "$OUT"
flags=(-s -Wl,--gc-sections -std=gnu11 -O2 -Wall -Wextra -Werror -Iintegration)
rustc --edition 2021 -O --crate-type staticlib "$RUST_REPO/examples/support/contact_radio.rs" -o "$OUT/libpolicy.a"
cc "${flags[@]}" integration/rover_radio.c integration/rover_contact.c -o "$OUT/contact-C"
cc "${flags[@]}" integration/rover_radio.c "$OUT/libpolicy.a" -ldl -lpthread -lm -o "$OUT/contact-Rust"
