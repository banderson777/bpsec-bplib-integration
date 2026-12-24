#!/usr/bin/env bash
# Build a temporary Linux cFS benchmark without modifying the source submodules.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
: "${OUT:?set OUT to a fresh absolute directory}"
: "${RUST_REPO:?set RUST_REPO to the Rust checkout}"
: "${QCBOR:?set QCBOR to the QCBOR installation prefix}"
: "${MLIB:?set MLIB to the directory containing m-core.h}"
[[ $OUT = /* && $RUST_REPO = /* && $QCBOR = /* && $MLIB = /* ]]
[[ ${GPU_GCM:-0} =~ ^(0|1|batch|streams|pipeline)$ ]] || { echo "GPU_GCM must be 0, 1, batch, streams or pipeline" >&2; exit 2; }
[[ ${LARGE_SEGMENTS:-0} =~ ^[01]$ ]] || { echo "LARGE_SEGMENTS must be 0 or 1" >&2; exit 2; }
if [[ ${LTP_FIVE:-0} == 1 ]]; then
    export LTP_DIRECT=1
fi
S="$OUT/src"
mkdir "$S"
tar --exclude=.git --exclude=__pycache__ --exclude=BSL/build --exclude=BSL/testroot \
    -cf - BSL bpnode bplib cfs-bundle cfs-buildconfig demo integration scripts | tar -xf - -C "$S"
export CARGO_TARGET_DIR="$OUT/target" CMAKE_PREFIX_PATH="$QCBOR"
export LD_LIBRARY_PATH="$S/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
export CPATH="${JANSSON_HEADER:-/usr/include}:$MLIB"
jansson=()
if [[ -n ${JANSSON_HEADER:-} ]]; then
    jansson=(-DJANSSON_HEADER="$JANSSON_HEADER" -DJANSSON_LIB="${JANSSON_LIB:?set JANSSON_LIB}")
fi
(
cd "$S"
# This disposable native mission accepts one 1 MiB record plus its 40-byte
# header. Resize the pool and all tasks that can nest record-sized buffers.
if [[ ${LARGE_SEGMENTS:-0} = 1 ]]; then
    python3 scripts/large_mission.py
fi
# Opt in only for the dedicated LTP receiver experiment.
if [[ ${LTP_OVERLAP_SYNC:-0} == 1 ]]; then
    [[ ${LTP_DIRECT:-0} == 1 ]]
    grep -q 'option(BPNODE_LTP_OVERLAP_SYNC ' bpnode/CMakeLists.txt
    echo 'set(BPNODE_LTP_OVERLAP_SYNC ON CACHE BOOL "Overlap LTP file syncs" FORCE)' >>cfs-buildconfig/global_build_options.cmake
fi
# Keep timing builds free of tracing. Diagnostic builds also need BPLIB_ORBIT_PROBE=1 at runtime.
if [[ ${CCS_TRACE:-0} == 1 ]]; then
    echo 'add_compile_definitions(BPLIB_LUNAR_TRACE=1)' >>cfs-buildconfig/global_build_options.cmake
fi
sed -i 's/entry->RetransmitTimeout = 30000;/entry->RetransmitTimeout = 1000; printf("WSL retransmit_ms=%u\\n", (unsigned)entry->RetransmitTimeout);/; /if (!published && !result) printf("DEMO segment=%u persisted/d' bpnode/fsw/src/bpnode_demo.c
sed -i 's/severity > LOG_DEBUG/severity > LOG_ERR/' BSL/src/bsl/dynamic/HostInterface.c
grep -q 'entry->RetransmitTimeout = 1000;' bpnode/fsw/src/bpnode_demo.c
grep -q 'severity > LOG_ERR' BSL/src/bsl/dynamic/HostInterface.c
mkdir -p BSL/testroot/usr/include
ln -s "$MLIB" BSL/testroot/usr/include/m-lib
cmake -S BSL -B BSL/build/default -DCMAKE_BUILD_TYPE=Release -DPROJECT_VERSION=0.0.0 \
    -DCMAKE_PREFIX_PATH="$QCBOR" -DMLIB_INCLUDE_DIR="$MLIB" \
    -Dqcbor_DIR="$QCBOR/lib/cmake/qcbor" "${jansson[@]}" \
    -DBUILD_UNITTEST=OFF -DBUILD_MOCK_BPA=ON -DBUILD_DOCS_API=OFF \
    -DBUILD_DOCS_MAN=OFF -DBSL_LOG_PLAINTEXT_ENABLE=OFF
cmake --build BSL/build/default -j8
if [[ ${LTP_DIRECT:-0} = 1 ]]; then
    # Apply the two-node lab fixture only inside the fresh benchmark copy.
    bash scripts/build_ltp_direct.sh
else
    GIT_DIR=/dev/null python3 demo/five_node.py build --build-dir "$OUT/native"
fi
)
if [[ ${LTP_DIRECT:-0} = 1 ]]; then exit 0; fi
if [[ ${LARGE_SEGMENTS:-0} = 1 ]]; then touch "$OUT/large.enabled"; fi
mkdir "$OUT/apps"
cc -std=gnu99 -O3 -Wall -Wextra -Iintegration \
    -Ibplib/{inc,cla/inc,ci/{eid,qm,mem,crc,time,rbt,em}/inc,bpa/ct/inc,aa/arp/inc} \
    -IBSL/src -I"$S/BSL/build/default/src" -isystem "$QCBOR/include" -isystem "$MLIB" \
    -isystem "${JANSSON_HEADER:-/usr/include}" scripts/x25_node.c integration/bplib_tcp_cla.c \
    -L"$S/BSL/build/default/src" -L"$QCBOR/lib" -lbsl_mock_bpa -lbsl_front -lbsl_dynamic \
    -lqcbor -pthread -ldl -lm -o "$OUT/apps/c"
cd "$RUST_REPO"
for arm in cpu gpu; do
    mkdir "$OUT/$arm"
    features=software,stcp
    if [[ $arm = gpu ]]; then
        features=software,stcp,gpu
        if [[ ${GPU_GCM:-0} != 0 ]]; then features+=,gpu-gcm; fi
    fi
    cargo build --locked --release --no-default-features --features "$features" \
        --example full_endpoint --bin custody_node --example x25_node
    cp "$CARGO_TARGET_DIR/release/examples/full_endpoint" "$CARGO_TARGET_DIR/release/custody_node" "$OUT/$arm/"
    cp "$CARGO_TARGET_DIR/release/examples/x25_node" "$OUT/apps/$arm"
    if [[ $arm = gpu && ${GPU_GCM:-0} != 0 ]]; then
        touch "$OUT/gpu/gcm.enabled"
        if [[ $GPU_GCM = pipeline ]]; then touch "$OUT/gpu/pipeline.enabled"; fi
        if [[ $GPU_GCM = streams || $GPU_GCM = pipeline ]]; then touch "$OUT/gpu/streams.enabled"; fi
        if [[ $GPU_GCM = batch || -f "$OUT/gpu/streams.enabled" ]]; then touch "$OUT/gpu/batch.enabled"; fi
    fi
done
