#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run on a prepared private AlmaLinux matrix workspace.
set -euo pipefail
umask 077
: "${T:?}" "${H:?}" "${I:?}" "${ION_BSL:?}"
mkdir "$T/ab"
run() {
    local arm=$1 exe=$2 placement=$3 reuse=$4 segment=$5
    shift 5
    LAB_LTP_REUSE=$reuse LAB_TCPCL_SEGMENT=$segment python3 -u demo/compare_relays.py \
        --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" --port 20500 \
        --out "$T/ab/$trial-$arm" --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/$exe" \
        --ltp-cpus "$placement" --resources --select "$@"
}
rust=(ltp-Rust-Rust ltp-Rust-C ltp-C-Rust ltpepp-Rust-Rust v4-Rust-Rust tls-Rust-Rust)
for trial in 1 2 3 4 5;do
    echo "round $trial"
    if ((trial%2));then
        run stock rpeer inherit 0 512 "${rust[@]}"
        run tuned tuned inherit 1 8192 "${rust[@]}"
    else
        run tuned tuned inherit 1 8192 "${rust[@]}"
        run stock rpeer inherit 0 512 "${rust[@]}"
    fi
    run controls rpeer inherit 0 512 ltp-C-C v4-C-C ltp-HDTN-HDTN v4-HDTN-HDTN tls-HDTN-HDTN
    run paired tuned paired 1 8192 ltp-Rust-Rust ltp-C-C
done
run external tuned inherit 1 8192 ltp-Rust-HDTN ltp-Rust-ION tls-Rust-HDTN v4-Rust-C v4-Rust-HDTN
