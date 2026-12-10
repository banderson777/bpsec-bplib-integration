# Three-component IPN destination routing

A native Linux loopback regression with BSL disabled compared original NASA BPLib `c5fb8358` and BPNode `c9cc1dd` with fork BPLib `39999691` and BPNode `31a3739`. Both configurations used the TX mission's UDP contacts. The observed difference starts when the primary block is decoded and becomes visible when storage selects bundles for egress.

| Wire destination SSP, in arrival order | NASA stored node, service | NASA UDP egress | Fork stored node, service | Fork UDP egress |
| --- | --- | --- | --- | --- |
| `[200,64]` | 200, 64 | Delivered | 200, 64 | Delivered |
| `[0,200,64]` | 0, 200 | Retained, zero egress attempts | 200, 64 | Delivered |
| `[200,64]` | 200, 64 | Delivered | 200, 64 | Delivered |

## Where forwarding stops

1. NASA's primary-block decoder passes the destination to `BPLib_QCBOR_EidDtnNoneParserImpl`. That parser assumes a two-element IPN SSP. For the explicit allocator form it consumes the allocator as the node and the node as the service, then exits the array without assigning the final service element. The bundle is admitted. [Primary-block dispatch](https://github.com/nasa/bplib/blob/c5fb8358dd99149aa7ba463ed416d76049521a3a/ci/cbor/src/bplib_cbor_decode_primary.c#L147) · [NASA IPN parser](https://github.com/nasa/bplib/blob/c5fb8358dd99149aa7ba463ed416d76049521a3a/ci/cbor/src/bplib_cbor_decode_types.c#L188)
2. The store path binds the decoded node and service as SQLite columns. With the outbound contact closed, the middle row already contained `(0,200)`. [Storage bindings](https://github.com/nasa/bplib/blob/c5fb8358dd99149aa7ba463ed416d76049521a3a/bpa/stor/src/bplib_stor_sql_store.c#L179)
3. Contact 0 selects an exact destination of `(200,64)`. BPLib builds the node and service predicates and binds the configured route values. The middle row fails this selection, before convergence-layer transmission. After both controls arrived, it was the only row left and its `egress_attempted` was zero. [Selection predicate](https://github.com/nasa/bplib/blob/c5fb8358dd99149aa7ba463ed416d76049521a3a/bpa/stor/src/bplib_stor_sql.c#L723) · [Route bindings](https://github.com/nasa/bplib/blob/c5fb8358dd99149aa7ba463ed416d76049521a3a/bpa/stor/src/bplib_stor_sql_load.c#L173)
4. The fork's `ParseIpnSsp` reads an explicit allocator when the SSP contains three elements. It stores the packed node number and the service. With allocator zero this produces `(200,64)`. The fork forwarded all three bundles with their original wire destinations and payloads, leaving the store empty. [Fork parser](https://github.com/banderson777/bplib/blob/399996919de86fcc0eededd44436d695ed391bb3/ci/cbor/src/bplib_cbor_decode_types.c#L163)

For this destination, use the two-component form when the path includes the tested NASA build. The test covers allocator zero, an exact route and noncustodial UDP traffic. A retained bundle could match a different configured route for the misdecoded key. This experiment had no such route.

## Repeat the comparison

Supply two native, BSL-disabled TX installation directories, each containing its own `core-tx`, `cf/*.so`, compiled mission tables and startup script. Use the revisions above to reproduce the baseline expectation. Run on Linux with Python 3, `cbor2`, GNU `stdbuf` and the mission's loopback ports available (command ingress 1234, UDP ingress 4501/4502, UDP egress 4551/4552). From the integration checkout run:

```sh
python3 demo/test_upstream_ipn_routing.py \
  --upstream /path/to/nasa/tx \
  --fork /path/to/fork/tx \
  --run-dir "$(mktemp -d)/ipn-routing"
```

The test creates fresh flight directories and databases, runs the builds sequentially, and retains each console log and database under the run directory. It starts contact 2, injects three independently identifiable CRC-32C bundles and reads the stored destination after each admission. It then opens contact 0 and checks the creation timestamp, sequence, destination and payload on UDP egress. The final database assertion distinguishes the upstream stranded row from the fork's complete drain. If an updated upstream revision fixes decoding, this pinned comparison will flag the changed behavior at admission.

The optional `--rust-cli /path/to/target/debug/examples/lab_bpsec` argument seals the three fixtures with Rust's combined BIB/BCB profile before admission and opens each forwarded bundle with Rust. The test uses IPN source and report-to EIDs supported by that profile. The original NASA and fork TX builds reproduced the same routing keys and delivery counts shown above with the protected payloads.
