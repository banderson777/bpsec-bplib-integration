#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Require a clean private output tree. Existing production builds stay uninstrumented.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")/../.." && pwd)
cd "$src"
out=$(realpath -m "${1:?new campaign directory}")
mkdir "$out"
mkdir "$out/evidence"
tool=scripts/mcdc
export LC_ALL=C
export LD_LIBRARY_PATH="$src/BSL/build/default/src:$src/BSL/testroot/usr/lib64:$src/BSL/testroot/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
python3 -B "$tool/test_mcdc.py" -v
bash "$tool/build.sh" "$out" bsl
python3 -B "$tool/run.py" "$out" bsl
python3 -B "$tool/report.py" "$out" "$out/evidence/data" bsl security
for profile in plain ltp epp packet spp full pq; do
    bash "$tool/build.sh" "$out" "$profile"
    python3 -B "$tool/run.py" "$out" "$profile"
    python3 -B "$tool/run.py" "$out" "$profile" --flight --port "${BASE_PORT:-35200}"
    python3 -B "$tool/recovery.py" "$out" "$profile" "${RECOVERY_PORT:-39500}"
    python3 -B "$tool/secure.py" "$out" "$profile" "${SIGNED_PORT:-37800}"
    python3 -B "$tool/eid.py" "$out" "$profile"
    for suite in unit integration flight abi; do
        python3 -B "$tool/report.py" "$out" "$out/evidence/data" "$profile" "$suite"
    done
    if [[ $profile != pq ]]; then
        bash "$tool/flight.sh" "$out" "$profile"
        python3 -B "$tool/mission.py" "$out" "$profile"
        python3 -B "$tool/modules.py" "$out" "$profile"
        for suite in native module; do
            python3 -B "$tool/report.py" "$out" "$out/evidence/data" "mission-$profile" "$suite"
        done
    fi
done
python3 -B "$tool/score.py" "$out/evidence" --write
python3 -B "$tool/score.py" "$out/evidence"
