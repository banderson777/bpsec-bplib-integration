#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# One live relay pair at a time. Use the same binary and idle policy for every arm.
set -euo pipefail
umask 077
: "${T:?}" "${H:?}" "${I:?}" "${ION_BSL:?}"
mkdir "$T/alternating"
for trial in 1 2 3; do
    case $trial in
        1) order=(serial one four);;
        2) order=(one four serial);;
        3) order=(four serial one);;
    esac
    for arm in "${order[@]}"; do
        flags=()
        case $arm in
            one) flags=(--custody-window 1);;
            four) flags=(--custody-window 4);;
        esac
        python3 -u demo/compare_relays.py --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
            --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer" --port 20500 \
            --out "$T/alternating/$trial-$arm" \
            --secure-endpoint "$T/peers/target/release/examples/secure_relay" "${flags[@]}" \
            --select ltp-C-C ltp-C-Rust ltp-Rust-C ltp-Rust-Rust
    done
done
