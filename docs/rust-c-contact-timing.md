# Why the Rust relay falls behind the C sink

12 December 2026. [Tested C pins](https://github.com/banderson777/bpsec-bplib-integration/commit/6bf6f25497513cda962cc80cc666ed41fa117251) | [Rust relay](https://github.com/banderson777/bpsec-bplib-rust/tree/a71067db040bcbdaec0f46459f22d8728b94e4df) | [Original test and build](custody-send-timing.md) | [Session measurements](validation-custody-send/contacts.jsonl) | [Sensitivity trials](validation-custody-send/sensitivity.csv)

The largest remaining delay was at the Rust 4 to C5 session boundary. Rust
accepted custody from C3 promptly. At egress it drained each batch, closed the
socket and reconnected while C5 was still finishing the previous contact.
The all-C relay sent the entire workload over one duplex session.

## Where the time went

These are the two final disk-backed pairs from the [sustained test](custody-send-timing.md).
Only relay 4 varied within each pair. The profile indicates the upstream Rust
signal format. Each arm delivered 512 byte-matched files plus EOF, with zero
custody remaining. Throughput divides file count by gate-to-drain time.
Publication p95 is measured from gate opening, so later files include time
waiting for source admission.

| Profile | Relay | Files/s | Drain s | Publication p95 s | C3 response p95 s | C3 to C5 p95 s |
|---|---|---:|---:|---:|---:|---:|
| CCSDS | Rust | 7.55 | 67.81 | 65.65 | 0.573 | 30.589 |
| CCSDS control | C | 13.90 | 36.85 | 33.31 | 2.318 | 1.062 |
| Legacy | Rust | 8.04 | 63.66 | 58.09 | 0.564 | 25.089 |
| Legacy control | C | 13.53 | 37.85 | 34.19 | 2.389 | 1.537 |

Match 513 subjects by C bundle ID on the same host monotonic clock.
C3 response runs from C3 acceptance to its first positive signal from
relay 4. C3 to C5 ends when C5 queues its positive custody signal. It
includes forwarding and storage at multiple nodes. Both percentiles use
nearest rank and include EOF. The two intervals overlap. The response can
arrive later than C5 admission because the relay can forward concurrently.

| Relay and profile | C5 contacts | Within s | Tail s | Gaps s | C5 span s | Reverse ACKs before last data read / total |
|---|---:|---:|---:|---:|---:|---:|
| Rust CCSDS | 17 | 14.09 | 29.30 | 23.66 | 67.05 | 1 / 20 |
| C control | 1 | 34.04 | 0.35 | 0 | 34.39 | 16 / 17 |
| Rust legacy | 18 | 8.46 | 29.49 | 24.87 | 62.82 | 0 / 18 |
| C control | 1 | 34.87 | 1.14 | 0 | 36.01 | 17 / 18 |

The three columns partition C5 elapsed time without double counting.

* **Within** sums the first through last TCPCL transfer start header read
  per contact. It includes any idle time and reverse traffic inside the burst.
* **Tail** sums the interval from each last header read to the final
  transfer ACK received by C5 for a reverse custody signal. It includes
  the last payload transfer, signal aggregation, processing and ACK.
* **Gaps** sums the time from each final reverse ACK to the next contact's
  first header read. This includes teardown, redial, any wait for work and
  first transfer startup. It excludes the final teardown.

Rust independently recorded 29.24 and 29.46 s in downstream custody
receives. Both runs saw 513 successful forward transfer ACKs, no failed
custody waits and no repeated offers. These Rust timings overlap the C5
measurements. The roughly 30 s aggregate is spread across contacts.
There was no evidence of a 30 s custody retransmission stall in either
final pair.

## Why a boundary costs time

1. [Rust egress](https://github.com/banderson777/bpsec-bplib-rust/blob/a71067d/examples/cfs_bpnode_app.rs#L1709-L1787)
   limits offers made over the entire session. A short queue or writer
   contention can also end a batch early. After sending, it services
   responses until all outstanding offers resolve, then returns and drops
   the socket. C5 [aggregates signals](https://github.com/banderson777/bplib/blob/16d2a47/bpa/ct/src/bplib_ct.c)
   using a size trigger and a 1000 ms time trigger checked by maintenance.
   A trigger is not an exact response deadline.
2. The [C adapter](../integration/bplib_tcp_cla.c) closes both the accepted
   socket and listener in `close_unlocked`. [BPNode](https://github.com/banderson777/bp/blob/fd441bc/fsw/src/bpnode_cla_in.c)
   listens again on contact startup. For every transition in the disk runs,
   the first new TCP connection succeeded but negotiation reset, then a
   connect was refused. This sequence is consistent with the old listener
   closing while a new connection is queued. Socket queue occupancy was
   not instrumented.
3. After a failed connect, [ContactRedial](https://github.com/banderson777/bpsec-bplib-rust/blob/a71067d/examples/cfs_bpnode_app.rs#L1905-L1944)
   defers the next attempt by 1000 ms by default. There were 16 resets
   and 16 refusals for CCSDS and 17 of each for legacy.

## Controlled follow-up on the same WSL2 host

Five sequential pairs used fresh private tmpfs run directories to limit
disk pressure. Each pair ran Rust first and then a fresh all-C control.
The two redial settings ran in both orders, with one half-batch trial.
Use comparisons inside this table only. File count and storage differ from
the disk-backed experiment. These are local loopback measurements without
simulated propagation, packet loss or competing network traffic.

Each arm sent 256 files (344128 bytes) and EOF using the same protected
five-node setup, rotating sizes, 32-source window, 8 files per feeder tick,
30 s custody retry, Rust passive target 256 and 30 s passive limit. The
upstream signal format was CCSDS. Only the Rust session limit or its redial
delay changed. No production timer changed.

| Trial | Limit | Redial ms | Contacts | Refusals | Gaps s | Mixed drain s | Mixed publication p95 s | C drain s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| batch32 | 32 | 1000 | 9 | 8 | 11.73 | 24.51 | 23.49 | 19.86 |
| batch16 | 16 | 1000 | 17 | 16 | 23.95 | 50.74 | 46.08 | 20.09 |
| redial100 | 32 | 100 | 9 | 28 | 6.44 | 20.99 | 18.77 | 19.96 |
| fast2 | 32 | 100 | 10 | 28 | 7.23 | 23.12 | 18.69 | 19.86 |
| base2 | 32 | 1000 | 9 | 8 | 11.63 | 25.19 | 23.98 | 19.85 |

All 2560 files matched byte for byte. The stopped-store audit verified
SQLite integrity and zero outstanding custody. No Rust subject was offered
twice and no custody wait failed. The largest C3 acceptance-to-response
time in the mixed arms was 0.205 s. Reducing the session limit doubled
elapsed time even though C3 admission took about 16.45 s in both trials.
At limit 32 the mean drain fell from 24.85 to 22.05 s with faster redial,
while refused connections increased 3.5 times. The two repeats provide
directional evidence only. The tmpfs tests cannot predict disk performance.

**Next change to test.** Reuse the duplex session and limit outstanding
custody offers with a rolling window. Refill slots after validated positive
custody signals, retain unconfirmed offers durably, and bound peer memory,
idle time and contact lifetime. Keep the existing retry policy on real
disconnects. Test lost signals, shutdown, slow peers and route changes
before deployment. Repeat both disk profiles with the same window and
check contact counts, byte identity, drain, p95 and stopped stores.
Reducing the global redial delay alone would increase pressure on recovering
peers and still leave the batch wait.

## Replay and audit

Complete the [build and disk comparisons](custody-send-timing.md#reproduction)
first. Keep the same Bash session, with the Rust repository as the current
directory. The launcher clears inherited Rust BPNode variables, so use
a private copy to inject the 100 ms override after environment filtering.
The copy points back to the same Rust build. The two launcher edits
below only affect this temporary launcher. Use a private executable tmpfs
with at least 1 GiB free. Keep the raw test directories private because
they contain test keys.

```bash
q=$(mktemp -d /dev/shm/bp-gap.XXXXXX)
cp examples/compare_native_relay.py "$q/"
sed -e 's/Path(__file__).resolve().parents\[1\]/Path.cwd()/' \
    -e '/env\[.RUST_BPNODE_TCPCL_SESSION_BUNDLES.\] =/a\    env["RUST_BPNODE_TCPCL_REDIAL_MS"] = "100"' \
    examples/check_five_node_source_restart.py > "$q/check_five_node_source_restart.py"
grep -q 'RUST_BPNODE_TCPCL_REDIAL_MS' "$q/check_five_node_source_restart.py"
trial() {
  native python3 -B "$4/compare_native_relay.py" "$c" "$b" --rust-first \
    --segments 256 --window 32 --batch 8 --timeout 265 --session-bundles "$2" \
    --ingress-bundles 256 --ingress-timeout-ms 30000 --ccs-format ccsds \
    --port-base "$3" --run-dir "$q/$1"
}
trial batch32 32 27842 examples
trial batch16 16 27826 examples
trial redial100 32 27875 "$q"
trial fast2 32 27890 "$q"
trial base2 32 27910 examples
pairs=("$q"/{batch32,batch16,redial100,fast2,base2})
python3 -B "$p/audit_drain.py" "$c" "$q/sensitivity.csv" "${pairs[@]}"
python3 -B "$p/contact_trace.py" --check "${pairs[@]}"
python3 -B "$c/docs/validation-custody-send/contacts.py" \
  "$lab"/final-{ccsds,legacy} "${pairs[@]}" > "$q/contacts.jsonl"
```

The [analyzer](validation-custody-send/contacts.py) checks complete C3 and C5
ID sets, positive signals, closed C5 contacts and Rust offer and ACK counts.
It assumes one source, no injected faults, one C5 peer and a shared host
clock. The JSON Lines output records seconds except for counts. C3 span
measures first to last acceptance. Rust arm, transfer ACK and custody wait
durations sum successful operations only. Dial and negotiation errors are
counts. Use the separate stopped-store audit for the delivery verdict.
