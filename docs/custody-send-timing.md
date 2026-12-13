# C custody retry and sustained TCPCL delivery

12 December 2026. [Measurements](validation-custody-send/measurements.csv) · [Mixed contact traces](validation-custody-send/traces.json) · [Five-node runbook](five-node-video-test.md#native-custody-edge-tests) | [Rust to C throughput investigation](rust-c-contact-timing.md)

## Result

The old path started the response timer when a new bundle was stored or a
reloaded batch had entered the send queue. A socket could fail before the
peer acknowledged the transfer. In that case the sender could wait the full
30 seconds to try again. Queue residence also consumed time that should have
been available to a peer after successful transfer.

With the new code a protected transfer cut at byte 672 of 1344 returned
792.27 ms after the cut, 274.02 ms after the replacement handshake. The
test gated EOF until it saw the original primary block, required the same
upstream custody ID, prohibited partial publication, checked the reconstructed
file and required one completion and zero outstanding custody. These times
include local scheduling. They are observations on loopback.

## Transport and storage contract

* New records start eligible. The storage lock protects a connection-local
  SQLite TEMP reservation for each queued remote custody row. A second worker
  rechecks eligibility before taking a claim, even with an older load batch.
  A queue entry and its eventual sender own one attempt ticket. A late batch
  accounting pass cannot reset a completed attempt. A database reopen drops
  the volatile reservations. Rebuild BPLib, BPNode and the bridge together
  because the in-memory bundle now carries the ticket. The on-wire format
  and persistent schema are unchanged.
* The BPNode sender and standalone bridge pair `BPLib_CLA_EgressBegin` with
  `BPLib_CLA_EgressComplete` on success and failure. Finish after the socket
  lock is released. TCPCLv4 send success requires the final transfer ACK.
  STCP reports a completed local write. For compatibility the old
  `BPLib_CLA_Egress` interface has only a buffer handoff boundary.
* A successful send starts the full configured custody interval. Failure
  allows a new attempt after the lesser of 250 ms and the interval, subject
  to contact availability and the scheduler. This local pacing avoids a tight
  failure loop. If the final ACK itself was lost, the receiver may see a
  duplicate. Keep the original custody identity and its replay checks.
* The transfer ACK does not release custody. Positive custody acceptance or
  expiration ends retention. Temporary refusal leaves the scheduled deadline
  intact. Suppressed, expired, removed or already released rows cannot be
  rearmed by a stale completion. SQL failures are reported. No timer update
  is treated as a custody release.
* The initial fix added a durable SQLite update per completed offer. A
  receiving C worker often finished its one 1 ms recheck before the sender
  finished this update. In the trace, the next transfer then waited close
  to 200 ms for an ACK. The BPNode build setting
  `BPNODE_TCPCLA_BURST_RECHECKS` now defaults to 8. Each empty recheck after
  traffic yields 1 ms outside the dispatcher lock. Initial idle polls, errors
  and exhausted bit budgets return immediately. Set 1 for the earlier policy
  or 0 to disable follow-up polling.
* In the recheck-only CCSDS trial the sink queued EOF acceptance after the
  sender closed. The sink had been syncing the output directory for each
  validated segment. At EOF the demo now validates every byte, individually
  flushes and syncs reconstructed files and performs one directory barrier
  before publishing or reaccepting completion. Each individual data delivery
  and the completion marker still have their own durability checks. The
  measurements do not isolate the contribution of directory sync latency.

## Matched load

One local Ubuntu WSL2 host, native cFE processes, disk-backed Linux files
and SQLite, loopback TCPCLv4, no TLS or added delay, BIB and BCB at the
endpoints. The route was C1 → C2 → C3 → Rust4 or C4 → C5. The Rust release
build was [a71067d](https://github.com/banderson777/bpsec-bplib-rust/commit/a71067db040bcbdaec0f46459f22d8728b94e4df)
with TCPCL enabled and Pause excluded. The starting C integration was
537544a with BPLib 1ea0294b and BPNode 6730330. Each pair ran the mixed
chain first, then C, with fresh stores, identical inputs and tracing.
A continuously ready feeder used eight files per tick and a 32-bundle
source custody window. Each arm sent 512 files rotating through 1, 256,
1024 and 4096 bytes, totaling 688256 bytes, plus EOF. This is sustained
queue pressure across multiple Rust contacts, not a large-payload bandwidth
test. The 256-transfer passive target is soft during duplex replies.
The absolute passive limit was 30 s, outgoing budget 5 s and outgoing
limit 32. Custody retry was 30 s throughout.

| Case | Mixed drain s | C drain s | Mixed p95 s | Longest C3 wait s | Rust repeat offers |
|---|---:|---:|---:|---:|---:|
| Baseline, CCSDS | 90.34 | 36.81 | 57.93 | 30.670 | 1 |
| Completion timing only, CCSDS | 96.01 | 98.33 | 90.25 | 0.803 | 0 |
| With bounded rechecks, CCSDS | 92.14 | 34.98 | 60.25 | 1.184 | 1 |
| With bounded rechecks, legacy | 63.51 | 36.32 | 57.75 | 1.169 | 0 |
| Final CCSDS | 67.81 | 36.85 | 65.65 | 0.952 | 0 |
| Final legacy | 63.66 | 37.85 | 58.09 | 0.972 | 0 |

The independent audit matched all 6144 files from 12 arms and found zero
outstanding custody. The final legacy mixed run included two failed C3 sends
and 513 successful C3 sends. In both final runs C3 received every acceptance
before one second had elapsed from local acceptance, EOF was last, and Rust
reported zero failed custody waits and zero repeated offers.

The mixed CCSDS gate-to-drain time fell 24.9%, from 5.67 to 7.55 files/s.
Its p95 publication time increased 13.3% and Rust relay CPU rose from 1.49
to 2.03 s. All-C CCSDS drain was essentially unchanged while C4 CPU rose
from 0.98 to 1.40 s. The principal gain was in recovery. These single
observations do not establish a general speedup or a difference attributable
to encoding. The CSV reports fourth-process CPU seconds and sampled peak RSS
in MiB. Its trace field describes Rust timing. C probes ran throughout.

## Reproduction

Use the [native build prerequisites](five-node-video-test.md) and
[Rust comparison setup](https://github.com/banderson777/bpsec-bplib-rust/blob/a71067d/docs/validation/2026-12-12-c-interop/README.md#reproduction).
Set c, r, b and BSL_BUILD to absolute Linux paths for this checkout, the
Rust checkout, a new build directory and the prepared BSL build. Use
private run folders. Logs, databases, frames and test keys stay local.

```bash
set -eu
umask 077
lab=$(mktemp -d)
export CFLAGS=-O2 BPNODE_PAUSE=0 BPNODE_STCP=0 BPNODE_TCPCL=1 BPNODE_PROFILE=release
export LD_LIBRARY_PATH="$b/integration:$BSL_BUILD/src:$c/BSL/testroot/usr/lib/x86_64-linux-gnu"
cmake -S "$c/integration" -B "$b/integration" -DBSL_BUILD:PATH="$BSL_BUILD"
python3 -B "$c/demo/five_node.py" build --build-dir "$b" --orbit-trace
cmake -S "$c/integration" -B "$b/integration" -DCFS_BUILD:PATH="$b/cfs"
cmake --build "$b/integration" -j3
ctest --test-dir "$b/integration" --output-on-failure --timeout 90
native() {
  unshare -Urimpf --mount-proc sh -c 'sysctl -qw fs.mqueue.msg_max=2048 && exec "$@"' sh "$@"
}
cd "$r"
p=docs/validation/2026-12-12-c-interop
export BPLIB_ORBIT_PROBE=1 BPLIB_TRACE_EGRESS_CONTACT=0 BPLIB_TRACE_GROUND_CONTACT=0
compare() {
  native python3 -B examples/compare_native_relay.py "$c" "$b" --rust-first \
    --segments 512 --window 32 --batch 8 --timeout 265 --session-bundles 32 \
    --ingress-bundles 256 --ingress-timeout-ms 30000 --ccs-format "$1" \
    --port-base "$2" --run-dir "$lab/final-$1"
}
compare ccsds 27760
compare legacy 27770
python3 -B "$p/audit_drain.py" "$c" "$lab/results.csv" "$lab"/final-{ccsds,legacy}
python3 -B "$p/contact_trace.py" --check "$lab"/final-{ccsds,legacy}
native python3 -B "$c/demo/test_custody_edges.py" disconnect --build-dir "$b" \
  --run-dir "$lab/cut" --port-base 27750 --timeout 110
```

The trace checker requires no repeated Rust offers, failed downstream
custody waits or C3 waits above 25 s in the normal final profiles. The
separate drain audit reopens stopped stores, runs SQLite integrity checks,
validates exact receipts, hashes and bytes and verifies all outstanding
custody, retry, handoff, acceptance and authorization inventories are empty.
Durable replay history can remain.

## Negative controls and regression coverage

All 45 C integration tests passed with the native cFS include path enabled.
The deterministic timer tests cover queue delay, competing claims, failed
send pacing, the full interval after a successful retry, repeated refusals,
SQL statement and commit failures, stale completion, stop and release races,
and reopening a store while an offer is outstanding. BPNode tests exercise
bounded idle polling and fault injection before and after marker publication.

The following controls used isolated Linux tmpfs run directories due to
limited host disk space. They check behavior and are excluded from the
disk-backed performance comparison.

* With one deliberately dropped C5 signal per arm, the all-C chain took
  32.89 s and the mixed chain 34.39 s. The first repeat ACK at C4 followed
  the last original ACK by 30.49 s. Both arms delivered four files and EOF
  and drained completely. This distinguishes true signal loss from an
  interrupted send.
* With two injected storage refusals, upstream custody survived both
  failed transactions. Recovery required no restart of the affected contact.
* During the outage the 30 s test record expired after 31.097 s of observed
  elapsed time. Both longer-lived control records survived. Only the expected
  control file was published after reconnection.

The three native fault cases each passed a stopped-store check of all five
databases, with zero custodial rows and identical control bytes. To replay
the extra controls after the steps above, use fresh directories and run
them sequentially.

```bash
native python3 -B "$c/demo/test_custody_edges.py" storage --build-dir "$b" \
  --run-dir "$lab/storage" --port-base 27780 --timeout 110
native python3 -B examples/compare_native_relay.py "$c" "$b" --rust-first \
  --session-bundles 32 --segments 4 --ingress-bundles 256 --ingress-timeout-ms 30000 \
  --ccs-format ccsds --drop-first-ccs --run-dir "$lab/loss" --port-base 27790
python3 -B "$p/audit_drain.py" "$c" "$lab/loss.csv" "$lab/loss"
python3 -B "$p/contact_trace.py" --check "$lab/loss"
native python3 -B "$c/demo/test_custody_edges.py" expiration --build-dir "$b" \
  --run-dir "$lab/expiry" --port-base 27800 --timeout 110
```
