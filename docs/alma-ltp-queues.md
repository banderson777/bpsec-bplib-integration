# Rust custody response queue sizing on AlmaLinux

**Use 64 slots as a starting point for this workload.** It was the
smallest tested queue with no blocked replies, extra checkpoints or
gaps over 950 ms at either file size. All 84 transfers passed on
23–24 December 2026 UTC. Set this on each protected Rust LTP receiver
or relay before startup.

```bash
export RUST_BPNODE_LTP_REPLY_QUEUE=64
```

For Rust to Rust, moving from eight to 64 slots raised the 4 MB median
from 3.56 to 14.03 Mbit/s (3.94 times) and the 2 MB median from 4.94
to 13.77. Across both sizes, eight slots produced 28 blocked replies,
16 produced 12, and 32 produced five. The totals for extra checkpoints
and long gaps matched those counts. No C direction experienced these
events. The larger queues gave no consistent improvement over 64.
The experiment does not establish the minimum capacity between 32 and
64 or predict a slower, asymmetric return path.

At 4 MB the two Rust processes together used 27.7% of a vCPU at 64
slots versus 8.6% at eight, spending less time idle between retries.
Combined CPU cost fell 20.3% from 209.42 to 166.84 ms/MiB. Rust
receiver peak PSS was 5.37 MiB at 64 and 5.76 MiB at eight. Peak PSS
did not track queue capacity monotonically. The C to Rust 128-slot
cell reached 8.83 MiB and is retained. These are whole processes, so
the figures do not imply that allocating more slots saves memory.
There were 89 to 1,011 active samples per trial.

With 64 slots on the Rust receiver, 4 MB medians were 16.71 Mbit/s
for C to Rust and 14.03 for Rust to Rust. The C receiver controls
delivered 12.72 for C to C and 14.77 for Rust to C. Use the ranges
when comparing small differences on this shared host.

The subsequent [five-node qualification](alma-ltp-five.md) uses 64 slots by default. The eight-slot default described below applies to the earlier revision measured here.

## Scope

