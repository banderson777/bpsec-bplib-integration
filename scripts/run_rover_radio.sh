set -euo pipefail
# Run from the integration root with the build and meter in the lab directory.
: "${T:?absolute lab directory}"
mkdir "$T/checked"
run_pair() {
    local arm=$1 profile=$2 port=$3 opts=()
    local key="$T/checked/$arm-$profile"
    if [[ $profile == fifo ]]; then opts+=(--fifo); fi
    for phase in restart negative live;do
        if [[ $phase == negative && $profile == fifo ]];then continue;fi
        rounds=1
        if [[ $phase == live ]];then rounds=3;fi
        python3 -u scripts/rover.py "$T/mission" "$T/hops.so" "$key-$phase.jsonl" --radio --port "$port" --rounds "$rounds" --arms "$arm" --modes "$phase" "${opts[@]}" >"$key-$phase.log" 2>&1 || { tail -14 "$key-$phase.log";return 1; }
        tail -1 "$key-$phase.log"
    done
}
run_pair C fifo 35000 & a=$!
run_pair C reserved 35200 & b=$!
run_pair Rust fifo 35400 & c=$!
run_pair Rust reserved 35600 & d=$!
failed=0
for pid in "$a" "$b" "$c" "$d";do wait "$pid" || failed=1;done
exit "$failed"
