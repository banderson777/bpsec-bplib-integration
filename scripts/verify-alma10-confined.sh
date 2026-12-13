#!/usr/bin/env bash
# Build a private runtime for this run. Domain transitions may discard LD_PRELOAD and LD_LIBRARY_PATH.
set -euo pipefail
source /etc/os-release
if [[ $ID != almalinux || ${VERSION_ID%%.*} != 10 || $(uname -m) != x86_64 ||
      $(cat /proc/sys/crypto/fips_enabled) != 1 || $(getenforce) != Enforcing ]]; then
    echo "Requires AlmaLinux 10 x86_64 with FIPS and enforcing SELinux" >&2
    exit 77
fi
root=$(cd -- "$(dirname "$0")/.." && pwd)
build=$(realpath -e -- "${1:-$root/build/native}")
python=${2:-$root/.venv/bin/python}
export PATH="$(dirname "$python"):$PATH"
export LD_LIBRARY_PATH="$root/BSL/testroot/usr/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export BPNODE_TEST_SELINUX_DOMAIN=bpnode_t BPNODE_ALMA_CONFINED=1
umask 077
out=$(mktemp -d "$HOME/bpnode-run-XXXXXXXX")
echo "Evidence: $out"
exec > >(tee "$out/qualification.log") 2>&1
echo "$PRETTY_NAME"
uname -r
id -Z
getenforce
cat /proc/sys/crypto/fips_enabled
openssl list -providers
chcon -t bpnode_lab_data_t "$out"
ram=/dev/shm/osal:RAM
mkdir -p -m 700 "$ram"
[[ -d $ram && -O $ram && ! -L $ram ]] || { echo "Expected a private OSAL directory owned by this account"; exit 1; }
chcon -h -t bpnode_lab_data_t "$ram"
runtime=$out/mission
lib=$runtime/lib
mkdir -p "$lib" "$runtime/install"
cp -R "$build/install/cpu1" "$runtime/install/"
cp -L "$root"/BSL/build/default/src/libbsl*.so.0 "$root"/BSL/testroot/usr/lib64/libqcbor.so.1 \
    "$build/integration/libbplib_bsl_security.so" /usr/libexec/coreutils/libstdbuf.so "$lib/"
patchelf --add-needed "$lib/libstdbuf.so" "$runtime/install/cpu1/core-cpu1"
for file in "$runtime"/install/cpu1/cf/*.so "$lib"/*.so*; do
    needed=$(patchelf --print-needed "$file")
    while IFS= read -r dep; do
        if [[ -f $lib/$dep ]]; then
            patchelf --replace-needed "$dep" "$lib/$dep" "$file"
        fi
    done <<< "$needed"
done
chcon -t bpnode_lab_lib_t "$lib"/*.so*
"$build/integration/bsl_boundary_test" --require-fips
"$python" "$root/demo/test_security.py" "$build/integration/libbplib_bsl_security.so"
"$python" "$root/demo/test_custody_edges.py" mixed-security --port-base 26500 \
    --build-dir "$runtime" --run-dir "$out/native"
ls -Z "$out/native/runtime/node1/video.key" "$out/native/integrity.key" "$out/native/runtime/node5/bplib-storage.db"
echo "PASS AlmaLinux confined five-node test"
