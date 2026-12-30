# C and Rust requirements verification traceability matrix

Read the [scope, test procedure and source documents](README.md) before using this table. Each row is partial. Use [case links](cases.csv) to expand the IDs into target, procedure and observed result.

## CRC encoding and integrity checks

**RFC 9171 4.2.2, 4.3.1** · `primary`

Recompute the indicated CRC over the encoded block and reject a mismatch.

* C uses `bplib/ci/cbor/src/bplib_cbor_crc.c`. Check `crc_regression`, `cbor_bounds_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/bundle.rs) has these test IDs — BP01, T239, BP05.
* Further verification needed — Full rejection reasons and security-block exceptions.

## Canonical block shape and optional CRC

**RFC 9171 4.3.2** · `canonical`

Check the encoded fields and CRC presence against the block shape.

* C uses `bplib/ci/cbor/src/bplib_cbor_decode_canonical.c`. Check `cbor_bounds_regression`, `crc_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/bundle.rs) has these test IDs — T236, T238.
* Further verification needed — Exact disposition for each malformed block.

## Extension actions and bounded reception

**RFC 9171 4.4, 5.6** · `extensions`

Parse extension blocks before admission and apply the supported unknown-block handling flags.

* C uses `bplib/ci/cbor/src/bplib_cbor_decode_bundle.c`. Check `bpnode_ingress_regression`, `cbor_bounds_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/bpsec.rs) has these test IDs — BP02, T231, BP08, BP12.
* Further verification needed — C singleton tests in components.csv. Verify reason codes end to end.

## Null identity and IPN normalization

**RFC 9171 4.2.5 and RFC 9758** · `identity`

Resolve the endpoint representation before comparing identity and distinguish a null report destination.

* C uses `integration/bplib_bsl_security.c`. Check `bsl_boundary`, `endpoint_security_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/bundle.rs) has these test IDs — BP03, T124.
* Further verification needed — Full allocator, LocalNode, service and authority assignments.

## Age, hop and lifetime behavior

**RFC 9171 4.4.2–3, 5.5, 5.10** · `lifetime`

Retain timing state and discard expired work. Rust also checks age and hop changes during forwarding.

* C uses `bplib/bpa/stor/src/bplib_stor_sql.c`. Check `storage_error_discard_expired_regression`, `storage_recovery_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/bpsec.rs) has these test IDs — BP07, BP04.
* Further verification needed — Clock error, extension order and every deletion path.

## Report checks and authenticated archive handling

**RFC 9171 6.1.1 and CCSDS 734.6-O-1** · `reports`

Check the report identity and integrity policy before publication. The C checks cover component boundaries.

* C uses `integration/bplib_bsl_security.c`. Check `endpoint_security_regression`, `bpnode_ingress_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/report_archive.rs) has these test IDs — SEC07, T052.
* Further verification needed — C report generation, storage and complete compressed reporting are open.

## Integrity protection and checking

**RFC 9172 3.6, 3.9 and RFC 9173 3** · `bib`

Verify the protected data with the configured scope and HMAC key. Reject ambiguous parameters.

* C uses `integration/bplib_bsl_security.c`. Check `video_security_regression`, `endpoint_security_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/bib.rs) has these test IDs — SEC01, T336, SEC08, SEC09, SEC17.
* Further verification needed — Other targets, identities and mission key policy.

## Confidentiality, tag handling and combined processing

**RFC 9172 3.9 and RFC 9173 4** · `bcb`

Match the configured endpoints and security source. Require tag verification before releasing plaintext.

* C uses `integration/bplib_bsl_security.c`. Check `video_security_regression`, `bsl_boundary`, `endpoint_security_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/bpsec.rs) has these test IDs — T332, SEC02, SEC04, SEC05, SEC11, SEC12, SEC13, SEC16.
* Further verification needed — Key management, provider qualification and all policy combinations.

## Session setup, segmentation, cumulative ACK and transfer length

**RFC 9174 4–6** · `tcp`

Negotiate session parameters, check transfer order and compare cumulative acknowledgments with the transmitted extent.

