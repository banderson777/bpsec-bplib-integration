# Standalone BP over Space Packet Protocol

## AlmaLinux 10.3 verification, 28 December 2026 UTC

Every cell reports delivered and verified BPv7 bundles. Rows transmit.
The same nine pairs passed with the development peer and again with the
installed C peer and release Rust peer. Counts below cover the latter run.

| Source to destination | C | Rust | ION |
| --- | ---: | ---: | ---: |
| C | 4/4 | 4/4 | 4/4 |
| Rust | 4/4 | 4/4 | 4/4 |
| ION | 4/4 | 4/4 | 4/4 |

The [driver](../demo/check_spp.py) generated fresh random payloads of 1, 256,
4,096 and 16,384 bytes per pair. It checked source and destination, creation
tuple, primary CRC, exact payload and payload CRC32C. It checked the SPP
bytes directly at exposed adapter boundaries. ION to ION was a black-box
BP delivery control. APID 123, type 0 and counts 0–3 were used with ION.
These were functional tests on an enforcing SELinux host with FIPS enabled.
No cryptographic qualification or link-rate measurement is implied.

C and Rust exchanged framed records through the test process. The other
five cases ran the actual ION BPv7 processes, with UDP at ION's external
BP boundaries and its SPP induct or outduct on the tested link. The driver
builds the ION loopback provider in a private directory, redirecting only
its hard-coded FIFO path. Original provider SHA-256
`d87440d6ef5843a270d161b6047cdefdbf192fc177e08f8348d728a19a0c0944`.
No installed ION file was patched. The [live MOC](cosmos-moc.md) is a
separate native mission test.

## Managed profile

The channel uses the six-byte [CCSDS Space Packet Protocol primary header](https://ccsds.org/Pubs/133x0b2e2.pdf)
and a single serialized BP bundle as its entire data field. Configure the same
APID (0–2046) and packet type (0 telemetry, 1 telecommand) at both ends.
Native contacts share one [sequence counter per sending APID](packet-profile.md#spp-application-identity)
within a process, including across channel reopens. The standalone tool
uses its explicit starting value.

Version is zero, secondary header absent, sequence flags 11 (unsegmented).
The 16-bit length encodes data bytes minus one. The adapter accepts 1–65,536
data bytes. The tested ION FIFO supports at most 65,536 bytes **including**
the header, so limit the serialized bundle to 65,530 bytes with that peer.
Account for BP headers and security blocks before choosing application sizes.

Run one stream per channel. Both sides of the executable use a four-byte
big-endian record size followed by exactly that many bytes. The size prefix
belongs to the stream provider and stays outside the space packet.

```text
spp_peer tx APID TYPE INITIAL_SEQUENCE   bundle records -> packet records
spp_peer rx APID TYPE INITIAL_SEQUENCE   packet records -> bundle records
```

Transmit increments the 14-bit count modulo 16,384 within the process.
Manage restart state externally. The receiver checks the configuration and
packet layout, but does not enforce continuity or suppress duplicates.
Invalid records terminate the peer with nonzero status before releasing the
bad record. The adapters leave BP parsing, CRC checks, BPSec, replay policy
and custody to the bundle agent. They do not segment bundles, drive a radio
or change any existing flight contact table.

The C [API](../integration/bplib_spp_cla.h) uses caller-owned memory.
`BP_SppEncode` supports overlapping input and output. `BP_SppDecode`
returns borrowed data and a sequence number only on success. The
[Rust equivalent](https://github.com/banderson777/bpsec-bplib-rust/blob/46b4d5235c88e90f31de8db466e6cd704d8eb03f/docs/spp.md)
uses a six-byte header and a borrowed slice. Both features default off.
These adapters are independent of the existing cFS software bus path
and [Encapsulation Packet Protocol](epp.md).

## Reproduction

Use the [native prerequisites](quickstart.md) including QCBOR and a sibling
Rust checkout. Start in the integration root. Set CMAKE_PREFIX_PATH to the
QCBOR install prefix if outside the normal search path. Use the default
Cargo target directory or adjust the peer path.

```bash
B=$PWD/build/native
R=$(realpath ../bpsec-bplib-rust)
cmake -S integration -B "$B/integration" -DBPNODE_ENABLE_SPP=ON
cmake --build "$B/integration" --target spp_peer spp_api_test
ctest --test-dir "$B/integration" -R '^spp_' --output-on-failure
(cd "$R" && cargo build --locked --release --no-default-features --features spp --example spp_peer)
peers=(--peer "$B/integration/spp_peer" --peer "$R/target/release/examples/spp_peer")
python3 demo/check_spp.py "${peers[@]}"
```

For the live matrix set I to an installed ION BPv7 prefix with sppcli and
sppclo, IS to the matching source tree and IL to any additional colon-separated
shared-library directories. Use a Linux account with unprivileged user,
mount and IPC namespaces, a C compiler, Python 3.12 with cbor2 and the
project test dependencies. Reserve loopback ports from base 38400 through
38500 or change `--base`. A namespace failure is a failed prerequisite.

```bash
export PYTHONPATH="$PWD/scripts${PYTHONPATH:+:$PYTHONPATH}"
python3 demo/check_spp.py "${peers[@]}" --ion-root "$I" --ion-source "$IS" --ion-libs "${IL:-}"
```

Each executable passed 18 independent packet round trips including rollover,
maximum length and telecommand, plus 34 negative cases including idle APID,
bad lengths, truncation, wrong channel, unsupported headers and segmentation.
The native integration build with EPP, LTP and SPP passed 53/53 CTest cases.
The minimal Rust SPP library passed 36 tests. The workspace run with
`cargo test --locked --workspace --all-targets --features epp,ltp,spp,pq`
reported 329 passes (319 distinct test names), zero failures and five
driver-only tests ignored. Those five were outside this run.

The [five-node flight test](spp-flight.md) selects SPP in the C and Rust
contact tables and verifies both directions through ION with a live COSMOS MOC.
