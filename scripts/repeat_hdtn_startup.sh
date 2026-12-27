#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Recreate both relays, endpoint stores and network namespace for each attempt.
set -euo pipefail
umask 077
: "${T:?}" "${I:?}" "${ION_BSL:?}" "${H:?}"
export LAB_PUBLISH=1
mkdir "$T/restarts"
for attempt in {1..12}; do
    python3 -u demo/compare_relays.py --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
        --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer" --port 20500 \
        --secure-endpoint "$T/peers/target/release/examples/secure_relay" --custody-window 4 \
        --out "$T/restarts/$attempt" --interrupt-link --select udp-HDTN-ION
done
