#!/usr/bin/env bash
# Build the optional ION UDP peer in a new private directory on Linux.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd)
deps="$root/BSL/testroot/usr"
if [[ $# != 1 || ! -f "$deps/include/m-lib/m-array.h" ]]; then
    echo 'Run scripts/bootstrap.sh --build-only first, then scripts/build_ion.sh NEW_DIRECTORY' >&2
    exit 2
fi
mkdir -m 700 -- "$1"
cd -- "$1"
lab=$PWD
prefix="$lab/bsl"
jobs=${JOBS:-4}

# Fetch immutable revisions and refuse a different checkout.
fetch_source() {
    git init -q "$1"
    git -C "$1" fetch --depth=1 "$2" "$3"
    git -C "$1" checkout -q --detach FETCH_HEAD
    [[ $(git -C "$1" rev-parse HEAD) == "$3" ]]
}
fetch_source ion-src https://github.com/nasa-jpl/ION-DTN.git bf306f1fb233561fc248c1d07565b10e7ecb3fb0
fetch_source bsl-src https://github.com/NASA-AMMOS/BSL.git 3e536c49f1d19301b07d0e6b3874f905a7bcf4e7

# The shallow BSL checkout has no version tag for CMake's git describe.
cmake -S bsl-src -B bsl-build -G Ninja -DPROJECT_VERSION=2.0.1 \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$deps" \
    -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_INSTALL_LIBDIR=lib64 \
    -DBUILD_UNITTEST=OFF -DTEST_MEMCHECK=OFF -DBUILD_DOCS_API=OFF \
    -DBUILD_DOCS_MAN=OFF -DBSL_LOG_PLAINTEXT_ENABLE=OFF
cmake --build bsl-build --target install -j "$jobs"

# m-lib.pc in the staged testroot still advertises /usr/include/m-lib.
export CPATH="$deps/include/m-lib:$deps/include${CPATH:+:$CPATH}"
export PKG_CONFIG_PATH="$prefix/lib64/pkgconfig:$deps/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
export LD_LIBRARY_PATH="$prefix/lib64:$deps/lib64:$deps/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export LDFLAGS="-L$deps/lib64 -L$deps/lib/x86_64-linux-gnu ${LDFLAGS:-}"
cd ion-src
autoreconf -fi
./configure --prefix="$lab/ion" --disable-man-pages --with-bsl
grep -q '^#define USING_BSL 1' config.h
make -j "$jobs"
make install
echo "ION installed under $lab/ion with BSL under $prefix/lib64"
