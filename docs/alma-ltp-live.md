# Continuous-contact CPU cost on five encrypted LTP nodes

24 December 2026 UTC · [Main series](alma-ltp-live.csv) · [Rust controls](alma-ltp-live-control.csv) · [Worker counters](alma-ltp-live-workers.csv)

**Rust delivered 5.854 Mbit/s and C delivered 5.462 Mbit/s** during
continuous contact. Rust delivered 7.2% more application data per
second in this series while using 60.8% of one core across the five
processes versus 56.0% for C. C still used less CPU per delivered MiB.
Rust recovered in 4.286 s compared with 8.014 s for C. All twelve
trials passed byte comparison, restart checks where applicable, and
stable custody drain.

Against four same-session live controls on the prior Rust build
43f7b75, the updated median rose 5.1% from 5.571 Mbit/s. CPU time
per file fell 6.4% from 3.869 to 3.620 seconds and utilization fell
from 64.7% to 60.8%. Two prior controls preceded the main series and
two followed it. The final control used 6.318 CPU seconds and delivered
4.638 Mbit/s. It remains in the data. The guest's one-minute load
before main trials ranged from 0.73 to 1.51. Other projects on the
host could affect scheduling and storage. The ranges overlap, and
three rounds cannot establish a stable performance lead.

## Five-node results

| Contact | Build | Mbit/s | Range | First ms | Complete s | Drain s | Drain Mbit/s | Recovery s | CPU % | CPU s/MiB | PSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 5.462 | 4.567–5.543 | 137.5 | 6.143 | 6.145 | 5.461 | — | 56.0 | 0.847 | 104.64 / 119.43 |
| live | Rust | 5.854 | 5.215–5.938 | 58.2 | 5.732 | 5.735 | 5.851 | — | 60.8 | 0.905 | 12.33 / 21.27 |
| gap | C | 1.817 | 1.739–1.829 | 139.7 | 18.463 | 18.516 | 1.812 | 8.014 | 24.2 | 1.115 | 104.66 / 116.84 |
| gap | Rust | 2.336 | 2.257–2.345 | 58.5 | 14.364 | 14.368 | 2.335 | 4.286 | 32.2 | 1.152 | 12.33 / 24.63 |

| Build | Runs | Pre-restore CPU s | Recovery CPU s | Recovery CPU % | Recovery s | Total CPU s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C | 3 | 2.004 | 2.456 | 30.6 | 8.014 | 4.460 |
| Rust | 3 | 2.563 | 2.293 | 53.5 | 4.286 | 4.606 |

Each cell is a median of three alternating rounds except for the
rate range and highest sampled peak PSS. Goodput counts 4 MiB once
from release until EOF and every output file at its expected length.
First measures record zero. Drain includes the time to observe empty
custody stores. A further six seconds of stable drain are mandatory
and excluded from timing. The gap includes a ten-second outage.
Recovery runs from relaunching node 4 to complete output.

Aggregate process CPU covers the five nodes and replacement generations
through complete delivery. The controller is excluded. One fully
busy vCPU equals 100%. CPU seconds per MiB measures work per delivered
byte. Medians of ratios use the ratio in each trial. PSS is aggregate
proportional memory at readiness and sampled peak, in MiB. Sampling at
roughly 50 ms intervals can miss short peaks. See the [original method](alma-ltp-five.md)
and [recovery CPU accounting](alma-ltp-recovery.md).

## Bottlenecks and changes

A prior-build diagnostic using [sync counters](alma-ltp-sync-probe.md)
attributed 860 CPU ms to the three relay senders and 661 ms to their
data receivers out of about 3,585 ms across the path. Those workers
made 3,147 and 3,154 file synchronization calls respectively.
A separate instrumented transfer counted about 679 MB read and
440 MB written by all node processes. About 2.68 of 4.85 CPU seconds
were charged to the kernel. Parsing was frequent but comparatively
cheap. At node 3 the first 8,064 relay parse calls in the data receiver
accounted for roughly 12 CPU ms. Selecting the next frame took about
93 CPU ms in the sender over 1,024 calls. These are diagnostic
observations with thread CPU timers, excluded from the main series.

