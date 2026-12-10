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
| Accept security from BSL and forward plaintext | Passed. Payload recovered and a separate bundle with damaged ciphertext dropped. | Dropped at HDTN. The acceptor reported missing target mask 2048 (block type 11, BIB). |
| Apply security and forward to BSL | HDTN emitted a BCB. The C endpoint rejected it. | HDTN emitted a BIB and a multi-target BCB. The C endpoint rejected them. |
| Forward BSL protection to mission operations | Delivered and opened by BSL. | Delivered, decrypted and integrity-checked by BSL. |

The combined-profile mismatch is in the grouping of security targets. The C endpoint emits separate BCBs for the payload and BIB. HDTN checks each individual BCB against the full set of target types in its policy. It therefore rejects the payload BCB even though another BCB protects the BIB. [HDTN target check](https://github.com/nasa/HDTN/blob/f92cec5cad507cb69a3a05188334ba29ffdbbf5e/common/bpsec/src/BpSecBundleProcessor.cpp#L895)

In the reverse direction, the HDTN ground station emits security source `ipn:10.1`. The C integration requires `ipn:10.0` for this traffic and one target per BCB. The test checks the source and target coverage on the wire before calling the C acceptor. This qualifies the configured endpoint profiles, rather than every capability of either library. [HDTN security source](https://github.com/nasa/HDTN/blob/f92cec5cad507cb69a3a05188334ba29ffdbbf5e/module/ingress/src/receive.cpp#L454) · [C acceptor policy](../integration/bplib_bsl_security.c)

For a lunar route requiring end-to-end BIB and BCB protection, use HDTN as a transit station with BSL acceptance at mission operations. The regression compares the primary, payload and security blocks across transit, allowing HDTN to add a Previous Node block. A passing regression means each pinned result was reproduced, including the expected rejections. The test does not exercise custody, TCPCL, nonzero IPN allocators or load.
