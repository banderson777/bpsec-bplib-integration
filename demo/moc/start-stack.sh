#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Rootless bootstrap on the MOC user's session bus.
set -euo pipefail
cd "${MOC_HOME:-$HOME/dtn-moc}/cosmos"
export OPENC3_USER_ID=0 OPENC3_GROUP_ID=0
export DOCKER_HOST="unix://$XDG_RUNTIME_DIR/moc-podman.sock"
for _ in {1..30}; do
    if [[ -S "$XDG_RUNTIME_DIR/moc-podman.sock" ]]; then break; fi
    sleep 1
done
exec ../bin/docker-compose --env-file .env --env-file .env.local -p dtnmoc \
    -f compose.yaml -f compose.override.yaml up -d --pull never
