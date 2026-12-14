# HDTN ground-station interoperability

This page describes unmodified NASA HDTN. Use the [native HDTN runbook](hdtn-native.md)
for the extended implementation, the C++ patch, profile options and direct
TCPCLv4 tests. Keep the two builds separate when reproducing the comparison.

This optional native test feeds real BPv7 bundles from the compiled BPLib–BSL C bridge into NASA's `hdtn-one-process` UDP ingress and inspects the UDP outduct toward mission operations. It also tests HDTN as the security source and as a transparent relay. The harness supplies traffic and observes delivery in place of a full lunar network. It uses allocator-zero two-component IPN endpoints, AES-256-GCM, 96-bit IVs, scope 7, and optionally HMAC-SHA-512 on the payload with the BIB itself encrypted.

The [current profile matrix](standards-profiles.md) supersedes historical
same-source combined security guidance. The custody harness waits for the
pinned UDP listener, next hop 50 and ingress forwarding path before sending
the first datagram. Its readiness timeout is 30 seconds. No data probe is
replayed to make the test pass. Run the full CTest group with a timeout
of at least 180 seconds per test to include two custody retry intervals.

## Reproduce

Start in the recursive C integration checkout with its [native build dependencies](quickstart.md). On Ubuntu, build both implementations:

```sh
bash scripts/bootstrap.sh --build-only
sudo apt-get install libboost-all-dev libzmq3-dev
export HDTN_SOURCE_ROOT="$(mktemp -d)/HDTN"
git clone https://github.com/nasa/HDTN "$HDTN_SOURCE_ROOT"
git -C "$HDTN_SOURCE_ROOT" checkout --detach f92cec5cad507cb69a3a05188334ba29ffdbbf5e
cmake -S "$HDTN_SOURCE_ROOT" -B "$HDTN_SOURCE_ROOT/build" -G Ninja \
  -DENABLE_BPSEC=ON -DENABLE_OPENSSL_SUPPORT=ON -DUSE_WEB_INTERFACE=OFF
cmake --build "$HDTN_SOURCE_ROOT/build" --target hdtn-one-process -j2
cmake -S integration -B build/native/integration -DHDTN_SOURCE_ROOT="$HDTN_SOURCE_ROOT" \
  -DPython3_EXECUTABLE="$PWD/.venv/bin/python"
ctest --test-dir build/native/integration -R '^hdtn_ground_interop$' --no-tests=error -V
```

Run one copy on an idle test host. HDTN uses its standard UDP ports 4556/4558 and telemetry ports. Each case starts a fresh native process with its own storage, contact plan, policy and random lab keys. The test prints the evidence directory containing the per-case console logs and final JSON. Supply `--run-dir` to the Python script to choose a new evidence directory.

## Results on Ubuntu WSL2

| Ground station role | Payload BCB | Payload BIB plus BCB protection for payload and BIB |
| --- | --- | --- |
| Accept security from BSL and forward plaintext | Decrypted the payload and dropped a separate bundle with damaged ciphertext. The forwarded plaintext payload lacked its required CRC. | Dropped at HDTN. The acceptor reported missing target mask 2048 (block type 11, BIB). |
| Apply security and forward to BSL | HDTN emitted a BCB. The C endpoint rejected it. | HDTN emitted a BIB and a multi-target BCB. The C endpoint rejected them. |
| Forward BSL protection to mission operations | Delivered and opened by BSL. | Delivered, decrypted and integrity-checked by BSL. |

