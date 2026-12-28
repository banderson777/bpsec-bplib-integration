#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from the integration root in a dedicated, idle MOC lab.
set -euo pipefail
umask 077
M=${MOC_HOME:-$HOME/dtn-moc}
G=${MOC_STORE:?set private Podman store}
pod=(podman --root "$G/storage" --runroot "$XDG_RUNTIME_DIR/moc-run")
pid=$("${pod[@]}" inspect -f '{{.State.Pid}}' dtnmoc-openc3-operator-1)
work=$(realpath -m "${1:?fresh output directory}")
mkdir -m700 "$work"
flags="$B/cfs/native/default/apps/bpnode/CMakeFiles/bpnode.dir/flags.make"
mapfile -t options < <(sed -nE 's/^C_(DEFINES|INCLUDES) = //p' "$flags" | tr ' ' '\n' | sed '/^$/d')
cc -shared -fPIC -O2 -Wall -Werror "${options[@]}" demo/moc/monitor.c -o "$work/moc.so"
cc -shared -fPIC -O2 -Wall -Werror scripts/spp_meter.c -o "$work/meter.so"
exec 9>"$M/spp-test.lock"
flock -n 9
case "${SPP_REQUIRE_CLEAN:-0}" in
    0) extra=() ;;
    1) extra=(--require-clean) ;;
    *) echo 'SPP_REQUIRE_CLEAN must be 0 or 1' >&2; exit 1 ;;
esac
systemctl --user is-active --quiet dtn-moc
restore() {
    # systemd reports the process active before the cFE UDP listener binds.
    local before
    before=$(stat -c %s "$M/flight.log" || echo 0)
    systemctl --user start dtn-moc
    for _ in {1..150}; do
        if tail -c "+$((before+1))" "$M/flight.log" | grep 'MOC monitor ready' >/dev/null; then
            sleep 1
            python3 demo/moc/probe.py > "$work/restored.log" && return 0
            return 1
        fi
        sleep 0.2
    done
    echo "MOC did not regain a responsive monitor" >&2
    return 1
}
trap 'restore || exit 1' EXIT
systemctl --user stop dtn-moc
(
    for _ in {1..500}; do
        if [[ -e "$work/ready" ]]; then
            python3 demo/moc/probe.py > "$work/probe.log" && touch "$work/probed"
            for _ in {1..1100}; do
                if [[ -e "$work/delivered" ]]; then
                    python3 demo/moc/probe.py >> "$work/probe.log" && touch "$work/confirmed"
                    exit
                fi
                sleep 0.1
            done
            exit 1
        fi
        sleep 0.1
    done
    exit 1
) &
probe=$!
export PYTHONPATH="$PWD/scripts:${PYTHONPATH:-}"
if ! "${pod[@]}" unshare nsenter -t "$pid" -n -- python3 -u demo/spp_flight.py \
    "${extra[@]}" --work "$work" --native "$B" --rust "$R" --module "$CARGO_TARGET_DIR/rust_bpnode_app.so" \
    --monitor "$work/moc.so" --meter "$work/meter.so" --size "${2:-65536}" --batch "${3:-4}" --window "${4:-32}" \
    --ion-root "$I" --ion-source "$IS" --ion-libs "${IL:-}" 9>&-; then
    kill "$probe" 2>/dev/null || true
    exit 1
fi
wait "$probe"
cat "$work/probe.log"
