# Mixed 20-node convergence-layer regression

The [bidirectional orbital test](alma-return.md) includes SELinux confinement, signed custody feedback and cumulative rates through all 19 hops.

See the [AlmaLinux orbital rerun](alma-orbit.md) for encrypted endpoint custody,
source restart, one-second timers and per-hop measurements with the updated HDTN and ION builds.

On December 15, 2026, **48 of 48** protected BPv7 bundles crossed a fixed
19-link route on one AlmaLinux 10.3 VM. Each pass started 20 fresh logical
nodes. Every bundle traversed all eight link configurations. The
[run record](mixed20-alma10.json) includes the ordered node assignments,
outducts, relay counters, input sizes and SHA-256 of the concatenated
unprotected input bundles for each pass.

| Source → sink | Payload service | Delivered | Received, forwarded and transmitted per ION relay | HDTN ingress / acknowledged |
| --- | --- | ---: | ---: | ---: |
| C → Rust | AES-256-GCM BCB | 12/12 | 12 each | 12 / 12 |
| Rust → C | AES-256-GCM BCB | 12/12 | 12 each | 12 / 12 |
| C → Rust | HMAC-SHA-512 BIB | 12/12 | 12 each | 12 / 12 |
| Rust → C | HMAC-SHA-512 BIB | 12/12 | 12 each | 12 / 12 |

Each batch contained three repetitions of 32, 256, 1,024 and 8,192 random
payload bytes. Total application data was 114,048 bytes. The 912 bundle
hops follow from the fixed route and verified delivery counts. They
exclude transport segmentation, control messages and retry traffic.

## Route and evidence

Read the route from IPN node 10 through nodes 11–28 in sequence, then to
50. In the table, S means the source implementation and D the other
implementation. The letters indicate code selection. Only 10 and 50
perform payload security processing. Node IDs remain fixed when C and
Rust exchange roles.

| Link | Implementations | Outduct in JSON | Configuration |
| --- | --- | --- | --- |
| 10 → 11 | S → Rust | `v4` | TCPCLv4 |
| 11 → 12 | Rust → Rust | `tls` | TCPCLv4 with mutual TLS 1.3 and IPN certificate checks |
| 12 → 13 | Rust → ION | `stcp` | STCP |
| 13 → 14 | ION → HDTN | `udp` | BP over UDP |
| 14 → 15 | HDTN → ION | `tcp` | TCPCLv3 with transfer acknowledgments |
| 15 → 16 | ION → ION | `udp` | BP over UDP |
| 16 → 17 | ION → S | `stcp` | STCP with ION keepalives |
| 17 → 18 → 19 | S → D → S | `epp` | Direct BP in EPP, EPI 4 |
| 19 → 20 → 21 | S → D → S | `ltp` | LTP over UDP |
| 21 → 22 → 23 | S → D → S | `ltpepp` | LTP in EPP, EPI 1 |
| 23 → 24 | S → D | `stcp` | STCP |
| 24 → 25 → 26 | D → S → D | `v4` | TCPCLv4 |
| 26 → 27 | D → S | `stcp` | STCP |
| 27 → 28 | S → S | `v4` | TCPCLv4 |
| 28 → 50 | S → D | `stcp` | STCP |

The [supervisor](../demo/test_mixed_cla.py) starts the sink first and
binds each preceding receiver before starting its upstream peer. The
[C test executable](../integration/mixed_cla_peer.c) and the Rust
`examples/mixed_cla_peer.rs` executable call their respective repository
adapters. Native ION runs at three nodes and HDTN runs at one. Python
prepares input files and checks observations. No Python process forwards
traffic. The TCPCLv4 segment limit is 512 bytes. The LTP senders use
one-second timers and one red segment per block. EPP uses the Linux
lab channel over loopback.

At the 16 C and Rust nodes the supervisor matches creation tuples without
assuming arrival order. It rejects unknown and repeated tuples, compares
the decoded primary, security and payload blocks with the sender's copy,
and allows relay metadata. At the sink it checks the authenticated output,
endpoints and exact input bytes. The driver also requires each ION
`bpstats` snapshot to report a full batch for receive, forward and transmit,
and checks HDTN ingress and TCPCL acknowledgment counts. These are aggregate
checks inside the native relay section. Only the C and Rust nodes have
per-bundle observations.

