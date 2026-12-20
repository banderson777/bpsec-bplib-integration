#!/usr/bin/env bash
# Use one WSL lab at a time. Each invocation keeps the private trial directories.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
: "${OUT:?set OUT to the build_secure.sh output directory}"
: "${QCBOR:?set QCBOR to the QCBOR installation prefix}"
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
case "${1:-}" in
    standard) trials=3; port=28400; driver=(scripts/compare_secure.py "$OUT") ;;
    nested) trials=1; port=29400; driver=(scripts/secure_x25.py "$OUT" "$OUT/apps") ;;
    *) echo "Usage: bash scripts/run_secure.sh standard|nested" >&2; exit 2 ;;
esac
csv="$OUT/$1.csv"
if [[ -e "$csv" ]]; then echo "Output already exists: $csv" >&2; exit 1; fi
for ((trial=1; trial<=trials; trial++)); do
    case "$trial" in
        1) order="c cpu gpu" ;;
        2) order="cpu gpu c" ;;
        3) order="gpu c cpu" ;;
    esac
    for mode in live gap; do
        for arm in $order; do
            port=$((port+10))
            python3 "${driver[@]}" "$arm" "$mode" "$csv" --trial "$trial" --port "$port"
        done
    done
done
