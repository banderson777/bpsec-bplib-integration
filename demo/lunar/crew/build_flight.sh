#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build isolated flight modules from a prepared native crew mission.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")";pwd)
out=${1:?new absolute output directory}
[[ "$out" = /* && ! -e "$out" ]]
mkdir "$out"
tmp=$(mktemp -d)
trap 'cd "$here"; python3 -c "import shutil,sys; shutil.rmtree(sys.argv[1])" "$tmp"' EXIT
export here out tmp B R C
dir="$B/cfs/native/default/apps/bpnode"
flags="$dir/CMakeFiles/bpnode.dir/flags.make"
test -s "$flags"
cp -r "$R"/{Cargo.toml,Cargo.lock,src,crypto,examples,bpsec-kem,tests,cuda-gcm} "$tmp/"
python3 "$here/flight_build.py"
cd "$tmp"
cc -std=c11 -Wall -Werror -O2 -fPIC -DRUST_RECORDS -DSCENARIO -DFLIGHT -DBPNODE_ENABLE_EPP -I"$C/integration" -c "$here/aux.c" -o worker.o
cc -std=gnu11 -fPIC -O2 -DBPNODE_ENABLE_EPP -c "$C"/integration/bplib_{ltp,epp,spp}_cla.c
make -f examples/Makefile.cfs cfs_bpnode_app BPNODE_PROFILE=release RUST_TARGET_DIR="$CARGO_TARGET_DIR" \
    BPNODE_PAUSE=0 BPNODE_STCP=0 BPNODE_TCPCL=1 CFE_FLAGS="$flags" \
    BPNODE_MODULE="$out/rust_bpnode_app.so" BPNODE_LINK="$tmp/worker.o $tmp/bplib_ltp_cla.o $tmp/bplib_epp_cla.o $tmp/bplib_spp_cla.o -lsqlite3"
cp "$tmp/examples/cfs_bpnode_app.scr" "$out/"
