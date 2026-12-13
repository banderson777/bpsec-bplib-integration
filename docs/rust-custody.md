# Mixed C and Rust custody transfer

## Wire compatibility

Rebuild and install BPLib with BPNode. Before this change the decoder read a
numeric sequence ID immediately below the disposition. Rust's default CCS
puts a collection of triples there, producing C administrative record error
−149 even after correct delivery. Both of the following forms now work for
the nonzero numeric streams assigned by C. Each acknowledges sequence 7 in
stream 1.

* Direct C map `{1: [1, 7, [1]]}`
* Rust CCSDS map `{1: [[1, 7, [1]]]}`

The parser accepts a single contiguous length or alternating included/gap
lengths. It validates the whole map before exposing any entries. The total
across keys is bounded by `BPLIB_CT_MAX_RECVD_SEQ_COLLECTIONS` (5). Ranges
must have odd length, at most 11 elements, positive counts, a bounded total
span and no sequence overflow. Duplicate keys and overlapping included
sequences are rejected. Old empty maps decoded from storage remain no-ops.
Destination-scoped zero BSIDs are outside the C stream index. An EID cannot
be safely mapped onto an unrelated numeric stream.

C still emits direct triples. If a disposition changes while the earlier
signal is open, the sender flushes it before staging the new response.
The acceptance and refusal cannot appear together for the same sequence.
No timer, retention limit or endpoint security policy changed.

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
C binaries still need `RUST_BPNODE_CCS_FORMAT=legacy` at the Rust peer.

For send-result handling, sustained 512-file measurements and the protected
mid-transfer disconnect test, see [custody send timing](custody-send-timing.md).
