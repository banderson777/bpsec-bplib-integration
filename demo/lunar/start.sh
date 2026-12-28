#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Launch only in the dedicated rootless COSMOS lab. Keep the previous monitor on until a player joins.
set -euo pipefail
umask 077
export LIVE_COSMOS=1 LIVE_RUN="${1:-live}" LUNAR_RTP=1 LUNAR_CUSTODY_WINDOW=${LUNAR_CUSTODY_WINDOW:-128}
export VIDEO="$T/suit.webm" RUST_BPNODE_TCPCL_TRACE=1 PREROLL_S=${PREROLL_S:-2.5}
[[ "$LIVE_RUN" =~ ^[a-zA-Z0-9_-]+$ ]]
cd "$T"
key="$LIVE_RUN"
test ! -e "$key"
test ! -e "$key.joined"
mp(){ podman --root "$G/storage" --runroot "$XDG_RUNTIME_DIR/moc-run" "$@"; }
exec 9>"$M/spp-test.lock"
flock -n 9
pid=$(mp inspect -f '{{.State.Pid}}' "$OP")
systemctl --user is-active --quiet dtn-moc
sed -e "s/previous = telemetry('CCSDS_SEQUENCE')/previous = telemetry('TIME_MONOTONIC_CNT')/" \
    -e "s/current != previous/(stamp := telemetry('TIME_MONOTONIC_CNT')) is not None and stamp != previous/" \
    "$M/probe.py" > "$T/fresh.py"
restore(){
 systemctl --user start dtn-moc
 stopped=0
 sleep 3
 python3 "$T/fresh.py"
}
stopped=0
cleanup(){
 for child in "${checkpid:-}" "${viewer:-}" "${hub:-}";do
    if [[ -n "$child" ]];then
      kill "$child" 2>/dev/null || :
      wait "$child" 2>/dev/null || :
    fi
 done
 if (( stopped )); then restore; fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM
python3 -u hub.py "$key" >"$key.hub" 2>&1 9>&- &
hub=$!
if [[ "${2:-}" != --manual ]];then
 python3 -u watch.py >"$key.browser" 2>&1 9>&- &
 viewer=$!
else
 echo "Open COSMOS → Lunar Live → Watch live within one minute."
fi
for k in {1..650};do
 if test -f "$key.joined";then break;fi
 kill -0 "$hub" || { tail -5 "$key.hub";exit 1; }
 if [[ -n "${viewer:-}" ]]; then kill -0 "$viewer" || { tail -5 "$key.browser";exit 1; }; fi
 sleep .1
done
test -f "$key.joined"
stopped=1
systemctl --user stop dtn-moc
(
 for mark in before after;do
  for k in {1..1200};do
   if test -f "$key/$mark";then
    python3 "$T/fresh.py" >>"$key/probes.log" && touch "$key/$mark.ok"
    break
   fi
   sleep .1
  done
 done
) 9>&- &
checkpid=$!
export CONTACT_BASE=${CONTACT_BASE:-40700}
if ! mp unshare nsenter -t "$pid" -n -- unshare --user --map-user=1001 --map-group=1001 --ipc --fork -- python3 -u "$T/mission.py" "$key" 11400621 4 > "$key.status" 2>&1 9>&-;then
 tail -8 "$key.status"
 exit 1
fi
wait "$checkpid"
checkpid=
cat "$key/probes.log"
restore
if [[ -n "${viewer:-}" ]];then
 wait "$viewer" || { tail -5 "$key.browser";exit 1; }
 viewer=
else
 touch "$key/manual.done"
fi
wait "$hub" || { tail -5 "$key.hub";exit 1; }
hub=
python3 verify_live.py "$key" "${2:-}"
