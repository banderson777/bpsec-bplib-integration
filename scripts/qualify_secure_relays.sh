#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Use only on a prepared lab with fresh output directories. Keep the raw files private.
set -euo pipefail
umask 077
window=()
if [[ -n ${LAB_CUSTODY_WINDOW:-} ]]; then
    [[ $LAB_CUSTODY_WINDOW =~ ^[1-8]$ ]] || exit 2
    window=(--custody-window "$LAB_CUSTODY_WINDOW")
fi
: "${T:?}" "${H:?}" "${I:?}" "${ION_BSL:?}"
run_grid() {
    local id=$1
    shift
    python3 -u demo/compare_relays.py --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
        --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer" --port 20500 \
        --out "$T/$id" --secure-endpoint "$T/peers/target/release/examples/secure_relay" "${window[@]}" "$@"
}
groups() {
    python3 - "$1" <<'PY'
import sys
sys.path.insert(0, 'demo')
from compare_relays import cases
for case in cases():
    if ('ION' in case) == bool(int(sys.argv[1])):
        print('-'.join(case))
PY
}
mapfile -t other < <(groups 0)
mapfile -t ion < <(groups 1)
[[ ${#other[@]} == 52 && ${#ion[@]} == 33 ]]
run_grid native --select "${other[@]}" >"$T/native.out" 2>&1 & p=$!
run_grid iondirect --select "${ion[@]}" >"$T/iondirect.out" 2>&1 & q=$!
run_grid tunnel --opaque-custody --select "${ion[@]}" >"$T/tunnel.out" 2>&1 & r=$!
rc=0
for pid in "$p" "$q" "$r"; do wait "$pid" || rc=1; done
# Preserve the failure exit for direct incompatibilities even if encapsulation worked.
exit "$rc"
