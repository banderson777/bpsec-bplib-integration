# HDTN ground-station interoperability

This optional native test feeds real BPv7 bundles from the compiled BPLib–BSL C bridge into NASA's `hdtn-one-process` UDP ingress and inspects the UDP outduct toward mission operations. It also tests HDTN as the security source and as a transparent relay. The harness supplies traffic and observes delivery in place of a full lunar network. It uses allocator-zero two-component IPN endpoints, AES-256-GCM, 96-bit IVs, scope 7, and optionally HMAC-SHA-512 on the payload with the BIB itself encrypted.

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

For a lunar route requiring end-to-end BIB and BCB protection, use HDTN as a transit station with BSL acceptance at mission operations. The regression compares the primary, payload and security blocks across transit, allowing HDTN to add a Previous Node block. A passing regression means each pinned result was reproduced, including the expected rejections. The test does not exercise custody, TCPCL, nonzero IPN allocators or load.

## RFC checks and reasons for the C changes

* **Primary integrity.** Neither C profile targets the primary block with a BIB. RFC 9171 therefore requires a primary CRC, even when BPSec authenticates the primary as associated data. The bridge rejects a missing CRC on input to either transformation. The decoder verifies a supplied CRC. The native restart probe and interoperability fixtures now supply CRC-32C, including after changing a timestamp or endpoint. The endpoint regression checks CRC-16 and CRC-32C, omitted and corrupted values, and a cryptographically valid BCB over a CRC-free primary. [RFC 9171 §4.3.1](https://www.rfc-editor.org/rfc/rfc9171.html#section-4.3.1)
* **Encrypted payload.** Both endpoint profiles remove the payload CRC before encryption and require a CRC-free encrypted target on reception. A negative test adds a mathematically valid CRC to the ciphertext and requires rejection with no output. This catches a wire-format error that the GCM tag alone does not detect. [RFC 9173 §4.8.1](https://www.rfc-editor.org/rfc/rfc9173.html#section-4.8.1)
* **Plaintext forwarded after decryption.** Our C acceptor delivers locally. HDTN in the acceptor case forwards onward, which requires a restored target CRC when security protection ends. With a valid primary CRC, the pinned HDTN still emitted payload CRC type zero. The test records that known failure separately from successful plaintext recovery and checks the checksum value if HDTN supplies one. [RFC 9173 §4.8.2](https://www.rfc-editor.org/rfc/rfc9173.html#section-4.8.2)
* **BCB grouping and IV uniqueness.** The combined C profile follows the separate-BCB construction in §3.9 and uses distinct IVs for the payload and BIB. A literal reading of the shared-target rule in §3.8 conflicts with that construction. Treat this profile as a documented interoperability choice. Copying the pinned HDTN multi-target encryption loop would reuse a key and IV for separate encryptions, in violation of RFC 9173. [RFC 9172 §3.8](https://www.rfc-editor.org/rfc/rfc9172.html#section-3.8) · [§3.9](https://www.rfc-editor.org/rfc/rfc9172.html#section-3.9) · [RFC 9173 §4.6](https://www.rfc-editor.org/rfc/rfc9173.html#section-4.6) · [HDTN encryption loop](https://github.com/nasa/HDTN/blob/f92cec5cad507cb69a3a05188334ba29ffdbbf5e/common/bpsec/src/BpSecBundleProcessor.cpp#L1013)
* **Security-source identity.** Both service-zero and service-one IPN EIDs can identify the source node. The C endpoint pins a specific EID as a local authorization decision. The profile mismatch alone gives no reason to broaden that trust. [RFC 9172 §3.6](https://www.rfc-editor.org/rfc/rfc9172.html#section-3.6) · [RFC 9758 §5.3](https://www.rfc-editor.org/rfc/rfc9758.html#section-5.3)

### Validation record

On December 10, 2026, the Linux checkout at `f0444c4` passed all 38 integration CTests under Ubuntu WSL2 with the pinned HDTN build enabled. The HDTN test exercised the six combinations in the results table. In separate native cFS runs, the five-node scenario delivered three segments byte for byte and all five nodes released accepted custody. The BPNode restart probe verified clean Software Bus teardown, rejection of the old key and successful operation with the rotated key. These results cover the C endpoint profiles and mission fixtures described above.

### Rust endpoint comparison

Build the Rust peer with `cargo build --locked --example lab_bpsec` in the Rust checkout. From the integration checkout run the same HDTN matrix with Rust as the endpoint:

```sh
.venv/bin/python demo/test_hdtn_ground.py --hdtn-root "$HDTN_SOURCE_ROOT" \
  --library build/native/integration/libbplib_bsl_security.so \
  --rust-cli ../bpsec-bplib-rust/target/debug/examples/lab_bpsec
```

Each case also exchanges protected bundles directly between Rust and C in both directions. The driver validates any local plaintext CRC before comparing content. The Rust run reproduced the six C outcomes in the table above, including the missing forwarded payload CRC. C and Rust both kept their security-source policy enabled.
