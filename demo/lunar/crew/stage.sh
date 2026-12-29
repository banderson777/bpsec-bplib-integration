#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Stage a separate runtime. No pass directories, credentials or private keys.
set -euo pipefail
umask 077
LAB=$(cd "$(dirname "$0")/..";pwd)
M="$HOME/dtn-moc"
target=${1:?fresh absolute destination}
cd "${T:?path to completed crew build}"
test -d "$M/lunar-live"
test ! -e "$target"
test -s "$LAB/cameras/1.ivf" && test -s "$LAB/cameras/2.ivf" && test -s "$LAB/cameras/3.ivf"
nm -D src/build/native/integration/libbplib_bsl_security.so | grep ' T BPLib_BSL_InstallSuit$'
# Refuse a stale install from an earlier single-path build.
grep -aq LUNAR_ROUTING src/build/native/install/cpu1/cf/bplib.so
grep -aq LAB_DIRECT_EARTH src/build/native/install/cpu1/cf/bpnode.so
mkdir -p "$target/crew"
cp -a "$M/lunar-live" "$target/runtime"
cp -a src/build/native/install/. "$target/runtime/src/build/native/install/"
# The exported library can carry a build-tree DT_RPATH that overrides the staged QCBOR.
cmake -DROOT="$target/runtime" -P "$LAB/crew/relocate.cmake"
cp src/build/native/integration/libbplib_bsl_security.so "$target/runtime/src/build/native/integration/"
cp mission/target/rust_bpnode_app.so "$target/runtime/mission/target/"
cd "$LAB"
cp crew/{audit_custody,native,adaptive,camera,receiver,downlink,tracker,server,channel,uhd_results,compare_adaptive,compare_stalls,compare_fps,compare_downlink,compare_routes,compare_triple,diagnostics,test_adaptive}.py crew/pass.sh "$target/crew/"
cp crew/{flight.py,agency_video.py,agency.html,radio.py,check_links.py,audit_agency.py} "$target/crew/"
cp ../../docs/lunar-agencies.json "$target/crew/"
B="$T/src/build/native" C="$T/src" R="$T/rust" CARGO_TARGET_DIR="$T/mission/target" bash crew/build_flight.sh "$target/flight"
cp crew/{scenario.py,scenario_server.py,scenario_bridge.py,scenario.html,lunar-scenarios.service,compare_telemetry.py,watch_wall.py} "$target/crew/"
bash crew/build_aux.sh "$target"
cp -r cameras "$target/"
cp mission.py routing.py contact.py rtp.py "$target/"
rustc --edition=2021 -O -D warnings rtp_input.rs -o "$target/rtp_input"
cc -Wall -Wextra -Werror -std=c11 -O2 rtp_output.c -o "$target/rtp_output"