The [Rust change](https://github.com/banderson777/bpsec-bplib-rust/commit/aad3adb0977fa6e2b1207788ede8528922223f82)
addresses three costs.

* **Durable queue traffic.** Frequent small custody updates rewrite
  SQLite pages. Fresh, uncapped process-configured stores on protected
  LTP nodes now use 2,048-byte pages. Pilot runs with 1,024-byte pages
  needed more system calls. A wider queue index did not improve the
  pilot and was dropped. SQLite WAL, FULL synchronization, durable
  admission, retries and release boundaries are unchanged.
* **Receive work.** In-order LTP data now appends to the valid prefix.
  The first gap or overlap initializes a bounded coverage map for
  the entire prefix. Conflicts fail before any new bytes are counted.
  A complete checkpoint can report one full claim without scanning
  every byte. Durable admission still precedes a positive report.
* **Repeated application work.** Source sequence reservation caches
  the schema guard and increments the sequence in one prepared upsert.
  A failed first admission can roll back the table as well as the
  allocation. Verified custody processing decodes the destination
  once per candidate and reuses it for scope and acceptance. All
  existing signature, peer, lifetime and refusal checks still apply.

**Deployment impact.** Existing queue files retain their page size.
The improvement from smaller pages applies to new stores only. Set
`RUST_BPNODE_DB_CREATE_PAGE_BYTES` to `1024`, `2048` or `4096`
to choose explicitly. When `RUST_BPNODE_DB_MAX_PAGES` is configured
the default stays with SQLite. Check `PRAGMA page_size` before
calculating a page budget. See the
[Rust storage settings](https://github.com/banderson777/bpsec-bplib-rust/blob/aad3adb0977fa6e2b1207788ede8528922223f82/docs/ltp-custody.md)
for the scope of these variables.

## Separating the storage change

After the main run and its bracketing controls, we ran six more
continuous transfers in symmetric order. The labels in the worker
CSV are new1, old1, fixed1, fixed2, old2 and new2. Each row below
averages the two corresponding runs. We checked the database headers
before releasing each file. Both revisions used the same application
subscriber and segment sizes.

| Rust | Page bytes | Mbit/s | CPU s | CPU % | Read MiB | Written MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| prior | 4096 | 5.702 | 3.724 | 63.3 | 604.54 | 414.46 |
| current | 4096 | 5.706 | 3.732 | 63.2 | 557.96 | 411.69 |
| current | 2048 | 5.809 | 3.356 | 58.1 | 392.64 | 242.26 |

Using the same updated binary, 2 KiB pages reduced average bytes
written by 41.2%, bytes read by 29.6% and CPU seconds per file by
10.1% relative to 4 KiB. The tradeoff was more read and write calls.
At 4 KiB, the older and newer builds were effectively tied in CPU and
goodput. The small sample does not demonstrate an independent
end-to-end CPU saving from the reassembly and metadata changes.
The strongest evidence is for reduced I/O volume on new databases.

Read and written MiB sum per-thread Linux `rchar` and `wchar` deltas,
including buffered file operations. These counters measure bytes passed
through system calls. They do not measure physical disk traffic, WAL
size or network throughput. The worker CSV includes read and write
call counts, scheduler CPU time rounded to milliseconds, and system
CPU in clock ticks. Node 1 is the source, 5 the destination and relay
combines nodes 2–4. Linux truncates worker names. Snapshots were taken
just before release and just after complete delivery. These six runs
include snapshot overhead outside the delivery window. The main series
used the unchanged supervisor without the worker probe.

## Validation

C retained 27, 18 and 30 identities through restart and Rust retained
4, 6 and 7. No main trial logged a database lock or would-block error.
The interrupted Rust runs logged 98, 97 and 98 connection refusals.
At the first scan after EOF, 66, 57 and 70 records respectively were
still incomplete. Completion includes the final 0.208, 0.192 and
0.209 seconds. All other trials had every record at that scan.

Compared with the [previous session](alma-ltp-recovery.md), Rust
recovery took 0.341 s longer and CPU per MiB in the gap rose from
0.987 to 1.152 seconds. C's recovery also took longer. The additional
prior-build controls in this session covered continuous contact only,
so the gap figures do not isolate the effect of this change.

For every gap, the supervisor waited for delivery and drain of one
record, stopped node 4 and resumed the source. With at least four
durable custody IDs on node 3 it restarted that node on its databases.
All IDs had to survive restart and remain present just before node 4
returned. No second record could arrive during the outage. A separate
wrong-neighbor test delivered all nine records and kept all nine
offers pinned to the configured peer across retries. This exercises
process restart on XFS, without simulating power loss.

Ubuntu checks passed for the library (75), host custody (27), memory
(12), default plus EPP and LTP host (83), software LTP (18), EPP (22),
combined host (25), LTP with handoff batching (18) and Clippy. The
cross-version test recovered uncheckpointed WALs from the historical
SQLite 3.46.0 writer using SQLite 3.54.1 with the 2 KiB creation hint,
including a TCPCL restart. AlmaLinux release checks passed 66 library
and 25 host tests. The supervisor exercised the ignored file fixture
explicitly. The separate constellation scenario was outside this run.
The new tests cover gap repair, overlap conflicts, complete claims,
failed initial reservation, configuration limits and reopening both
page sizes with the opposite hint. Integration tests regenerate the
series and control tables and check the control order and worker data.

## Reproduction

Use integration 0275bd7 or this report revision with recursive
submodules (BPNode 228c576, BPLib 1dc6597, BSL 6dd7aea) and Rust
aad3adb. The final AlmaLinux Rust release host matched the
timed executable byte for byte after restricting an unused helper
to TCPCL builds.

The VM ran AlmaLinux 10.3 x86-64 on four vCPUs with inherited affinity,
XFS in /var/tmp, the kernel FIPS flag set to 1 and SELinux enforcing.
The guest processes ran in unconfined_t. This performance run does
not qualify the dedicated BPNode domain or a cryptographic provider.
Native C ran in cFS with LTP sync overlap. The release Rust CPU host
used software, EPP and LTP outside the cFE Software Bus. Both Rust
revisions used [up to eight deliveries per wake](alma-ltp-paired.md).

Each homogeneous path ran ipn:10 → 20 → 30 → 40 → 50 over four
IPv4 loopback LTP/UDP contacts. Each file had 1,024 records of
4,096 bytes plus authenticated EOF. The segment limit was 1,024
bytes. Fresh endpoint AES-256-GCM protection, independent per-hop
HMAC-SHA-512 custody signals and persistent custody remained enabled.
Custody retry, checkpoint and report timers were 1,000 ms. All 30 Rust
receiver starts checked the 64-slot default.

Follow the [AlmaLinux prerequisites](alma-ltp-mixed.md#reproduce-on-almalinux).
Set QCBOR, MLIB and any necessary JANSSON_HEADER and JANSSON_LIB.
Allow private user and IPC namespaces, child procfs reads and free
loopback ports. Run from the integration root.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
lab=$(mktemp -d /var/tmp/ltplive.XXXXXXXX)
mkdir "$lab/updated"
OUT="$lab/updated" LTP_FIVE=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$QCBOR/lib"
python3 scripts/compare_ltp_five.py --build "$lab/updated" --port 26000 --records 1024 --trials 3
python3 scripts/compare_ltp_five.py --build "$lab/updated" --port 26500 --check-peer
python3 scripts/compare_ltp_five.py --csv docs/alma-ltp-live.csv
python3 scripts/test_compare_ltp.py
```

Build Rust 43f7b75 with the same integration checkout and options in
`$lab/base`. For the four bracketing controls add that build's
src/BSL/build/default/src to LD_LIBRARY_PATH and use this command
with port bases 25100 and 25140 before the main run, then 26600
and 26640 afterward.

```bash
export LD_LIBRARY_PATH="$lab/base/src/BSL/build/default/src:$QCBOR/lib"
unshare --user --map-current-user --ipc -- python3 scripts/compare_ltp_five.py \
    --build "$lab/base" --port 25100 --records 1024 --index 1
```

For the six interleaved runs use the same command with fresh output
directories and ports 27000 to 27200 in steps of 40. Use the updated
build for new and fixed, and the prior build for old. For fixed only,
in a disposable copy of the driver set
`env["RUST_BPNODE_DB_CREATE_PAGE_BYTES"] = "4096"` immediately
after the call to `profile` in `start`. The driver clears inherited
mission settings. Before timing, verify the big-endian page size
at offsets 16–17 in each node's SQLite header. For the worker probe
sample `/proc/PID/task/TID/{comm,io,schedstat,stat}` at the same
two boundaries given above. Use field 1 of schedstat for CPU
nanoseconds and field 15 of stat for system ticks. Subtract the
initial values after grouping by node class and thread name.
