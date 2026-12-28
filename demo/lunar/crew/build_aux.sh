#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build same-architecture cFE libraries and external station companions.
set -eu
dst=${1:?absolute output directory}
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -f "$tmp/librecords.a"; rmdir "$tmp"' EXIT
rustc --edition=2021 --crate-name lunar_records --crate-type staticlib -C relocation-model=pic \
    -C panic=abort -O -D warnings aux.rs -o "$tmp/librecords.a"
build() {
    cc -std=c11 -O2 -fPIC -Wall -Wextra -Werror -Wl,-z,defs -pthread aux.c "$@" -lcrypto
}
build -shared -o "$dst/lunar_c.so"
build -shared -DRUST_RECORDS "$tmp/librecords.a" -Wl,--exclude-libs,ALL -ldl -lm -o "$dst/lunar_rust.so"
build -DADAPTER -o "$dst/lunar_adapter"
