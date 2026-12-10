#!/usr/bin/env bash
# Run under the intended deployment account with a locally built native mission.
# Exit 77 means the required platform was unavailable. Other failures fail the test.
set -euo pipefail
if (( $# != 4 )); then
  echo "Usage: $0 NATIVE_BUILD PYTHON NEW_EVIDENCE_DIRECTORY EXPECTED_NODE_SELINUX_TYPE" >&2
  exit 2
fi
source /etc/os-release
if [[ $ID != rhel || ${VERSION_ID%%.*} != 9 || $(uname -m) != x86_64 ]]; then
  echo "Requires RHEL 9 x86_64" >&2; exit 77
fi
if [[ $(cat /proc/sys/crypto/fips_enabled) != 1 || $(getenforce) != Enforcing ]]; then
  echo "Requires booted FIPS mode and enforcing SELinux" >&2; exit 77
fi
root=$(cd -- "$(dirname "$0")/.." && pwd)
build=$(realpath -- "$1")
python=$(realpath -s -- "$2")
out=$(realpath -m -- "$3")
export BPNODE_TEST_SELINUX_DOMAIN=${4:?Expected SELinux type required}
umask 077
mkdir -- "$out"
exec > >(tee "$out/qualification.log") 2>&1
echo "$PRETTY_NAME"; uname -r; id -Z; getenforce
openssl version; openssl list -providers
"$build/integration/bsl_boundary_test" --require-fips
"$python" "$root/demo/test_security.py" "$build/integration/libbplib_bsl_security.so"
"$python" "$root/demo/test_custody_edges.py" mixed-security --build-dir "$build" --run-dir "$out/native"
ls -Z -- "$out/native/runtime/node1/video.key" "$out/native/integrity.key" "$out/native/runtime/node5/bplib-storage.db"
echo "PASS native C endpoint profiles, provider selection and enforcing deployment"
