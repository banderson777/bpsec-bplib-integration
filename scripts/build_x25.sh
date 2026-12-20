#!/usr/bin/env bash
# Build the three Linux workers in a fresh directory. See docs/wsl-x25.md.
set -eu
: "${OUT:?Set OUT to a fresh absolute output directory}"
: "${RUST_REPO:?Set RUST_REPO to the Rust checkout}"
: "${QCBOR:?Set QCBOR to the QCBOR installation prefix}"
: "${MLIB:?Set MLIB to the directory containing m-core.h}"
cd "$(dirname "$0")/.."
[[ $OUT = /* && $RUST_REPO = /* && $QCBOR = /* && $MLIB = /* ]]
export CARGO_TARGET_DIR="$OUT/target"
export LD_LIBRARY_PATH="$OUT/bsl/src:$QCBOR/lib:/usr/lib/wsl/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
jansson=()
if [[ -n ${JANSSON_HEADER:-} ]]; then
    jansson=(-DJANSSON_HEADER="$JANSSON_HEADER" -DJANSSON_LIB="${JANSSON_LIB:?Set JANSSON_LIB}")
fi
cmake -S BSL -B "$OUT/bsl" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_PREFIX_PATH="$QCBOR" -DMLIB_INCLUDE_DIR="$MLIB" \
    -Dqcbor_DIR="$QCBOR/lib/cmake/qcbor" "${jansson[@]}" \
    -DBUILD_UNITTEST=OFF -DBUILD_MOCK_BPA=ON -DBUILD_DOCS_API=OFF \
    -DBUILD_DOCS_MAN=OFF -DBSL_LOG_PLAINTEXT_ENABLE=OFF
cmake --build "$OUT/bsl" -j8
cc -std=gnu99 -O3 -Wall -Wextra -Iintegration \
    -Ibplib/{inc,cla/inc,ci/{eid,qm,mem,crc,time,rbt,em}/inc,bpa/ct/inc,aa/arp/inc} \
    -IBSL/src -I"$OUT/bsl/src" -isystem "$QCBOR/include" -isystem "$MLIB" \
    -isystem "${JANSSON_HEADER:-/usr/include}" \
    scripts/x25_node.c integration/bplib_tcp_cla.c \
    -L"$OUT/bsl/src" -L"$QCBOR/lib" -lbsl_mock_bpa -lbsl_front -lbsl_dynamic \
    -lqcbor -pthread -ldl -lm -o "$OUT/c"
cd "$RUST_REPO"
cargo build --locked --release --example x25_node
cp "$CARGO_TARGET_DIR/release/examples/x25_node" "$OUT/cpu"
cargo build --locked --release --features gpu --example x25_node
cp "$CARGO_TARGET_DIR/release/examples/x25_node" "$OUT/gpu"
