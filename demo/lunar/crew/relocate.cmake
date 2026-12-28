# SPDX-License-Identifier: Apache-2.0
# Use the staged loader path in pass.sh after the private build tree is removed.
file(RPATH_REMOVE FILE "${ROOT}/src/build/native/install/cpu1/cf/bplib.so")
