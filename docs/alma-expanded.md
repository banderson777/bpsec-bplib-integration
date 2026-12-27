# Seven-implementation BPv7 relay matrix on AlmaLinux

The [follow-up qualification](alma-qualification.md) reruns all 114 cases and describes the fixes, configuration changes and remaining uncertainty. This page retains the original baseline.

**23 of 29 new direct cases passed with the upstream configurations.**
The [matrix CSV](alma-expanded/matrix.csv) contains 114 measured cases.
36 of the 42 fresh TCPCL and MTCP cases passed. The remaining 72 measured
rows are explicitly marked historical and come from the
[earlier 85-case run](alma-cla-resources.md). There are 670 other
ordered combinations across the 16 transport profiles. “Not profiled”
means we have no result for that combination. It does not establish that
an implementation lacks a capability.

All four [routes through ION](alma-expanded/bridged.jsonl) passed.
Our C and Rust peers have no native TCPCLv3 or MTCP adapter in this
build. Those tests used a BP/UDP hop on the C or Rust side and a
TCPCLv3 hop on the µD3TN side. They are three-router forwarding tests
and never count as direct µD3TN interoperability.

## Which implementations were publicly available

* ESA's [ground-segment demonstration](https://doi.org/10.1109/JRFID.2024.3415746)
  identifies ESA BP, NASA bplib, NASA ION and µD3TN, including an earlier
  BPv6 scenario. The [OPS-SAT experiment](https://www.spatiam.com/blogs/blog_008.html)
  also connects ION and µD3TN. The C column here uses this project's
  BPv7 bplib integration. It does not reproduce that historical flight build.
* [JAXA's SpaceOps report](https://publications.spaceops.org/2025/download_by_id.php?id=0242)
  describes its DTN Autonomous System Hub (DASH), BPv7/LTP and ION testing.
  The NASA ION fork is represented here. An ION pass cannot establish DASH compatibility.
* No publicly downloadable, buildable ESA-BP or JAXA DASH release was
  verified. The [ESA software catalogue](https://essr.esa.int/project/esa-bundle-protocol)
  returned an error during this review. [Hardy's ESA harness](https://github.com/ricktaylor/hardy/tree/97533b6f28f90dc7497631f9c8976ee63b868ad7/tests/interop/ESA-BP)
  requires a separately supplied checkout. The [IPNSIG inventory](https://ipnsig-pwg.github.io/)
  also notes gaps in public information for both agencies. Those two
  implementations remain untested pending an accessible release. This
  is a public-evidence inventory, not a complete agency software manifest.

## Direct results

Values are arithmetic mean application Mbps over three bursts. Rows send
and columns receive. Each burst contains sixteen new 4,096-byte payloads
after a one-bundle warm-up. Each case starts fresh processes. “Fail” means
the full trial did not finish successfully. We never substitute a retry or
a modified build for a failed stock implementation.

### TCPCLv4

| From ↓ / To → | C | Rust | HDTN | Hardy | Unibo-BP |
|---|---:|---:|---:|---:|---:|
| C | 87.07 | 80.91 | 45.77 | 47.88 | 10.47 |
| Rust | 93.67 | 90.86 | 45.68 | 47.60 | 27.63 |
| HDTN | 636.12 | 375.93 | 653.41 | 123.86 | Fail |
| Hardy | 80.10 | 79.42 | 48.23 | 75.91 | Fail |
| Unibo-BP | Fail | 90.39 | Fail | 84.26 | 89.62 |

### TCPCLv3

| From ↓ / To → | HDTN | ION | µD3TN | Unibo-BP |
|---|---:|---:|---:|---:|
| HDTN | 12.38 | 11.86 | Fail | 6.17 |
| ION | 153.08 | 73.99 | 132.59 | 82.32 |
| µD3TN | 304.82 | 97.78 | 260.67 | 86.37 |
| Unibo-BP | 152.86 | 64.70 | Fail | 90.90 |

### MTCP

| From ↓ / To → | µD3TN |
|---|---:|
| µD3TN | 227.23 |

### Separate controls and routes via ION

| Profile | From | To | Mbps min / mean / max | p95 ms | CPU % mean | RSS KiB mean |
|---|---|---|---:|---:|---:|---:|
| v4 | HDTN | Unibo-BP | 134.96 / 139.66 / 143.89 | 3.625 | 126.1 | 58,270 |
| v4 | Unibo-BP | HDTN | 11.57 / 50.54 / 128.46 | 4.170 | 76.1 | 54,018 |
| tcp | Unibo-BP | µD3TN | 123.88 / 133.79 / 139.98 | 3.073 | 166.2 | 31,998 |
| v4 | Unibo-BP | C | 11.60 / 11.67 / 11.71 | 41.531 | 12.8 | 32,890 |
| via | C | µD3TN | 106.59 / 134.58 / 153.51 | 4.676 | 119.6 | 44,312 |
| via | µD3TN | C | 11.15 / 77.19 / 126.67 | 46.773 | 63.9 | 48,872 |
| via | Rust | µD3TN | 98.15 / 118.56 / 137.94 | 5.152 | 129.7 | 44,470 |
| via | µD3TN | Rust | 11.21 / 88.54 / 132.54 | 46.501 | 69.8 | 49,322 |

New passes **23/29**.
Fresh passes **36/42**.
Combined passes **108/114**.

## Six failures and follow-up checks

* **HDTN ↔ Unibo-BP, TCPCLv4.** Both directions stopped during startup
  with an allocation failure in HDTN. The Unibo session advertises the
  maximum unsigned 64-bit transfer limit. HDTN sizes acknowledgement
  tracking from the advertised transfer and segment limits. Restricting
  the lab Unibo build to a 65,536-byte transfer limit allowed both
  directions to complete. We retained the first two failures and excluded
  these two combinations from further unbounded runs. This remains an
  issue for stock deployments.
* **Unibo-BP → C, TCPCLv4.** C stops at the nonempty transfer extension
  list used for segmented traffic. Increasing just the C segment setting
  to 8,192 failed. Increasing the Unibo file reader too still failed with
  the Unibo segment limit at 4,096. Matching both segment limits and the
  reader at 8,192 let each test bundle fit a single segment. This only
  qualifies that size profile. No receiver validation was bypassed.
* **Hardy → Unibo-BP, TCPCLv4.** One sweep stopped after 12 deliveries.
  Three independent retries passed at 4.22, 3.51 and 3.51 Mbps. The
  intermittent loss remains unexplained. During driver development the
  collector also needed to accept multiple TCP sessions from Hardy.
  Hardy → Hardy and Unibo-BP → Hardy passed after that collector fix.
* **HDTN → µD3TN, TCPCLv3.** Two runs stopped after 20 deliveries, the
  configured HDTN pipeline depth. µD3TN does not negotiate segment ACKs.
  This points to outstanding transfer accounting. We did not establish
  causality or extend the window to conceal the stall. The opposite
  direction passed.
* **Unibo-BP → µD3TN, TCPCLv3.** The Unibo reader splits a serialized
  4 KiB payload plus BP overhead across segments. µD3TN's v3 parser
  expects both start and end flags together. A lab build with an
  8,192-byte sender buffer passed. Larger bundles still need qualification.

The [control results](alma-expanded/controls.csv) and [development runs](alma-expanded/checks.csv)
are separate from the primary grid. The checks include preliminary access
handshake failures, collector revisions, the initial HDTN → C run with
the wrong 512-byte lab segment setting and individual retries. The
reference HDTN → C case uses the established 8,192-byte setting from
`compare_relays.py`. It passed on repeat. The two stock HDTN/Unibo
startup failures predate the collector adjustment.

## Performance, resources and validation

| Self-pair | Mbps min / mean / max | Combined mean CPU % | p95 ms | Useful % | Mean RSS KiB | Mean threads |
|---|---:|---:|---:|---:|---:|---:|
| Hardy TCPCLv4 | 70.67 / 75.91 / 80.72 | 175.52 | 6.08 | 93.86 | 93,888 | 14 |
| Unibo-BP TCPCLv4 | 65.33 / 89.62 / 111.88 | 160.86 | 5.61 | 94.47 | 58,478 | 72 |
| Unibo-BP TCPCLv3 | 75.44 / 90.90 / 106.80 | 153.56 | 5.01 | 96.71 | 58,632 | 72 |
| µD3TN TCPCLv3 | 11.65 / 260.67 / 432.57 | 72.76 | 44.89 | 90.20 | 5,850 | 25 |
| µD3TN MTCP | 11.69 / 227.23 / 349.09 | 60.13 | 44.70 | 84.76 | 5,662 | 22 |

* **CPU and resources.** 100% is one occupied vCPU. Divide by four
  for the pair's share of guest capacity. The CSV gives CPU, RSS, PSS,
  thread, descriptor and kernel write deltas across the first two bursts
  while all processes remain live. Loaded memory and thread counts are
  snapshots, not continuous peaks. Separate endpoint columns include
  ready and high-water RSS. ION bridge rows group the extra adapter with
  the ION side. The injector and collector are excluded from CPU counts.
* **Latency and bandwidth.** Timings include injection, both relays and
  collection. The central link carries native protocol traffic directly.
  Private nftables counters measure IP bytes in both directions at that
  link only. Outside access uses UDP for legacy relays, TCPCLv4 for
  Hardy and Unibo, and MTCP for µD3TN. The TCPCLv4 injector waits for
  segment ACKs. No common physical link or fixed WAN delay was emulated.
  Values in `mbps` are medians. `avg_mbps` averages burst rates equally.
* **Bottlenecks and deployment.** The µD3TN self-pairs had the smallest
  resident footprints and large swings between bursts. Unibo recorded
  about 570 KiB of writes per sampled burst across both nodes. Hardy used
  memory storage with a gRPC sidecar and two Tokio workers per process.
  Unibo and µD3TN required scheduled contacts with a configured rate
  of 100,000,000 in their respective native configuration units. Load
  can vary on this shared platform. Multiple tests overlapped. Do not
  interpret these bursts as sustained link capacity or language rankings.
  See the [three-minute comparison](alma-matched.md) for that separate workload.
* **Security.** We checked endpoint IDs, creation tuples, exact payloads,
  uniqueness and the payload CRC on 48 timed bundles per passing case.
  Integrity checks here do not authenticate senders. These new transport
  profiles use cleartext test links inside private namespaces. They do
  not qualify mutual TLS, BPSec, custody, loss recovery, restart or a
  confined SELinux domain. FIPS was enabled and SELinux enforcing on
  the AlmaLinux 10.3 guest. Processes ran in the lab's unconfined domain.
  µD3TN logged CLA termination errors during some shutdowns. The pass
  criterion covers live delivery, not graceful service shutdown.

## Reproduction

Use the [existing relay lab](alma-cla-resources.md#reproduction) and
[matched C and Rust revisions](alma-matched.md#how-to-reproduce).
The VM used the native C mixed peer, Rust f2caf80 with features
`epp,ltp`, HDTN 5fce01b7 and ION 235b8020. Build these additional
projects in private workspaces.

| Project and revision | Tested build | Upstream license |
|---|---|---|
| [Hardy 97533b6](https://github.com/ricktaylor/hardy/tree/97533b6f28f90dc7497631f9c8976ee63b868ad7) | Ubuntu x86-64, Rust 1.96, protoc, release BPA and TCPCLv4 server | Apache-2.0 |
| [Unibo-BP 756a2e8](https://gitlab.com/unibo-dtn/unibo-bp/-/tree/756a2e8eff9b2f1da568e59c02588e9d1ac9f964) | Ubuntu x86-64 CMake Release, pinned CGR 12752759, default TCPCL build | GPLv3 |
| [µD3TN 4805f05](https://gitlab.com/d3tn/ud3tn/-/tree/4805f05f7a80629488a68ea8adf28f109bbd2bc0) | AlmaLinux x86-64 POSIX, TinyCBOR, nanopb, Jansson and SQLite | AGPLv3 with individually licensed components |

Build the first two in disposable source checkouts. `DESTDIR` stages
Unibo's absolute shell-completion destination outside the system.
Copy the staged runtime tree to the AlmaLinux VM with the same layout.

```bash
set -euo pipefail
umask 077
(cd "$HARDY" && cargo build --release --locked -j 2 \
  -p hardy-bpa-server -p hardy-tcpclv4-server --no-default-features \
  --features hardy-bpa-server/grpc,hardy-bpa-server/tcpclv4)
(cd "$UNIBO" && git submodule update --init --recursive &&
  cmake -S . -B build -DCMAKE_BUILD_TYPE=Release &&
  cmake --build build -j 2 &&
  DESTDIR="$STAGE" cmake --install build --prefix /new)
cp "$HARDY"/target/release/hardy-{bpa,tcpclv4}-server "$STAGE/new/bin/"
```

On AlmaLinux use a Python 3.12 environment with cbor2, protobuf 7.36.2
and jsonschema 4.26.0. Provide the µD3TN checkout with the tinycbor and
nanopb submodules populated. Set the variables below to absolute paths
and use a fresh private output directory. The tests require unprivileged
user, mount, IPC and network namespaces, iproute2 and nftables. The
driver generates a private AAP2 secret and uses local Unix sockets.
Keep runtime logs, stores and keys private.

```bash
(cd "$UD3TN" && ARCH=x86-64 make posix -j2)
export PATH="$STAGE/new/bin:$UD3TN/build/posix:$PATH"
export PYTHONPATH="$UD3TN/python-ud3tn-utils:$UD3TN/pyd3tn:$PWD/scripts:${PYTHONPATH:-}"
common=(--ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H"
        --c-peer "$C_PEER" --rust-peer "$RUST_PEER")
python3 demo/expanded_relays.py "${common[@]}" --out "$OUT/direct" \
  --reference --skip-hdtn-unibo
python3 demo/report_expanded.py --run "$OUT/direct"
python3 demo/expanded_relays.py "${common[@]}" --out "$OUT/via" --via
python3 demo/report_expanded.py --run "$OUT/via"
```

The driver exits nonzero on incomplete delivery. Inspect `results.jsonl`
before proceeding. Use `--select v4-C-Hardy tcp-ION-ud3tn` for individual
cases. The command above skips the two known startup failures and runs
40 direct cases. The archive retains the original two failed observations.
For bounded controls rebuild Unibo in a separate tree. Under
`src/cla/src/cla/tcpcla` set the local transfer MRU to 65536 in both
planned and opportunistic neighbour headers. For the TCPCLv3 control
also increase the outbound file reader in `tcpclav3_session.cpp` to 8192.
For the TCPCLv4 C control also increase the corresponding v4 reader and
both local segment MRUs to 8192. Run the last case using
`--wide-c --select v4-Unibo-C`. Keep each control in a separate output folder.

For offline replay use `python3 demo/report_expanded.py docs/alma-expanded`
and `python3 demo/test_expanded.py`. The new driver, reports and measurements
are Apache-2.0. No external implementation, private log or test secret
is redistributed here.
