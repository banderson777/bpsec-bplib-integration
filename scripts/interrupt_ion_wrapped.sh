#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Also rerun the older opaque ION middle-link controls in separate namespaces.
set -euo pipefail
umask 077
: "${T:?}" "${I:?}" "${H:?}" "${ION_BSL:?}"
export LAB_PUBLISH=1
pids=()
for parity in 0 1; do
    mapfile -t selected < <(python3 - "$parity" <<'PY'
import sys
sys.path.insert(0, 'demo')
from compare_relays import cases
from relay_metrics import boundary
for index, case in enumerate(cases()):
    if boundary(case[0]) == 'IPv4' and 'ION' in case and index%2 == int(sys.argv[1]):
        print('-'.join(case))
PY
)
    name=middle-opaque-$parity
    python3 -u demo/compare_relays.py --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
        --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer" --port 20500 \
        --out "$T/$name" --secure-endpoint "$T/peers/target/release/examples/secure_relay" \
        --custody-window 4 --interrupt-link --opaque-custody --select "${selected[@]}" >"$T/$name.out" 2>&1 &
    pids+=("$!")
done
rc=0
for pid in "${pids[@]}"; do wait "$pid" || rc=1; done
exit "$rc"
