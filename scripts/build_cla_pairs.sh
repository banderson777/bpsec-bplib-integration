#!/usr/bin/env bash
# Run only in a disposable tree containing integration, bplib and a Rust export.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
mkdir pair-build
cc -std=gnu11 -O3 -Wall -Wextra -Werror -DBPNODE_ENABLE_EPP -DBPNODE_ENABLE_LTP \
    -Iintegration -Ibplib/{inc,cla/inc,ci/{eid,qm,mem,crc,time,rbt,em}/inc,bpa/ct/inc,aa/arp/inc} \
    scripts/cla_pair.c integration/bplib_{tcp,epp,ltp}_cla.c -pthread -shared -fPIC -Wl,-z,defs \
    -o pair-build/libpair.so
test ! -e rust/examples/cla_pair.rs
cp scripts/cla_pair.rs rust/examples/
cd rust
cargo rustc --locked --release --features epp,ltp --example cla_pair -- \
    -Lnative="$PWD/../pair-build" -ldylib=pair -Clink-arg='-Wl,-rpath,$ORIGIN'
cp "${CARGO_TARGET_DIR:-target}/release/examples/cla_pair" ../pair-build/
