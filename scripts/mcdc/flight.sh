#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build native cFE modules with all five-node demo and unit-only code disabled.
set -euo pipefail
umask 077
root=$(realpath "${1:?campaign root}")
profile=${2:?transport profile}
src=$(cd "$(dirname "$0")/../.." && pwd)
cd "$src"
case "$profile" in plain|epp|ltp|packet|spp|full) ;; *) exit 2;; esac
work="$root/mission-$profile"
mkdir "$work"
cp -r "$root/$profile/mission" "$work/mission"
config="$work/mission/global_build_options.cmake"
sed -i 's/set(BPNODE_ENABLE_FIVE_NODE_DEMO ON)/set(BPNODE_ENABLE_FIVE_NODE_DEMO OFF)/;/^set(BPNODE_DEMO_SECURITY_LIBRARY /d' "$config"
grep -q '^set(BPNODE_ENABLE_FIVE_NODE_DEMO OFF)' "$config"
export GIT_DIR=/dev/null LC_ALL=C
export CFS_APP_PATH="$src:$src/bpnode/psp_mod:$src/cfs-bundle/apps:$src/cfs-bundle/libs:$src/cfs-bundle/psp/fsw/modules:$src/cfs-bundle/cfe/modules"
gcc --version >"$work/compiler.txt"
gcov --version >>"$work/compiler.txt"
cmake -S cfs-bundle/cfe -B "$work/cfs" -G 'Unix Makefiles' -DENABLE_UNIT_TESTS=OFF \
    -DSIMULATION=native -DMISSIONCONFIG=five_node -DMISSION_DEFS="$work/mission" \
    -DCMAKE_INSTALL_PREFIX="$work/install"
arch="$work/cfs/native/default"
cmake --build "$arch" --target bpnode bplib -j"${JOBS:-2}"
flags="$arch/apps/bpnode/CMakeFiles/bpnode.dir/flags.make"
if grep -Eq 'BPNODE_ENABLE_FIVE_NODE_DEMO|BPNODE_PQ|_UNIT_TEST_' "$flags"; then exit 1; fi
grep 'fcondition-coverage' "$flags"
