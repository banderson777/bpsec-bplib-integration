# Late custody acceptances on the encrypted five-node route

20 December 2026 | Ubuntu WSL | [Standard data](wsl-custody-replay.csv) | [Application data](wsl-custody-replay-x25.csv) | [Diagnostic counts](wsl-custody-trace.csv)

**All 24 transfers passed. The eight C transfers logged zero custody sequence
lookup errors**, down from [89 in the original comparison](wsl-secure.md#c-custody-signal-diagnostics).
The fix recognizes a late acceptance only when the sender has evidence for
the exact stream and sequence. It leaves retransmission and release timing intact.

## Why the lookup failed

The old C handler recognized a duplicate while the transferred bundle
still had a custody database entry. After storage cleanup removed that entry,
the same acceptance produced `BPLIB_NOT_FOUND_ERR` (−17). A one-second
retransmission timer can expire while the next hop is batching signals for
one second. The receiver then queues another acceptance for the same offer.
In one live trace, node 3 assigned stream 1, sequence 248, committed its
release, then reported it missing 2.162 seconds after the commit. Node 4
had queued two acceptances for that offer.

A second path appeared during the outage. Node 4 forwarded the first
segment, then stopped before node 5's delayed acceptance arrived. On
restart, node 4 recovered pending custody from SQLite, but the old stream
mapping was gone. The acceptance for stream 1, sequence 0 arrived before
the bundle was assigned stream 3, sequence 0. Only the new offer's own
acceptance could release it.

The 89 historical log entries counted collections with errors. A collection
can contain many sequence numbers and the old log did not identify each
missing member. We reproduced both paths with separate instrumented runs
and checked the sender's assignments and commits against the next hop's
queued signals by bundle ID, stream and sequence. The traces explain the
failure mechanism without claiming to classify each historical event.

| Build | Contact | Assignments | Committed releases | Late after commit | From earlier boot | Error events |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Original | Live | 4,104 | 4,104 | 822 | 0 | 35 |
| Original | Gap | 4,102 | 4,100 | 663 | 1 | 2 |
| Fixed | Live | 4,100 | 4,100 | 42 | 0 | 0 |
| Fixed | Gap | 4,102 | 4,100 | 716 | 1 | 0 |

The two late columns count individual lookups, including repeats. The
original produced 1,486 misses in 37 events. The fixed build recognized
759 late acceptances without a second release. Counts vary with scheduling.
These four diagnostic runs are separate from the benchmark.

## What changed

* [BPLib 35eb816](https://github.com/banderson777/bplib/commit/35eb816c909ba365d3fbf464db992e94c90e3bac)
  records exact sequence bits under the custody lock after a successful
  storage commit. A live entry always wins. Only an included acceptance
  (disposition 1) with a missing entry and an exact history match is a
  no-op. It cannot release another bundle, update storage or decrement
  custody twice. Unknown sequences, refusals and storage errors keep
  their existing handling. Each of 256 tagged slots covers 64 numbers.
  A tag collision evicts the old group.
* [BPNode fc8cba2](https://github.com/banderson777/bp/commit/fc8cba2c1933c996ffc4d1445fae546b73f8ae5c)
  records successful new offers in a private per-node `custody-offers`
  file, capped at 4,096 records (81,920 bytes). Startup loads complete
  CRC-checked records within the persistent stream allocator's watermark
  as retired history only. SQLite remains authoritative for pending
  custody. CRC detects accidental damage and provides no authentication.
  Keep the file with its private node state. No per-offer sync is required.
  Eviction, file loss or failed writes can still leave an old signal
  unrecognized. They cannot authorize a release.

Rebuild both C components together because the custody context layout
changed. The Rust checkout remained at
[afe940b](https://github.com/banderson777/bpsec-bplib-rust/commit/afe940b).

## Timed comparison

The [original host, encryption profile, clocks and workload](wsl-secure.md#workload-clocks-and-custody-checks)
were retained. Five local processes used four STCP links and persistent
SQLite custody. Endpoints used fresh keys with HMAC-SHA-512 and AES-256-GCM.
C used a 1,000 ms retransmission timer and signal trigger. Rust retried
one second after a forwarding failure, with a separate 10-second socket
deadline. Gap trials stopped node 4 for at least ten seconds and restarted
node 3 with pending custody. Recovery runs from the node 4 restart request
to verified EOF. CPU % sums the five processes, with 100% equal to one core.

### Standard encrypted mission

Each cell reports medians of three 4 MiB transfers in rotating order.
Range gives minimum and maximum throughput. The GPU build has no eligible
payload CRC in this profile. Neither Rust build offloads encryption.

| Contact | Build | KiB/s | Range | First ms | EOF s | Drained s | CPU % | CPU s/MiB | Recovery s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 652.0 | 641.7-663.0 | 123.8 | 6.282 | 6.587 | 59.2 | 0.930 | - |
| live | Rust CPU | 615.1 | 590.7-638.7 | 36.4 | 6.659 | 6.661 | 20.6 | 0.335 | - |
| live | Rust GPU build | 616.9 | 608.3-635.0 | 26.1 | 6.639 | 6.641 | 19.9 | 0.335 | - |
| gap | C | 259.5 | 257.9-260.6 | 135.5 | 15.782 | 16.189 | 35.2 | 1.390 | 5.424 |
| gap | Rust CPU | 252.1 | 242.8-255.7 | 31.3 | 16.249 | 16.251 | 7.9 | 0.320 | 6.200 |
| gap | Rust GPU build | 253.6 | 252.2-256.3 | 36.9 | 16.153 | 16.242 | 8.1 | 0.328 | 6.110 |

C's median rate rose from 641.7 to 652.0 KiB/s live and from 247.5 to
259.5 KiB/s with the outage. The small sample and host variability limit
any claim that the fix improved performance. Rust had lower first-segment
latency and used about a third of a CPU-second per MiB in both modes.

### Encrypted carriage of eight 1 MiB application bundles

One run per cell carried 2,049 padded segments. Only the GPU build used
CUDA, with two encode and eight receive-side CRC launches per run.
Serial throughput uses the original 8 MiB and includes both warmed
application stages. It excludes controller staging and reassembly.

| Contact | Build | Mission KiB/s | Encode ms | Check ms | Serial KiB/s | CPU % | Recovery s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 661.6 | 69.15 | 61.68 | 654.4 | 62.3 | - |
| live | Rust CPU | 601.7 | 30.07 | 18.72 | 599.2 | 20.4 | - |
| live | Rust GPU build | 581.4 | 13.69 | 2.67 | 580.5 | 19.3 | - |
| gap | C | 390.4 | 70.80 | 60.76 | 387.8 | 42.4 | 10.649 |
| gap | Rust CPU | 363.3 | 26.75 | 18.61 | 362.3 | 11.4 | 12.524 |
| gap | Rust GPU build | 370.4 | 11.90 | 3.11 | 369.9 | 11.3 | 12.082 |

Across both workloads, all 30,726 data segments matched the inputs. All
159 pending IDs sampled at 12 node 3 restarts survived (5–32 per restart).
Each transfer passed endpoint receipt and digest checks, five SQLite quick
checks, a six-second quiet interval and a final custody drain check. Rust
archived 20,500 frames including end records. A separate scan of all 120
node logs found zero BSC processing errors and zero offer history warnings.
The strict report check also rejected both original CSVs as expected.

## Checks and reproduction

All 45 integration tests passed. The three extended tests also passed
with AddressSanitizer, leak detection and UndefinedBehaviorSanitizer.

* `custody_regression` checks that failed indexing records no offer and
  retransmission records no second offer.
* `storage_error_ccs_ranges_regression` covers rollback, repeated
  acceptance before and after cleanup, mixed unknown ranges, another
  stream, refusal, history eviction and unchanged commit and custody counts.
* `demo_delivery_regression` checks recovery across bitmap boundaries,
  damaged and partial file records, future stream IDs, ring wrap and
  absence of any restored live mapping.

Use a recursive checkout of this revision. Follow the
[Ubuntu setup](wsl-secure.md#reproduce-on-ubuntu-wsl) through the environment
exports, including a fresh private `OUT` directory, the pinned Rust checkout,
QCBOR, m-lib and, where staged, Jansson. Keep all run directories private.
For the timed comparison and integration checks run the following commands
from the repository root.

```bash
set -eu
umask 077
unset CCS_TRACE BPLIB_ORBIT_PROBE
bash scripts/build_secure.sh
bash scripts/run_secure.sh standard
bash scripts/run_secure.sh nested
python3 scripts/report_secure.py --require-clean-ccs "$OUT/standard.csv"
python3 scripts/report_secure.py --require-clean-ccs --nested "$OUT/nested.csv"

export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
export CPATH="${JANSSON_HEADER:-/usr/include}:$MLIB:$QCBOR/include"
configure_tests() {
    cmake -S integration -DCFS_BUILD="$OUT/native/cfs" \
        -DBSL_BUILD="$OUT/src/BSL/build/default" \
        -Dqcbor_DIR="$QCBOR/lib/cmake/qcbor" "$@"
}
configure_tests -B "$OUT/reg"
cmake --build "$OUT/reg" -j2
ctest --test-dir "$OUT/reg" --output-on-failure --timeout 120
configure_tests -B "$OUT/san" \
    -DCMAKE_C_FLAGS="-fsanitize=address,undefined -fno-omit-frame-pointer -fno-pie" \
    -DCMAKE_EXE_LINKER_FLAGS="-no-pie"
cmake --build "$OUT/san" -j2 --target custody_regression \
    demo_delivery_regression storage_error_regression
ASAN_OPTIONS=detect_leaks=1 UBSAN_OPTIONS=halt_on_error=1 \
    ctest --test-dir "$OUT/san" --output-on-failure \
    -R '^(custody|demo_delivery|storage_error_ccs_ranges)_regression$'
```

For a separate diagnostic build, use the same dependencies and free ports.
The checker expects the private trial directory printed on the first line
of each controller log. The probe changes timing. Late counts can vary
or be zero on a particular run.

```bash
export OUT="$(mktemp -d)"
CCS_TRACE=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
for mode in live gap; do
    BPLIB_ORBIT_PROBE=1 python3 scripts/compare_secure.py "$OUT" c "$mode" \
        "$OUT/probe.csv" --port 30900 >"$OUT/$mode.log"
    python3 scripts/audit_custody_trace.py "$(head -1 "$OUT/$mode.log")"
done
```

For the original trace we used the pins in `df4ab94` with the same
compile definition and a `BPLAB("missing", ...)` probe immediately before
`NotFoundErr = true` in `bplib_ct_ccs.c`. It printed `sid`, `seq` and
`disp` in the same format as the current missing probe. Use `--baseline`
only on those pre-fix logs. The strict trace check rejects their misses.

To verify the published timings and regenerate both tables, run

```bash
python3 scripts/report_secure.py --require-clean-ccs docs/wsl-custody-replay.csv
python3 scripts/report_secure.py --require-clean-ccs --nested docs/wsl-custody-replay-x25.csv
```
