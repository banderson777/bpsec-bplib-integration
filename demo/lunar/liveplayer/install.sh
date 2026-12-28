#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Install the local COSMOS iframe. Only the public qualification clip belongs in a static tool.
set -euo pipefail
umask 077
LAB=$(cd "$(dirname "$0")";pwd)
export M="$HOME/dtn-moc" G=${MOC_STORE:-/var/tmp/dtn-moc-guest-28}
export PATH="$M/bin:$PATH" DOCKER_HOST="unix://$XDG_RUNTIME_DIR/moc-podman.sock"
export OPENC3_USER_ID=0 OPENC3_GROUP_ID=0
mp(){ podman --root "$G/storage" --runroot "$XDG_RUNTIME_DIR/moc-run" "$@"; }
dc(){ (cd "$M/cosmos";docker-compose --env-file .env --env-file .env.local -p dtnmoc -f compose.yaml -f compose.override.yaml "$@"); }
build_tool(){
 local dir="$1"
 mp run --rm --user 0:0 -v "$dir:/project:Z" -w /project --entrypoint gem docker.io/openc3inc/openc3-operator:7.7.0 build openc3-cosmos-lunarlive.gemspec
}
tool_cli(){
 local dir="$1" action="$2"
 dc run --rm -T --no-deps -v "$dir:/openc3/local:z" -w /openc3/local openc3-cosmos-cmd-tlm-api ruby /openc3/bin/openc3cli "$action" /openc3/local/openc3-cosmos-lunarlive-${VERSION:-1.0.0}.gem DEFAULT
}

target="$T/player"
mkdir "$target"
base="$target/tools/staticlunarlive"
mkdir -p "$base"
cp "$LAB"/{plugin.txt,openc3-cosmos-lunarlive.gemspec} "$target/"
cp "$LAB/index.html" "$base/"
VERSION=1.0.1
if [[ $# == 1 ]];then
 python3 "$LAB/../verify_live.py" "$1"
 test "$(sha256sum "$1/received.webm"|cut -d' ' -f1)" = 4fc7758df5b72de04232cd0afaf28840431f91162d608c0fabe02b4450f85f2f
 cp "$1/received.webm" "$base/"
else
 # Fresh installation without the archived qualification recording.
 VERSION=1.0.0
 sed -i 's/id="replay"/id="replay" hidden/;s/ Replay last pass plays the recorded qualification run.//' "$base/index.html"
 sed -i 's/1.0.1/1.0.0/' "$target/openc3-cosmos-lunarlive.gemspec"
fi
build_tool "$target"
tool_cli "$target" validate </dev/null
tool_cli "$target" load </dev/null
curl -fsS http://127.0.0.1:2900/tools/staticlunarlive/index.html | cmp - "$base/index.html"
if [[ -f "$base/received.webm" ]];then
 curl -fsS http://127.0.0.1:2900/tools/staticlunarlive/received.webm | cmp - "$base/received.webm"
fi
