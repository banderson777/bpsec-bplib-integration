# SQLite commits and authenticated custody windows on AlmaLinux

26 December 2026 UTC · AlmaLinux 10.3 · four virtual CPUs · XFS · Apache-2.0

[All 816 matrix phases](alma-custody-windows.csv) · [Matrix evidence](alma-custody-windows.jsonl) ·
[Alternating LTP test](alma-custody-alternating.csv) · [Alternating evidence](alma-custody-alternating.jsonl) ·
[Native file runs](alma-custody-native.csv) · [Native repeat](alma-custody-native-repeat.csv) ·
[240 candidate paths and adapter gaps](alma-secure-coverage.csv)

**The strongest improvement came from keeping four durable offers outstanding.**
With one C or Rust relay pair running at a time, median encrypted LTP/UDP custody throughput
rose from 2.478 to 8.167 Mbps. The matrix uses two common Rust storage endpoints.
The separate native file trials exercise C cFS/BPLib storage and the Rust CPU host with their
own CLA and security code. The relay result cannot be assigned to C's database.

## What changed

* [C BPLib](https://github.com/banderson777/bplib/commit/7ca567dfacddcab82498f97ed35eb05b2b49c0be)
  reuses one private encoding buffer per admission group. It reserves the SQLite writer with
  `BEGIN IMMEDIATE` before reading for duplicates. This avoids upgrading a stale read snapshot
  while another writer commits. The configured busy timeout still applies. A pure release list
  with four or more entries updates up to eight authorized IDs per statement, with NULL tail
  padding. All chunks share the original transaction. Mixed timer operations keep their order.
* [Rust storage](https://github.com/banderson777/bpsec-bplib-rust/commit/cd1dab8f6dd23c1f0eb8ebebddb8f07e9483a6d2)
  hashes up to eight ready frames before acquiring the writer. A direct admission transaction
  now binds fresh frames, deadlines, ciphertext and authorized peer together. A separate strict
  operation retires up to 32 verified exact frames by ID, digest, live bytes and peer. Stale,
  duplicate or unauthorized members abort the whole release. Native LTP still uses staged
  dispatch. For a verified prefix without older offers and within the release cap it skips
  publishing indexes that the same commit would immediately remove. Undispatched data remains
  ineligible for acceptance.
* **Concurrency.** Independent producers can prepare work concurrently. SQLite still admits one
  writer per database. The fixture bounds outstanding custody offers, with serial submission to
  the adjacent relays. The database uses a single writer and the transport session
  count is unchanged. No worker waits for a socket inside a write transaction.
  WAL and synchronous FULL remain enabled. Existing native group defaults and all timers remain
  unchanged. C local enqueue can still precede persistence. Retain the input spool until commit.

## Interoperability and security

The [original matrix](alma-secure-relays.md) defines the paths, stock adapters, security controls,
clock boundaries and all 155 missing lab combinations. Both access sweeps ran 52 direct cases,
33 direct ION attempts and 33 encapsulated ION cases. The new build also ran 80 middle-link losses.
Every supported direction delivered encrypted data. Direct custody passed 52/85. All 33 direct ION
attempts still rewrote the custody request, so the test refused acceptance. Each failed grouped case
retained all four pending offers and all four retry records, with zero accepted at the sink.
The serial controls retained one pending offer and retry. The opaque fallback passed 33/33.
It provides end-to-end custody through the relays and does not enable native ION custody.

All 85 supported paths recovered from the access interruption and source crash, including 33 using
the wrapper. All 80 IPv4 link interruptions recovered. Five non-IP profiles had access loss only.
The driver isolates offers 33 and 34 as singletons so recovery compares the same one lost frame
and original one-second deadline. The grouped interrupted phase uses sizes 1, 1, 4, 4, 4, 2.
Restart verifies saved ciphertext, pending identity and due time. This outage test does not crash
the source with four pending offers. A separate file-backed test checks concurrent writers and reopen.

The source encrypts with AES-256-GCM. Only the destination decrypts. The destination checks every
bundle and commits the full group before returning individual full-scope HMAC-SHA-512 BIB-protected
CCS messages on separate UDP. The source checks MAC, identities, lifetime, sequence and disposition
before one peer-bound release. Negative ciphertext and CCS tests and store reopen checks remain
mandatory. TLS profiles retain the existing identity and trust controls. FIPS mode read 1 and SELinux
was enforcing. Lab workers ran as `unconfined_t`. This is functional evidence, without module
certification or a confined-service claim.

## One live relay pair at a time

Three trials rotated the order of legacy serial, fused single-offer and four-offer operation.
Each used the same updated endpoint executable, 16 × 4,096 useful bytes per phase and one-second
custody timers. Rates include encryption, storage, control pipes and authenticated release.
The table compares the uninterrupted custody phase.

| Setting | Application commits per 16 payloads | Median Mbps | Median relay p50 ms | Origin / sink CPU % | Origin / sink writes KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Serial | 64 | 2.478 | 0.372 | 8.96 / 4.44 | 1,672 / 460 |
| Fused one | 48 | 3.046 | 0.372 | 7.85 / 5.23 | 1,480 / 460 |
| Four outstanding | 12 | 8.167 | 0.279 | 13.88 / 8.21 | 468 / 172 |

Commit counts cover application transactions for admissions, retry state and releases.
The serial count follows the four successful store operations per payload. Grouped counts
are recorded on successful API returns. They exclude schema, reopen and checkpoint activity.
The origin and destination together wrote 70.0% fewer Linux-accounted bytes at four than serial.
The higher live CPU percentages accompanied a shorter transfer. Median useful IPv4 bytes were
93.09% in all three custody arms. Encryption-only controls were 58.565, 56.958 and 57.253 Mbps.

| LTP relay direction | Serial Mbps | Fused one | Four outstanding |
| --- | ---: | ---: | ---: |
| C → C | 2.921 | 2.785 | 7.748 |
| C → Rust | 2.382 | 3.426 | 8.586 |
| Rust → C | 2.629 | 3.756 | 9.362 |
| Rust → Rust | 2.208 | 2.374 | 7.166 |

## Full matrix and resource costs

Medians across directions give every supported pair equal weight. The control ran three workers.
The four-offer sweep overlapped the four link-loss workers, compilation and some native trials.
These workloads share a VM used by other projects. The fall in encryption-only throughput shows
why this broad sweep should be used for functional coverage and resource ranges. Use the rotating
experiment above to evaluate the effect of the window.

| Phase | Cases | Mbps | Median relay p50 / p95 ms | Useful % | Relay TX / RX CPU % | Endpoint TX / RX CPU % | Recovery ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Control, encryption | 85 | 62.211 | 0.301 / 0.618 | 94.40 | 15.78 / 16.19 | 6.82 / 11.23 | — |
| Control, custody | 85 | 4.200 | 0.409 / 0.637 | 93.09 | 1.52 / 1.51 | 6.79 / 3.58 | — |
| Control, restart | 85 | 0.461 | 0.405 / 1.022 | 93.07 | 0.29 / 0.32 | 1.83 / 0.35 | 1,012 |
| New, encryption | 85 | 33.094 | 0.632 / 1.113 | 94.38 | 16.95 / 18.71 | 7.19 / 9.12 | — |
| New, custody | 85 | 4.451 | 0.712 / 1.385 | 93.09 | 3.39 / 2.60 | 5.83 / 4.54 | — |
| New, restart | 85 | 0.454 | 0.782 / 1.844 | 93.07 | 0.52 / 0.53 | 2.76 / 0.45 | 1,006 |
| New, middle loss | 80 | 0.469 | 0.792 / 828.661 | 87.18 | 0.42 / 0.49 | 0.84 / 0.35 | 1,005 |

CPU is percent of one vCPU per process group including waits, excluding Python. Adjacent latency
runs from injection through the relay pair to collector output. The nearest-rank p95 of 16 is
the largest sample. Transport retries remain in that interval. Source replay has a separate
recovery clock through verified release. Efficiency divides payload bytes by measured bidirectional
IPv4 or the named local transport bytes. The separate CCS path is reported independently.

Median summed ready PSS and summed sampled maxima were 17,516 / 20,436 KiB in control custody
and 16,863 / 20,306 KiB grouped. The grouped maxima reached 42,274 KiB PSS, 130,016 KiB RSS
high-water sum, 46 threads and 190 descriptors. Peaks may occur at different times.
Grouped storage calls took median totals of 32.305 ms at the origin and 18.483 ms at the receiver
per 16 payloads, including binding, hashing and lock time. These are not individual fsync times.

## Native C and Rust file comparisons

36/36 encrypted transfers delivered the exact 4 MiB file and drained source custody. The two
endpoints within a trial used the same implementation. Each trial sent 1,024 × 4,096 bytes plus
headers and EOF, with one-second LTP checkpoint, report and BP custody timers. SQLite used
1,024-byte pages on XFS. The Rust reply policy stayed at eight replies / 25 ms, with a 64-slot
queue. C kept its own aggregation. These are end-to-end native rates through the later of
publication and custody drain. Figures pool six trials per row over two rotating sweeps.
The caps are maxima. A short transaction can commit.

| Native source | Admit / release caps | Median Mbps | Range | CPU % TX / RX | PSS MiB ready / peak | CCS to report ms | Useful UDP % | TX / RX syncs | TX sync seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C previous | 1 / 1 | 3.629 | 2.591–3.873 | 18.27 / 16.36 | 41.67 / 46.79 | 0.241 | 91.28 | 3,196.5 / 4,102 | 2.960 |
| C previous | 8 / 8 | 3.354 | 2.694–3.864 | 12.70 / 15.20 | 41.66 / 46.69 | 0.263 | 91.29 | 1,365 / 4,101 | 1.722 |
| C updated | 8 / 8 | 3.844 | 2.632–4.306 | 14.26 / 16.47 | 41.65 / 46.88 | 0.260 | 91.36 | 1,359.5 / 4,102 | 1.421 |
| Rust previous | 1 / 1 | 4.484 | 3.516–5.430 | 18.19 / 13.12 | 6.61 / 10.34 | 5.835 | 91.11 | 2,347 / 2,096 | 5.801 |
| Rust previous | 8 / 8 | 5.600 | 3.937–7.051 | 13.32 / 15.95 | 6.60 / 10.93 | 2.296 | 91.25 | 600.5 / 2,096 | 2.013 |
| Rust updated | 8 / 8 | 6.404 | 3.957–6.772 | 15.99 / 19.52 | 6.60 / 10.85 | 2.710 | 91.32 | 588.5 / 2,096 | 1.464 |

At matched caps the pooled medians rose 14.6% in C and 14.4% in Rust. In the first sweep
both fell (C 3.712 → 3.382, Rust 6.785 → 5.308 Mbps). That sweep partially overlapped
the matrix. In the repeat after the matrix both rose (C 2.997 → 3.898 and Rust
4.595 → 6.616). Live CPU rose for both in the pooled comparison. Ranges overlap and
there is no reliable evidence of a universal speedup. The driver verifies integrity,
security mode, timers, storage profile and completion before saving a row.

Native efficiency divides file bytes by both directions' UDP payload lengths, excluding IP
and UDP headers. The native control latency follows the reverse CCS to its LTP report.
Sync totals include all measured process file synchronizations. They do not measure
SQLite commit latency in isolation. At matched caps median combined write accounting was
44,634,112 → 44,984,320 bytes for C and 62,025,728 → 61,638,656 for Rust.
Receiver sync counts barely changed. Per-record durable delivery and application publication
remain candidates for separate profiling. No acknowledgement was moved ahead of persistence.

**Deployment.** For satellite and rover profiles bound live frames, ciphertext and outstanding
replies to RAM and the contact's retry budget. Consider a single offer for sparse commands.
On long-delay relay or lunar-base links, measure deadline headroom before increasing a window.
For ground stations, cloud hosts and mission operations centers, provision independent queues
where appropriate and measure WAL contention, storage latency, free space and CPU scheduling
under concurrent workloads. Linux write counters do not measure physical flash wear or power.

## Reproduce

Use the [private relay lab](alma-secure-relays.md#reproduction), with the same ION, HDTN and
standalone C/Rust relay peers as the control. Start from integration `658f154` and Rust
`abef361` for the previous build. Use this integration revision, including its pinned
BPLib submodule, and Rust `cd1dab8` for the update. The final Rust test-only addition
exercises two producers competing for the same identity. Set `OLD_C`, `OLD_R`, `C` and
`R` to absolute source roots in recursive checkouts. Export a fresh private `T` and the
relay environment, including `I`, `H`, `ION_BSL`, QCBOR, m-lib and shared library paths.
Use the stock relay peers at `$T/peers`. Keep private keys and databases out of the repository.

```bash
set -euo pipefail
umask 077
lab=$T
cd "$C"
for arm in control newgrid; do
    tree=$OLD_C
    rust=$OLD_R
    if [[ $arm == newgrid ]]; then tree=$C; rust=$R; fi
    dst=$lab/$arm/peers
    mkdir -p "$dst/rust"
    ln -s "$lab/peers/build" "$lab/peers/rpeer" "$dst/"
    git -C "$rust" archive HEAD | tar xf - -C "$dst/rust"
    cp "$tree/scripts/secure_relay.rs" "$dst/rust/examples/"
    (cd "$dst/rust" && CARGO_TARGET_DIR="$dst/target" cargo build --locked --release \
        --features ltp,epp --example secure_relay)
done
unset LAB_CUSTODY_WINDOW LAB_LTP_REUSE LAB_TCPCL_SEGMENT
for arm in control newgrid; do
    export T=$lab/$arm
    if [[ $arm == newgrid ]]; then export LAB_CUSTODY_WINDOW=4; fi
    if ! bash scripts/qualify_secure_relays.sh; then
        grep -v ' OK$' "$T"/{native,iondirect,tunnel}.out
    fi
done
bash scripts/interrupt_relays.sh
bash scripts/alternate_custody_windows.sh
python3 demo/report_custody_windows.py --collect "$lab" "$lab/windows."{jsonl,csv}
python3 demo/report_custody_windows.py --collect "$lab" --alternating "$lab/alternating."{jsonl,csv}
export T=$lab
for variant in old opt; do
    tree=$OLD_C
    export RUST_REPO=$OLD_R
    if [[ $variant == opt ]]; then tree=$C; export RUST_REPO=$R; fi
    export OUT=$lab/$variant
    mkdir "$OUT"
    LTP_DIRECT=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash "$tree/scripts/build_secure.sh"
done
python3 scripts/compare_ltp_groups.py "$lab" --paired-storage
mkdir "$lab/repeat"
ln -s "$lab/old" "$lab/opt" "$lab/repeat/"
python3 scripts/compare_ltp_groups.py "$lab/repeat" --paired-storage
```

Running the campaigns sequentially above avoids deliberate timing overlap. The ION direct
exit stays nonzero. The collector accepts only the known CTEB mismatch with the exact live
offer and retry counts and zero sink admissions. A changed outcome requires review.
Run the [Rust tests](https://github.com/banderson777/bpsec-bplib-rust/blob/cd1dab8f6dd23c1f0eb8ebebddb8f07e9483a6d2/docs/alma-custody-windows.md)
and the following checks. The guest passed 98 Rust and 24 C tests. New C tests exercise
two live WAL handles, rollback of an eleven-member release list after an injected second-chunk
failure, duplicate IDs, replay and NULL padding. Rust checks include rollback, stale digests,
competing producers, suppressed inserts and cleanup of confirmed prefixes.

```bash
b=$lab/opt/native/integration
cmake --build "$b" -j2 --target storage_init_regression storage_commit_regression \
    storage_binding_regression storage_error_regression storage_parallel_regression \
    storage_recovery_regression custody_parallel_regression sql_ownership_regression
ctest --test-dir "$b" -R '^(storage_|custody_parallel|sql_ownership)' --output-on-failure
python3 demo/test_custody_windows.py
python3 demo/report_custody_windows.py docs/alma-custody-windows.jsonl "$lab/grid.csv"
python3 demo/report_custody_windows.py --alternating docs/alma-custody-alternating.jsonl "$lab/rotate.csv"
cmp "$lab/grid.csv" docs/alma-custody-windows.csv
cmp "$lab/rotate.csv" docs/alma-custody-alternating.csv
```

New source, documentation and results are available under the [Apache License, Version 2.0](../LICENSE).
Retain the project [NOTICE](../NOTICE) and [third-party attributions](../THIRD_PARTY.md).
