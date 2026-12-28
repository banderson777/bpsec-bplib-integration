#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Package only the public lab clip for loopback COSMOS. The bucket is readable without login.
set -euo pipefail
umask 077
: "${T:?use the successful run workspace}"
LAB=$(cd "$(dirname "$0")";pwd)
cd "$T"
export M="$HOME/dtn-moc" G=${MOC_STORE:-/var/tmp/dtn-moc-guest-28}
export PATH="$M/bin:$PATH" DOCKER_HOST="unix://$XDG_RUNTIME_DIR/moc-podman.sock"
export OPENC3_USER_ID=0 OPENC3_GROUP_ID=0
mp(){ podman --root "$G/storage" --runroot "$XDG_RUNTIME_DIR/moc-run" "$@"; }
dc(){ (cd "$M/cosmos";docker-compose --env-file .env --env-file .env.local -p dtnmoc -f compose.yaml -f compose.override.yaml "$@"); }
build_tool(){
 local dir="$1"
 mp run --rm --user 0:0 -v "$dir:/project:Z" -w /project --entrypoint gem docker.io/openc3inc/openc3-operator:7.7.0 build openc3-cosmos-lunarvideo.gemspec
}
tool_cli(){
 local dir="$1" action="$2"
 dc run --rm -T --no-deps -v "$dir:/openc3/local:z" -w /openc3/local openc3-cosmos-cmd-tlm-api ruby /openc3/bin/openc3cli "$action" /openc3/local/openc3-cosmos-lunarvideo-1.0.1.gem DEFAULT
}

cmp Houston-11-node.mp4 moon0/runtime/node11/output/ground-000000.ts
test "$(sha256sum Houston-11-node.mp4 | cut -d' ' -f1)" = 1a1eb8934cc072bdb14daa8f2bdb7390af56bdb722ac0e7cf38af1f478815e1e
if [[ -f helmet.webm ]];then
 # Only reuse the specific host conversion from this campaign.
 test "$(sha256sum helmet.webm | cut -d' ' -f1)" = d1e520f4aca8ab5bd3a8cc4c1e7f7c08c6e5d0cfa5efea8db5aaac137a411416
else
 ffmpeg -nostdin -xerror -threads 3 -i Houston-11-node.mp4 -c:v libvpx-vp9 -deadline realtime -cpu-used 5 -row-mt 1 -threads 4 -b:v 2500k -crf 28 -c:a libopus -b:a 96k helmet.webm
fi
mkdir tool
mkdir -p tool/tools/staticlunarvideo
cp "$LAB"/{plugin.txt,openc3-cosmos-lunarvideo.gemspec} tool/
cp "$LAB/index.html" tool/tools/staticlunarvideo/
python3 - <<'PY'
import json,pathlib
m=json.load(open('moon0/metrics.json'))
assert m['cosmos'] and m['sha256']=='1a1eb8934cc072bdb14daa8f2bdb7390af56bdb722ac0e7cf38af1f478815e1e'
p=pathlib.Path('tool/tools/staticlunarvideo/index.html')
p.write_text(p.read_text().replace('@DIGEST@',m['sha256']).replace('@SWITCHES@',str(len(m['contacts'])-1)).replace('@SECONDS@','%.2f'%m['delivery_s']).replace('@RATE@','%.3f'%m['mbps']))
PY
cp helmet.webm tool/tools/staticlunarvideo/

build_tool "$T/tool"
tool_cli "$T/tool" validate </dev/null
if [[ ${1:-} == --install ]];then
 tool_cli "$T/tool" load </dev/null
 curl -fsS http://127.0.0.1:2900/tools/staticlunarvideo/index.html | cmp - tool/tools/staticlunarvideo/index.html
 curl -fsS http://127.0.0.1:2900/tools/staticlunarvideo/helmet.webm | cmp - helmet.webm
fi
