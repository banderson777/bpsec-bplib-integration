# Signed post-quantum key delivery in the five-node lab

## 4 MiB transfers with six trials per case

[All 24 runs](alma10-pq-4mib.csv) passed. Each cell shows the median of
six runs, calculated separately from unrounded values. Throughput divides
4,096 KiB by delivery time, including the outage in interrupted runs.

| Stack | Contact | KiB/s | Delivery s | Recovery s | Drain s |
|---|---|---:|---:|---:|---:|
| C | Live | 734.68 | 5.575 | — | 5.983 |
| C | Interrupted | 270.12 | 15.164 | 4.808 | 15.573 |
| Rust | Live | 678.24 | 6.039 | — | 6.040 |
| Rust | Interrupted | 263.33 | 15.554 | 5.471 | 15.555 |

C led all six live pairs, with 8.3% higher median throughput.
C also recovered sooner in four of six interrupted pairs. Its median
recovery was 0.663 s shorter, while Rust had a narrower recovery range.
Median interrupted custody drain differed by only 0.018 s.

Each row below groups three observations by which implementation ran
first within the scenario. The pattern varied by round. C recovered
in 5.730, 5.749 and 4.736 s when first. These data cannot establish whether
running first caused a delay.

| Stack | Position | Median live KiB/s | Median recovery s |
|---|---|---:|---:|
| C | First | 720.54 | 5.730 |
| C | Second | 736.07 | 4.736 |
| Rust | First | 681.19 | 5.462 |
| Rust | Second | 666.41 | 5.523 |


Live throughput ranged from 672.15–736.35 KiB/s for C and
612.86–691.75 KiB/s for Rust. Recovery ranged from
4.682–5.749 s for C and 5.378–5.544 s for Rust.
Relative to the [1 MiB forwarding measurements](alma10-pq-rust-forwarding.csv),
median live throughput changed by +11.5% for C
and +8.5% for Rust. The same binaries
ran both series. Workload size, sample count and run order differed.

Delivery runs from source release through verified EOF. It includes key
establishment and excludes provisioning. In gap mode the runner stops node 4
after segment zero, releases the remaining input, and restarts node 3 with
outstanding custody. Node 4 stays down for ten seconds. Recovery measures
from the restart request for node 4 to verified EOF, including time to
forward the backlog. It is longer than the retry interval. Drain measures
from source release to the first empty pending sample followed by six
seconds of continuous emptiness.

All 24 sessions and signed packages were distinct. The audit rehashed
24,576 delivered segments (96 MiB), checked receipt counts, verified
all 144 process starts in `bpnode_t` and confirmed the endpoint key labels.
Every C contact logged 1000 ms. Node 3 retained 33–45
records in C and 8–13 in Rust across restart.
All 120 stores passed SQLite quick_check with no pending custody.
The Rust archival sink retained 1,026 records per transfer.

### Workload and reproduction

Each run used a fresh signed BPK1 package, 1,024 deterministic 4,096-byte
segments and one EOF record. The payload is four times the size of the
prior 1 MiB series. The record size stayed fixed. Both stacks used
ML-KEM-768, ML-DSA-65, AES-256-GCM, HMAC-SHA-512 and persistent SQLite
custody on the same five-node AlmaLinux 10.3 VM with kernel FIPS enabled
and SELinux enforcing.

