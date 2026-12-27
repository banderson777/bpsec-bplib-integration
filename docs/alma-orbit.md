# Encrypted custody across a 20-node lunar relay route

The [confined follow-up](alma-return.md) routes signed acceptances back across all 19 links and measures source goodput through every receiver.

27 December 2026 UTC · [Apache License 2.0](../LICENSE) for this lab and report.
Third-party projects retain their own licenses.

[Native baseline](alma-orbit-native.json) · [Six custody passes](alma-orbit-custody.json) ·
[114 hop measurements](alma-orbit-links.csv) · [Original topology](mixed20.md)

**All 96 encrypted custody records and 48 native baseline bundles arrived.**
All six restarts recovered the original protected offer. All 96 authenticated
acceptances drained the source store. After reopening SQLite the destination
verified the saved bundles and published files. Both moving links dropped
traffic before acquisition and recovered on every pass. No selected pass was
substituted within either complete run.

The median useful rate was **107.12 kbit/s** after the access retry and
**88.77 kbit/s** including admission, the failed connection and process restart.
These are end-to-end application rates across 19 links, measured through final
custody release. They summarize this constrained route on a shared VM. Neither
is a single-link capacity estimate or a comparison of native endpoint languages.

## What ran

A clean build used the public branch heads checked at the start of the run.
The integration base was [dcb3261](https://github.com/banderson777/bpsec-bplib-integration/commit/dcb326199d2e99dcd2d73b914c4cc7c909d416a0)
plus the lab changes in this report's commit, with BSL `6dd7aea`, BPLib `7ca567d`,
BPNode `e15f151` and [Rust a0a9977](https://github.com/banderson777/bpsec-bplib-rust/commit/a0a9977565524235e80b85439cadb3be603b164b).
[HDTN 5fce01b7](https://github.com/banderson777/HDTN/commit/5fce01b7b0631b077033f89436a57cf1bd2e8cbc)
retains early link events until outduct installation. The lab waited for the
route and ingress readiness with the original startup limit.
[ION 235b80201](https://github.com/banderson777/ION-DTN/commit/235b8020127843b9fde48fe1ad9ce053dfcdafa4)
preserves the original transfer extension block (CTEB) on refusal.
All 10 complete passes used live nodes 10 through 28 and 50. No extra BP node
or encapsulating custody tunnel was inserted.

Nodes 11–12 ran Rust, 13, 15 and 16 ran ION and 14 ran HDTN. The layout label
selects the language at nodes 17, 19, 21, 23, 25, 27 and 28. The other language
ran at 18, 20, 22, 24 and 26. The custody passes used the common compiled Rust
security endpoint at 10 and 50 with native TCPCLv4 and STCP, respectively.
The baseline separately exercised both C and Rust as source and destination.
Only endpoints had payload keys. Intermediate nodes routed the protected data.

The [orbital model](alma-delivery.md) placed node 20 at 100 km altitude
above a 1,737.4 km sphere. The two surface terminals are 4° apart. The model
uses a 7,080 s period at 80× orbital motion, 5° elevation mask, real light
time and separate 256 kbit/s queues per direction. Only links 19→20 and
20→21 change with orbital position. Routes are fixed. The experiment omits
Doppler, terrain, RF loss other than visibility, real ephemerides and route
recomputation. Each access restart precedes the orbital time origin.

## Custody measurements

Each pass sent sixteen 4,096-byte records in four windows of four. The first
rate spans the retry handoff through the final verified release. The second
includes the initial failure. Latency starts before each source operation
(after restart for the first record) and ends when the controller reads its
STCP frame. It includes window and controller wait. Release adds verification,
durable acceptance, publication and authenticated feedback. CPU is summed
across all node processes, with 100% equal to one busy vCPU.

| Round | Layout | Exchange s | kbit/s | Including restart kbit/s | Median receipt ms | Max release ms | CPU % | Ready / peak PSS KiB |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | C | 4.881 | 107.42 | 88.98 | 560.37 | 2707.38 | 3.06 | 60945 / 64016 |
| 1 | Rust | 4.880 | 107.43 | 88.98 | 557.62 | 2708.46 | 2.78 | 60217 / 63892 |
| 2 | Rust | 4.890 | 107.22 | 88.83 | 558.34 | 2720.70 | 3.31 | 60793 / 63845 |
| 2 | C | 4.903 | 106.93 | 88.61 | 558.65 | 2723.93 | 3.39 | 60868 / 63920 |
| 3 | C | 4.902 | 106.96 | 88.65 | 558.55 | 2719.86 | 3.09 | 60918 / 63989 |
| 3 | Rust | 4.899 | 107.01 | 88.70 | 554.75 | 2720.35 | 2.80 | 60651 / 63726 |

### Seven deployment measurements

1. **CPU.** The median sum of Linux process CPU clocks was 150.35 ms per
   exchange or 3.07% of one vCPU. Group medians were C 37.03, Rust 76.10,
   ION 20.40 and HDTN 13.92 ms. These groups have different roles and counts.
   The high-resolution clocks include the ION helpers in the node directories
   and unreaped peers. They exclude the Python driver, emulator, setup, access
   wait and post-run checks. Per-node seconds are in the custody JSON.
2. **Latency.** Across 96 records, median receipt was 558.01 ms and nearest-rank
   p95 was 2,692.07 ms. Median release was 574.99 ms and p95 was 2,708.46 ms.
   Median time from the first admission attempt to first release was 3.325 s.
   For each adjacent link the CSV reports when cumulative received forward
   transport payload reached 4,096 bytes and the step from the preceding
   receiver's marker. The first step starts at sender dispatch. Kernel receive
   timestamps include relay work, framing, queuing and the next link. These
   markers approximate progress of the first bulk transfer. They do not
   measure pure propagation or a per-bundle one-way delay distribution.
3. **Bandwidth.** Across 114 link samples, useful byte-hops divided by measured
   IPv4 bytes gave 82.87% (9,015,801 bytes). Each sender was counted once,
   including reverse ACKs and failed orbital attempts, excluding emulator
   duplicates. The separate return path used another 17,868 IPv4 bytes from
   the measured CCS sizes plus UDP/IP headers. Loopback packet sizes reflect
   the guest network stack including segmentation and coalescing. No physical
   link framing or retransmission by a radio is included.
4. **Memory.** Ready PSS was 60,217–60,945 KiB and the highest sampled PSS
   was 64,016 KiB. Ready RSS was 214,124–215,956 KiB and sampled RSS reached
   227,512 KiB. RSS double counts shared pages. Ready means initialized
   during the retry wait. Samples taken about every 75 ms can miss short peaks.
5. **Bottlenecks.** Both moving links lost one forward datagram in every
   pass. First visible packets arrived at the emulator around 1.002 and
   2.139 s after its first attempted packet. Observed visible slant ranges
   spanned 100.32–403.94 km. These two steps accounted for a median 99.26% of
   the time to the final 4 KiB marker. A 4,096-byte payload alone needs 128 ms
   at 256 kbit/s. Median summed destination SQLite acceptance and publication
   times per pass were 159.29 and 37.37 ms respectively. The two layouts
   overlap in throughput. Host contention and placement preclude ranking them.
6. **Security.** Each pass rejected a damaged AES-256-GCM BCB payload before
   admission and a damaged full-scope BIB custody signal while the source
   offer remained pending. All 1,440 comparisons of primary, security block,
   encrypted payload and CTEB passed at the 14 observable C/Rust relays and
   destination. All three ION relays refused to take custody from 10.0 and
   HDTN used transit mode. Native counters matched 16 ingress and egress per
   relay per pass. The 11→12 link used mutual TLS with IPN identity checks.
   The guest reported FIPS enabled and SELinux enforcing. The lab ran in
   `unconfined_t`. These observations do not establish module certification,
   confinement or deployment key management.
7. **Deployment resources.** AlmaLinux 10.3 x86-64, kernel
   `6.12.0-264.25.1.el10_3.x86_64`, four vCPUs, 6,062,928 KiB RAM, XFS.
   Samples reached 42 processes, 72 threads and 281 descriptors. Peak summed
   Linux write charges reached 4,177,920 bytes including lab snapshots and
   SQLite activity. These are process counters, not physical flash wear.
   Keep room for persistent backlog and file publication. A flight design
   needs separate storage, energy and thermal tests. For ground or cloud
   sizing, repeat with realistic concurrent contacts and isolation.

| CLA | Samples | IPv4 bytes | Weighted efficiency | Median step ms |
|---|---:|---:|---:|---:|
| TCPCLv4 | 24 | 2,375,200 | 66.22% | 0.577 |
| TCPCLv4 mutual TLS | 6 | 677,420 | 58.05% | 0.778 |
| STCP | 30 | 2,119,956 | 92.74% | 0.177 |
| BP/UDP | 12 | 821,784 | 95.70% | 0.924 |
| TCPCLv3 | 6 | 421,780 | 93.23% | 7.477 |
| BP/EPP | 12 | 822,552 | 95.61% | 0.101 |
| LTP/UDP | 12 | 926,923 | 84.84% | 1,138.300 |
| LTP/EPP | 12 | 850,186 | 92.50% | 0.290 |

### Timer and recovery boundaries

The C and Rust LTP senders and report timers used 1,000 ms. The source
stored each encrypted offer and a 1,000 ms custody deadline. Before node 11
started listening the first TCP connection was refused. The lab killed
the source with SIGKILL, restarted it against the same store, validated the
saved ciphertext and waited out the original deadline. Admission through
retry took 1,011–1,013 ms including database work. The lab drives that retry
explicitly. Once TCPCL accepts a submission, the driver waits for delivery
while LTP handles the two outages. It does not continuously resubmit pending
offers during the one-second-plus in-flight delay.

The sink committed to SQLite and published each file before sending its BIB
acceptance on a separate direct UDP channel. The source checked the signer,
scope, time, peer and exact acceptance before release. Reopening both stores
checked for an empty source and all destination records and files. This tests
endpoint custody with keyless transit. It does not qualify hop-by-hop custody,
a reverse 19-hop control route, automatic timeout scheduling under a lost
CCS, sink power loss or destructive disk failure.

## Native regression and investigations

| Source → destination | Service | Delivered | Exchange s | Lifecycle child CPU s | Ready / peak PSS KiB |
|---|---|---:|---:|---:|---:|
| C → Rust | BCB | 12/12 | 3.864 | 0.44 | 50,539 / 57,407 |
| Rust → C | BCB | 12/12 | 3.856 | 0.51 | 50,479 / 57,768 |
| C → Rust | BIB | 12/12 | 3.864 | 0.42 | 50,515 / 50,871 |
| Rust → C | BIB | 12/12 | 3.900 | 0.40 | 50,546 / 50,939 |

The baseline repeated 32, 256, 1,024 and 8,192 random bytes three times.
BCB encrypts, while BIB alone authenticates. These four passes tested
transport recovery without custody. Their child CPU is lifecycle time and
the ready sample precedes source launch. Only the six custody passes use
the detailed per-hop meters.

An initial baseline stopped on the fourth pass at Rust node 10 with exit 1.
Its temporary console was already gone. The driver now includes the last
400 log characters on startup failure. The complete rerun moved the fixed
ports below the guest ephemeral range (32,768–60,999). The cause of the
initial exit remains unconfirmed. There was no evidence of another HDTN
startup failure.

An initial custody check expected 16 ION refusal lines and observed 32.
The [transit daemon](https://github.com/banderson777/ION-DTN/blob/235b8020127843b9fde48fe1ad9ce053dfcdafa4/bpv7/daemon/bptransit.c#L82)
invokes [forwardBundle](https://github.com/banderson777/ION-DTN/blob/235b8020127843b9fde48fe1ad9ce053dfcdafa4/bpv7/library/libbpP.c#L6585),
which checks custody. The [static exit](https://github.com/banderson777/ION-DTN/blob/235b8020127843b9fde48fe1ad9ce053dfcdafa4/bpv7/ipn/ipnfw.c#L1270)
invokes it again. A two-layout pilot confirmed the same counts at all three
ION nodes. The final driver requires exactly 32 refusals naming 10.0, zero
acceptances and 16 received, forwarded and transmitted per ION node. All
six passes met that requirement. Pilot figures are excluded from the tables.

## Reproduction

Use the [private AlmaLinux build environment](alma-cla-resources.md#reproduction)
and [BSL-enabled ION installation](alma-ion-cteb.md#reproduction) with BIBE.
Build the [metered HDTN revision](alma-hdtn-startup.md#reproduction) with
CCSDS custody and BPsec enabled, without the forced startup probe. Use the
pinned heads above, a fresh private XFS directory `T` and absolute integration,
Rust, ION source, ION prefix, ION library and HDTN paths in `C`, `R`, `IS`,
`I`, `ION_BSL` and `H`. Retain the documented dependency search paths and
Python environment. The test needs Linux user, mount, IPC and network
namespaces, nftables, packet sockets and 64-bit timestamps. Use a private lab.

```bash
set -euo pipefail
umask 077
cd "$C"
export T IS RUST_REPO="$R" TMPDIR="$T/hdcases"
mkdir "$TMPDIR" "$T/old" "$T/report"
unset LAB_LTP_REUSE LAB_TCPCL_SEGMENT
OUT="$T/old" LTP_DIRECT=1 LTP_FIVE_DELIVERY=8 LTP_OVERLAP_SYNC=1 bash scripts/build_secure.sh
ln -s "$T/old" "$T/base"
bash scripts/build_relay_pairs.sh
export LD_LIBRARY_PATH="$T/base/src/BSL/build/default/src:$QCBOR/lib:${LD_LIBRARY_PATH:-}"
cp scripts/secure_relay.rs "$T/peers/rust/examples/"
(cd "$T/peers/rust" && CARGO_TARGET_DIR="$T/peers/target" cargo build --release --locked \
    --features ltp,epp --example secure_relay)
args=(--ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H"
      --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer")
unshare --user --map-root-user --net --fork bash -ec 'ip link set lo up; exec "$@"' \
    lab python3 demo/test_mixed_cla.py "${args[@]}" --orbit --repeat 3 --port-base 24500 \
    > "$T/report/alma-orbit-native.json"
python3 demo/test_orbit_custody.py "${args[@]}" \
    --secure-endpoint "$T/peers/target/release/examples/secure_relay" \
    > "$T/report/alma-orbit-custody.json"
python3 demo/report_orbit.py "$T/report"
python3 demo/test_orbit_report.py
```

The report script checks the two JSON records before writing the CSV.
The six negative tests mutate the checked-in evidence in memory. To replay
offline, copy both public JSON files to a new directory and pass that directory
to `demo/report_orbit.py`. Compare the generated CSV to the published one.
Keep keys, console logs, temporary stores and payloads out of Git.

### Validation of this run

The guest reran the six report controls and 16 existing delivery, ION,
HDTN and relay-metric tests. The Ubuntu staged-tree suite ran 122 checks.
120 passed there and two optional native rover tests skipped without their
build paths. Both were then exercised on AlmaLinux with the compiled bridge
and C/Rust contact radios (13/13 across those two suites). The guest and
Ubuntu reproduced the same CSV. SHA-256 comparisons matched the five
modified runtime files and both JSON records across hosts.

```bash
python3 demo/test_delivery_metrics.py
python3 demo/test_ion_cteb.py
python3 demo/test_hdtn_startup.py
python3 demo/test_relay_metrics.py
OUT="$T/radios" bash scripts/build_rover_radio.sh
RADIO_DIR="$T/radios" unshare --user --map-root-user --net --fork \
    bash -ec 'ip link set lo up; python3 scripts/test_rover_radio.py'
ROVER_BSL="$T/peers/build/libbplib_bsl_security.so" python3 scripts/test_rover.py
```
