#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Bind the two actual packet selectors to the shared physical link emulator.
set -euo pipefail
umask 077
: "${RUST_REPO:?absolute Rust tree}" "${1:?fresh directory for the policy libraries}"
cd "$(dirname "$0")/.."
mkdir "$1"
cc -std=c11 -Wall -Wextra -Werror -O2 -fPIC -shared -Iintegration -x c -o "$1/C.so" - <<'C'
#include "bplib_ltp_priority.h"
unsigned next_packet(unsigned mask, unsigned urgent, unsigned controls)
{
    return BP_LtpSelect(mask, urgent, controls);
}
C
cp "$RUST_REPO/src/ltp_priority.rs" "$1/policy.rs"
cat > "$1/adapter.rs" <<'RS'
mod policy;
#[no_mangle]
pub extern "C" fn next_packet(mask: u32, urgent: u32, controls: u32) -> u32 {
    policy::select(mask, urgent, controls)
}
RS
rustc --edition 2021 -O --crate-type cdylib "$1/adapter.rs" -o "$1/Rust.so"
