# BSL GCM memory check and AlmaLinux qualification

28 December 2026 UTC · [Requirements review](standards-review.md) · [COSMOS readiness](cosmos-moc.md)

## Release decision

The BSL regression is closed for this build. On AlmaLinux 10.3 the corrected
suite reported 358 tests in 16 executables, zero ignored tests, zero Memcheck
errors and zero suppressions. The finding was in an independent EVP decryption
helper used to verify BSL encryption. No change to the installed provider,
system policy, wire format, key handling, tag length or acceptance criteria
was necessary. This result does not establish product FIPS validation.

The test system was x86-64, FIPS enabled, SELinux enforcing, ordinary
unconfined user and loopback links. We tested the integration changes based
on 5d23c86 with BSL fdfa66c, BPLib 42e3868, BPNode 3d8fef3 and unchanged
Rust f2caf80. The WSL files and AlmaLinux inputs matched by SHA-256.
The provider and libraries were openssl-fips-provider and openssl-libs
3.5.10-1.el10_3.alma.1. Memcheck was Valgrind 3.27.1-2.el10_3.

## Reproduction and isolation

The original test at BSL 6dd7aea passed all 68 functional cases in
`test_CryptoInterface`. Its six encryption cases exercised two AES key sizes
and empty, nine-byte and ten-byte plaintext. The unmodified Memcheck run
reported six conditional uses of undefined data in one context, through
`EVP_DecryptFinal_ex` in the helper at line 185. The original suppression
covered libcrypto, while this trace passed through fips.so.

Temporary definedness checks on IV, AAD, ciphertext and the 16-byte output
tag, including before the old tag annotation, did not report undefined
input. Changing IV length to 12 bytes or using a fixed, initialized output
buffer did not resolve the warning. Keeping one test binary and changing
when it supplied the expected tag produced the following sequence.

| Expected tag installed | Functional tests | Memcheck errors |
|---|---:|---:|
| Before AAD | 68/68 | 0 |
| After ciphertext update | 68/68 | 6 |
| Before AAD again | 68/68 | 0 |

The [standalone EVP probe](../scripts/fips_gcm_order.c) independently
reproduces the effect without BSL. It requires FIPS default properties and
checks that both AES-GCM ciphers come from the FIPS provider. Each run uses
fresh test material for two key sizes and lengths from 0 to 64 in steps of
eight. All 18 valid decryptions matched in each mode.

| Stage | Timing | Memcheck errors |
|---|---|---:|
| 0 | Before AAD | 0 |
| 1 | After AAD and before payload | 0 |
| 2 | After payload and before final | 16 |

