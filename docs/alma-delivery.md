# Durable destination delivery and orbital interoperability

26 December 2026 UTC · [Apache License 2.0](../LICENSE) for these changes, tests and results.
Upstream components retain their own licenses.

The 4 MiB native file test measured **7.856 Mbps for C** and **13.160 Mbps for Rust**
with grouped durable publication. All 85 available relay directions carried encrypted
bundles. Of those, 52 preserved direct custody and 33 required an opaque wrapper.
The separate 20-node run delivered 48 of 48 bundles after eight simulated link losses.

[Native trials](alma-delivery-native.csv) · [All 816 measured phases](alma-delivery.csv) ·
[316 raw cases](alma-delivery.jsonl) · [240 directional cells](alma-delivery-map.csv) ·
[Four orbital passes](alma-delivery-orbit.json)

## Native file delivery

Two processes on AlmaLinux 10.3, Linux 6.12.0-264.25.1.el10_3.x86_64, four vCPUs,
6,323,024 KiB RAM and local XFS. The host was shared. Three rotating rounds sent
1,024 × 4,096 useful bytes plus EOF per arm over encrypted LTP/UDP. Both endpoints
used persistent custody, 1 KiB SQLite pages, WAL, source admission and release caps
of eight and 1,000 ms custody, checkpoint and report timers. Rust retained its
eight-response, 25 ms aggregation setting. C retained its own aggregation policy.

Each value is a median across three trials unless a range is given. Mbps counts only
useful file bits from source release until transport completion, custody drain **and**
destination completion. The new timing gate waits for C's post-directory-sync completion
message or Rust's empty inbox. The publication column stops earlier at observed final
lengths and EOF. Byte validation follows timing. CPU is percent of one core per process.
PSS is the sum of ready values or the two independently sampled peaks, in MiB.

| Build | Mbps (range) | Publication s | Both s | CPU % source / sink | PSS idle / peak | Sink sync calls | Sink sync time s | Duplex efficiency % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| C previous | 7.489 (6.971–7.877) | 4.473 | 4.480 | 10.89 / 12.72 | 41.64 / 46.83 | 4100 | 4.677 | 91.58 |
| C updated | 7.856 (7.690–7.959) | 4.252 | 4.271 | 11.02 / 12.45 | 41.62 / 46.84 | 4100 | 4.556 | 91.60 |
| Rust previous, unsynced files | 12.390 (12.167–12.447) | 2.707 | 2.708 | 12.21 / 14.79 | 6.60 / 11.38 | 2096 | 2.272 | 91.57 |
| Rust durable cap 1 | 8.541 (7.896–8.853) | 3.925 | 3.929 | 9.13 / 14.45 | 6.71 / 12.74 | 4143 | 4.595 | 91.56 |
| Rust durable cap 8 | 13.160 (13.013–14.099) | 2.524 | 2.550 | 14.75 / 17.61 | 6.74 / 10.94 | 2555 | 3.541 | 91.56 |

