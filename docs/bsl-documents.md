# BSL requirements and interface baseline for the C integration

The C integration uses NASA-AMMOS BSL through upstream commit
[`e8aa0cb`](https://github.com/NASA-AMMOS/BSL/commit/e8aa0cb1a1cb4c0a413dd007e1a5c336b2ec6261).
Its documentation is published in a separate repository. On December 9, 2026,
the documentation main branch and its v2.0.0 release both pointed to
[`73211cc`](https://github.com/NASA-AMMOS/BSL-docs/tree/73211cccd8261daa959461d3deb7b27a337e6e86).
The integration previously linked the live guides without pinning a revision.
This review compares the preceding tagged manuals (v1.1.0) with v2.0.0.
There were no later documentation commits on main at the time of review.

## SRD Revision A

The SRD is AMMOS DOC-005735. Revision A is dated August 15, 2025 and was
published to the documentation repository on September 24, 2026. Its change
log says “BSL-GEN-3 Removed”. The actual change in section 4.1.1, Table 8,
printed page 16 (PDF page 20), is a red strikeout across **BSL-GEN-2-3**,
the standalone security-operation uniqueness requirement. The preceding
edition printed that row as active. Plain-text extraction preserves the
words and loses the strikeout. **BSL-GEN-3-0, -3-1 and -3-2** remain printed
as active removal requirements on pages 16–17. Record the identifier
discrepancy pending clarification from the document owner.
[Revision A](https://github.com/NASA-AMMOS/BSL-docs/blob/73211cccd8261daa959461d3deb7b27a337e6e86/BSL%20Software%20Requirements%20Document.pdf)
and [previous edition](https://github.com/NASA-AMMOS/BSL-docs/blob/v1.1.0/BSL%20Software%20Requirements%20Document.pdf).

The bridge continues to validate block numbers and security targets and to
supply the host block-removal callback. Its combined profile decrypts the
BIB, decrypts the payload, and checks payload integrity before releasing
output. These checks serve the endpoint policy and the remaining protocol
and acceptor obligations. The cross-reference discrepancy gives no basis
for removing them. The source and the wire-level regression fixtures show
the actual processing order and acceptance conditions.
[Endpoint implementation](../integration/bplib_bsl_security.c) and
[endpoint tests](../demo/test_security.py).

## SIS and guide changes

| Upstream document | Consequence for this integration |
| --- | --- |
| SIS v2.0, October 1, 2026, sections 2.2, 2.4 and 3.1–3.5 | BSL is a linked C library. The BPA provides host callbacks and drives security processing. The SIS describes four application/convergence-layer interaction points and a policy-provider workflow. The five-node bridge implements a fixed endpoint profile and constructs ordered actions directly. General four-point policy dispatch is a separate capability. |
| User Guide, context and key-store initialization | Install host and key-store services before starting workers. The guide names `BSL_LibCtx_Init()`; the merged public header declares `BSL_API_InitLib()` and `BSL_API_DeinitLib()`. Use the public header for callable signatures. The bridge registers RFC 9173 contexts, serializes transforms on its process-local context, and closes before reinitialization. The general guide describes a context per thread. |
| User Guide, security contexts and Sample Policy Provider | The guide documents COSE options, source-rule correlation for coalescing operations, and `policy_action_no_rules` per interaction point (default `nothing`, optional `delete_bundle`). These options belong to the sample provider. The fixed endpoint accepts AES-256-GCM and optional HMAC-SHA-512 according to its configured profile. It does not read the sample provider's JSON configuration or expose COSE as a BPNode option. |
| Product Guide, compiling and linking | Installed consumers can use `find_package(bsl CONFIG REQUIRED)` or the BSL pkg-config modules. `BUILD_MOCK_BPA` controls the example executable. This lab links the Mock BPA host library for wire access and builds the pinned sources through its integration CMake project. The executable is also used for upstream acceptance tests. |
| SIS section 2.1, deployment environment | Upstream identifies RHEL 9 x86-64 and calls for testing with FIPS mode enabled and SELinux enforcing. This review exercised Ubuntu x86-64. RHEL/FIPS/SELinux qualification remains open. |
| PDR and CDR | Neither historical design presentation changed between these documentation tags. The upstream documentation README directs integrators to the in-source API for the realized interfaces. |

[Software Interface Specification](https://github.com/NASA-AMMOS/BSL-docs/blob/73211cccd8261daa959461d3deb7b27a337e6e86/BSL%20Software%20Interface%20Specification.md),
[User Guide](https://github.com/NASA-AMMOS/BSL-docs/blob/73211cccd8261daa959461d3deb7b27a337e6e86/user-guide/manual.adoc),
[Product Guide](https://github.com/NASA-AMMOS/BSL-docs/blob/73211cccd8261daa959461d3deb7b27a337e6e86/product-guide/manual.adoc),
[public C API](../BSL/src/bsl/BPSecLib_Public.h) and
[sample provider schema](../BSL/src/bsl/sample_pp/config-schema.json).

## Verification of the December integration

- All 16 BSL CTest targets and all 39 C integration tests passed.
- The upstream Mock BPA suite passed 126 tests and 54 subtests. Two COSE
  ML-DSA cases skipped on the local OpenSSL 3.0.2 build. Results cover the
  executed fixtures, not every mission deployment or SRD requirement.
- The native five-node test delivered byte-identical segments, released custody
  at all five nodes, and verified clean Software Bus teardown and endpoint key rotation.
- Controlled failures of each of the two OpenSSL cipher initialization calls
  returned an endpoint error, preserved the caller's output buffer, reported
  zero output bytes and logged the selected AES-256-GCM cipher name.

## Next tests for the native C interface

The existing endpoint suite checks wrong keys, tampering, target structure,
capacity, relay-mutable blocks and lunar endpoint pairs. Native restart
tests cover key rotation. The following are acceptance criteria for
the boundary between BPNode, BPLib and BSL.

| Priority | Test | Pass condition |
| --- | --- | --- |
| 1 | Exchange independently generated bundles in both directions for the supported AES-256-GCM profile and the combined HMAC-SHA-512 plus AES-256-GCM profile. Record keys dedicated to testing, input bytes, scope flags, target numbers, IVs and expected results. | An independent peer accepts C output and the C endpoint accepts the peer's output. Both recover the expected payload. A changed authenticated field is rejected with zero output and the caller's buffer intact. Compare cryptographic results using the recorded IV. |
| 2 | Exercise each host boundary failure independently, including second-key loading, context registration, block creation/removal, allocation, and final encoding. Exercise the metadata adapter's supported fields and output ownership separately. | Every failed transform leaves caller output untouched. Partial initialization is cleaned up, returned metadata can be released as documented, and a subsequent valid initialization and transform succeed. Run the same cases under address and leak sanitizers. |
| 3 | Hold a transform in progress at a test barrier while another thread calls close. Repeat with queued workers, then reinitialize under the caller's lifecycle lock with different keys. | Close waits for the active operation. A call made after close fails with zero output, old-key ciphertext fails after rotation, new-key traffic succeeds, and the workers exit without a race or deadlock. |
| 4 | Interleave valid and invalid protected application bundles on a native C source–relay–destination route, including an outage and restart with protected bundles already in durable storage. | The receiver publishes only the expected authenticated payloads, exactly once per application file. A failed transform publishes no file. Trace custody decisions separately at their designated hop and verify retained rows against those decisions and expiry. |
| 5 | Repeat the supported endpoint profiles on RHEL 9 with FIPS mode enabled and SELinux enforcing. Capture the provider selection, service security context and algorithm results. | Supported operations complete through the configured provider, unavailable algorithms fail cleanly, and the native node can access its intended key and storage locations under enforcement. Record skips separately from passes. |

Use the [RFC 9173 Appendix A examples](https://www.rfc-editor.org/rfc/rfc9173.html#appendix-A)
for known-answer checks at the matching security-context layer. Record which
examples the endpoint policy intentionally rejects. For example, the RFC's
combined example uses one multi-target BCB, while this C endpoint profile
expects two single-target BCBs. A second implementation using the endpoint's
exact policy is needed for the positive, end-to-end combined-profile case.

### Execution and evidence

The Linux CTest targets `endpoint_security_regression` and `bsl_boundary`
exercise priorities 1–3. The Python reference peer uses cbor2, AESGCM and
HMAC directly, without calling BSL. It verifies both targets of the pinned
RFC 9173 A.4 example and checks its inner SHA-384 result before exercising
the endpoint's SHA-512 profile. The peer provides an independent wire and
policy implementation. Third-party DTN product interoperability remains a
separate qualification. GNU linker wrappers inject the C failures only in
the regression executable. CI also runs that executable with sanitizers.

The five-node native bootstrap runs priority 4 with an initially disconnected
sink. A source fault alters one protected record before forwarding. The
harness records its durable ID at the last relay, stops that relay, checks
its closed database and restarts it. After the sink rejects the recovered
bundle, the harness checks that no application file was published and that
the relay still holds custody. Valid data and EOF then use the same route.
The destination inventory, byte comparison, completion count and five-node
custody check are mandatory. To repeat using a built five-node mission:

```sh
"$BPSEC_PYTHON" demo/test_custody_edges.py mixed-security \
  --build-dir "$NATIVE_BUILD" --run-dir "$NEW_RUN_DIR"
```

On Ubuntu WSL2 the sink recorded two rejections, the corrupted ID cleared
46.23 seconds after offer with a 45-second lifetime, the expected file
matched byte-for-byte, and all five custody databases drained. The
boundary test passed 25 repetitions with ASan, LSan and UBSan. Valgrind
also reported zero errors and no outstanding allocations.

### RHEL 9 qualification

Run the following on a RHEL 9 x86-64 host already booted in FIPS mode with
SELinux enforcing. Use a locally built native mission, its Python environment,
a new evidence directory and the expected deployed BPNode SELinux type.
Run as the intended service account. Give that account access to the same
storage and key locations used for the deployment under test.

```sh
scripts/verify-rhel9-bsl.sh "$NATIVE_BUILD" "$BPSEC_PYTHON" "$NEW_EVIDENCE_DIR" "$BPNODE_SELINUX_TYPE"
```

The runner checks the OpenSSL default FIPS property in the C process,
checks the selected providers for AES-256-GCM and HMAC, requires ChaCha20
to be unavailable, and runs both endpoint profiles and the native outage
case. It verifies each launched node's actual SELinux type and records its
context and the labels of the lab keys and database. Retain
`qualification.log` and `native/result.json`. Exit 77 records an
ineligible platform. The local Ubuntu preflight returned 77. A qualifying
RHEL 9 execution remains outstanding.

See the [AlmaLinux 10 confined lab](alma10-confined.md) for the separate BPNode policy, reproduction steps and measured results.
