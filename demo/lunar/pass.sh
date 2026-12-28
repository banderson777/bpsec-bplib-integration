#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# No persistent network server. Stream only while this foreground lab command runs.
set -euo pipefail
umask 077
ROOT=$(cd "$(dirname "$0")";pwd)
export M="$HOME/dtn-moc" D="$HOME/dtn-8c1c832"
export G=${MOC_STORE:-/var/tmp/dtn-moc-guest-28} OP=dtnmoc-openc3-operator-1
export H=${HDTN_ROOT:-/var/tmp/cla85.ibbVg1Fv/core}
export C="$ROOT/src" R="$ROOT/rust" CARGO_TARGET_DIR="$ROOT/mission/target"
export B="$C/build/native" PATH="$ROOT/micro/build/posix:$M/bin:$PATH"
export LD_LIBRARY_PATH="$B/integration:$C/BSL/build/default/src:$ROOT/qcbor/lib:$D/deps/usr/lib64:$D/update92/prefix/usr/lib64"
export PYTHONPATH="$C/demo:$C/scripts:$ROOT/pylib:$ROOT/micro/python-ud3tn-utils:$ROOT/micro/pyd3tn:$D/bpsec-bplib-integration/.venv/lib/python3.12/site-packages"
export PYTHONDONTWRITEBYTECODE=1
test -x "$H/build/module/hdtn_one_process/hdtn-one-process"
(cd "$ROOT";sha256sum -c source.sha256)
T=$(mktemp -d /var/tmp/helmet.XXXXXXXX)
export T
echo "Private work directory $T"
if [[ "${1:-}" != --verify ]]; then
 # Manual playback needs no on-disk archive of the session keys.
 retire_run(){
   python3 - <<'PY'
import os, pathlib, shutil
p = pathlib.Path(os.environ["T"])
if (p.parent == pathlib.Path("/var/tmp") and p.name.startswith("helmet.") and
    p.resolve() == p and p.stat().st_uid == os.getuid() and not p.stat().st_mode & 0o077
    and shutil.rmtree.avoids_symlink_attacks):
    shutil.rmtree(p)
PY
 }
 trap retire_run EXIT
fi

for item in mission.py routing.py contact.py rtp.py hub.py watch.py verify_live.py rtp_input rtp_output moc.so suit.webm;do
 ln -s "$ROOT/$item" "$T/$item"
done
export CONTACT_BASE=${CONTACT_BASE:-$((38000+(RANDOM%12)*700))}
case "${1:-}" in
 --verify) bash "$ROOT/start.sh" live ;;
 "") bash "$ROOT/start.sh" live --manual ;;
 *) echo "Usage: bash pass.sh [--verify]";exit 2 ;;
esac
