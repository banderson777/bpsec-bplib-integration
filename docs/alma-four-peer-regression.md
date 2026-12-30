# C and Rust regression with HDTN and ION

30 December 2026 · AlmaLinux 10.3 · x86-64 · Apache-2.0 for project contributions

**All 34 supported directions between C or Rust and HDTN or ION passed** in the
[114-case matrix](alma-four-peer-regression/metrics.csv). Each entry below covers
both directions for each listed transport. This is the inventory supported by
these lab adapters. No result is inferred for absent combinations.

| Pair | Tested transports | Cases | Bundles delivered |
|---|---|---:|---:|
| C ↔ HDTN | BP/UDP, STCP, LTP/UDP, TCPCLv4 | 8 | 392 |
| C ↔ ION | BP/UDP, STCP, LTP/UDP, BP/EPP | 8 | 392 |
| Rust ↔ HDTN | BP/UDP, STCP, LTP/UDP, TCPCLv4, mutual TLS over TCPCLv4 | 10 | 490 |
| Rust ↔ ION | BP/UDP, STCP, LTP/UDP, BP/EPP | 8 | 392 |

The [85 core](alma-four-peer-regression/original.jsonl) and
[29 extended](alma-four-peer-regression/expanded.jsonl) cases delivered 5,586
bundles including first deliveries. The 5,472 measured payload CRC checks
passed. Additional checks ran separately.

* [C integration](alma-four-peer-regression/ctest.txt) passed 51/51 tests in
  the existing native build. The matrix used separately built mixed peers.
* [SPP](alma-four-peer-regression/spp.txt) delivered four bundles per ordered
  pair across C, Rust and ION, including self-pairs, for 36 deliveries.
  C and Rust each passed 18 packet round trips and 34 negative tests.
* [HDTN and Rust mutual TLS](alma-four-peer-regression/mtls.txt) passed
  three positive trials and rejected all nine invalid configurations or
  peer identities. No trust or identity checks were relaxed.
* [Protected results](alma-four-peer-regression/protected.csv) cover 85 direct
  routes and 33 additional wrapped ION controls. Each ran encryption,
  persistent custody, then access interruption and source restart, 16 bundles
  per phase. All 354 phases passed. Each run verified 32 custody blocks and
  32 custody acknowledgments and rejected modified data and acknowledgments.
  The wrapper applies to the two custody phases. Its encryption-only control
  is direct. The window was four. The retry timer remained one second.

The protected experiment uses two [Rust endpoint processes](../scripts/secure_relay.rs)
with private SQLite stores and two intervening relay implementations.
The controlled loss is on the access link. It exercises ciphertext retransmission
and recovery from durable state. It does not establish native custody at every
intermediate node or resilience to losing the inter-relay link. Across 118
restart trials, median recovery from first loss was 1,014 ms (990–1,259 ms).
Median recovery after access resumed was 392 ms.

The VM had FIPS enabled and SELinux enforcing. The guest lab used host
processes and loopback transport. This run made no flight-domain confinement
or cryptographic module certification assessment. Some test groups overlapped
on the shared VM. Use the measurements to inspect individual trials, not to
rank hardware or forecast sustained link rates. The direct table gives CPU
percentages per process group, adjacent latency, delivered payload rate and
useful-byte fraction at the indicated boundary, RSS and PSS, diagnostic
signals, security checks and deployment costs including threads, file
descriptors and writes. The protected table separates the four process roles.
See the [measurement definitions](alma-cla-resources.md).

## Failures and corrections

The [control log](alma-four-peer-regression/controls.csv) preserves two
installation problems encountered before the final results.

