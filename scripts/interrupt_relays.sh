#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
umask 077
window=()
if [[ -n ${LAB_CUSTODY_WINDOW:-} ]]; then
    [[ $LAB_CUSTODY_WINDOW =~ ^[1-8]$ ]] || exit 2
    window=(--custody-window "$LAB_CUSTODY_WINDOW")
fi
: "${T:?}" "${H:?}" "${I:?}" "${ION_BSL:?}"
pids=()
for ion in 0 1; do
    for parity in 0 1; do
        mapfile -t selected < <(python3 - "$ion" "$parity" <<'PY'
import sys
sys.path.insert(0, 'demo')
from compare_relays import cases
from relay_metrics import boundary
for i, case in enumerate(cases()):
    if boundary(case[0]) == 'IPv4' and ('ION' in case) == bool(int(sys.argv[1])) and i%2 == int(sys.argv[2]):
        print('-'.join(case))
PY
)
        flags=()
        if [[ $ion == 1 && ${LAB_ION_DIRECT:-0} != 1 ]]; then flags=(--opaque-custody); fi
        name=middle-$ion-$parity
        python3 -u demo/compare_relays.py --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
            --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer" --port 20500 \
            --out "$T/$name" --secure-endpoint "$T/peers/target/release/examples/secure_relay" "${window[@]}" \
            --interrupt-link "${flags[@]}" --select "${selected[@]}" >"$T/$name.out" 2>&1 &
        pids+=("$!")
    done
done
rc=0
for pid in "${pids[@]}"; do wait "$pid" || rc=1; done
exit "$rc"
