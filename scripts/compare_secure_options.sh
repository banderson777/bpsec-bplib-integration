#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Reuse the private workspace and executable names from the encrypted matrix.
set -euo pipefail
umask 077
mkdir "$T/secure-ab"
for trial in 1 2 3;do
    arms=(stock tuned)
    if [[ $trial == 2 ]];then arms=(tuned stock);fi
    for arm in "${arms[@]}";do
        exe=rpeer
        export LAB_LTP_REUSE=0 LAB_TCPCL_SEGMENT=512
        if [[ $arm == tuned ]];then
            exe=tuned
            export LAB_LTP_REUSE=1 LAB_TCPCL_SEGMENT=8192
        fi
        python3 -u demo/compare_relays.py --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
            --port 20500 --out "$T/secure-ab/$trial-$arm" \
            --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/$exe" \
            --secure-endpoint "$T/peers/target/release/examples/secure_relay" \
            --select ltp-Rust-Rust v4-Rust-Rust tls-Rust-Rust
    done
done
