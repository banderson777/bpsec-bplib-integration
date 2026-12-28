#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copy a small runtime without private session data or test outputs.
set -euo pipefail
umask 077
cd "$T"
target=${1:-"$HOME/dtn-moc/lunar-live"}
mkdir "$target"
cp --parents -a src/build/native/install src/build/native/integration/*.so src/BSL/build/default/src/*.so* \
    qcbor/lib/*.so* src/demo/*.py src/scripts/*.py micro/build/posix/ud3tn micro/pyd3tn micro/python-ud3tn-utils \
    pylib mission/target/rust_bpnode_app.so rust/examples/cfs_bpnode_app.scr \
    rtp_input rtp_output moc.so suit.webm hub.py mission.py routing.py watch.py verify_live.py rtp.py contact.py start.sh pass.sh "$target/"
(cd "$target"; sha256sum suit.webm >source.sha256)
chmod 700 "$target/pass.sh"
du -sh "$target"