1. All 33 direct protected ION routes with the older installation changed
   the custodian to ipn:10.16 or ipn:10.17. The 33 wrapped controls succeeded.
   Rebuilding [ION 235b8020](https://github.com/banderson777/ION-DTN/tree/235b8020127843b9fde48fe1ad9ce053dfcdafa4)
   with BSL and BIBE in a private prefix restored exact block preservation.
   We reran all 33 core and four extended ION entries, all 33 direct and
   33 wrapped protected entries, and SPP with the pinned build. The collector
   rejects duplicate, missing or unrelated replacements. It preserves every
   non-ION row from the completed runs.
2. Unibo-BP could not load libipc.so.1 for 16 extended cases. Adding the
   staged Unibo-BP library directory and retaining the lab's dependency
   overlay resolved startup. All 29 cases were rerun before ION replacement.

The C repository started at `b8137bb`. The Rust relay source was
[`8c3163e`](https://github.com/banderson777/bpsec-bplib-rust/tree/8c3163e).
The subsequent Rust qualification changes only added tests and evidence.
The [HDTN fork](https://github.com/banderson777/HDTN/tree/aac08558acf105edfd9a899022d3c8d43144ff2e)
used the metered build. See [file digests](alma-four-peer-regression/manifest.txt).
The old lab script expected a removed Rust LTP exchange function. The
[updated adapter](../scripts/build_relay_pairs.sh) patches only a private
copy using SenderIo. It keeps the connected UDP source filter for reports,
sends data and retries to the configured adjacent lab port, and checks
each replacement occurs once. The production socket implementation is unchanged.

## Reproduce and verify

Use the [AlmaLinux setup](alma-qualification.md#reproduction) and
[protected endpoint setup](alma-secure-relays.md#reproduction) with the
revisions above and a new private lab root `T`. Keep certificate material,
stores and raw process logs private. Build ION from a fresh checkout `IS`
with the prepared BSL and dependency paths and a new install prefix `I`.

```bash
set -euo pipefail
umask 077
(cd "$IS" && autoreconf -fi && ./configure --prefix="$I" --disable-man-pages \
  --with-bsl --enable-bibe && grep -q '^#define USING_BSL 1' config.h && make -j3 && make install)
test -x "$I/bin/bibeadmin"
export LAB_CUSTODY_WINDOW=4 LAB_PUBLISH=1 LAB_ION_DIRECT=1
bash scripts/build_relay_pairs.sh
cp scripts/secure_relay.rs "$T/peers/rust/examples/"
(cd "$T/peers/rust" && CARGO_TARGET_DIR="$T/peers/target" cargo build \
  --locked --release --features ltp,epp --example secure_relay)
bash scripts/qualify_secure_relays.sh
```

Run the 114 cases and mutual TLS per the linked setup with the same
`I`, `ION_BSL`, `H`, and mixed peers. Set `OUT=$T/run`. Also run
`ctest --test-dir "$B/integration" --output-on-failure` for the native
build `B` and `python3 demo/check_spp.py --peer "$C_SPP" --peer "$RUST_SPP" --ion-root "$I" --ion-source "$IS" --ion-libs "$ION_BSL"`
with the two built SPP peers. For a clean run using the pinned build throughout,
prepare the collector inputs as follows. The published rerun instead supplied
fresh ION-only measurements in all four final directories.

```bash
mkdir -p "$T/final/base" "$T/final/extra"
for suite in original:base expanded:extra; do
  python3 -c 'import json,sys
for line in sys.stdin:
    if "ION" in json.loads(line)["case"]: sys.stdout.write(line)' \
    < "$T/run/${suite%:*}.jsonl" > "$T/final/${suite#*:}/results.jsonl"
done
ln -s "$T/iondirect" "$T/final/direct"
ln -s "$T/tunnel" "$T/final/wrapped"
python3 demo/report_four_peers.py "$T/export" --collect "$T"
```

To regenerate both tables offline from the published observations including
[protected samples](alma-four-peer-regression/protected.jsonl.gz), run from the integration root.

```bash
python3 demo/report_four_peers.py docs/alma-four-peer-regression
(cd demo && python3 -m unittest test_four_peers test_report_relays test_secure_relays)
```

All 17 offline checks passed. Third-party projects retain their own licenses.
