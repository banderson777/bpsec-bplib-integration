#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run in a dedicated idle AlmaLinux lab. Use disposable source copies.
set -euo pipefail
umask 077
LAB=$(cd "$(dirname "$0")";pwd)
: "${T:?set T to a fresh absolute workspace with src, rust and micro}"
[[ "$T" = "$(realpath "$T")" && "$T" = /* && "$T" != / && "$T" != "$HOME" && -d "$T/src" && ! -e "$T/src/.git" && ! -e "$T/rust/.git" && ! -e "$T/cbuild" ]]
cd "$T"
export T C="$T/src" R="$T/rust" M="$HOME/dtn-moc" D="$HOME/dtn-8c1c832"
export G=${MOC_STORE:-/var/tmp/dtn-moc-guest-28} OP=dtnmoc-openc3-operator-1
export H=${HDTN_ROOT:-/var/tmp/cla85.ibbVg1Fv/core}
export VIDEO=${VIDEO:-$D/bpsec-bplib-integration/client-test/moon-30s.mp4}
export QCBOR="$T/qcbor" MLIB="$C/BSL/deps/mlib" JANSSON_HEADER="$D/deps/usr/include" JANSSON_LIB=/lib64/libjansson.so.4
export CARGO_TARGET_DIR="$T/mission/target" CARGO_BUILD_JOBS=2 CMAKE_PREFIX_PATH="$QCBOR" B="$C/build/native"
export CPATH="$MLIB:$JANSSON_HEADER" LIBRARY_PATH="$D/deps/usr/lib64"
export HDLIB="$D/update92/prefix/usr/lib64"
export LD_LIBRARY_PATH="$B/integration:$C/BSL/build/default/src:$QCBOR/lib:$D/deps/usr/lib64:$HDLIB"
export PYTHONPATH="$C/demo:$C/scripts:$T/pylib:$T/micro/python-ud3tn-utils:$T/micro/pyd3tn:$D/bpsec-bplib-integration/.venv/lib/python3.12/site-packages"
export PATH="$T/micro/build/posix:$HOME/.cargo/bin:$PATH"
mp(){ podman --root "$G/storage" --runroot "$XDG_RUNTIME_DIR/moc-run" "$@"; }
test -x "$H/build/module/hdtn_one_process/hdtn-one-process"
test "$(sha256sum "$VIDEO" |cut -d' ' -f1)" = 1a1eb8934cc072bdb14daa8f2bdb7390af56bdb722ac0e7cf38af1f478815e1e
cp "$LAB"/{mission.py,routing.py,contact.py,lab.patch,test_lunar.py} "$T/"
cp "$LAB/verify_suit.rs" "$R/examples/"
(cd micro; ARCH=x86-64 make posix -j2)
python3 -m pip install --target="$T/pylib" protobuf==7.36.2 jsonschema==4.26.0
cd "$C";ls BSL/deps;cmake -S BSL/deps/QCBOR -B "$T/q" -DCMAKE_INSTALL_PREFIX="$QCBOR" -DBUILD_SHARED_LIBS=ON -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_BUILD_TYPE=Release >"$T/qlog" 2>&1 && cmake --build "$T/q" -j3 --target install >>"$T/qlog" 2>&1 || { tail -10 "$T/qlog";exit 1; };tail -4 "$T/qlog";ls "$QCBOR/lib"
cd "$T"
git apply --check lab.patch
git apply lab.patch
if [[ ${1:-} == --crew ]]; then
    git apply --check "$LAB/crew/independent.patch"
    git apply "$LAB/crew/independent.patch"
    git apply "$LAB/crew/multipath.patch"
fi
cd "$C"
mkdir -p BSL/testroot/usr/include
ln -s "$MLIB" BSL/testroot/usr/include/m-lib
(
cmake -S BSL -B BSL/build/default -DCMAKE_BUILD_TYPE=Release -DPROJECT_VERSION=0.0.0 -DCMAKE_PREFIX_PATH="$QCBOR" -DMLIB_INCLUDE_DIR="$MLIB" -Dqcbor_DIR="$QCBOR/lib/cmake/qcbor" -DJANSSON_HEADER="$JANSSON_HEADER" -DJANSSON_LIB="$JANSSON_LIB" -DBUILD_UNITTEST=OFF -DBUILD_MOCK_BPA=ON -DBUILD_DOCS_API=OFF -DBUILD_DOCS_MAN=OFF -DBSL_LOG_PLAINTEXT_ENABLE=OFF
cmake --build BSL/build/default -j3
GIT_DIR=/dev/null python3 demo/five_node.py build --build-dir "$B" --ltp --epp --spp
) > "$T/cbuild" 2>&1
tail -5 "$T/cbuild"
cd "$R"
make -f examples/Makefile.cfs cfs_bpnode_app BPNODE_PROFILE=release RUST_TARGET_DIR="$CARGO_TARGET_DIR" BPNODE_PAUSE=0 BPNODE_STCP=0 BPNODE_TCPCL=1 CFE_FLAGS="$B/cfs/native/default/apps/bpnode/CMakeFiles/bpnode.dir/flags.make" BPNODE_FLAGS="-DRUST_BPNODE_SOURCE=20 -DRUST_BPNODE_DEST=50 -DRUST_BPNODE_DELIVERY_MID=0x19F1" > "$T/rbuild" 2>&1 || { tail -14 "$T/rbuild"|cut -c1-180;exit 1; }
ls -l "$CARGO_TARGET_DIR/rust_bpnode_app.so"
cd "$C"
flags="$B/cfs/native/default/apps/bpnode/CMakeFiles/bpnode.dir/flags.make"
mapfile -t options < <(sed -nE 's/^C_(DEFINES|INCLUDES) = //p' "$flags" | tr ' ' '\n' | sed '/^$/d')
cc -shared -fPIC -O2 -Wall -Werror "${options[@]}" demo/moc/monitor.c -o "$T/moc.so"
cd "$T"
python3 test_lunar.py
if [[ ${1:-} == --crew ]]; then
    exit 0
fi
if [[ ${1:-} == --live ]]; then
    test -s "$T/suit.webm"
    cp "$LAB"/{rtp_input.rs,rtp_output.c,rtp.py,hub.py,watch.py,verify_live.py,test_media.py,start.sh,pass.sh,install.sh} .
    rustc --edition=2021 -O -D warnings rtp_input.rs
    cc -Wall -Wextra -Werror -std=c11 -O2 rtp_output.c -o rtp_output
    python3 test_media.py
    bash install.sh
    exit
fi
sed -e "s/previous = telemetry('CCSDS_SEQUENCE')/previous = telemetry('TIME_MONOTONIC_CNT')/" \
    -e "s/current != previous/(stamp := telemetry('TIME_MONOTONIC_CNT')) is not None and stamp != previous/" \
    "$M/probe.py" > "$T/fresh.py"
export LIVE_COSMOS=1
exec 9>"$M/spp-test.lock"
flock -n 9
pid=$(mp inspect -f '{{.State.Pid}}' "$OP")
systemctl --user is-active --quiet dtn-moc
restore(){
 systemctl --user start dtn-moc
 sleep 3
 python3 "$T/fresh.py"
}
trap restore EXIT
trap 'exit 130' INT TERM
systemctl --user stop dtn-moc
key=moon0
test ! -e "$T/$key"
(
 for mark in before after;do
  for k in {1..7200};do
   if test -f "$T/$key/$mark";then
    python3 "$T/fresh.py" >>"$T/$key/probes.log" && touch "$T/$key/$mark.ok"
    break
   fi
   sleep .1
  done
 done
) &
checkpid=$!
export CONTACT_BASE=40700
if ! mp unshare nsenter -t "$pid" -n -- unshare --user --map-user=1001 --map-group=1001 --ipc --fork -- python3 -u "$T/mission.py" "$key" 73764301 12 > "$key.status" 2>&1 9>&-;then
 kill "$checkpid" 2>/dev/null || :
 tail -8 "$key.status"
 exit 1
fi
wait "$checkpid"
tail -1 "$key.status"
cat "$key/probes.log"
trap - EXIT
restore
python3 test_lunar.py moon0/metrics.json
mkdir "$T/pins"
cd "$R"
cargo build --locked --release --no-default-features --features software,pq,tcpcl --example verify_suit >"$T/verifybuild" 2>&1 || { tail -12 "$T/verifybuild";exit 1; }
cd "$T/pins";"$CARGO_TARGET_DIR/release/examples/verify_suit"
cd "$T"
cmp "$VIDEO" moon0/runtime/node11/output/ground-000000.ts
cp moon0/runtime/node11/output/ground-000000.ts Houston-11-node.mp4
printf 'Verified replay input %s/Houston-11-node.mp4\n' "$T"
