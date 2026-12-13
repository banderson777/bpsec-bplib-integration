# Signed post-quantum key delivery in the five-node lab

## Scope and results

On AlmaLinux 10.3 with kernel FIPS enabled and SELinux enforcing, each
endpoint pair established fresh traffic keys from one signed control ADU.
No shared video or integrity key file was present when nodes started.
The three relays forwarded the package under normal custody. Sender and
receiver private keys remained at their respective endpoints. All nodes
and restarted processes ran as bpnode_t. This experiment does not establish
FIPS certification or implement a standardized BPSec key distribution context.

[All twelve runs](alma10-pq.csv) used 256 deterministic 4096-byte segments,
one EOF record and a separate package. The clock starts at source release
after provisioning trust anchors and includes encapsulation, signing,
forwarding, verification and decapsulation. Medians below use three trials
per case. Round two ran Rust first. On interruption, node 4 was stopped
for ten seconds after segment zero. Node 3 restarted with at least four
pending records. Recovery starts when node 4 restart was requested. Drain
is the first empty sample that stayed empty for six seconds. All 60
SQLite stores passed quick_check and all payload hashes matched.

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

The [runner](../scripts/compare_pq.py) sets BPNODE_DEMO_PQ=1, generates
new keys before timing and labels PEMs bpnode_lab_key_t. The initial timed
harness used private files inheriting bpnode_lab_data_t. Both stacks also
passed an eight-segment run with the dedicated key labels. Pass the
directory containing install/cpu1 as MISSION and the staged executable
directory as RUST_BIN. Run sequentially from the integration checkout.

```sh
for trial in 1 2 3; do
    order="c rust"
    if [ "$trial" = 2 ]; then order="rust c"; fi
    for mode in live gap; do
        for stack in $order; do
            python3 scripts/compare_pq.py "$stack" "$mode" --mission "$MISSION" \
                --rust-bin "$RUST_BIN" --port "$((31000 + trial * 40))" || exit 1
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
in a sibling checkout named `bpsec-bplib-rust`. The twelve timing runs
preceded the source restart validation fix. The eight fault runs include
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
