#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -eu
dst=${1:?absolute output directory}
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -f "$tmp"/{librecords.a,aux.rs,tcp.rs,memory.rs,tcpcl.rs,cla.o}; rmdir "$tmp"' EXIT
rust=${RUST_REPO:-../../../../bpsec-bplib-rust}
cla=${CLA_ROOT:-../../../integration}
cp aux.rs tcp.rs "$rust"/src/{tcpcl,memory}.rs "$tmp/"
echo 'include!("tcp.rs");' >> "$tmp/aux.rs"
rustc --cfg 'feature="tcpcl"' --edition=2021 --crate-name lunar_records --crate-type staticlib -C relocation-model=pic \
    -C panic=abort -O -D warnings "$tmp/aux.rs" -o "$tmp/librecords.a"
cc -std=gnu11 -O2 -fPIC -fvisibility=hidden -Istandalone -c "$cla/bplib_tcp_cla.c" -o "$tmp/cla.o"
build() {
    cc -std=c11 -O2 -fPIC -Wall -Wextra -Werror -Wl,-z,defs -pthread -Istandalone -I"$cla" \
        aux.c "$@" -lcrypto -lsqlite3
}
build -shared "$tmp/cla.o" -o "$dst/lunar_c.so"
build -shared -DRUST_RECORDS "$tmp/librecords.a" -Wl,--exclude-libs,ALL -ldl -lm -o "$dst/lunar_rust.so"
build -DADAPTER "$tmp/cla.o" -o "$dst/lunar_adapter"
build -DADAPTER -DSCENARIO -DBPNODE_ENABLE_EPP "$cla"/bplib_{spp,epp,ltp}_cla.c "$tmp/cla.o" -o "$dst/scenario_c"
build -DADAPTER -DSCENARIO -DBPNODE_ENABLE_EPP "$cla"/bplib_{spp,epp,ltp}_cla.c -DRUST_RECORDS "$tmp/librecords.a" -Wl,--exclude-libs,ALL -ldl -lm -o "$dst/scenario_rust"
cc -std=c11 -O2 -Wall -Wextra -Werror -fPIC -shared route.c -o "$dst/route_c.so"
rustc --edition=2021 -O -D warnings --crate-type cdylib route.rs -o "$dst/route_rust.so"
