# C and Rust DTN security assurance review

December 15, 2026 · AlmaLinux 10.3 x86-64 · FIPS mode enabled · SELinux enforcing

**Release decision.** Keep the current builds on managed lab networks.
The strongest evidence covers endpoint authentication, persistent custody
and recovery. The next release needs a mandatory peer and control-message
policy, protection of persistent key material, and a repeatable hardened
build for each implementation. The Rust flight application still needs
equivalent confinement evidence.

This review maps controls to the [MITRE CWE hierarchy](https://cwe.mitre.org/data/definitions/1000.html).
The identifiers describe the errors the controls are designed to prevent.
They are neither confirmed defects nor severity scores. Passing tests do
not rule out untested coding errors. No upstream or application code was
changed during this review.

## Scope and confidence

The [evidence record](c-rust-assurance.json) contains 33 Git revisions,
the Cargo lockfile digest and 76 package entries, selected build artifacts,
test names, counts and fingerprints. The integration baseline is
`cdca4d6` with BPNode `fead9b5`, BPLib `2ff9db7`, BSL `360b8ff` and
cFS bundle `38dc973`. Rust references below are relative to the
[reviewed Rust tree](https://github.com/banderson777/bpsec-bplib-rust/tree/e75ab594f74d254fc6b82b5c557558c2d78f9d71).

| Scope | Work performed |
| --- | --- |
| Integration, BPNode, BPLib, integration BSL and Rust | Compared 1,082 selected source, test, build and configuration inputs against the VM. This included 345 C, 186 header, 17 C++ and 73 Rust files. All those C, header, C++ and Rust files matched. |
| VM comparison exceptions | 54 documentation tools and two workflow files were absent from the VM export. The ION build helper matched after removing blank lines. All 159 selected Rust files matched. A matching source file does not establish which object files were linked. |
| Security-sensitive paths | Read selected code for policy, encryption, identity, transport, FFI, custody, database operations, reports, resource controls, test supervision, packaging and deployment. Verified selected behaviors with the repository's existing tests. |
| Platform and dependencies | Inventoried the recursive cFS and BSL dependencies. Reviewed interface assumptions and sampled final binaries. Separately reviewed [HDTN and ION](hdtn-ion-security.md). |

This is an implementation-wide **control review with targeted source
inspection**. It is not a line-by-line audit of all application, test,
platform, generated or third-party code. No new exploit testing, external
network assessment, exhaustive dependency advisory review, formal proof
or certification was performed. Earlier [C](review-2026-12-14.md) and
[Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/e75ab594f74d254fc6b82b5c557558c2d78f9d71/docs/review-2026-12-14.md)
reviews supply historical context. Their test totals are excluded below.

## Release priorities

### 1. Require authenticated peers and authoritative control messages

**High priority on shared networks.** Relevant categories include
[CWE-287](https://cwe.mitre.org/data/definitions/287.html),
[CWE-295](https://cwe.mitre.org/data/definitions/295.html),
[CWE-345](https://cwe.mitre.org/data/definitions/345.html) and
[CWE-294](https://cwe.mitre.org/data/definitions/294.html).

The [C TCP adapter](../integration/bplib_tcp_cla.h) implements the lab
STCP and TCPCLv4 profiles without native TLS. Rust `src/tcpcl_tls.rs`
requires TLS 1.3, a peer certificate and IPN identity binding **when
credentials are supplied**. The mutual TLS test checked identity, trust
and downgrade rejection. The [mixed network](mixed20.md) used mutual
TLS only between two Rust peers. Payload security and peer authentication
serve different purposes under [BPSec](https://www.rfc-editor.org/rfc/rfc9172.html#section-7)
and [TCPCLv4](https://www.rfc-editor.org/rfc/rfc9174.html#section-4.4.4).

The C bridge's `BPLib_BSL_EppCcs` and Rust
`examples/support/secure_epp.rs` use directional integrity keys. Rust
checks the authorized peer, offer and acceptance before release.
The EPP and LTP channel contracts also constrain neighbors and packet
types. A configured address, claimed EID, transport ACK or LTP report
alone does not establish custody authority. Signed EPP evidence applies
to that profile. Rust `src/report_archive.rs::verify_report` applies
reporter-key verification when configured. Report structure and local
destination checks alone cannot establish the reporter's identity.

**Release check.** Maintain a per-link policy listing each endpoint,
permitted services, authenticated transport or managed protected network,
custody authority, allowed report sources and key IDs. Enforce the policy
before accepting traffic. Require authenticated reports wherever a report
influences state. Demonstrate that missing credentials, wrong peers,
unrelated or expired signals and duplicate responses cannot authorize
publication or release. Include both ends of every production link.
Keep experimental Pause and plaintext lab tools outside that profile
unless separately approved and tested.

### 2. Protect persistent key state and enforce cryptographic profiles

**High priority before using mission keys.** Relevant categories include
[CWE-312](https://cwe.mitre.org/data/definitions/312.html),
[CWE-323](https://cwe.mitre.org/data/definitions/323.html) and
[CWE-347](https://cwe.mitre.org/data/definitions/347.html).

* [C endpoint security](../integration/bplib_bsl_security.c) selects
  contexts at initialization. Its BCB acceptor checks the context,
  security source, target count, AES variant, scope and 12-byte IV.
  It separates the experimental combined profile. The integration BSL
  uses OpenSSL and its mock BPA key store. Plaintext logging was disabled
  in the tested BSL builds.
* Rust `src/security_profile.rs` selects the strict service using the
  provisioned key. `src/bib.rs` and `src/bpsec.rs` verify the selected
  service. The ION compatibility tests cover the real wire form, endpoint
  binding and allowed relay metadata. BIB alone leaves payloads visible.
  Restrict experimental combined profiles to matching peers.
* C `bpnode/fsw/src/bpnode_pq.c` and Rust `examples/support/pq.rs`
  bind the BPK1 session and key fingerprints to the signed ciphertext.
  The signature covers the package. The local cache of derived keys and
  creation time has a separate trust boundary. The test helpers use
  private lab directories and provisioned PEM material.
* C has an optional source IV audit. Rust tests cover fresh IVs after
  restart and persisted retry bytes. These checks do not establish a
  global key and nonce lifetime across independent encryptors, restored
  backups and cloned machines. See [RFC 9173](https://www.rfc-editor.org/rfc/rfc9173.html).

**Release check.** Separate signing, decapsulation, data and directional
custody keys by role. Bind protected local state to its session and key
epoch, including freshness and rollback policy. Require restricted storage,
backup and dump handling, rotation and retirement evidence. Document
per-key usage limits. Prove that restored nodes either retain valid state
or obtain fresh keys before encrypting. Check the actual provider and
approved mode of each cryptographic operation. The C provider probe
covers AES-GCM and HMAC only. Neither host FIPS mode nor matching PQ
digests qualifies the full Rust, C or PQ crypto path.

### 3. Qualify the deployed native runtime and service domains

**High priority for external deployment.** Relevant categories include
[CWE-250](https://cwe.mitre.org/data/definitions/250.html),
[CWE-732](https://cwe.mitre.org/data/definitions/732.html) and
[CWE-693](https://cwe.mitre.org/data/definitions/693.html).

All six sampled ELF artifacts had non-executable stacks and GNU RELRO.
Only the Rust mixed peer showed immediate binding. The cFS core and
C mixed peer were ET_EXEC. The Rust mixed peer was a dynamically
positioned executable. The C BPNode, C BPLib and Rust cFS modules were
shared objects. Executable PIE criteria do not apply to shared modules.

The [lab policy](../scripts/selinux/bpnode_lab.te) separates keys,
libraries, data and shared memory. It allows broad lab port use.
The [confined driver](../scripts/verify-alma10-confined.sh) checks actual
process domains through the native test harness. The C five-node pass
does not qualify standalone Rust processes, Rust cFS deployments or
HDTN and ION. Other commands ran from an unconfined guest account.

**Release check.** Produce separate, signed release manifests with PIE
for executables, full RELRO with immediate binding, stack protection and
fortification where supported. Verify installed files and loaded libraries
after packaging. Restrict service accounts, allowed ports, key reads,
library writes, IPC, databases and logs. Verify positive and denied access
under each actual service domain, including Rust startup and restart.

## Other code and data boundaries

The following table pairs source evidence with the next assurance check.
Each requirement applies only to the corresponding enabled profile.

| Boundary and CWE categories | Controls reviewed and observed evidence | Remaining check |
| --- | --- | --- |
| Parsing, arithmetic and lengths · 20, 125, 190, 787 | C CBOR bounds, CRC, ingress and BSL tests. Rust `bundle.rs`, `custody.rs` and receive vectors cover duplicate blocks, range overflow, CRC and unsupported-block disposition. | Verify all deployed size ceilings agree across cFE, BP, CLAs and storage. Include target ABI integer widths. |
| C buffer ownership, Rust FFI and lifetime · 119, 416, 476 | C memory, ingress, queue and video-sink regressions passed. Rust `examples/cfs_bpnode_app.rs::RustBpNode_AdmitWithIdentity` checks a non-null pointer and 1–65,536 byte length. The C shim checks published message size and delivery MID. | Document and verify caller guarantees for lifetime, alignment, non-overlap, writable identity, thread ownership and panic boundaries. Rust's type system cannot certify foreign caller contracts. |
| Concurrency and termination · 362, 667, 835 | TCP, custody, SQL ownership and storage parallel tests passed. C tracks partial frames and deadlines. Rust uses deadline streams, per-contact workers and transaction scopes. | Exercise orderly shutdown, cancellation and concurrency under target load. The C header excludes DNS and lock waits from socket deadlines. Require an overall operation budget. |
| Resource limits · 400, 770 | C EPP and LTP lab boundaries are 17,000 bytes. Rust `memory.rs` and `host_custody/retention.rs` support reservations and database page limits. The tests cover pressure, control space and restart. | Supply explicit per-role quotas for disk, WAL, reports, replay history, memory and worker counts. Prove service recovery after the longest planned outage. |
| Durable custody and database correctness · 89, 252, 362 | C BPLib storage uses SQLite bindings and transaction rollback. Rust `host_custody.rs` tracks peer offers and digest-based release. Both request WAL and FULL synchronization. C storage error tests and Rust restart, refusal and handoff tests passed. | Exercise the deployed filesystem, backups, failure reporting and recovery. Preserve replay identities and sequence authority through restore. Repeat the supervised SQLite migration on every schema or engine change. |
| Files, application delivery and diagnostics · 22, 59, 117, 532 | Rust report archive creates private directories and limits report size. C health checks distinguish application readiness from a live process. The separate Python video suite exercises durable delivery. | Enforce ownership of input, spool, archive and log directories. Verify rotated logs, artifacts and core dumps exclude secrets. Require private test outputs. Python simulation results cannot substitute for native checks. |
| Configuration and build integrity · 494, 1104 | Git submodule revisions and the Rust lockfile were recorded. Both examined workflows limit token permissions and pin checkout actions. The Rust native workflow at this revision targets manual dispatch and a named branch. The Python client lists minimum dependency versions. | Require routine main and pull-request checks for both implementations, locked deployment dependencies, signed provenance and an advisory review of the actual shipped package inventory. A lockfile is not an advisory review. |

## Fresh verification

| AlmaLinux check | Result and limits |
| --- | --- |
| Integration CTest with EPP and LTP | 48/48. These include Python drivers. |
| Instrumented integration | 44/44 CTest entries in the ASan/UBSan build. Four additional Python drivers loaded the rebuilt libraries with ASan preloaded, passing 3 EPP, 3 LTP, 3 custody and 18 endpoint cases. Interpreter leak reporting was disabled in those four. Only rebuilt native code was instrumented. This repeats the original selection. |
| Integration BSL | 16/16 separate Unity runners, 347 cases, zero failures or ignores. This is the integration repository's BSL, distinct from ION's separately staged BSL. |
| Rust release, locked and offline | 211 top-level passes, nine filtered child passes, five ignored by Cargo. The [earlier supervised results](https://github.com/banderson777/bpsec-bplib-rust/blob/e75ab594f74d254fc6b82b5c557558c2d78f9d71/docs/validation/2026-12-15-alma-drivers/README.md) cover those five separately. They were not rerun for this review. |
| Rust without default features | 30 library and eight standards-profile passes. Overlaps the release suite. All 13 feature combinations in the repository feature script also passed all-target compilation checks. The full test suite was not repeated for every combination. |
| Post-quantum BPK1 | ML-KEM-768 and ML-DSA-65 exchange matched traffic key digests C to Rust and Rust to C. All 11 negative cases per direction passed. |
| C FIPS and SELinux | Explicit AES-256-GCM and HMAC provider probe passed. All five native nodes and the restarted relay ran as `bpnode_t`. The receiver rejected the same corrupted record twice. The relay retained custody through the 45-second lifetime. Release was observed at 46.101 seconds. Valid content matched byte for byte and all five final custody sets were empty. |

No failing application regression required a code correction. The initial
instrumented build lacked sanitizer runtimes, and Unity needed Ruby.
Signature-verified AlmaLinux packages were unpacked in a private scratch
directory without a system installation. The Rust build still reported
two deprecated atomic API uses. Clippy was unavailable on the VM.
No clean lint or whole-program memory-safety claim is made.

## Reproduce and maintain the evidence

Use the [AlmaLinux setup](alma10-confined.md) with the matching recursive
checkout, a native EPP/LTP mission, the staged BSL dependencies and the
Python environment activated. Use a private scratch path. The commands
below assume the standard sanitizer development packages and runtime
libraries are available. The review used GCC 14.4.1 and Rust 1.100.1.
A separate build directory keeps test instrumentation out of the mission.

```bash
set -euo pipefail
umask 077
work=$(mktemp -d)
native="$PWD/build/native"
rust=$(cd ../bpsec-bplib-rust && pwd)
deps="$PWD/BSL/testroot/usr"
export LD_LIBRARY_PATH="$deps/lib64:${LD_LIBRARY_PATH:-/usr/lib64}"
cmake --build "$native/integration" -j2
ctest --test-dir "$native/integration" --no-tests=error --output-on-failure
cmake -S integration -B "$work/san" -DCMAKE_BUILD_TYPE=Debug \
  -DCFS_BUILD="$native/cfs" -DBPNODE_ENABLE_EPP=ON -DBPNODE_ENABLE_LTP=ON \
  -Dqcbor_DIR="$deps/lib64/cmake/qcbor" -DPython3_EXECUTABLE="$(command -v python3)" \
  -DCMAKE_C_FLAGS="-fsanitize=address,undefined -fno-omit-frame-pointer" \
  -DCMAKE_EXE_LINKER_FLAGS="-fsanitize=address,undefined"
cmake --build "$work/san" -j3
ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
  ctest --test-dir "$work/san" --no-tests=error --timeout 90 \
  -E '^(epp_regression|ltp_regression|epp_custody_regression|endpoint_security_regression)$'
for spec in integration/test_epp.py:bplib_epp_cla integration/test_ltp.py:bplib_ltp_cla \
            demo/test_epp_custody.py:bplib_bsl_security demo/test_security.py:bplib_bsl_security
do
  ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
  LD_PRELOAD="$(gcc -print-file-name=libasan.so)" \
    python3 "${spec%:*}" "$work/san/lib${spec#*:}.so"
done
cmake -S BSL -B "$work/bsl" -G Ninja -DCMAKE_PREFIX_PATH="$deps" \
  -DMLIB_INCLUDE_DIR="$deps/include/m-lib" -Dqcbor_DIR="$deps/lib64/cmake/qcbor" \
  -Dunity_DIR="$deps/lib64/cmake/unity" -DBUILD_UNITTEST=ON -DBUILD_MOCK_BPA=ON \
  -DTEST_MEMCHECK=OFF -DBUILD_DOCS_API=OFF -DBUILD_DOCS_MAN=OFF -DBSL_LOG_PLAINTEXT_ENABLE=OFF
cmake --build "$work/bsl" -j3
ctest --test-dir "$work/bsl" --no-tests=error
(
  cd "$rust"
  cargo test --locked --offline --release --all-features --all-targets --no-fail-fast -- --test-threads=1
  cargo test --locked --offline --release --no-default-features --lib --test standards_profiles -- --test-threads=1
  cargo build --locked --offline --release --features pq --example verify_package
  cargo check --locked --offline --all-targets
  cargo check --locked --offline --all-targets --no-default-features
  for features in stcp,tcpcl stcp stcp,pause tcpcl tcpcl,pause pause ltp stcp,tcpcl,pause,ltp epp epp,ltp stcp,tcpcl,pause,ltp,epp
  do
    cargo check --locked --offline --all-targets --no-default-features --features "$features"
  done
)
cc -Ibpnode/fsw/src scripts/pqcheck.c bpnode/fsw/src/bpnode_pq.c -lcrypto -o "$work/pqcheck"
python3 scripts/check_pq_interop.py "$work/pqcheck" "$rust/target/release/examples/verify_package"
"$native/integration/bsl_boundary_test" --require-fips
bash scripts/verify-alma10-confined.sh "$native" "$(command -v python3)"
```

The inventory uses recursive Git revisions and tracked entries, including
tests and supporting tools. For the two main repositories, BPNode, BPLib
and BSL, each manifest digest hashes the compact JSON array of pairs
`[relative_path, sha256_hex]` in Git file order. Selection covers the
source extensions listed per repository, CMakeLists.txt, Cargo.toml,
Cargo.lock and the root Makefile. The package list is lockfile inventory,
including optional dependencies. It is not a deployed SBOM. Recheck
the installed artifacts after changes and retain raw logs and keys only
in restricted storage.
