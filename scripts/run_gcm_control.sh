#!/usr/bin/env bash
# Same GPU binary, STCP window and input fixtures, one kernel per GCM target.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
: "${OUT:?use a GPU_GCM=batch build}"
: "${QCBOR:?set QCBOR to the installation prefix}"
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
[[ -f "$OUT/gpu/batch.enabled" && -f "$OUT/gpu/gcm.enabled" ]]
for kind in standard nested; do
    [[ ! -e "$OUT/control-$kind.csv" ]] || { echo "Control output already exists" >&2; exit 1; }
done
port=30400
for kind in standard nested; do
    trials=3
    driver=(scripts/compare_secure.py "$OUT")
    if [[ $kind = nested ]]; then
        trials=1
        driver=(scripts/secure_x25.py "$OUT" "$OUT/apps")
    fi
    for ((trial=1; trial<=trials; trial++)); do
        for mode in live gap; do
            port=$((port+10))
            python3 "${driver[@]}" gpu "$mode" "$OUT/control-$kind.csv" \
                --trial "$trial" --port "$port" --scalar-control
        done
    done
done
