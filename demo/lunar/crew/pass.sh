#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# The camera service runs one shared pass in an isolated loopback network.
set -euo pipefail
umask 077
ROOT=$(cd "$(dirname "$0")/..";pwd)
export M="$HOME/dtn-moc" D="$HOME/dtn-8c1c832"
export L="$ROOT/runtime" LUNAR_INDEPENDENT=1
export H=${HDTN_ROOT:-/var/tmp/cla85.ibbVg1Fv/core}
export C="$L/src" R="$L/rust" CARGO_TARGET_DIR="$L/mission/target" B="$L/src/build/native"
export PATH="$M/bin:$L/micro/build/posix:/usr/local/bin:/usr/sbin:/usr/bin:/bin"
export LD_LIBRARY_PATH="$B/integration:$C/BSL/build/default/src:$L/qcbor/lib:$D/deps/usr/lib64:$D/update92/prefix/usr/lib64"
export PYTHONPATH="$ROOT:$C/demo:$C/scripts:$L/pylib:$L/micro/python-ud3tn-utils:$L/micro/pyd3tn:$D/bpsec-bplib-integration/.venv/lib/python3.12/site-packages"
export T="${1:?private test directory}" PYTHONDONTWRITEBYTECODE=1 LUNAR_RTP=1 LUNAR_CREW=3
export LUNAR_CUSTODY_WINDOW=128 CREW_SECONDS=${CREW_SECONDS:-180} VIDEO="$ROOT/cameras/1.ivf" CONTACT_BASE=20700
# A relay-only route with one or two spacecraft has genuine coverage gaps.
if [[ ${LUNAR_CONTINUOUS:-1} == 1 && ${LUNAR_ROUTING:-} =~ ^(single|multi)$ &&
      ${LUNAR_RELAYS:-3} -le 2 && -n ${LUNAR_OUTAGE_SLOTS:-} ]]; then
    export LUNAR_AUX_SLOTS="$LUNAR_OUTAGE_SLOTS"
fi
cd "$T"
for item in rtp_input rtp_output cameras;do ln -s "$ROOT/$item" .;done
export ROOT
store=${MOC_STORE:-/var/tmp/dtn-moc-guest-28}
exec podman --root "$store/storage" --runroot "$XDG_RUNTIME_DIR/moc-run" unshare \
  unshare --net -- bash -ec 'ip link set lo up; exec unshare --user --map-user=1001 --map-group=1001 --ipc --pid --fork --kill-child --mount-proc python3 -u "$ROOT/mission.py" pass 0 4'
