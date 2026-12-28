#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Start the ground profile inside the COSMOS operator network namespace.
set -euo pipefail
umask 077
root=${MOC_HOME:-$HOME/dtn-moc}
store=${MOC_STORE:?Set MOC_STORE to the rootless MOC store directory}
pod=(podman --root "$store/storage" --runroot "$XDG_RUNTIME_DIR/moc-run")
if [[ ${1:-} != inside ]]; then
    pid=$("${pod[@]}" inspect -f '{{.State.Pid}}' dtnmoc-openc3-operator-1)
    [[ $pid =~ ^[1-9][0-9]*$ ]] || exit 1
    exec "${pod[@]}" unshare nsenter -t "$pid" -n -- unshare --user --map-user=1001 --map-group=1001 -- bash "$0" inside
fi
cd "$root/run/node5"
export BPNODE_DEMO_NODE=5 BPNODE_DEMO_PORT_BASE=35100 CFE_RAM_MOUNT=/ram5
export LD_LIBRARY_PATH="$root/lib"
exec ./core-cpu1 -C 5 -N node5
