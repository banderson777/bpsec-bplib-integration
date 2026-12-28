#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Fresh native lab only. Never replace a live node, mission keys or databases.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
M="$HOME/dtn-moc"
B=$(realpath "${1:?native build directory}")
U=$(realpath "${2:?BSL build directory}")
QCBOR=$(realpath "${3:?QCBOR library directory}")
export MOC_HOME="$M"
[[ ! -e "$M/run" && ! -e "$M/lib" && ! -e "$M/samples" ]]
mkdir -p "$M"/{lib,samples}
flags="$B/cfs/native/default/apps/bpnode/CMakeFiles/bpnode.dir/flags.make"
# Reuse the generated flags from this trusted native mission.
mapfile -t options < <(sed -nE 's/^C_(DEFINES|INCLUDES) = //p' "$flags" | tr ' ' '\n' | sed '/^$/d')
gcc -shared -fPIC -O2 -Wall -Werror "${options[@]}" demo/moc/monitor.c -o "$M/moc.so"
head -c 9000 /dev/urandom > "$M/samples/segment-000000.ts"
PYTHONPATH=demo python3 - "$B" <<'PY'
import five_node, os, sys
from pathlib import Path
home = Path(os.environ['MOC_HOME'])
five_node.prepare(home/'run', Path(sys.argv[1]), home/'samples', 4096)
PY
cp -a "$U"/src/*.so* "$QCBOR"/*.so* "$B/integration/libbplib_bsl_security.so" "$M/lib/"
cmake -P demo/moc/strip.cmake
cp "$M/moc.so" "$M/run/node5/cf/"
echo 'CFE_APP, moc, Moc_Main, MOC, 65, 65536, 0x0, 0;' >> "$M/run/node5/cf/cfe_es_startup.scr"
cp demo/moc/{monitor.sh,start-stack.sh,units.sh,probe.py} "$M/"
