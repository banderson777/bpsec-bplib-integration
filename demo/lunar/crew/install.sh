#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Install alongside the single-camera tools without changing their runtime or telemetry.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
M="$HOME/dtn-moc"
G=${MOC_STORE:-/var/tmp/dtn-moc-guest-28}
test -x "$M/lunar-live/pass.sh"
target="$M/live-video"
test ! -e "$target"
test ! -e "$HOME/.config/systemd/user/lunar-video.service"
test -s cameras/1.ivf && test -s cameras/2.ivf && test -s cameras/3.ivf
mkdir -p "$target/crew"
cp crew/{camera,receiver,server,channel}.py crew/pass.sh "$target/crew/"
cp -r cameras "$target/"
cp mission.py contact.py rtp.py "$target/"
rustc --edition=2021 -O -D warnings rtp_input.rs -o "$target/rtp_input"
cc -Wall -Wextra -Werror -std=c11 -O2 rtp_output.c -o "$target/rtp_output"
export PATH="$M/bin:$PATH" DOCKER_HOST="unix://$XDG_RUNTIME_DIR/moc-podman.sock"
export OPENC3_USER_ID=0 OPENC3_GROUP_ID=0
mp(){ podman --root "$G/storage" --runroot "$XDG_RUNTIME_DIR/moc-run" "$@"; }
dc(){ (cd "$M/cosmos";docker-compose --env-file .env --env-file .env.local -p dtnmoc -f compose.yaml -f compose.override.yaml "$@"); }
build_tool(){
 local dir="$1"
 mp run --rm --user 0:0 -v "$dir:/project:Z" -w /project --entrypoint gem docker.io/openc3inc/openc3-operator:7.7.0 build openc3-cosmos-livevideo.gemspec
}
tool_cli(){
 local dir="$1" action="$2"
 dc run --rm -T --no-deps -v "$dir:/openc3/local:z" -w /openc3/local openc3-cosmos-cmd-tlm-api ruby /openc3/bin/openc3cli "$action" /openc3/local/openc3-cosmos-livevideo-1.0.0.gem DEFAULT
}

mkdir -p "$target/tool/tools/staticlivevideo"
cp crew/{plugin.txt,openc3-cosmos-livevideo.gemspec} "$target/tool/"
cp crew/index.html "$target/tool/tools/staticlivevideo/"
build_tool "$target/tool"
tool_cli "$target/tool" validate </dev/null
tool_cli "$target/tool" load </dev/null
curl -fsS http://127.0.0.1:2900/tools/staticlivevideo/index.html | cmp - crew/index.html
install -m 600 crew/lunar-video.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now lunar-video.service
systemctl --user is-active lunar-video dtn-moc