This isolates late tag installation as the trigger on this system.
[OpenSSL's GCM contract](https://docs.openssl.org/3.5/man3/EVP_EncryptInit/)
permits the original ordering before finalization.
[OpenSSL issue 19719](https://github.com/openssl/openssl/issues/19719)
also describes order-sensitive Memcheck reports. The observations do not
distinguish an internal provider defect from a Valgrind modeling problem.
No assumption that the finding is benign is needed to pass the new tests.

## Correction and guards

* The test helper installs its full detached tag before any update, checks
  every EVP result and releases the context on every exit. The helper
  reports zero length until authentication succeeds. It clears provisional
  bytes on failed finalization. The test allocates room for final output
  even for an empty message.
* All six valid cases still require exact recovery. Each now flips one bit
  in each of 16 tag bytes separately and changes the AAD once. These 102
  negative trials must reach finalization, fail authentication and report
  zero plaintext length. Setup failures cannot count as rejection.
* The tag annotation now checks definedness instead of declaring the
  result defined. The old conditional-branch suppression was removed.
  The streaming path for an appended tag remains supported. The mixed
  direct EPP appended-tag sink case passed.
* The [BSL gate](../scripts/check_bsl_memcheck.py) checks registration,
  Memcheck invocation, leak and origin options, CTest status, per-process
  error summaries and Unity results. A build without memory instrumentation
  cannot be submitted as this qualification profile.

## Run commands

Start with the [test build prerequisites](standards-review.md#reproduce-the-review).
Use a fresh private directory and an existing debug BSL build configured
with BUILD_UNITTEST=ON and TEST_MEMCHECK=ON. Keep verbose logs private.

```bash
set -euo pipefail
umask 077
cd "$C"
evidence=$(mktemp -d)
cmake --build "$BSL_TEST_BUILD" -j2
python3 scripts/check_bsl_memcheck.py "$BSL_TEST_BUILD" "$evidence/memcheck.log"
cc -g -Wall -Wextra -Werror scripts/fips_gcm_order.c -lcrypto -o "$evidence/order"
for stage in 0 1; do
  valgrind --error-exitcode=2 --track-origins=yes "$evidence/order" "$stage"
done
```

For diagnosis only, run the same command with stage 2 manually. On this
host the expected result for that original order is exit code 2. Keep it
separate from release acceptance. A future provider or Memcheck build may
change this result.

## Qualification evidence

The [full run instructions](standards-review.md#reproduce-the-review)
include the C and Rust core and the additional driver runs. The three
generated tables for components, tests and standards matched the audited
inventory byte for byte before updating the BCB follow-up wording. Replaying the same logs verified that change. The first temporary staging tree omitted
`client-test/test_security.py`. Restoring the tracked client-test directory
and rerunning all 51 integration tests resolved that staging error.

| Check | Result |
|---|---|
| BSL CTest and Memcheck | 16/16, 358 tests, 0 errors and 0 suppressions |
| C integration and native components | 51/51, 39/39 default and 39/39 LTP/EPP |
| Rust | 317 distinct workspace tests, 34 minimal, 3 documentation and all five driver-only cases passed |
| Cross-language EPP and security | 3/3 packet checks, independent BIB and BCB fixtures, eight exchanges in each direction per service, 16 distinct observed BCB IVs and negative controls passed |
| Native mission | Exact five-node delivery and custody drain, mixed protection, expiry, storage refusal and recovery, disconnect, key rotation and clean restart passed |
| Mixed mission | 12/12 role and transport cases plus the appended tag, four disrupted restarts and two dropped custody response cases passed |
| Rust external drivers | Historical SQLite writer and live WAL replay, HDTN custody, mixed file handling and constellation passed. The constellation delivered 48 with zero outstanding |
| Additional checks | cFE BIB, combined and independent reference, live C source to Rust delivery and rejection, five-node source restart passed |
| Signed post-quantum package | C to Rust and Rust to C agreed on traffic keys. All 11 negative cases each way passed |

The historical SQLite writer was staged from Git archive
`6660fa6ae274ddd0d39721c9a63a6214520962a7` on the host. Only the source
location and archive extraction in the temporary driver changed because
the VM source snapshots did not include .git. Keep the original driver
when running from a full clone. The optional additional commands follow.

```bash
cd "$R"
unset CARGO_TARGET_DIR RUST_BPNODE_SMOKE_REJECTION
flags="$B/cfs/native/default/apps/bpnode/CMakeFiles/bpnode.dir/flags.make"
core="$B/install/cpu1/core-cpu1"
bash examples/check_cfs_bib.sh "$core" "$flags"
bash examples/check_cfs_bib.sh "$core" "$flags" combined
bash examples/check_cfs_bib.sh "$core" "$flags" combined-reference
bash examples/check_cfs_bpnode_legacy_source.sh "$C" "$B" 37330 "$flags"
RUST_BPNODE_SMOKE_REJECTION=1 bash examples/check_cfs_bpnode_legacy_source.sh "$C" "$B" 37430 "$flags"
python3 examples/check_five_node_source_restart.py "$C" "$B" "$HDTN_SOURCE_ROOT" --port-base 39230 --run-dir "$evidence/ivrestart"
cd "$C"
cc -Wall -Wextra -Werror -Ibpnode/fsw/src scripts/pqcheck.c bpnode/fsw/src/bpnode_pq.c -lcrypto -o "$evidence/pqcheck"
cargo build --manifest-path "$R/Cargo.toml" --release --locked --features pq --example verify_package
python3 scripts/check_pq_interop.py "$evidence/pqcheck" "$R/target/release/examples/verify_package"
```

These results apply to the requirements-review host profile. The OpenC3
mission environment, SELinux confined service deployment and flight
hardware require separate validation.