The staged binaries matched the SHA-256 values in the Rust forwarding
section and the C restart-validation table below. Use BPNode
[1e5b8e2](https://github.com/banderson777/bp/commit/1e5b8e228dc74a6990200a6c5cb318c350fe70c1)
with the benchmark controls below and Rust
[bc55baa](https://github.com/banderson777/bpsec-bplib-rust/commit/bc55baae5f6fa025bb673c61bcf830d20c593c0b)
for both the PQ endpoint and minimal STCP relay. Both stacks kept their
one-second retry settings. C starts a custody timer after a successful send
and paces local failures at 250 ms. Rust waits one second after a forward
error. See the confined build and staging instructions under Reproduction.

Run the [comparison runner](../scripts/compare_pq.py) serially from the
integration checkout. Odd rounds run C first and even rounds run Rust first.
Use a new private log directory. The logs point to run directories that
contain secret keys. Only the sanitized measurements belong in Git.

```sh
set -eu
umask 077
logs=$(mktemp -d)
echo "$logs"
port=29600
for trial in 1 2 3 4 5 6; do
    order="c rust"
    if [ "$((trial % 2))" = 0 ]; then order="rust c"; fi
    for mode in live gap; do
        for stack in $order; do
            port=$((port + 10))
            python3 -u scripts/compare_pq.py "$stack" "$mode" --segments 1024                 --port "$port" --mission "$MISSION" --rust-bin "$RUST_BIN"                 >"$logs/$trial-$mode-$stack.log" 2>&1
        done
    done
done
```

## Rust forwarding update on AlmaLinux 10.3, 2026-12-13

[All 12 new runs](alma10-pq-rust-forwarding.csv) passed with the signed
ML-KEM-768 and ML-DSA-65 package, encrypted payloads, persistent custody,
one-second retries, kernel FIPS mode and enforcing SELinux. The C mission
was unchanged. Each cell is the median of three trials. The recovery clock
starts at the request to restart node 4 after a ten-second outage.

| Stack | Live KiB/s | Live delivery s | Live drain s | Interrupted delivery s | Recovery s | Interrupted drain s |
|---|---:|---:|---:|---:|---:|---:|
| C | 658.63 | 1.555 | 1.925 | 12.015 | 1.675 | 12.421 |
| Rust | 625.33 | 1.638 | 1.639 | 11.617 | 1.555 | 11.618 |

Against the [restart-validation baseline](alma10-pq-final.csv), Rust live
throughput rose from 412.84 to 625.33 KiB/s
(+51.5%). Median recovery fell from
2.346 to 1.555 s
(-33.7%).
The Rust live range was 618.69–650.50 KiB/s and the C range
was 576.03–676.76 KiB/s. Recovery took 1.474–2.163 s
in Rust and 1.658–1.757 s in C. With only three trials
and variable retry phase, small differences between stacks are uncertain.

### What slowed Rust down

The source and three plain relays slept for up to 100 ms each after an
empty queue read. File timestamps in the baseline live runs put first
output 0.17–0.51 s after release. Waking on admission alone reduced that
delay to about 0.08 s in one exploratory run, but output then stalled for
up to 0.41 s between segments. Each ingress commit and local ACK release
competed for SQLite's single writer. Repeated FULL commits also cost time
during backlog drain. The following single-run probes guided the changes.
They are separate from the comparison medians.

| Rust probe | Live KiB/s | Recovery s |
|---|---:|---:|
| Unchanged control rerun | 372.29 | 2.223 |
| Wake idle workers on admission | 309.24 | 2.846 |
| Also group releases of already queued frames | 316.62 | 2.184 |
| Also coordinate local SQLite writers | 492.33 | 1.472 |
| Also group source inserts and include new arrivals while draining | 642.70 | 1.492 |

The paired connections serialize admission and release locally without
holding a lock across network I/O. The source commits up to 16 ready
records together and flushes before waiting for held input. The signed
package commits separately. The sender validates one ACK per connection
in FIFO order and retires at most 16 confirmed IDs and digests together.
On failure it releases only the confirmed prefix. A crash before release
can cause replay, which the receiver checks against the retained digest.
Relay acceptance still commits before ACK. WAL synchronous mode remains
FULL. Notifications interrupt idle waits only. The one-second error delay
and the PAUSE-enabled relay scheduler are unchanged.

### Verification and reproduction

Use [Rust bc55baa](https://github.com/banderson777/bpsec-bplib-rust/commit/bc55baae5f6fa025bb673c61bcf830d20c593c0b)
for **both** Rust executables. Build the minimal STCP relay and PQ endpoint
using the commands below. Follow the same C controls, rounds, input and
interruption schedule, starting the port counter at 30200. The baseline
used a retained older relay. The update rebuilds it from the same checkout
as the endpoint. The probes are diagnostic and cannot separate every
build difference or quantify SQL wait time directly.

| Staged Rust executable | SHA-256 |
|---|---|
| full_endpoint | `931209a3735f29c7d4e1d20594ba5d86a1fae65b2e56ae5f826f12ed63b7b14c` |
| custody_node | `fa7a742ae4228741e1b5cee861fad3cbe790a5a59f7a1d60c9307a5ab03d819b` |

The audit checked 12 distinct sessions and packages, 72 confined process
starts, endpoint key labels, per-contact C timer logs, all reconstructed
payloads, receipt counts, empty pending custody and 60 SQLite stores.
Node 3 retained 7–14 records in Rust and
34–38 in C through restart. The counts include
records awaiting local retirement. They do not measure lost traffic.

The optimized live runs published their first segment after 56–62 ms
by file timestamps. From the second to last segment took 1.49–1.57 s,
down from 1.94–1.98 s. Timestamps are approximate. The table uses the
runner's monotonic clock. The slowest Rust interrupted trial took 2.163 s
to recover, of which about 2.08 s elapsed between the second and last
output segments. Backlog processing still affects tail latency.

Both minimal STCP and default-plus-PQ configurations passed 4 connection
and 21 host custody tests each, including conflicting input rollback,
incorrect and lost ACKs, reopen and replay. The default endpoint compiled.
The confined PSK lost-ACK check passed with one publication. See the
[Rust test register](https://github.com/banderson777/bpsec-bplib-rust/blob/bc55baae5f6fa025bb673c61bcf830d20c593c0b/TEST-CASES.md)
for commands. All four 1 MiB Rust fault cases below passed again with
the updated binaries. Gate-to-delivery times were 5.691 s for setup-loss,
9.027 s for rotate, 5.699 s for early-data and 2.031 s for restart-pins.
All eight invalid starts were rejected. These induced delays are separate
from the 12 timing trials.

## Previous comparisons and shared workload

On AlmaLinux 10.3 with kernel FIPS enabled and SELinux enforcing, each
endpoint pair established fresh traffic keys from one signed control ADU.
No shared video or integrity key file was present when nodes started.
The three relays forwarded the package under normal custody. Sender and
receiver private keys remained at their respective endpoints. All nodes
and restarted processes ran as bpnode_t. This experiment does not establish
FIPS certification or implement a standardized BPSec key distribution context.

The three 1 MiB performance series used 256 deterministic 4096-byte segments,
one EOF record and a separate package. The clock starts at source release
after provisioning trust anchors and includes encapsulation, signing,
forwarding, verification and decapsulation. Medians below use three trials
per case. Round two ran Rust first. On interruption, node 4 was stopped
for ten seconds after segment zero. Node 3 restarted with at least four
pending records. Recovery starts when node 4 restart was requested. Drain
is the first empty sample that stayed empty for six seconds. In each series all 60
SQLite stores passed quick_check and all payload hashes matched.

### Restart-validation baseline, 2026-12-13

[All 12 final trials](alma10-pq-final.csv) passed on the binaries from the
restart and key-rotation qualification. C delivered 1.62 times the median
live throughput of Rust. Median recovery was 0.934 seconds faster in C.
The outage restarts two relays. It leaves the endpoints running, so the
separate restart-pins test below covers the saved-state validation path.

| Stack | Live KiB/s | Live delivery s | Live drain s | Interrupted delivery s | Recovery s | Interrupted drain s |
|---|---:|---:|---:|---:|---:|---:|
| C | 667.82 | 1.533 | 1.862 | 11.768 | 1.412 | 12.174 |
| Rust | 412.84 | 2.480 | 2.481 | 12.552 | 2.346 | 12.552 |

Live throughput ranged from 657.88–685.95 KiB/s in C and
399.33–415.95 KiB/s in Rust. Recovery ranged from
1.373–1.719 s in C and 2.123–2.462 s in Rust.
Node 3 retained 26–35 pending records in C and
5–11 in Rust across its restart. These counts depend on
how far the transfer progressed when the relay stopped.

Compared with the [earlier BPK1 runs](alma10-pq.csv), median live
throughput changed by -1.36% in C and +1.81% in Rust.
The final runs also used dedicated key labels and the current runner.
Three observations per case cannot attribute these differences to the fix.

All 12 sessions and packages were distinct. The post-run audit rehashed
each set of 256 output segments and checked receipt counts, empty pending
custody and all 60 SQLite stores. Rust retained delivered frames at node 5.
All 72 process starts, including the 12 relay restarts, ran in `bpnode_t`.
Endpoint PEM files used `bpnode_lab_key_t`. Relays had no PEM files.
Both contact logs on every C startup recorded 1000 ms. Rust used the
one-second retry builds identified below.

The [runner at 86a4840](https://github.com/banderson777/bpsec-bplib-integration/blob/86a4840006ef10fbcad381a4669d08a02a202039/scripts/compare_pq.py)
used the source revisions and temporary measurement controls below.
SHA-256 identifies the exact staged binaries.

| Binary | SHA-256 |
|---|---|
| bpnode.so | `0ca360d500a78e5871e1380f68d80ee4c1477908af9175ab5ba58ad1b6075bc8` |
| full_endpoint | `6a054d66de7dc87b49b82c267841ee36a5e5cc53d9f978f0452db71f0160ae0c` |
| custody_node | `20b2a238c21494445cd4f4c4e5537e9672b1283231dc893eabeb5543f583d3be` |

### Earlier measurements before source restart validation

| Stack | Live KiB/s | Live delivery s | Live drain s | Interrupted delivery s | Recovery s | Interrupted drain s |
|---|---:|---:|---:|---:|---:|---:|
| C | 677.05 | 1.512 | 1.920 | 11.848 | 1.492 | 12.157 |
| Rust | 405.49 | 2.525 | 2.627 | 12.448 | 2.223 | 12.448 |

The [previous PSK measurements](alma10-throughput-ack.csv) were 668.09
and 420.06 KiB/s respectively. The newer Rust endpoint uses a newer
checkout than that historical run. Three samples cannot isolate PQ cost.
The existing Rust relay executable was retained. C starts its 1000 ms
custody response interval after a successful send and allows 250 ms
pacing on local failure. Rust waits one second after a failed forward.
Timing equivalence is limited to the configured one-second settings.
The forced outage followed successful key establishment. Loss of the key
package itself during an outage was not measured.

## BPK1 lab format

The control record is a BPv7 payload of exactly 4485 bytes. This adds
0.428% of the 1 MiB application payload per hop before framing and retries.
It is separate from the existing combined AES-256-GCM and HMAC-SHA-512
data profile. Version 1 fixes the suite and addresses. Reject any other
version, suite or endpoint pair. Byte ranges below include both endpoints.

| Bytes | Contents |
|---|---|
| 0–3 | ASCII BPK1 |
| 4–7 | Four octets 10, 1, 50, 1 for ipn:10.1 to ipn:50.1 |
| 8–23 | Fresh random transfer session, provisioned out of band |
| 24–55 | SHA-256 of sender ML-DSA-65 DER SubjectPublicKeyInfo |
| 56–87 | SHA-256 of recipient ML-KEM-768 DER SubjectPublicKeyInfo |
| 88–1175 | ML-KEM-768 ciphertext |
| 1176–4484 | Pure ML-DSA-65 signature over bytes 0–1175 with empty context |

Verify before decapsulation. Use HKDF-SHA-256 with the 32-byte KEM
secret as input and SHA-256 of bytes 0–1175 as salt. Two independent
expansions use ASCII info strings `BPK1/AES-256-GCM` (32 bytes) and
`BPK1/HMAC-SHA-512` (64 bytes). C and Rust produced matching key digests
in both directions. Each rejected changes to nine fields or boundary
bytes plus truncated and oversized input. This checks package
interoperability. Full transfers ran with homogeneous stacks.

For each transfer use fresh private directories, a unique session and
trusted public keys. Node 1 gets sign.pem and kem.pub. Node 5 gets kem.pem
and sign.pub. New transfers must never reuse the previous run directory.
The source retains the packet and derived keys in a mode-0600 pq.source
file for retries. Protect that file like a private key. The sink retains
pq.package and verifies it again on startup. An exact duplicate is
idempotent. A different package cannot replace a pinned one. Early data
has no PSK fallback. This ordered lab profile relies on retry and does
not implement a general out-of-order queue, revocation, key expiry or
forward secrecy. A compromised recipient private key can expose previously
recorded sessions. The single-VM lab shares an account and SELinux domain
among nodes and provides no mutually isolated tenant boundary.

## Reproduction

Use [the confined mission setup](alma10-confined.md) with OpenSSL 3.5
and its development headers. Enable `-DBPNODE_PQ=ON` in the native
architecture CMake build, rebuild bpnode and stage the new module in
the private mission. Reapply the benchmark-only one-second timer and
reduced BSL and segment logging controls for performance measurements.
The repository's normal C timeout is unchanged. Build Rust with
`cargo build --release --locked --features pq --example full_endpoint`.
Use the ordinary one-second STCP relay, for example build custody_node
with `cargo build --release --locked --no-default-features --features stcp --bin custody_node`.
Stage full_endpoint and custody_node together as bpnode_exec_t.

The [runner](../scripts/compare_pq.py) sets `BPNODE_DEMO_PQ=1` and `BPNODE_DEMO_SECURITY_PROFILE=experimental-combined`, generates
new keys before timing and labels PEMs bpnode_lab_key_t. The initial timed
harness used private files inheriting bpnode_lab_data_t. Both stacks also
passed an eight-segment run with the dedicated key labels. Pass the
directory containing install/cpu1 as MISSION and the staged executable
directory as RUST_BIN. Run sequentially from the integration checkout.

```sh
port=31000
for trial in 1 2 3; do
    order="c rust"
    if [ "$trial" = 2 ]; then order="rust c"; fi
    for mode in live gap; do
        for stack in $order; do
            port=$((port + 10))
            python3 scripts/compare_pq.py "$stack" "$mode" --mission "$MISSION" \
                --rust-bin "$RUST_BIN" --port "$port" || exit 1
        done
    done
done
```

Retain only sanitized metrics outside the lab. The raw run directories
contain sensitive key material.

## Establishment and restart qualification

The [fault measurements](alma10-pq-qualification.csv) cover eight additional
1 MiB transfers on AlmaLinux 10.3. One run per stack and scenario used the
same one-second settings and confined nodes. Each run had a distinct
package. All 40 databases passed SQLite quick_check. Both implementations
published all 256 segments with matching SHA-256, verified EOF and drained
custody. The runner observed no application output while key material was
unavailable. Durations below include induced delays, restarts and checks.
They are individual gate-to-delivery observations, not throughput rankings.

| Scenario | C seconds | Rust seconds | Result |
|---|---:|---:|---|
| setup-loss | 5.786 | 6.807 | Unacknowledged truncated control transfer retried |
| rotate | 9.519 | 9.934 | New pins provisioned in two steps |
| early-data | 6.894 | 5.985 | Encrypted segment retained until package restored |
| restart-pins | 4.716 | 3.241 | Eight invalid starts rejected per stack |

- **setup-loss** uses a loopback proxy between nodes 4 and 5. It cuts the
  first package immediately before its signature. No ACK is accepted. Node
  4 must retain custody for three seconds. The runner restarts node 5 and
  allows automatic retransmission. The package was installed and its
  custody drained by 4.045 s in C and 4.299 s in Rust. The runner restarts
  node 5 again before releasing the remaining input.
- **rotate** starts the recipient with old signing and KEM credentials.
  After three seconds the runner installs only the current verification
  key and restarts the recipient. After three more seconds it installs
  the current KEM private key and restarts again. Only the complete pair
  allows acceptance. This tests a staged handover at a transfer boundary.
  It does not establish support for automatic rotation during a transfer.
- **early-data** models an incomplete recipient restore. After successful
  setup, the runner stops the recipient, withholds pq.package, restarts it
  and releases one encrypted record. Node 4 retains custody for at least
  three seconds. The runner restores the original file and restarts the
  recipient. This requires a recoverable package copy. Permanent loss after
  custody release and arbitrary network reordering remain unqualified.
- **restart-pins** stops both endpoints after key setup and before body
  delivery. In turn it substitutes each endpoint's two keys, changes the
  session and flips a signature bit in saved state. Each attempt must fail
  initialization. The restored endpoints then complete delivery. The
  source now rechecks the signed transcript against both currently pinned
  key identities before reuse. Local traffic keys and other unsigned state
  still rely on trusted storage. This test does not simulate resuming the
  source midway through a partially transmitted body.

Reproduce with the same build, paths and trust assumptions described above.
The setup-loss proxy also uses port base plus six. Keep the cases serial.

```sh
set -e
port=28300
for mode in setup-loss rotate early-data restart-pins; do
    for stack in c rust; do
        port=$((port + 10))
        python3 scripts/compare_pq.py "$stack" "$mode" --segments 256 \
            --port "$port" --mission "$MISSION" --rust-bin "$RUST_BIN"
    done
done
```

An initial short C proxy trial timed out while the harness waited for its
own handshake. Starting node 4 last and driving that handshake immediately
resolved it before the full runs. Additional checks passed for both PSK
smoke transfers, the lost-ACK case, 45 C integration tests, 647 cFS
assertions, 23 Rust connection and custody tests and 22 cross-language
package rejection checks.

## Source revisions and measurement controls

The integration gitlink selects [BPNode 1e5b8e2](https://github.com/banderson777/bp/commit/1e5b8e228dc74a6990200a6c5cb318c350fe70c1).
Use [Rust cfdfb94](https://github.com/banderson777/bpsec-bplib-rust/commit/cfdfb94e4d56d128efaa43bd5c8f7aa27c2b17b0)
in a sibling checkout named `bpsec-bplib-rust`. The original twelve timing runs
preceded the source restart validation fix. The eight fault runs and all later timing series include
that fix. Previously a source could reuse stored keys without confirming
that the signed package still matched its configured identities. Both
sources now check the session, both key fingerprints and signature before
reusing saved state. This leaves the packet format unchanged.

For timing runs prepare a disposable mission build before compiling.

1. In `bpnode/fsw/src/bpnode_demo.c` set `entry->RetransmitTimeout`
   to 1000 instead of 30000 ms. Keep the 1000 ms custody time trigger.
   Log the timeout and contact once per configuration and omit the
   `DEMO segment=%u persisted` print from the hot path.
2. In `BSL/src/bsl/dynamic/HostInterface.c` change the upper severity
   bound in `BSL_LogIsEnabledFor` from `LOG_DEBUG` to `LOG_ERR`.
   Rebuild BSL and relink the demo. Leave Rust per-segment tracing off.
3. Check the staged binaries and use an idle VM. The historical Rust
   STCP relay had SHA-256
   `20b2a238c21494445cd4f4c4e5537e9672b1283231dc893eabeb5543f583d3be`.
   Record a rebuilt relay's revision and hash with new measurements.
   Keep these temporary controls out of the normal mission build.

Run with assertions enabled. Each invocation prints a private run directory
and writes `metrics.json` there after the checks pass. Do not publish the
directory. In the timing CSV, `survived` counts pending node 3 records at
the restart. In the fault CSV, `initial_drain_s` corresponds to
`establish_s` after the package is installed and custody first empties.
`resume_s` measures from source release to releasing the remaining input.
It includes the first delivered record for early-data. `delivery_s`
corresponds to `seconds`. Sink restarts exclude deliberate invalid starts.
The SHA-256 column identifies the deterministic input. The runner checks
received content separately and runs SQLite quick_check after shutdown.

## Standalone cross-language tests

Run from the integration checkout on the OpenSSL 3.5 host. These probes
exercise the package code directly outside the five-node domain checks.
Use a private temporary build directory and disposable keys only.

```sh
set -eu
probe=$(mktemp -d)
cc -Wall -Wextra -Werror -Ibpnode/fsw/src scripts/pqcheck.c \
    bpnode/fsw/src/bpnode_pq.c -lcrypto -o "$probe/pqcheck"
cargo build --manifest-path ../bpsec-bplib-rust/Cargo.toml \
    --target-dir "$probe/target" --release --locked --features pq --example verify_package
python3 scripts/check_pq_interop.py "$probe/pqcheck" \
    "$probe/target/release/examples/verify_package"
```

Expect two PASS lines. For each direction the test compares SHA-256 over
all 96 derived bytes. It flips one bit independently at offsets 0, 4, 8,
24, 56, 88, 1175, 1176 and 4484 and tests a one-byte truncation and
extension. Each rejection must exit with status 1. A crash fails the test.
The orchestrator captures the digests privately and removes its temporary
credentials on normal exit.

## Regression checks

Use the [confined build](alma10-confined.md) and the
[Rust test register](https://github.com/banderson777/bpsec-bplib-rust/blob/cfdfb94e4d56d128efaa43bd5c8f7aa27c2b17b0/TEST-CASES.md)
for the default-feature build, lost-ACK test and connection and custody
suites. For the PSK smoke checks unset `BPNODE_DEMO_PQ` completely and
run the ordinary live workload with eight segments and the PQ-capable
binaries. Require byte agreement and empty pending custody for both stacks.

For the C regression subset set `INTEGRATION_BUILD` to the configured
integration test directory and `UT` to the cFS unit build's native/default
directory. Check the five assertion summaries as well as the CTest status.

```sh
cmake --build "$INTEGRATION_BUILD" -j4
ctest --test-dir "$INTEGRATION_BUILD" --output-on-failure
cmake --build "$UT" -j4 --target coverage-bpnode-bpnode_maint-testrunner \
    coverage-bpnode-bpnode_cla_out-testrunner coverage-bplib_ct-testrunner \
    coverage-bplib_cla-testrunner coverage-bplib_stor-testrunner
ctest --test-dir "$UT" -R 'bpnode_cla_out|bpnode_maint|coverage-bplib_(ct|cla|stor)-' -V
```
