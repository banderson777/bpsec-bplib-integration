# Mixed C and Rust custody transfer

## Wire compatibility

Rebuild BPLib, BPNode and the integration bridge together. Both senders now
default to CCSDS 734.6-O-1 collections. The C codec recognizes both shapes
internally. The native receive path enforces the configured peer format before
custody processing. For sequence 7 in stream 1 the encodings are

* Standard map `{1: [[1, 7, [1]]]}`
* Explicit compatibility map `{1: [1, 7, [1]]}`

The parser accepts a single contiguous length or alternating included/gap
lengths. It validates the whole map before exposing any entries. The total
across keys is bounded by `BPLIB_CT_MAX_RECVD_SEQ_COLLECTIONS` (5). Ranges
must have odd length, at most 11 elements, positive counts, a bounded total
span and no sequence overflow. Duplicate keys and overlapping included
sequences are rejected. Old empty maps decoded from storage remain no-ops.
Zero BSID offers receive a destination-scoped CCS. The C sender uses
nonzero streams for its own offers, so EID identifiers cannot release a
numeric stream. When a disposition conflicts with a pending one, C flushes
the first before staging the second. See the
[standards matrix and migration steps](standards-profiles.md).

## Verify a rebuilt installation

From the integration checkout, use a dedicated native build directory with
the BSL dependency paths configured as described in the main README.

```bash
python3 demo/five_node.py build --build-dir "$NATIVE"
cmake --build "$NATIVE/integration" -j3
ctest --test-dir "$NATIVE/integration" --output-on-failure --timeout 90
```

The storage parser regression checks both encodings, three triples, holes,
duplicates, truncation, mismatched array sizes, zero, overflow and conflicting
claims. The sender regression round-trips each generated map through the
production decoder. Recovery tests cover persisted empty maps.

In the Rust checkout, use the five-node instructions under
`docs/validation/2026-12-12-c-interop/recovery.md`. C nodes 1, 2, 3 and 5
use this mission. Node 4 alternates between C and Rust. The keyless Rust
relay must send an acceptance back to node 3 over the same contact, including
after an age-only retry. Check published bytes and receipts independently.
After shutdown the following query must return zero at every C node.

```sql
SELECT count(*) FROM bundle_data WHERE is_custodial = 1;
```

In local Ubuntu WSL2 testing, all four mixed 128-file trials delivered
128 files plus the EOF record, and all four C controls drained too.
The Rust default CCS format worked with the updated decoder. Older installed
C binaries require `RUST_BPNODE_CCS_FORMAT=legacy` and an explicit
`RUST_BPNODE_LEGACY_CCS_PEER=ipn:30.0` when the old peer is node 30.

For send-result handling, sustained 512-file measurements and the protected
mid-transfer disconnect test, see [custody send timing](custody-send-timing.md).