[Raw data in launch order](alma-ltp-queues.csv) covers 84 encrypted
transfers, 252,000,000 original application bytes, and three trials
per cell. Each size tests C and Rust CPU sources against a C receiver
and six Rust receiver capacities. C has no Rust reply setting. The
[earlier study](alma-ltp-secure.md) varied CPU placement and built
a separate enlarged receiver. Here one [Rust build](https://github.com/banderson777/bpsec-bplib-rust/commit/9781307ca0cba35f6a2adef1c7cb921658f31dba)
serves all capacities. The benchmark sets the environment on the
receiving Rust process only and checks the exact capacity in its startup
log before opening the file gate.

Each signed compressed custody signal (CCS) returns through a separate
LTP session. A full queue immediately returns WouldBlock. The node can
continue processing incoming traffic and regenerate a response from
durable state on retry. One additional response can be in flight.
Each waiting message retains its transfer memory lease. The existing
node memory limit applies independently of the slot count. The sender
still needs authenticated custody acceptance before retiring live offers.
The [configuration guide](https://github.com/banderson777/bpsec-bplib-rust/blob/9781307ca0cba35f6a2adef1c7cb921658f31dba/docs/ltp-custody.md#size-the-signed-custody-reply-queue)
covers the 1–1,024 range, the unchanged default of eight, and role checks.

### Reading the tables

* Mbit/s is median file goodput with the observed minimum and maximum.
  Count the original application bits once, divided by one million and
  elapsed seconds from file release through first observed source custody
  drain including EOF. Startup and final sink verification are excluded.
  The CSV also contains source UDP payload rates including protocol
  traffic. All accepted rows require reverse checkpoints, complete
  verified delivery, and a stable source drain after 100 ms.
* CPU is total process CPU time across threads divided by total measured
  wall time per cell. One busy logical processor is 100%. CPU ms/MiB
  combines both endpoints per 1,048,576 delivered bytes. Delays from
  retries can lower instantaneous utilization even while increasing cost
  per byte.
* PSS is **median ready / highest sampled active** proportional set size
  in MiB per endpoint. It divides shared pages among processes. The
  controller reads Linux smaps_rollup before release and then at most
  once every 10 ms while waiting for drain. RSS and sample counts are
  also recorded. Samples can miss short peaks. Neither PSS nor RSS
  isolates the channel allocation, measures disk usage or includes the
  entire OS. Compare within a direction because identical binaries can
  share pages. The controller runs separately and is excluded from CPU.
* Extra CP totals forward checkpoints beyond one per data record and EOF.
  Blocked totals receiver log messages reporting operation would block.
  The CSV also counts intervals over 950 ms. The workload uses no
  deliberate packet loss or interruptions.

## 4,000,000 application bytes

| Tx | Rx | Slots | Mbit/s | Range | Tx CPU % | Rx CPU % | CPU ms/MiB | Tx PSS MiB | Rx PSS MiB | Extra CP | Blocked |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | — | 12.72 | 12.63–13.65 | 12.1 | 8.8 | 135.16 | 21.33 / 24.95 | 21.33 / 22.79 | 0 | 0 |
| C | Rust | 8 | 15.56 | 13.28–16.37 | 17.5 | 12.6 | 169.07 | 22.12 / 25.70 | 5.14 / 7.20 | 0 | 0 |
| C | Rust | 16 | 15.56 | 15.52–16.99 | 18.0 | 12.6 | 160.40 | 22.17 / 25.81 | 5.17 / 7.24 | 0 | 0 |
| C | Rust | 32 | 15.66 | 15.56–17.19 | 18.2 | 12.7 | 161.28 | 22.03 / 25.70 | 5.16 / 7.18 | 0 | 0 |
| C | Rust | 64 | 16.71 | 16.10–17.21 | 19.1 | 13.3 | 163.05 | 22.03 / 25.71 | 5.14 / 7.28 | 0 | 0 |
| C | Rust | 128 | 16.98 | 16.89–17.00 | 19.1 | 12.9 | 158.08 | 22.10 / 25.66 | 5.13 / 8.83 | 0 | 0 |
| C | Rust | 256 | 16.08 | 15.97–16.08 | 18.4 | 13.1 | 165.13 | 22.09 / 25.70 | 5.17 / 7.08 | 0 | 0 |
| Rust | C | — | 14.77 | 13.51–15.00 | 10.3 | 9.5 | 115.28 | 5.22 / 11.01 | 22.03 / 23.50 | 0 | 0 |
| Rust | Rust | 8 | 3.56 | 2.92–4.00 | 4.7 | 3.9 | 209.42 | 3.57 / 8.59 | 3.51 / 5.76 | 21 | 21 |
| Rust | Rust | 16 | 6.51 | 6.26–6.94 | 7.9 | 5.9 | 177.29 | 3.58 / 8.70 | 3.53 / 5.99 | 8 | 8 |
| Rust | Rust | 32 | 10.13 | 7.61–10.63 | 11.2 | 7.8 | 171.89 | 3.57 / 8.92 | 3.52 / 6.09 | 4 | 4 |
| Rust | Rust | 64 | 14.03 | 13.41–14.40 | 18.3 | 9.4 | 166.84 | 3.57 / 7.73 | 3.52 / 5.37 | 0 | 0 |
| Rust | Rust | 128 | 14.20 | 11.70–14.26 | 19.0 | 9.7 | 181.68 | 3.58 / 7.86 | 3.54 / 5.37 | 0 | 0 |
| Rust | Rust | 256 | 13.52 | 13.43–13.63 | 17.5 | 9.2 | 166.03 | 3.57 / 7.82 | 3.57 / 5.32 | 0 | 0 |

## 2,000,000 application bytes

| Tx | Rx | Slots | Mbit/s | Range | Tx CPU % | Rx CPU % | CPU ms/MiB | Tx PSS MiB | Rx PSS MiB | Extra CP | Blocked |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C | C | — | 13.40 | 12.14–13.60 | 12.8 | 9.4 | 142.96 | 21.33 / 24.95 | 21.35 / 22.81 | 0 | 0 |
| C | Rust | 8 | 15.80 | 12.26–16.80 | 17.5 | 12.5 | 171.73 | 22.03 / 25.78 | 5.16 / 7.09 | 0 | 0 |
| C | Rust | 16 | 15.21 | 13.90–15.51 | 17.8 | 12.8 | 172.78 | 22.07 / 25.66 | 5.15 / 7.20 | 0 | 0 |
| C | Rust | 32 | 15.48 | 14.09–16.56 | 17.6 | 12.3 | 163.97 | 22.08 / 25.69 | 5.16 / 7.12 | 0 | 0 |
| C | Rust | 64 | 16.65 | 14.85–16.78 | 18.8 | 13.2 | 167.47 | 22.03 / 25.66 | 5.14 / 7.11 | 0 | 0 |
| C | Rust | 128 | 15.18 | 13.60–15.44 | 18.0 | 13.1 | 177.41 | 22.06 / 25.65 | 5.17 / 7.06 | 0 | 0 |
| C | Rust | 256 | 14.59 | 14.39–16.49 | 18.4 | 13.2 | 175.56 | 22.03 / 25.61 | 5.14 / 7.41 | 0 | 0 |
| Rust | C | — | 13.39 | 12.72–15.13 | 11.3 | 10.2 | 132.34 | 5.17 / 10.44 | 22.01 / 23.55 | 0 | 0 |
| Rust | Rust | 8 | 4.94 | 4.00–5.24 | 6.1 | 4.7 | 194.79 | 3.55 / 8.03 | 3.51 / 5.64 | 7 | 7 |
| Rust | Rust | 16 | 6.93 | 5.25–7.18 | 8.1 | 5.9 | 185.56 | 3.58 / 7.32 | 3.54 / 5.95 | 4 | 4 |
| Rust | Rust | 32 | 13.51 | 7.19–13.90 | 12.7 | 7.8 | 163.67 | 3.56 / 6.93 | 3.51 / 5.89 | 1 | 1 |
| Rust | Rust | 64 | 13.77 | 12.72–13.89 | 16.3 | 9.3 | 159.71 | 3.61 / 6.85 | 3.53 / 5.27 | 0 | 0 |
| Rust | Rust | 128 | 12.43 | 12.41–13.95 | 17.5 | 10.2 | 180.20 | 3.57 / 6.84 | 3.54 / 5.21 | 0 | 0 |
| Rust | Rust | 256 | 13.03 | 12.23–14.48 | 16.3 | 9.4 | 163.84 | 3.60 / 6.59 | 3.57 / 5.19 | 0 | 0 |

## Method and controls

The shared AlmaLinux 10.3 x86-64 VM had four vCPUs, XFS under /var/tmp,
FIPS kernel flag 1 and SELinux enforcing. Tests used an unconfined
guest account. This is a performance run outside the dedicated BPNode
domain. Both endpoints shared vCPU 2 while the controller ran on vCPU
0 (layout 2,2,0). Tests used private IPC namespaces and IPv4 loopback.
The driver rotates capacity order across rounds and alternates sender
and size order. Guest load before each transfer ranged from 0.32 to 1.36.
Other host work may influence these three-trial medians and ranges.

The native cFS C mission has LTP sync overlap enabled. The release Rust
software workers use the mixed file fixture without the cFE software
bus. The integration baseline was 1e6bd81, with BPNode 228c576,
BPLib 1dc6597 and BSL 6dd7aea. Files have 250 or 500 records of
8,000 application bytes with 40-byte headers, plus a separate EOF.
LTP segment data is capped at 1,024 bytes. Each transfer gets fresh
AES-256-GCM payload protection keys, HMAC-SHA-512 custody authentication
keys and persistent SQLite state. Custody, checkpoint and report timers
are all 1,000 ms. No GPU is used.

Two preliminary launches exposed harness issues. The Rust test runner
can prefix the startup line, and numeric zero is a valid sync duration.
The driver checks the capacity at the end of the line and validates
zero using the same representation as saved CSV data. The reported
series started fresh with both corrections. All [six compatibility transfers](alma-ltp-queues-compat.csv)
also passed with the original large-file driver using 64 records and
one trial. They are excluded from the tables. The legacy rust-wide
name now aliases rust-host when the runtime option is available. The
driver requests 256 slots for that control. Older Rust revisions still
use the two-binary fixture.

Rust tests passed for the library (69) and the native example with
LTP (15), EPP (20), and both features (22). The combined release suite
also passed on AlmaLinux. These counts overlap between feature builds.
The policy tests cover defaults, endpoints, relay, invalid capacities,
mixed settings and backpressure. Clippy passed for the combined host.
Offline integration checks cover both report tables, memory sampling
boundaries, role-specific environment cleanup, capacity limits, and
rejection of inconsistent timing and memory evidence.

## Reproduce

Use a clean recursive integration checkout and the [AlmaLinux dependencies](alma-ltp-mixed.md#reproduce-on-almalinux).
Use Rust 9781307 as linked above. Export QCBOR, MLIB and any private
Jansson paths. Check loopback port availability, CPU masks and read
access to child process smaps_rollup. A shorter list of unique
capacities, up to 16, is accepted. Use a fresh build directory for each
new sweep. The default layout matches this VM. Use `--layout inherit`
to keep the available CPU mask.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/ltp-queue.XXXXXXXX)
mkdir "$lab/base"
unset METER_LATE_CCS METER_SINK_SYNCS METER_SYNC_TRACE CCS_TRACE BPLIB_ORBIT_PROBE
OUT="$lab/base" LTP_DIRECT=1 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$QCBOR/lib"
python3 scripts/compare_ltp_queues.py --build "$lab/base" --port 28100 \
    --slots 8 16 32 64 128 256 --trials 3 --layout 2,2,0
python3 scripts/compare_ltp_queues.py --csv "$lab/base/queues.csv"
python3 scripts/compare_ltp_queues.py --csv docs/alma-ltp-queues.csv
python3 scripts/test_compare_ltp.py
```

Run Rust policy and channel tests from the matching Rust repository.
The ignored mixed file worker runs under the benchmark supervisor.

```bash
cargo test --locked --features ltp,epp --lib
for features in software,ltp software,epp software,epp,ltp; do
    cargo test --locked --no-default-features --features "$features" --example cfs_bpnode_app
done
```