The combined-profile mismatch is in the grouping of security targets. The C endpoint emits separate BCBs for the payload and BIB. HDTN checks each individual BCB against the full set of target types in its policy. It therefore rejects the payload BCB even though another BCB protects the BIB. [HDTN target check](https://github.com/nasa/HDTN/blob/f92cec5cad507cb69a3a05188334ba29ffdbbf5e/common/bpsec/src/BpSecBundleProcessor.cpp#L895)

In the reverse direction, the HDTN ground station emits security source `ipn:10.1`. The C integration requires `ipn:10.0` for this traffic and one target per BCB. The test checks the source and target coverage on the wire before calling the C acceptor. This qualifies the configured endpoint profiles, rather than every capability of either library. [HDTN security source](https://github.com/nasa/HDTN/blob/f92cec5cad507cb69a3a05188334ba29ffdbbf5e/module/ingress/src/receive.cpp#L454) · [C acceptor policy](../integration/bplib_bsl_security.c)

For a lunar route requiring end-to-end BIB and BCB protection, use HDTN as a transit station with BSL acceptance at mission operations. The regression compares the primary, payload and security blocks across transit, allowing HDTN to add a Previous Node block. A passing regression means each pinned result was reproduced, including the expected rejections. The endpoint matrix covers UDP. The native custody regression below also exercises TCPCL on both sides of its test adapter. Both fixtures use allocator zero and a small fixed workload.

## Pinned HDTN deficiencies and closure criteria

These findings apply to HDTN `f92cec5`. The endpoint matrix records the first, third and fourth outcomes on the wire. The GCM finding comes from reviewing the sender's encryption loop. The intact-custody test records the fifth outcome. Use the following checks when qualifying a replacement HDTN build.

| Finding | Evidence and what would close it |
| --- | --- |
| Missing CRC on onward plaintext | The BCB-only acceptor recovered the original bytes and then forwarded a payload with CRC type zero. A passing replacement must emit a valid payload CRC when the acceptor forwards plaintext without another security service. The damaged-ciphertext control must still be dropped. [RFC 9173 §4.8.2](https://www.rfc-editor.org/rfc/rfc9173.html#section-4.8.2) |
| AES-GCM key and IV reuse when sourcing a multi-target BCB | The pinned sender invokes GCM separately for each target with the same key and IV. Keep multi-target **origination** out of this mission profile. A corrected sender must use a distinct key/IV pair for each encryption invocation and produce wire data that its peer verifies. The C and Rust combined senders use independent IVs in separate BCBs. [HDTN sender](https://github.com/nasa/HDTN/blob/f92cec5cad507cb69a3a05188334ba29ffdbbf5e/common/bpsec/src/BpSecBundleProcessor.cpp#L1013) · [RFC 9173 §4.6](https://www.rfc-editor.org/rfc/rfc9173.html#section-4.6) |
| Combined-profile rejection at the acceptor | HDTN evaluates both required target types against each BCB individually. The test records missing mask 2048 for the payload BCB. To qualify an acceptor for this mission, require successful verification across both BCBs and rejection if either required protection is absent. The RFC interpretation and target grouping are discussed below. |
| Fixed source service number | HDTN originates with service 1 and this mission pins service 0 at the C and Rust acceptors. Both EIDs can identify a node. Endpoint interoperability requires an explicitly authorized security-source EID and key at both ends, with a negative check for an unauthorized source. |
| Custody extension type conflict | HDTN interprets type 13 as priority and reports the intact C custody bundle as malformed. Transparent protected transit works when the lab adapter carries custody metadata across the UDP hop. Qualifying HDTN as a custodian would require accepting an intact CTEB, issuing a matching CCS, retaining the subject durably and releasing it upon downstream acceptance or expiry. [Intact-CTEB regression](https://github.com/banderson777/bpsec-bplib-rust/blob/7a28d532d97d85fb8b9b5ffdf10aa91087bb0372/examples/check_hdtn_custody.py) |

The six-extension receive error `-137` was in C BPLib. Its fix and five-node custody-drain regression are described below.

## Five-node protected custody through HDTN

Run this test on the same idle Linux host as the endpoint matrix. Build the five-node
cFS mission with the updated BPLib headers so BPNode, BPLib and their callers agree
on the bundle layout. Starting from the native build in the quickstart:

```sh
cmake -S integration -B build/native/integration \
  -DCFS_BUILD="$PWD/build/native/cfs" -DHDTN_CUSTODY_BUILD="$PWD/build/native" \
  -DHDTN_SOURCE_ROOT="$HDTN_SOURCE_ROOT" -DPython3_EXECUTABLE="$PWD/.venv/bin/python"
cmake --build build/native/integration -j4
ctest --test-dir build/native/integration -R '^hdtn_native_six_block_custody$' --no-tests=error -V
```

For a named evidence directory, run the [driver](../demo/test_hdtn_custody.py) with
`--build-dir build/native --hdtn-root "$HDTN_SOURCE_ROOT" --run-dir PATH` using
the quickstart Python environment. Choose a new directory. It contains the HDTN
console, five BPNode logs, and `result.json`. The run directories also contain
ephemeral endpoint keys and should stay private.

The topology is five native C BPNode processes. On the node 2 to node 3 TCPCL
session, a test adapter sends each protected data transfer through a separate
HDTN UDP station at `ipn:60.0`. HDTN has a contact plan and no BPSec keys. The
adapter carries the hop-local CTEB across the UDP hop separately because the two
stacks assign different meanings to type 13. It restores the CTEB with an unused
block number and a fresh CRC. Custody signals return on the native TCPCL session.
The adapter verifies the primary and protected blocks against the input and checks
the HDTN Previous Node EID. Every protected transfer entering node 3 must have
Previous Node, Bundle Age, BIB, two BCBs, CTEB, and a separate payload.

Node 3 refuses two storage writes; node 2 must retain the data bundle throughout.
After restoring inserts, the test requires byte-for-byte delivery, one publication,
one application receipt, zero custody rows at all five nodes, and no restart of
the refused contact. The five-slot build rejected both the data and EOF at C
ingress with `-137`. The six-slot build passed these checks with the same
1,024-byte data fixture. The fast decoder regression also checks rejection at
the first unsupported extension slot. New storage rows recover from BPv7 wire
data. The legacy reader also recognizes same-ABI raw headers written with five
slots and restores their original payload header at its new offset.

## Configuration choices for this profile

| Need | Configuration or implementation consequence |
| --- | --- |
| Carry combined protection through a ground station | Give HDTN the UDP induct/outduct and contact plan for the destination and omit the BPSec acceptor policy on that transit instance. The tested route leaves decryption and integrity verification to the C destination. Keep endpoint keys there. |
| Have HDTN decrypt a C confidentiality-only bundle | Match the acceptor rule to security source `ipn:10.0`, bundle source `ipn:10.1`, and destination `ipn:50.1` for this fixture. Target payload type 1 and match AES-256-GCM, key and scope 7. Preserve the failure actions. This passed decryption and rejection of damaged ciphertext. Forwarding the resulting plaintext still requires the HDTN payload-CRC fix. The `securityBlockCrc` parameter applies to the security block itself. |
| Have C accept HDTN-originated protection | The pinned HDTN sets its outgoing security source to service 1 in code. The C bridge checks service 0 in code. Changing an HDTN policy match or its custody service ID cannot change that on-wire identity. A future C per-peer allowlist could authorize an exact service-1 EID for the intended key while keeping current defaults. The combined profile would still require compatible target grouping. |
| Require confidentiality of both payload and BIB and integrity at HDTN | Keep the required targets. The pinned HDTN compares the complete configured target mask with each individual BCB. A target-list edit cannot make that check enforce aggregate coverage across the two BCBs. Supporting this at the endpoint requires implementation work. |
| Obtain native custody across the HDTN hop | The pinned HDTN codec decodes block 13 as its priority extension. The `enforceBundlePriority` option controls forwarding behavior after decoding. Turning it off does not enable CCSDS custody. A C source channel can omit the CTEB via `CustodyTransferBlkConfig.IncludeBlock` for traffic that does not require custody; the five-node custody fixture explicitly enables it. Native custody at HDTN requires compatible CTEB and custody-signal processing. |

See the pinned [HDTN service IDs](https://github.com/nasa/HDTN/blob/f92cec5cad507cb69a3a05188334ba29ffdbbf5e/module/ingress/src/receive.cpp#L454),
[block type assignments](https://github.com/nasa/HDTN/blob/f92cec5cad507cb69a3a05188334ba29ffdbbf5e/common/bpcodec/include/codec/bpv7.h#L92)
and [C endpoint checks](../integration/bplib_bsl_security.c).

## RFC checks and reasons for the C changes

* **Primary integrity.** Neither C profile targets the primary block with a BIB. RFC 9171 therefore requires a primary CRC, even when BPSec authenticates the primary as associated data. The bridge rejects a missing CRC on input to either transformation. The decoder verifies a supplied CRC. The native restart probe and interoperability fixtures now supply CRC-32C, including after changing a timestamp or endpoint. The endpoint regression checks CRC-16 and CRC-32C, omitted and corrupted values, and a cryptographically valid BCB over a CRC-free primary. [RFC 9171 §4.3.1](https://www.rfc-editor.org/rfc/rfc9171.html#section-4.3.1)
* **Encrypted payload.** Both endpoint profiles remove the payload CRC before encryption and require a CRC-free encrypted target on reception. A negative test adds a mathematically valid CRC to the ciphertext and requires rejection with no output. This catches a wire-format error that the GCM tag alone does not detect. [RFC 9173 §4.8.1](https://www.rfc-editor.org/rfc/rfc9173.html#section-4.8.1)
* **Plaintext forwarded after decryption.** Our C acceptor delivers locally. HDTN in the acceptor case forwards onward, which requires a restored target CRC when security protection ends. With a valid primary CRC, the pinned HDTN still emitted payload CRC type zero. The test records that known failure separately from successful plaintext recovery and checks the checksum value if HDTN supplies one. [RFC 9173 §4.8.2](https://www.rfc-editor.org/rfc/rfc9173.html#section-4.8.2)
* **BCB grouping and IV uniqueness.** Separate IVs prevent reuse across these two encryption operations. [RFC 9172 §3.9](https://www.rfc-editor.org/rfc/rfc9172.html#section-3.9) distinguishes encrypting an existing BIB from originating both services at one security source. The historical same-source arrangement is [experimental](standards-profiles.md). Rejection of that layout alone does not establish a violation by HDTN.
* **Security-source identity.** Both service-zero and service-one IPN EIDs can identify the source node. The C endpoint pins a specific EID as a local authorization decision. The profile mismatch alone gives no reason to broaden that trust. [RFC 9172 §3.6](https://www.rfc-editor.org/rfc/rfc9172.html#section-3.6) · [RFC 9758 §5.3](https://www.rfc-editor.org/rfc/rfc9758.html#section-5.3)

### Validation record

On December 10, 2026, the Linux checkout at `f0444c4` passed all 38 integration CTests under Ubuntu WSL2 with the pinned HDTN build enabled. The HDTN test exercised the six combinations in the results table. In separate native cFS runs, the five-node scenario delivered three segments byte for byte and all five nodes released accepted custody. The BPNode restart probe verified clean Software Bus teardown, rejection of the old key and successful operation with the rotated key. These results cover the C endpoint profiles and mission fixtures described above.

The December 10 six-slot rerun on Ubuntu WSL2 passed all 46 configured CTests,
including the endpoint matrix and native six-block custody test. Node 3 refused
two writes, the refused contact restarted zero times, and each of the five final
custody counts was zero. The input and published segment both had SHA-256
`785b0751fc2c53dc14a4ce3d800e69ef9ce1009eb327ccf458afe09c242c26c9`.
The decoder-boundary and SQLite recovery tests also passed with AddressSanitizer,
leak detection and UndefinedBehaviorSanitizer enabled.

### Rust endpoint comparison

Build the Rust peer with `cargo build --locked --example lab_bpsec` in the Rust checkout. From the integration checkout run the same HDTN matrix with Rust as the endpoint:

```sh
.venv/bin/python demo/test_hdtn_ground.py --hdtn-root "$HDTN_SOURCE_ROOT" \
  --library build/native/integration/libbplib_bsl_security.so \
  --rust-cli ../bpsec-bplib-rust/target/debug/examples/lab_bpsec
```

Each case also exchanges protected bundles directly between Rust and C in both directions. The driver validates any local plaintext CRC before comparing content. The Rust run reproduced the six C outcomes in the table above, including the missing forwarded payload CRC. C and Rust both kept their security-source policy enabled.

### December 14 live regression on Ubuntu 26.04.1

The local WSL2 run used C integration `b5a886d`, BPLib `92274e8`, BPNode `d935f03`, BSL `556f588`, cFS `64df8fe`, Rust `e3ffc5e` with extra test-only database checks, and the unmodified HDTN revision above. GCC 15.2 built HDTN with C++17, OpenSSL 3.5.5, Boost 1.83 and ZeroMQ 4.3.5. The two live CTests and 45 other CTests passed. The six-case Rust matrix reproduced the C results, including the three endpoint limitations above. Both protected transit profiles delivered intact. The type-13 negative control still failed at the HDTN decoder as expected.

| Five-node route with the HDTN adapter | Delivery | Custody after drain |
|---|---|---|
| C BPNode at all five nodes | One 1,024-byte segment and EOF. Node 3 refused two writes before recovery without a contact restart. | 0 at each node |
| Rust cFS relay at node 4, session limit 1 | Same bytes and one completion after a C source crash and Rust storage refusal | 0 at each node |
| Rust cFS relay at node 4, session limit 8 | Same bytes and one completion under the same faults | 0 at each node |

An independent read-only check after shutdown verified the three files against their sources and the SHA-256 above. SQLite quick checks passed for each participating store. Rust retained the replay identities without live frames, retries, protected copies, authorized offers, handoffs or pending acceptances. HDTN forwarded four datagrams in the C run including retries, and two in each mixed run. Its logs recorded zero ingress bundles sent to storage. HDTN never took CCSDS custody. The successful route depends on the test adapter and endpoint security termination at the destination.
