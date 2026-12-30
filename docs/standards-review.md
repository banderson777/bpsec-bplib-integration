# C and Rust requirements review

27–28 December 2026 UTC · [DIG register](standards-review/dig.csv) · [Standards checks](standards-review/standards.csv) · [Named tests](standards-review/tests.csv) · [Native components](standards-review/components.csv) · [OpenC3 references](standards-review/procedures.csv) · [Source fingerprints](standards-review/sources.csv)

See the [updated RFC and CCSDS traceability matrix](rvtm/README.md) for the 30 December 2026 C and Rust runs and SPP sequence checks.

## Decision

**The measured profile passed the core regression suite. Full conformance remains open.**
A newly added negative control found a C bundle validation gap. The local
correction passed both native profiles. The test proves rejection at the
validator. It does not prove that every ingress path emits the requested
status report. The [BSL follow-up](alma-bsl-memcheck.md) resolves the
host regression and adds an explicit memory qualification gate.
See [COSMOS readiness](cosmos-moc.md) for the offline interface check.

This is a review of the C and Rust implementations. HDTN supplied a
custody peer in a driver test. Neither that result nor an earlier
interoperability matrix is a substitute for individual clause evidence.

### Findings and action

| Priority | Observation and consequence | Disposition |
|---|---|---|
| High | DIG DTN.6.06260 includes the custody transfer extension block (CTEB) among the singleton blocks. The C validator checked three singleton types and block number collisions, but accepted two CTEBs with distinct numbers. Rust rejected the pair. | Added a positive and negative control in BPLib BI. The second assertion initially got success instead of invalid bundle. C now checks for a second CTEB before admission. Both profiles pass both assertions. Verify the on-wire deletion reason and telemetry at the flight interface. |
| High | The AlmaLinux BSL Memcheck run failed in test_CryptoInterface. All 68 functional assertions in that executable passed. Memcheck reported six conditional uses of undefined data from one context in the OpenSSL FIPS provider during EVP_DecryptFinal_ex, reached by the test helper at test_CryptoInterface.c:185. | Closed for the rerun. The independent EVP helper now supplies the detached tag before updates. All 16 executables passed with no suppressions. See the [controlled reproduction](alma-bsl-memcheck.md). |
| High | RFC 9174 implementation scope differs. The C adapter provides a limited TCPCLv4 session implementation. Rust tests mutual TLS, peer identity, wrong trust and downgrade rejection. | Do not credit C with the separate HDTN/Rust TLS test. Document the approved secure transport for each mission link and qualify the actual C endpoint. |
| Medium | The packet-enabled C mission selected strict C99 for a C11 thread-local and omitted the POSIX feature level required by the EPP descriptor operation. The ingress unit harness lacked the new EPP turn stub. | Scoped C11 to the shared LTP source and POSIX.1-2008 to the EPP source. Added the ingress stub. Both 39-component profiles now build and pass. |
| Medium | The delivery regression assumed receipt staging preceded output sync. The application now overlaps them and uses fdatasync. The storage unit fixtures also treated compile-time capacity as the active commit policy. | Intercept both sync APIs. Verify blocked output, blocked receipt and completed worker ownership before return. With host groups enabled require immediate commit of noncustodial data. The delivery regression passed ten repeats. No durability checks were disabled. |
| Medium | Ten historical summaries differ from the current PDF extraction. Procedure identifiers also differ from the selected DIG edition. | Use the source pages and separate procedure inventory below. Never assign pass from a citation, code comment, word match or parent relationship. |

## Source and applicability

