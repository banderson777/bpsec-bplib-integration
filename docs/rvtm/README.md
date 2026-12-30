# DTN verification results and traceability

On 30 December 2026 the AlmaLinux host passed 54 C integration tests and two runs of 615 distinct active Rust tests on the updated implementations. These tests support a bounded interoperability profile. Qualification for mission use remains open.

## Find a requirement or a test

1. Start in the [readable matrix](matrix.md) or filter [matrix.csv](matrix.csv) by reference or checkpoint. Each entry records the behavior, implementation approach, C and Rust source locations, named C tests, Rust test IDs, related DIG identifiers and remaining work.
2. In [cases.csv](cases.csv), filter by checkpoint to get every linked procedure or filter by procedure to trace back to its checkpoints. The 17 checkpoints have 115 links to 100 distinct passing procedures. A test can support multiple checkpoints.
3. Match C test names with [CTest results](c.csv). Use the Rust ID to look up the package and match target and name with [the two post-change runs](rust.csv). The [Rust trace register](https://github.com/banderson777/bpsec-bplib-rust/blob/e1f6eda/docs/npr7150/traces.csv) supplies stable IDs, behaviors and proposed SWE links for the measured baseline. Source lines in that register refer to the measured revision.
4. For example, the SPP sequence entry maps to `spp_api` and `spp_regression` in C and SPP01 and T039 in Rust. SPP01 verifies continuity after reopening. T039 exercises managed contact selection. A cold reset requires its own mission policy and test.

The matrix covers selected obligations, including both positive and negative checks. A row's checks may cover different parts in each language. All rows are partial. Neither a related DIG entry nor a procedure name proves all mandatory clauses. Consult the [earlier review](../standards-review.md), [964 DIG entries](../standards-review/dig.csv), [profile precedence and prior C and Rust findings](../standards-profiles.md) and [space packet scope](../spp.md) before allocating additional requirements. Gaps include fragmentation, operational timing, independent session indications, hardware channels and power-loss testing.

## Normative sources for the selected profile

* [RFC 9171](https://www.rfc-editor.org/rfc/rfc9171.html) defines BPv7 processing. [RFC 9758](https://www.rfc-editor.org/rfc/rfc9758.html) updates IPN naming.
* [RFC 9172](https://www.rfc-editor.org/rfc/rfc9172.html) and [RFC 9173](https://www.rfc-editor.org/rfc/rfc9173.html) define bundle security and the default security contexts. Local choices such as key provisioning and trusted relay admission need separate review.
* [RFC 9174](https://www.rfc-editor.org/rfc/rfc9174.html) covers TCPCLv4 and [RFC 5326](https://www.rfc-editor.org/rfc/rfc5326.html) covers LTP.
* See [CCSDS Blue Books](https://ccsds.org/publications/bluebooks/) for LTP 734.1-B-1 and EPP 133.1-B-3 and [SPP 133.0-B-2](https://ccsds.org/Pubs/133x0b2e2.pdf) for packet sequence control. See the [Orange Books](https://ccsds.org/publications/orangebooks/) for the experimental BPv7 profile 734.20-O-1 and custody specification 734.6-O-1. Confirm the mission's adopted editions and optional features before using the matrix.

## Which code was tested

| Scope | Result and limit |
|---|---|
| [Rust qualification source b2a471b](https://github.com/banderson777/bpsec-bplib-rust/commit/b2a471b) | Two 612-pass inventories plus the five external drivers. The [measured evidence](https://github.com/banderson777/bpsec-bplib-rust/tree/e1f6eda/docs/npr7150) shows 2,183/2,315 condition pairs. Of 103 previously open nonpriority conditions, 12 gained a pair, zero pairs were lost and 91 remain open. Of those, 38 have separate feature-build evidence. |
| [Rust role configuration af8f2b8](https://github.com/banderson777/bpsec-bplib-rust/commit/af8f2b8) | The test archive was a7d4c68. Its application, tests, examples and crate sources match af8f2b8 byte for byte. Two identical inventories contained 615 distinct passes, 620 successful executions including repeats and five ignored entries each. Clippy with warnings denied, 42 minimal tests and three doc tests passed. Separate STCP, TCPCL, EPP and LTP configurations compiled. Three standalone STCP tests, the endpoint scenarios and receive-window EOF check passed. The five driver-only results and MC/DC figures belong to the preceding qualification. |
| [C integration 73f4a54](https://github.com/banderson777/bpsec-bplib-integration/commit/73f4a54) and [BPNode 11e4476](https://github.com/banderson777/bp/commit/11e4476) | Fresh CMake integration build with LTP, EPP and SPP enabled against the provisioned BSL, BPLib and native cFS build. All 54 tests passed in 7.74 seconds. The modified BPNode demo and LTP translation units compiled with native cFS flags. The C and Rust contact scheduler transcripts were identical. Full cFS runtime qualification of the new numeric profile remains open. |

The host reported AlmaLinux 10.3, FIPS mode 1 and enforcing SELinux, GCC 14.4.1, CMake 3.31.8, Rust 1.100.1 and OpenSSL 3.5.10. Host settings alone do not demonstrate a particular confined process domain or cryptographic module certification. The Ubuntu OpenSSL 3.0.2 CLI could not create the post-quantum test keys. The BPK1 restart procedure passed in both AlmaLinux runs.

A supervised process stopped while writing a diagnostic during the second Rust inventory. To parse the log copy we inserted a newline after the exact prefix `receive 1: faile` before the complete successful result for `recovery_checks::lunar_ingress_window_rolls_over_before_a_new_contact`. No test outcome was inferred. Both inventories were compared by package, target, name, result and multiplicity. There were three new identities and no removals.

## Additional role checks

| Procedure | Expected behavior observed |
|---|---|
| C `flow_policy` | Parsed direct and relayed paths, rejected ambiguous IDs, invalid slots, key-role mismatches and identical hop keys, and preserved named compatibility. |
| Rust `configured_pairs::endpoint_identity_is_local_policy` | Accepted a valid local pair and rejected partial, duplicate, out-of-range or mixed numeric and preset settings. |
| Rust `endpoint_policy_binds_both_nodes` and `transit_pair_is_pinned_before_admission` | Recovered plaintext only on the intended association. Rejected wrong direction, changed receiver and changing the configured transit pair. |
| [Wire exchange](../../scripts/flow_wire.rs) | C sealed a bundle that Rust opened and Rust sealed one that C opened. Both rejected the wrong destination with the same key. This exercises the BSL bridge directly. |
| [Rust live workers](https://github.com/banderson777/bpsec-bplib-rust/blob/main/examples/check_node_roles.py) | Paths 101 → 77 → 4021, 4021 → 88 → 101 and 65537 → 130 → 41 each delivered four distinct test records byte for byte over loopback LTP with one-second timers. Origin and relay outboxes drained. The intermediate process received no payload key. |

## Reproduce and review

Follow the [C preparation and wire check](../node-roles.md) and [Rust role guide](https://github.com/banderson777/bpsec-bplib-rust/blob/main/docs/node-roles.md). For the pinned measurement use the separate [qualification instructions](https://github.com/banderson777/bpsec-bplib-rust/blob/e1f6eda/docs/npr7150/README.md). Rebuild this trace view from its checked-in ledgers with `python3 docs/rvtm/render.py ../bpsec-bplib-rust` from the C repository. The renderer rejects ambiguous names, absent paths, unresolved references and linked results without a pass. Regeneration checks links and does not execute tests.

For project verification and validation see the [Class A through D evidence views](https://github.com/banderson777/bpsec-bplib-rust/tree/main/docs/assurance). Independent verification, safety allocation and formal acceptance remain pending.