* C uses `integration/bplib_tcp_cla.c`. Check `tcp_cla_regression`, `tcp_queue_regression`, `tcpclv4_chain_smoke`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/tcpcl.rs) has these test IDs — TCP02, TCP01, TCP04, TCP03, TCP05, TCP06, TCP07, TCP08, TCP16.
* Further verification needed — Session termination and all extension error handling.

## 10 MiB encoded transfer and configured limit plus one

**CCSDS 734.20-O-1 3.6** · `size`

Enforce the configured encoded length during transfer. Transport limits and application payload limits differ.

* C uses `integration/bplib_tcp_cla.c`. Check `tcp_cla_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/tcpcl.rs) has these test IDs — T344.
* Further verification needed — C transport only. Prove full-size decode, storage and forwarding in the selected mission.

## CCS collections, bounds and disposition handling

**CCSDS 734.6-O-1 3–4** · `custody`

Decode bounded disposition ranges and correlate custody decisions to outstanding offers.

* C uses `bplib/bpa/ct/src/bplib_ct_ccs.c`. Check `custody_regression`, `storage_ccs_parse_regression`, `storage_ccs_sender_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/custody.rs) has these test IDs — T335, T258, T255, SEC14, TCP10.
* Further verification needed — All BSID allocation policies and non-lab status dispositions.

## Durable admission, rollback, duplicate handling and replay

**CCSDS 734.6-O-1 4.3** · `durability`

Use transactions for admission and release. Retain ownership across failed commits and replay.

* C uses `bplib/bpa/stor/src/bplib_stor_sql_cust.c`. Check `demo_delivery_regression`, `custody_admission_regression`, `storage_durability_regression`, `storage_recovery_regression`, `storage_group_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/host_custody.rs) has these test IDs — DB14, T317, DB07, TCP12, TCP15.
* Further verification needed — Power removal and all destination roles including application acceptance.

## Red data, loss, checkpoint recovery, credit and cancellation

**RFC 5326 6 and CCSDS 734.1-B-1** · `ltp`

Validate session and report bounds, track red-data coverage and retransmit only outstanding work.

* C uses `integration/bplib_ltp_cla.c`. Check `ltp_regression`, `ltp_reply_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/ltp.rs) has these test IDs — T204, T201, LTP06, LTP01, LTP02, LTP04, LTP05, LTP07, LTP11, LTP13, LTP14, LTP15, LTP16, LTP17.
* Further verification needed — All session indications, simultaneous contact-stop outcomes and resource release.

## Packet boundaries and correct service selection

**CCSDS 133.1-B-3 3–4, 734.1 B2 and 734.20 B2.1.6** · `epp`

Inspect the protocol identifier and encoded length before delivering BP or LTP data. Exclude idle packets.

* C uses `integration/bplib_epp_cla.c`. Check `epp_regression`, `epp_custody_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/epp.rs) has these test IDs — EPP04, EPP01, EPP02, EPP03, EPP05.
* Further verification needed — Physical link, managed SDLP and flight adapter acceptance.

## Suspend or resume timers and cancel interrupted sessions

**RFC 5326 §§6–7 and CCSDS 734.1-B-1** · `ltp-timers`

Retain pending exchanges through contact interruption and bound cancellation retries.

* C uses `integration/bplib_ltp_cla.c`. Check `ltp_regression`, `ltp_reply_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/ltp.rs) has these test IDs — LTP03, LTP12, LTP18.
* Further verification needed — Independent BPA notifications and physical loss of signal.

## Deliver only supported space packets

**CCSDS 133.0-B-2 §4** · `spp`

Validate the managed channel, APID, packet type, length and unsegmented flags before handing up data.

* C uses `integration/bplib_spp_cla.c`. Check `spp_api`, `spp_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/spp.rs) has these test IDs — SPP02, SPP03, SPP04, SPP05.
* Further verification needed — Segmentation, other managed services and actual flight links.

## Preserve packet sequence continuity

**CCSDS 133.0-B-2 §4.1.3.4** · `sequence`

Maintain the sequence count per managed channel as contacts close and reopen.

* C uses `integration/bplib_spp_cla.c`. Check `spp_api`, `spp_regression`.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/af8f2b8/src/epp.rs) has these test IDs — SPP01, T039.
* Further verification needed — Cold reset, multi-producer arbitration and mission reset policy.