### STCP regression

The first pilot stopped at node 17. ION sent a zero-length STCP keepalive
before a bundle. The C receiver treated zero as an invalid bundle length
and closed the socket. Rust's standard frame reader also rejects zero.
The ION-facing receiver at 17 now explicitly selects
`BPLib_TCPCLA_ReceiveIonStcp` or `read_ion_stcp_frame` with a single
read deadline. Up to 32 consecutive keepalives may precede a bundle.
A 33rd fails. The default receivers still reject zero and retain their
existing size checks. The change applies only where the caller selects
the ION reader. The general BPNode configuration is unchanged.

## Reproduce

Start with the [ION and HDTN setup](ion-interop.md#reproduce) including
the recursive C build, sibling Rust checkout, Python environment with
`cbor2`, OpenSSL and the private ION installation. Use Python 3.10 or
newer. The VM used integration base `b6b6841`, Rust base `f2dee9b` with
the ION changes and the mixed test additions, ION `bf306f1` with BSL
2.0.1 and HDTN `f92cec5`. Use the matching working sources in both
repositories. The base commits alone lack the mixed test executables.

Run from the integration checkout. Set `HDTN_SOURCE_ROOT` to the absolute
HDTN source path and keep its build dependencies on the library path.
Use an idle VM with user, mount and IPC namespaces enabled. Leave HDTN
management ports and loopback ports 39000–39460 free. The harness isolates
ION shared memory and named semaphores but shares the host network.
Run one supervisor at a time.

```bash
set -e
umask 077
rust=$(cd ../bpsec-bplib-rust && pwd)
lab="$HOME/ion-qualified"
build="$PWD/build/native/integration"
deps="$PWD/BSL/testroot/usr"
export LD_LIBRARY_PATH="$deps/lib64:$deps/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
cmake -S integration -B "$build" -DBPNODE_ENABLE_LTP=ON -DBPNODE_ENABLE_EPP=ON
cmake --build "$build" -j3
cmake --build "$build" --target mixed_cla_peer -j3
(cd "$rust" && cargo build --locked --release --all-features --example mixed_cla_peer)
.venv/bin/python demo/test_mixed_cla.py \
  --ion-root "$lab/ion" --ion-libs "$lab/bsl/lib64" \
  --hdtn-root "$HDTN_SOURCE_ROOT" --c-peer "$build/mixed_cla_peer" \
  --rust-peer "$rust/target/release/examples/mixed_cla_peer" \
  >mixed20-results.json 2>mixed20.log
ctest --test-dir "$build" --output-on-failure
(cd "$rust" && cargo test --locked --release --all-features --all-targets -- --test-threads=1)
```

The default is `--repeat 3`. Use `--repeat 1` for a shorter run, or
`--port-base` to move the data ports. Payloads, keys and TLS credentials
are fresh for every pass. Expect different input hashes on the next run.
The supervisor writes JSON only after all four passes succeed. Keep
diagnostics private.

The accompanying CTest run passed 48/48. Rust passed 211 top-level tests
with five driver-dependent tests ignored. Nine additional filtered child
invocations passed. The [separate UDP matrix](ion-interop.md) repeated
69/69 deliveries and all 52 tamper rejections with identical JSON.

## Limits

This covers the integration repositories' lab transports on the links
listed above. It is not an all-pairs matrix or a test of every optional
transport in upstream ION and HDTN. The C and Rust peers use fixed
forwarding and run outside cFS. No custody, restart, disrupted contacts,
throughput, post-quantum key exchange or physical space link was tested.
FIPS mode was enabled and SELinux was enforcing. The guest ran as
`unconfined_t`. Dedicated `bpnode_t` confinement and cryptographic
module certification are outside this result.

## Companion Rust results

Use the [matching Rust revision](https://github.com/banderson777/bpsec-bplib-rust/tree/e75ab594f74d254fc6b82b5c557558c2d78f9d71)
for the mixed peer and ION compatibility changes. All five tests delegated
by Cargo subsequently passed under their [separate drivers](https://github.com/banderson777/bpsec-bplib-rust/blob/e75ab594f74d254fc6b82b5c557558c2d78f9d71/docs/validation/2026-12-15-alma-drivers/README.md).
