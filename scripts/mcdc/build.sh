#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Configure a fresh per-profile build. Never write flags into the flight sources.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")/../.." && pwd)
out=$(realpath -m "${1:?new or existing campaign root}")
profile=${2:?bsl, plain, ltp, epp, packet, spp, full, or pq}
mkdir -p "$out"
dir="$out/$profile"
jobs=${JOBS:-2}
flags="-O0 --coverage -fcondition-coverage -fprofile-update=atomic -fprofile-abs-path"
export GIT_DIR=/dev/null LC_ALL=C
unset GCOV_PREFIX GCOV_PREFIX_STRIP
cd "$src"
case "$profile" in
  bsl|plain|ltp|epp|packet|spp|full|pq) ;;
  *) echo 'unknown profile' >&2; exit 2;;
esac
test "$(gcc -dumpversion | cut -d. -f1)" -ge 14
mkdir "$dir"
gcc --version >"$dir/compiler.txt"
gcov --version >>"$dir/compiler.txt"
if [[ $profile == bsl ]]; then
    cmake -S BSL -B "$dir" -G Ninja -DPROJECT_VERSION=0.0.0 -DCMAKE_BUILD_TYPE=Debug \
        -DCMAKE_PREFIX_PATH="$src/BSL/testroot/usr" -DCMAKE_INSTALL_PREFIX=/usr \
        -DBUILD_UNITTEST=ON -DTEST_MEMCHECK=OFF -DBUILD_DOCS_API=OFF -DBUILD_DOCS_MAN=OFF \
        -DBSL_LOG_PLAINTEXT_ENABLE=OFF -DCMAKE_C_FLAGS="$flags" -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
    cmake --build "$dir" -j"$jobs"
    exit
fi
test -f "$out/bsl/src/libbsl_front.so"
test -s build/native/mission/global_build_options.cmake
export CFS_APP_PATH="$src:$src/bpnode/psp_mod:$src/cfs-bundle/apps:$src/cfs-bundle/libs:$src/cfs-bundle/psp/fsw/modules:$src/cfs-bundle/cfe/modules"
ltp=OFF epp=OFF spp=OFF pq=OFF
case "$profile" in ltp|packet|full|pq) ltp=ON;; esac
case "$profile" in epp|spp|packet|full|pq) epp=ON;; esac
case "$profile" in spp|full|pq) spp=ON;; esac
if [[ $profile == pq ]]; then pq=ON; fi
args=(-DBSL_BUILD="$out/bsl" -DCFS_BUILD="$dir/cfs" -DCMAKE_C_FLAGS="$flags"
      -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DPython3_EXECUTABLE="$(command -v python3)"
      -DBPNODE_ENABLE_LTP="$ltp" -DBPNODE_ENABLE_EPP="$epp" -DBPNODE_ENABLE_SPP="$spp")
cmake -S integration -B "$dir/integration" "${args[@]}"
cmake --build "$dir/integration" --target bplib_bsl_security -j"$jobs"
cp -r build/native/mission "$dir/mission"
config="$dir/mission/global_build_options.cmake"
sed -i -e "s/set(BPNODE_ENABLE_LTP [A-Z]*/set(BPNODE_ENABLE_LTP $ltp/" \
       -e "s/set(BPNODE_ENABLE_EPP [A-Z]*/set(BPNODE_ENABLE_EPP $epp/" \
       -e "s/set(BPNODE_ENABLE_SPP [A-Z]*/set(BPNODE_ENABLE_SPP $spp/" \
       -e "s|^set(BPNODE_DEMO_SECURITY_LIBRARY .*|set(BPNODE_DEMO_SECURITY_LIBRARY \"$dir/integration/libbplib_bsl_security.so\")|" \
       -e '/BPLIB_STOR_HOST_GROUPS/d' -e '/BPLIB_STOR_INSERTBATCHSIZE=/d' "$config"
if [[ $ltp == ON ]]; then
    echo 'add_compile_definitions(BPLIB_STOR_INSERTBATCHSIZE=64 BPLIB_STOR_HOST_GROUPS=1)' >>"$config"
else
    echo 'add_compile_definitions(BPLIB_STOR_INSERTBATCHSIZE=1)' >>"$config"
fi
cat >>"$config" <<EOF
set(BPNODE_PQ $pq CACHE BOOL "BPK1" FORCE)
if(IS_CFS_ARCH_BUILD)
  set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
  add_compile_options($flags)
  add_link_options(--coverage)
endif()
EOF
cmake -S cfs-bundle/cfe -B "$dir/cfs" -G 'Unix Makefiles' -DENABLE_UNIT_TESTS=ON \
    -DSIMULATION=native -DMISSIONCONFIG=five_node -DMISSION_DEFS="$dir/mission" \
    -DCMAKE_INSTALL_PREFIX="$dir/install"
arch="$dir/cfs/native/default"
cmake --build "$arch" --target help >"$dir/targets"
mapfile -t targets < <(awk '$2 ~ /^coverage-(bpnode|bplib).*testrunner$/ {print $2}' "$dir/targets")
test "${#targets[@]}" -eq 39
cmake --build "$arch" --target bpnode bplib "${targets[@]}" -j"$jobs"
cmake -S integration -B "$dir/integration" "${args[@]}"
cmake --build "$dir/integration" -j"$jobs"