Use the experimental [CCSDS 734.20-O-1 BPv7 profile](https://ccsds.org/wp-content/uploads/gravity_forms/5-448e85c647331d9cbaf66c096458bdd5/2025/06/734x20o1.pdf)
and [734.6-O-1 custody and compressed reports](https://ccsds.org/publications/orangebooks/entry/4868/)
for the selected mission services. Record each exception to the referenced
RFCs and the shipping Annex A choices. For LTP consult
[734.1-B-1 with corrigendum](https://ccsds.org/wp-content/uploads/gravity_forms/5-448e85c647331d9cbaf66c096458bdd5/2026/02/734x1b1c1.pdf)
and for EPP consult [133.1-B-3](https://ccsds.org/Pubs/133x1b3e1.pdf).
The host checks cover selected behaviors. A published standard contains
other conditions, options, management interfaces and procedures. This
review does not claim an exhaustive paragraph-by-paragraph certification.

| References | What the evidence exercises | Open qualification boundary |
|---|---|---|
| [RFC 9171](https://www.rfc-editor.org/rfc/rfc9171.html), [RFC 8949](https://www.rfc-editor.org/rfc/rfc8949.html), [RFC 9758](https://www.rfc-editor.org/rfc/rfc9758.html) | BPv7 CBOR structure, CRCs, IPN forms, lifetime, extension actions, reports and singleton checks | Mission identifiers and allocations, full CBOR and URI profiles, all report dispositions and fragmentation applicability. No generic fragmentation claim. |
| [RFC 9172](https://www.rfc-editor.org/rfc/rfc9172.html), [RFC 9173](https://www.rfc-editor.org/rfc/rfc9173.html) | BIB/BCB independent fixtures, scope, tampering and missing-operation rejection, combined security and fresh IVs | Payload-focused profiles with configured keys. Complete target combinations, trust management, IV uniqueness under all restarts and provider qualification remain open. |
| [RFC 9174](https://www.rfc-editor.org/rfc/rfc9174.html) | Negotiation, transfer lengths, segmentation, ACK identity, bounds, TLS tests on Rust | C secure transport, full termination and extension handling. STCP is a separate compatibility mode. |
| [RFC 5326](https://www.rfc-editor.org/rfc/rfc5326.html), 734.1 and 133.1 | LTP red data, interruption, replay, checkpoint recovery, EPI 1 and 4, length transitions and negative indications | Green and mixed service scope, every session indication, actual managed SDLP links, contact-stop resource accounting and flight timing. |
| 734.20 and 734.6 | Negotiated byte ceiling, CCS collections, duplicate and refusal handling, atomic storage, restart and custody release | C mission-size processing, power-cut persistence, all destination roles, full compressed status reporting and operational configuration. |

The new C boundary test sends 10,485,760 patterned bytes over a negotiated
32 KiB segment limit. The sender's local maximum is one byte larger.
The test requires rejection at the peer's limit plus one and byte equality
at the limit on the same session. It passed three repeats. The Rust suite
also tests forwarding at this size. The C test uses opaque transport data.
It does not establish a 10 MiB C BPA, store or flight path.

The paired EPP harness links the actual C and Rust libraries to a single
independent oracle. It checks both service identifiers, all 256 first
octets, incomplete headers, one-byte payloads, short and overlong packets,
idle packets, user and reserved fields, 253/254 and 65,531/65,532 byte
transitions and maximum encoded length without a multi-gigabyte allocation.

## NASA DIG Preliminary Release 3

We extracted the recommendation sections from the four supplied documents,
excluded front matter and the L5 repeated index, checked unique identifiers
against both repositories, verified every starting page, and checked parent
references. The CSV separates the source verification method, historic
locators, current scoped evidence, and proposed acceptance checks.
The proposed checks are section-based planning aids. Read the actual
obligation, preconditions and exceptions before accepting any result.

| Level | Recommendations | Verification method |
|---|---:|---|
| 3 | 18 | Allocate service obligations with the mission owner |
| 4 | 150 | Allocate end node, provider network and management roles |
| 5 | 170 | 152 test, 2 test and inspection, 4 inspection, 3 demonstration, 9 TBD |
| 6 | 626 | 609 test, 9 test and inspection, 6 inspection, 1 analysis and test, 1 analysis |

**56** have related named checks, **46** need fragmentation applicability
review, and **862** remain open for individual evidence. These categories
describe traceability. They do not measure percent compliant. The earlier
index was based on C fba13de and Rust 8812b3b. At least one cited file
changed on 617 C rows and 781 Rust rows. Another 72 C and 124 Rust rows
lack a candidate. A changed file can contain unchanged behavior. The
historical [obligation index](dig-requirements-trace.csv) remains intact.

* Read DTN.3.00070 and DTN.6.05062 in full. The historical summaries are
  abbreviated and the text spans pages.
* Check the continued lists for DTN.6.12180, .19090, .20010, .20020,
  .20080, .20090 and .20100. Preserve all authorized directives, parameters
  and counters in an eventual configuration-level test.
* DTN.6.26270 describes the CTEB array. Include its field list, order and
  semantics in addition to the three-element length.
* Fifteen OpenC3 procedure files parsed successfully. Their 1,328 literal
  references cover 470 IDs present in this release and 53 other distinct
  IDs. Some are only placeholders. Reconcile the latter with the procedure
  owners before using them. The COSMOS operational procedures require the
  mission target, command/telemetry mapping and external tooling. They
  were inventoried, not executed. For example the repeated Hop Count case
  alone cannot establish that two distinct-number CTEBs are rejected.

## Runs and limitations

AlmaLinux 10.3 x86-64, FIPS mode enabled, SELinux enforcing, unconfined
test user, private disposable builds, loopback and host storage. FIPS mode
does not establish product validation. No flight hardware, confined service
or live provider network was qualified. The Ubuntu checkout heads matched
public main when reviewed. The local integration base was 5d23c86 with
BPNode ea2fcda, BPLib 7ca567d, BSL 6dd7aea and Rust f2caf80. The rerun used BPNode 3d8fef3, BPLib 42e3868 and BSL fdfa66c with
the integration changes published alongside this review. Rust sources
were unchanged.

| Suite | Result |
|---|---|
| C integration | 51/51 passed after rebuilding the mission |
| Default and packet-enabled cFS components | 39/39 in each, including the new C singleton check |
| Rust workspace, EPP, LTP and PQ | 317 distinct tests passed. Ten subordinate reruns excluded. Five ignored drivers exercised separately |
| Rust doc and minimal library | 3 and 34 passed respectively |
| BSL memory-checked suite | Initially 15/16. Corrected rerun 16/16, 358 tests, zero errors |
| Paired EPP conformance | 3/3 passed |
| Independent standard profiles | Fixture bytes matched. Eight exchanges each way per BIB and BCB, 16 distinct observed BCB IVs, negative controls passed |
| Native five-node | Exact payload and custody drain passed before and after the C fix |
| Mixed C/Rust | 12/12 after the fix. Rust endpoints, relay, source and sink across EPP, LTP/UDP and LTP/EPP |
| Additional fault and security runs | Expiration, storage recovery, disconnect, mixed protection, key rotation, BIB, combined service, IV restart, rejected input with empty inbox and appended tag passed |
| Signed custody and interruptions | Both Rust endpoint roles across LTP/UDP and LTP/EPP recovered after disruption and restart. Both relay cases recovered a dropped custody response |
| Driver-only Rust tests | Old SQLite writer/new reader and old WAL TCPCL, HDTN native custody, mixed file node and constellation passed. The constellation delivered 48 bundles with zero outstanding |
| Ubuntu WSL | Rust default, minimal, workspace, documentation, optional handoff batching and SQLite upgrade passed |

The full follow-up reran the core, component, fault, restart, security,
five-node and mixed packet cases against the corrected sources. A shell driver originally looked
for tcpcl_probe in the local target directory when a shared Cargo target
was selected. It passed with the default target directory. Unset the
rejection environment variable for the positive control. A value of zero
still selects that mode in the C smoke shim.

## Reproduce the review

Use disposable clean trees at the listed revisions with the accompanying
changes. Set `C` and `R` to their absolute roots. Follow the
[native prerequisites](quickstart.md) and [profile instructions](standards-profiles.md)
for BSL, QCBOR, Jansson, cFS, Python packages, Cargo and the Rust
security CLI. Use GCC and the Linux host with ordinary user privileges.
Keep logs and generated keys in a private directory. The scripts fail
on missing named checks. The BSL memory check has its own required gate.

```bash
set -euo pipefail
umask 077
cd "$C"
T=$(mktemp -d)
B="$C/build/native"
export CARGO_BUILD_JOBS=2
# Prepare BSL dependencies and build the unit-test-enabled library first.
# Use the ordinary bootstrap workflow or the equivalent private staging paths.
GIT_DIR=/dev/null python3 demo/five_node.py build --build-dir "$B" --ltp --epp
cmake -S integration -B "$B/integration" -DBSL_BUILD="$C/BSL/build/default" \
  -DCFS_BUILD="$B/cfs" -DPython3_EXECUTABLE="$(command -v python3)" \
  -DBPNODE_ENABLE_LTP=ON -DBPNODE_ENABLE_EPP=ON
cmake --build "$B/integration" -j2
export CFS_APP_PATH="$C:$C/bpnode/psp_mod:$C/cfs-bundle/apps:$C/cfs-bundle/libs:$C/cfs-bundle/psp/fsw/modules:$C/cfs-bundle/cfe/modules"
cp -r "$B/mission" "$T/plain"
sed -i -e 's/ENABLE_LTP ON/ENABLE_LTP OFF/' -e 's/ENABLE_EPP ON/ENABLE_EPP OFF/' \
  -e 's/INSERTBATCHSIZE=64/INSERTBATCHSIZE=1/' -e '/BPLIB_STOR_HOST_GROUPS/d' "$T/plain/global_build_options.cmake"
for profile in plain packet; do
  defs="$B/mission"
  if [[ $profile = plain ]]; then defs="$T/plain"; fi
  GIT_DIR=/dev/null cmake -S cfs-bundle/cfe -B "$T/$profile-unit" -DENABLE_UNIT_TESTS=ON \
    -DSIMULATION=native -DMISSIONCONFIG=five_node -DMISSION_DEFS="$defs"
  arch="$T/$profile-unit/native/default"
  cmake --build "$arch" --target help > "$T/targets"
  mapfile -t targets < <(awk '$2 ~ /^coverage-(bpnode|bplib).*testrunner$/ {print $2}' "$T/targets")
  test "${#targets[@]}" -eq 39
  cmake --build "$arch" --target "${targets[@]}" -j2
done
bash scripts/check_standards.sh "$R" "$B" "$T/plain-unit/native/default" "$T/packet-unit/native/default" "$T/core"
python3 scripts/test_standards_review.py
# Use full git histories, including the submodules, and PyMuPDF 1.28.2.
python3 scripts/dig_review.py "$DIG_PDF_DIRECTORY" "$R" "$T/core/summary"
diff -r docs/standards-review "$T/core/summary"
```

The summary diff also detects changes in the underlying PDF hashes.
A digest mismatch requires checking the source edition. Keep the
Preliminary Release 3 documents in the original private directory.
The parser expects the four original filenames and physical layout.
Run from a checkout with Git history for baseline comparisons.

Run the additional suites with separate ports and fresh test directories.
Use the matching HDTN test build for the driver-only custody test.
`BSL_TEST_BUILD` must have been configured with both `BUILD_UNITTEST`
and `TEST_MEMCHECK` enabled. The final gate requires actual Memcheck execution.

```bash
cd "$C"
python3 demo/test_five_node.py --build-dir "$B" --run-dir "$T/five" --port-base 32400
for mode in mixed-security expiration storage disconnect; do
  python3 demo/test_custody_edges.py "$mode" --build-dir "$B" --run-dir "$T/$mode" --port-base 34560
done
python3 demo/test_endpoint_restart.py --build-dir "$B" --run-dir "$T/restart" --port-base 34010
cd "$R"
unset CARGO_TARGET_DIR RUST_BPNODE_SMOKE_REJECTION
bash examples/check_sqlite_upgrade.sh
python3 examples/check_hdtn_custody.py "$C" "$B" "$HDTN_SOURCE_ROOT"
python3 examples/constellation/scenario.py "$T/network" --tcpcl-only --session-bundles 4
python3 examples/check_mixed_epp.py "$C" "$B" --base 32000 --evidence "$T/direct"
python3 examples/check_mixed_epp.py "$C" "$B" --case sink --append-tag --base 31800 --evidence "$T/appended"
for link in udp epp; do
  python3 examples/check_mixed_epp.py "$C" "$B" --ltp "$link" --base 32000 --evidence "$T/$link"
  for role in source sink; do
    python3 examples/check_mixed_epp.py "$C" "$B" --ltp "$link" --case "$role" \
      --disrupt --restart --base 31100 --evidence "$T/$role-$link"
  done
  python3 examples/check_mixed_epp.py "$C" "$B" --ltp "$link" --case relay \
    --drop-ccs --base 31500 --evidence "$T/loss-$link"
done
python3 "$C/scripts/check_bsl_memcheck.py" "$BSL_TEST_BUILD" "$T/bsl.log"
```

Project additions are supplied under Apache-2.0 where applicable.
Each dependency and modified upstream file retains its own licensing
and notices.