* [C BPNode](https://github.com/banderson777/bp/commit/e15f151f9fc10f9b6b8ec745c6d2cd0ef7abbeaf)
  starts output writeback before staging the receipt. Both exclusive temporary files
  use data barriers. The worker always finishes before close, including the error path.
  Receipt readback and directory sync precede no-replace output installation and its
  directory barrier. EOF still checks every segment. The observed 4.9% gain has
  overlapping ranges. Keep the single-part worker optional. The same number of syncs
  still dominates. C retains both receipts and reconstructed files.
* [Rust](https://github.com/banderson777/bpsec-bplib-rust/blob/a0a9977565524235e80b85439cadb3be603b164b/docs/alma-delivery.md)
  now syncs each ADU, installs without replacement and syncs the containing directory.
  A failed callback returns zero to preserve the pending frame. In the dedicated
  destination fixture, `RUST_BPNODE_FILE_GROUP=1..8` drains available rows with one
  directory barrier and one exact transactional retirement per group. No fill delay
  or open transaction during file I/O. Readers may observe a prefix. Replaying
  identical files is safe, and conflicts fail. Use a private, single-writer directory
  per transfer. Unset selects the ordinary callback. Production Software Bus delivery
  stays unchanged. Rust publishes whole records, including EOF, so its disk workload
  differs from C's two-file layout.
* Grouping improved Rust by 54.1% over the durable singleton and 6.2% over the old
  unsynced fixture. Median receiver CPU rose to 17.61%. Sync time sums overlapping calls
  and can exceed wall time. Median combined Linux write charges were 43,843,584 bytes
  for updated C and 55,750,656 for grouped Rust, down from 65,814,528 at cap one.
  Duplex efficiency divides useful bytes by both directions' UDP payload bytes.
* The last reverse checkpoint to source report took a median 0.119 ms for updated C
  and 1.382 ms for grouped Rust. This measures the adjacent control response.
  One old C trial had 1,026 forward checkpoints and one updated C trial had 1,027
  for 1,025 records. Those rows omit ambiguous checkpoint pairings. No forward gap
  exceeded 950 ms. Extra sends alone do not establish a timer expiry. All fifteen
  runs passed byte, authentication and drain checks.

## Interoperability map

Columns give sender → receiver on the **middle CLA**. C, R, H and I denote BPNode C,
Rust CPU, HDTN and ION. Each populated cell passed encryption and interrupted access
with source restart. **D** preserved direct custody. **W** required wrapping the
protected offer inside an opaque bundle because ION changed its custody transfer
extension block (CTEB). An asterisk marks the five adapters without an IPv4 middle-link
loss test. A dash means a missing lab adapter on one or both sides. The CSV identifies
which side. These 155 cells remain untested. Coverage applies to the fifteen modes
exposed by this harness, including local and encapsulation interfaces.

| CLA | C→C | C→R | C→H | C→I | R→C | R→R | R→H | R→I | H→C | H→R | H→H | H→I | I→C | I→R | I→H | I→I |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| udp | D | D | D | W | D | D | D | W | D | D | D | W | W | W | W | W |
| stcp | D | D | D | W | D | D | D | W | D | D | D | W | W | W | W | W |
| v4 | D | D | D | – | D | D | D | – | D | D | D | – | – | – | – | – |
| tcp | – | – | – | – | – | – | – | – | – | – | D | W | – | – | W | W |
| ltp | D | D | D | W | D | D | D | W | D | D | D | W | W | W | W | W |
| tls | – | – | – | – | – | D | D | – | – | D | D | – | – | – | – | – |
| epp | D | D | – | W | D | D | – | W | – | – | – | – | W | W | – | W |
| ltpepp | D | D | – | – | D | D | – | – | – | – | – | – | – | – | – | – |
| ipc | – | – | – | – | – | – | – | – | – | – | D* | – | – | – | – | – |
| encap | – | – | – | – | – | – | – | – | – | – | D* | – | – | – | – | – |
| ltpencap | – | – | – | – | – | – | – | – | – | – | D* | – | – | – | – | – |
| dgr | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | W |
| spp | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | W* |
| file | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | W* |
| bibe | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | W |

The three TCP profiles are TCPCLv4 (`v4`), TCPCLv3 (`tcp`) and the TLS profile
(`tls`). STCP is separate. LTP runs over UDP or encapsulation packets (`ltpepp`).
See the [adapter definitions and limits](alma-secure-relays.md). The relay pair
has no endpoint keys. Two common compiled Rust endpoints protect and open bundles
and exchange authenticated custody signals over a separate reverse UDP path.
A D cell therefore establishes transparent forwarding of the offer between those
endpoints. It does not certify native custody negotiation by the middle stacks.
In all 33 changed-CTEB tests the new source retained four pending frames and four
retry entries, while the destination had neither. Do not silently accept a rewritten
offer or assume an unmodified ION peer unwraps the workaround.

## Seven measurements per direction

The 118 serial control and 198 updated cases yield 288 and 528 phase rows.
Each phase sends sixteen 4,096-byte payloads. These are medians across distinct
directions, excluding redundant fallback phases. The last row includes only
IPv4 links. The new durable phases use a four-offer window, verify persisted
frames, publish the opened bundles as files and wait for the directory sync
before positive acceptance. The source verifies the returned BIB before release.
The destination reopens the database and compares every file against its saved
frame after each phase. Encryption alone does not publish files.

| Phase | Paths | Mbps | Adjacent p50 / p95 ms | Useful % | CPU % origin / TX / RX / destination | Ready / max PSS KiB | Publication ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Encryption | 85 | 58.145 | 0.346 / 0.760 | 94.40 | 6.84 / 15.71 / 17.06 / 11.04 | 16129 / 18443 | — |
| Persistent custody | 85 | 5.967 | 0.467 / 0.855 | 93.09 | 3.77 / 1.91 / 1.48 / 5.50 | 16899 / 20438 | 27.42 |
| Access loss and restart | 85 | 0.470 | 0.485 / 1.414 | 93.07 | 1.66 / 0.27 / 0.33 / 0.49 | 16899 / 19969 | 33.83 |
| Middle-link loss | 80 | 0.473 | 0.559 / 824.882 | 87.18 | 0.58 / 0.27 / 0.36 / 0.63 | 15019 / 17499 | 42.71 |

1. **CPU.** The CSV separates all four roles and includes microseconds per bundle.
   Interrupted wall time includes idle waits. Short bursts are scheduler sensitive.
2. **Latency.** The adjacent measure spans submission through the keyless pair
   and return to the harness, including access sockets. It ends before destination
   file I/O. Nearest-rank p95 of sixteen is the maximum. Access retries are timed
   from resubmission. An in-flight transport stall can enter the middle-link sample.
   Median full recovery was 1,016.01 ms at access and 1,004.55 ms on the link.
   From reopening it was 386.73 and 377.77 ms.
3. **Bandwidth.** Phase throughput counts 65,536 useful bytes and includes endpoint
   processing and any outage. Efficiency uses only metered adjacent bytes. IPv4,
   local records, frames, archives and FIFOs have different denominators.
   The reverse CCS IPv4 byte count is separate. Filter the CSV on CLA, TX, RX,
   phase, path, arm and outage before comparing.
4. **Memory.** The table sums each role's ready PSS and largest sampled PSS.
   Short peaks can be missed. Per-role RSS high-water marks are also archived.
5. **Bottlenecks.** Continuous median destination publication consumed 27.42 ms per
   16 records, compared with 8.23 ms for destination SQLite writes and 14.19 ms
   for origin writes. The serial control reached 2.961 Mbps with custody and no
   file publication. Both the admission window and file guarantees changed.
   Concurrent matrix workers, some overlapping build and regression activity and
   host contention preclude assigning that difference to publication alone. The
   native trials ran separately, serially. Three trials cannot establish a stable
   small speedup. Keep the per-run load and ranges with any quoted result.
6. **Security.** Every case rejected a damaged bundle. Completed custody paths
   rejected modified acceptances, verified 32 valid signals each, and checked
   destination persistence and source drain. Restart paths recovered the saved
   ciphertext. C and Rust used one-second custody and applicable LTP timers.
   HDTN and ION retain their transport-specific timers. FIPS mode was enabled
   and SELinux enforcing. Tests ran in `unconfined_t`. These facts do not certify
   a confined deployment, every crypto provider, sudden power loss or standards
   compliance.
7. **Deployment.** Median continuous writes were 479,232 bytes at origin and
   307,200 at destination. The largest four-role totals reached 190 descriptors
   and 46 threads. Small satellites and rovers should budget for queued frames,
   SQLite WAL, temporary files, retained receipts and restart backlog. Test cap one
   on constrained hardware before increasing it. Lunar surface and relay systems
   need storage through planned outages. Ground stations, cloud deployments and
   MOCs should measure sustained concurrent sessions, storage queueing and CPU
   quotas. Linux write accounting does not measure physical media wear. No power,
   thermal, radiation, long-haul or flight hardware measurements were made.

## Twenty live nodes with a simulated circular pass

[Machine-readable pass records](alma-delivery-orbit.json) include identities, all
19 outducts per pass, ION and HDTN counters, input hashes, resources and both links.
The [mixed chain](mixed20.md) kept fixed routes. Nodes 19 and 21 represent surface
stations separated by 4° along the equator. Node 20 is an overhead relay. The two
duplex LTP/UDP links run through a datagram scheduler. The other 17 links use
the existing lab contacts. No orbit data was inferred from the real Moon.

The synthetic sphere has radius 1,737.4 km, altitude 100 km, relative period
7,080 s and a 5° elevation mask. At the first datagram the first rise is 0.5 s
away. The horizon angle is `acos(R cos(mask)/(R+h)) − mask`. Rotate the satellite
at 80× simulated orbital time, subtract the station longitude, and calculate
range by the law of cosines. Drop below-mask traffic, including packets whose
contact closes before forwarding. Serialize UDP plus 28 bytes at 256 kbit/s
independently per direction and add range / 299,792.458 km/s in real time.
A 256-datagram limit fails the trial on overflow. This exercises acquisition and
recovery with real LTP endpoints. It omits propagation impairments, Doppler,
terrain, ephemerides and dynamic route selection.

| Origin → destination | Protection | Delivered | Exchange s | First visible traffic 19→20 / 20→21 s | Child CPU s | Ready / sampled max PSS KiB |
|---|---|---:|---:|---:|---:|---:|
| C → Rust | BCB | 12/12 | 3.869 | 1.001 / 2.012 | 0.50 | 50600 / 51099 |
| Rust → C | BCB | 12/12 | 3.876 | 1.002 / 2.012 | 0.56 | 50639 / 51206 |
| C → Rust | BIB | 12/12 | 3.890 | 1.001 / 2.013 | 0.52 | 50629 / 51177 |
| Rust → C | BIB | 12/12 | 3.864 | 1.002 / 2.013 | 0.53 | 50626 / 51023 |

Each pass sent 32, 256, 1,024 and 8,192-byte payloads three times. Each moving link
lost one forward datagram and recovered in both directions. Visible samples ranged
from 120.75 to 403.93 km. All observed protected fields, identities, final payloads
and ION and HDTN counts matched. BCB and BIB ran separately. This chain exercises
transport recovery, without a persistent custody claim. Exchange runs from source
launch to observed peer exit. CPU counts reaped children over the whole lifecycle,
including setup and teardown. PSS samples use node working directories, with ready
taken before launching the source. Neither includes the controller's own usage.

## Reproduction and checks

Use recursive integration checkouts `OLD_C` at `8ef35f5` and `C` at this revision.
Set `OLD_R` to Rust `cd1dab8`, and `R` to Rust `a0a9977`. Follow the
[private AlmaLinux build and counter setup](alma-cla-resources.md#reproduction)
and [relay prerequisites](alma-secure-relays.md#reproduction), including metered
HDTN `8656d92`, the qualified ION installation, m-lib, QCBOR, Jansson and Python
dependencies. Use absolute exported paths and a fresh private XFS workspace `T`.
Set `H`, `I`, `IS`, `ION_BSL`, library and include paths as in that setup.
Use the stock relay binary, without the optional tuning script. The lab build
fixes return ports. Only the common endpoint needs rebuilding for the matrix.
For reproducibility the commands below schedule campaigns sequentially.

```bash
set -euo pipefail
umask 077
cd "$C"
lab=$T
unset LAB_CUSTODY_WINDOW LAB_PUBLISH LAB_LTP_REUSE LAB_TCPCL_SEGMENT LAB_FILE_GROUP
for arm in old opt; do
    tree=$OLD_C
    export RUST_REPO=$OLD_R
    if [[ $arm == opt ]]; then tree=$C; export RUST_REPO=$R; fi
    export OUT=$lab/$arm
    mkdir "$OUT"
    (cd "$tree" && LTP_DIRECT=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh)
done
ln -s "$lab/old" "$lab/base"
export RUST_REPO=$OLD_R
bash "$OLD_C/scripts/build_relay_pairs.sh"
export LD_LIBRARY_PATH="$lab/base/src/BSL/build/default/src:$QCBOR/lib:${LD_LIBRARY_PATH:-}"
mkdir "$lab"/{control,newgrid,export,hdcases}
for arm in control newgrid; do
    tree=$OLD_C
    if [[ $arm == newgrid ]]; then
        tree=$C
        export LAB_CUSTODY_WINDOW=4 LAB_PUBLISH=1
        (cd "$R" && tar cf - src/host_custody.rs src/host_custody/delivery.rs) |
            tar xf - -C "$lab/peers/rust"
    fi
    export T=$lab/$arm
    ln -s "$lab/peers" "$T/peers"
    cp "$tree/scripts/secure_relay.rs" "$T/peers/rust/examples/"
    (cd "$T/peers/rust" && CARGO_TARGET_DIR="$lab/peers/target" cargo build --release \
        --locked --features ltp,epp --example secure_relay)
    if ! bash "$tree/scripts/qualify_secure_relays.sh"; then
        grep -v ' OK$' "$T"/{native,iondirect,tunnel}.out
    fi
done
bash scripts/interrupt_relays.sh
export T=$lab
unset LAB_CUSTODY_WINDOW LAB_PUBLISH
python3 demo/report_delivery.py "$T/export" --collect "$T"
python3 scripts/compare_delivery.py "$T"
export TMPDIR="$T/hdcases"
unshare --user --map-root-user --net --fork bash -c '
    ip link set lo up
    python3 demo/test_mixed_cla.py --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
        --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer" --repeat 3 --orbit
' > "$T/orbit.json"
python3 demo/test_delivery_publication.py
python3 demo/test_delivery_metrics.py
mkdir "$T/replay"
cp docs/alma-delivery.jsonl "$T/replay/"
python3 demo/report_delivery.py "$T/replay"
for file in alma-delivery{,-map}.csv; do cmp "$T/replay/$file" "docs/$file"; done
```

Only the exact changed-CTEB refusal with the required live database counts is
accepted as a known gap. The collector rejects missing, unexpected or failed paths.
Keep private labs, temporary keys, plaintext and databases out of version control.

On the VM the [C storage and custody checks](alma-custody-windows.md#reproduce)
passed 24/24. The [Rust commands](https://github.com/banderson777/bpsec-bplib-rust/blob/a0a9977565524235e80b85439cadb3be603b164b/docs/alma-delivery.md)
passed 90 library, 9 TCPCL, 1 TLS and 31 example tests. The ignored mixed file
fixture ran separately under the native driver. New fault tests exercise C staging,
receipt and output directory failures, no replacement and worker fallback, plus
Rust partial replay, conflicts and transactional rollback. The archive tests
check missing timing, coverage, contact geometry, orbital results and native timers.
