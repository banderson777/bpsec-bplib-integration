# Five-node SPP flight interoperability with ION and COSMOS

Historical baseline. See the [updated SPP receiver results](spp-receive.md) for the current defaults and larger bursts.

28 December 2026 UTC · [Run measurements](spp-results.json) ·
[Standalone packet matrix](spp.md) · [MOC operator guide](cosmos-moc.md)

**Six of six measured 512 KiB transfers passed.** Every trial recovered
the exact file, verified signed custody responses across ION and ended with
zero outstanding custody at all four custodians. The live OpenC3 interface
returned fresh BPNode telemetry before and after each transfer. An additional
512 KiB functional run verified automatic restoration of the normal MOC.
The results below exclude development probes and the final restoration check.

## Route and test boundary

| Slot | BP identity | Process and job |
|---|---|---|
| 1 | ipn:10 | Native C cFS BPNode, source and AES-256-GCM encryption |
| 2 | ipn:20 | Native C cFS BPNode, durable relay and verifier of Rust custody responses |
| 3 | ipn:30 | ION BPv7, forwarding-only relay with two SPP inducts and two SPP outducts |
| 4 | ipn:40 | Rust cFE BPNode, durable relay and signer of responses routed back through ION |
| 5 | ipn:50 | Native C cFS BPNode, decryption and publication, monitored by COSMOS |

All links used unsegmented SPP, APID 123 and packet type 0 in both
directions. The mission limit is 17,000 serialized bundle bytes. The source
sent 128 chunks of 4,096 bytes and one EOF record. Timers for custody
retransmission were one second. This direct BP/SPP path uses no LTP.
The endpoints alone received the payload key. Each custodial pair had
a separate 64-byte response key. No relay needed the payload plaintext.

The four cFS processes ran in the network namespace of the rootless
OpenC3 7.7.0 operator. The test temporarily stopped the normal dtn-moc
service and attached a fresh SPP-enabled node 5 to the existing BPNode
DTNFSW MOC_INT interface. Its cFE monitor accepted NOOP and storage
housekeeping. The live operator probe used authentication. The runner
restored the original service and its original state. The SPP test
configuration is opt-in and does not replace the regular operational profile.

This is a Linux packet-service simulation on one AlmaLinux 10.3 VM with
four vCPUs, SELinux enforcing and FIPS enabled. It uses connected loopback
UDP sockets. The driver bridges the two ION links to private FIFOs using
the ION provider with only the path redirected. It passes the complete
space packets unchanged. The FIFO record prefix stays outside SPP.
There was no RF link, propagation delay model, contact outage or physical
link-rate cap. The host settings do not demonstrate dedicated BPNode SELinux
confinement, FIPS validation of every component or flight certification.

## Seven deployment measures

### 1. CPU usage and 4. memory usage

The two source controls were varied together. The bounded case admits four
records per source wake with a 32-record custody window. The comparison
uses the existing demo values of 32 and 1,024. Both cases used the same
builds, peer addresses and keys policy. Each case ran three times with fresh
data, stores and keys. Source admission values are driver options only.

| Node | Bounded CPU % min / mean / max | Larger CPU % min / mean / max | Bounded idle → peak RSS MiB | Larger idle → peak RSS MiB | Max threads |
|---|---:|---:|---:|---:|---:|
| C source | 6.98 / 6.99 / 6.99 | 5.52 / 5.69 / 5.97 | 24.54 → 29.75 | 24.55 → 30.32 | 25 |
| C relay | 6.99 / 7.41 / 7.63 | 4.20 / 4.41 / 4.56 | 24.80 → 29.50 | 24.80 → 29.50 | 26 |
| ION relay | 2.54 / 4.66 / 6.36 | 3.15 / 3.49 / 3.86 | 48.35 → 49.05 | 48.08 → 48.51 | 13 |
| Rust relay | 6.36 / 6.99 / 7.63 | 3.85 / 3.95 / 4.14 | 11.30 → 16.13 | 11.16 → 16.07 | 15 |
| C MOC | 5.08 / 5.72 / 6.36 | 3.50 / 3.72 / 3.86 | 24.61 → 29.18 | 24.53 → 28.98 | 26 |

CPU is total process user and kernel time divided by elapsed time from
source release through observed custody drain. One fully occupied logical
CPU is 100%. The table summarizes three run averages. All five nodes
combined used 0.45 / 0.50 / 0.55 CPU-seconds in the bounded case and
0.58 / 0.61 / 0.63 in the larger case. Lower average CPU utilization over
a longer elapsed time can consume more CPU-seconds per file.

RSS uses mean pre-release and maximum sampled live values. ION sums 11
processes and may count shared pages repeatedly. The driver sampled
/proc approximately every 100 ms with a final partial interval. Tick
quantization affects short intervals. The JSON contains per-run minimum,
arithmetic mean and maximum sample values, always in that order.
The Python observer and COSMOS service containers are excluded from node
figures. Observer CPU averaged 0.109 and 0.194 seconds respectively.

### 2. Adjacent latency and 3. bandwidth efficiency

| Data direction | Bounded latency ms min / mean / max | Larger latency ms min / mean / max | Bounded / larger SPP efficiency | Bounded / larger forward SPP Mbps |
|---|---:|---:|---:|---:|
| C source → C relay | 0.047 / 16.616 / 58.289 | 0.154 / 73.590 / 164.074 | 95.16% / 54.75% | 3.595 / 4.435 |
| C relay → ION | 0.018 / 0.044 / 0.217 | 0.014 / 0.047 / 0.371 | 91.16% / 91.13% | 3.605 / 2.550 |
| ION → Rust | 0.023 / 1.165 / 28.833 | 0.024 / 0.966 / 19.506 | 91.94% / 91.91% | 3.607 / 2.551 |
| Rust → C MOC | 0.026 / 9.762 / 28.415 | 0.022 / 12.104 / 50.821 | 95.43% / 95.32% | 3.586 / 1.742 |

The [observer](../scripts/spp_meter.c) correlates SPP sequence, direction,
socket and length on one monotonic clock. The C and Rust timestamps
bracket local UDP submission and return from receive. ION timestamps are
at the UDP/FIFO adapter boundary. These measurements include scheduling
and queueing. ION's internal forwarding and downstream application
processing are outside the adjacent link latency. Only matched packets
contribute latency. Extrema are over all observations and means average the
three per-run means. Reverse timing is in the JSON. ION → C relay control
traffic showed the largest mean reverse waits at 93.04 and 148.72 ms.

Forward SPP rate counts submitted packet bytes including retransmissions
over the observed link span. Link efficiency divides the original file bytes
by all SPP data and control bytes in both directions. Network efficiency
uses four times the file bytes divided by total SPP bytes on all four links.
IP, UDP, FIFO prefixes, COSMOS traffic and link-layer overhead are excluded.
Repeated packets and rejected reports cost bandwidth even when discarded.

### 5. Throughput and processing bottlenecks

| Source batch / window | File Mbps min / mean / max | Delivery seconds min / mean / max | Additional drain ms min / mean / max | Network efficiency min / mean / max |
|---|---:|---:|---:|---:|
| 4 / 32 | 3.211 / 3.234 / 3.250 | 1.290 / 1.297 / 1.306 | 269.0 / 277.1 / 282.8 | 93.38 / 93.38 / 93.38% |
| 32 / 1024 | 1.604 / 1.624 / 1.636 | 2.563 / 2.583 / 2.615 | 285.4 / 286.5 / 287.3 | 78.22 / 79.03 / 79.89% |

End-to-end goodput equals 524,288 × 8 bits divided by seconds from
releasing the source gate until the MOC completion marker, in decimal
Mbps. Byte verification and the separate drain check must pass for a
trial to count. The JSON lists bounded trials first, then larger bursts.

The larger setting submitted 217, 230 and 224 data packets on the first
link. Respectively 88, 95 and 95 had no matching receive observation.
The bounded case submitted 129 in every trial with zero gaps on all
four links. Larger bursts also produced 131 last-link sends in each run.
First-hop delays and extra submissions are consistent with an overloaded
receive queue. The observations cannot distinguish kernel drops from every
other cause of missing receive events. Batch size and window effects
were not isolated. Prefer 4 / 32 as a starting point on this VM.

### 6. Security and custody verification

ION initially accepted custody and Rust rejected the changed offer. The
test now uses the [ION preservation fix](https://github.com/banderson777/ION-DTN/commit/235b8020127843b9fde48fe1ad9ce053dfcdafa4)
and a policy under which none of the test nodes may transfer custody
to ION. The originator of the intermediate offer remains ipn:20.0.
On the reverse route ION translated the null report-to EID and narrowed a
64-bit administrative sequence, invalidating the signed primary. Rust now
selects dtn:none and a 32-bit administrative count before signing the
routed reply. The full custody sequence in the payload is preserved.
The count restarts with the process. Use a reliable creation clock.

C pins the signer to ipn:40.0, receiver to ipn:20.0 and the extra Previous
Node to ipn:30.0 on this profile alone. The additional Bundle Age must
be a minimally encoded unsigned integer below the lifetime. Neither mutable
field grants authority. C requires the full-scope BIB and checks the custody
record before release. Each measured trial verified 129 routed replies and
rejected 25 unsigned ION administrative reports. No unsigned report released
custody. Tests rejected tampered MACs, wrong via identities, missing or
duplicate blocks and expired or noncanonical ages. The four custodians
drained their SQLite obligations. Source and destination file digests matched.

### 7. Deployment and shared-host considerations

The Rust relay had the smallest sampled peak RSS. Its SQLite files including
sidecars averaged 8.31 MiB after the bounded transfer, compared with 1.15 MiB
at C relay 20. File sizes are logical sizes, not cumulative write volume or
a limit on persistent storage. ION uses its SDR and has no SQLite figure.
Reserve separate resources for the operator, database and other COSMOS
containers. The VM's one-minute load averages observed after the runs
ranged from 0.12 to 0.22. These short sequential transfers on shared
hardware do not establish sustained orbital, radio or deep-space capacity.
Measure longer contacts, storage wear, power and restarts on target hardware.

## Reproduction

Use the [MOC setup](cosmos-moc.md) first. Run only in an idle test account
where temporarily replacing the monitor is appropriate. The runner requires
rootless Podman, access to the operator network namespace, user systemd,
unprivileged private user, IPC and mount namespaces, GCC, Python 3.12,
cbor2 and the repository's test dependencies. Keep test paths absolute,
private and free of whitespace. Run from the integration root with the
pinned submodules and the [Rust flight revision](https://github.com/banderson777/bpsec-bplib-rust/commit/aa7f85093eb833892415eb2224fb265c5591a84e).
Rebuild the BPLib, contact tables and native mission together because the
C table layout changed.

Build BSL with shared QCBOR, mock BPA and plaintext logging disabled.
Use the [ION build instructions](alma-ion-cteb.md#reproduction) and the
fork above. Set I to the ION installation prefix, IS to its source tree,
IL to its additional BSL library search path, QCBOR to its install prefix
and MOC_STORE to the active private Podman store. Export these variables.
Use a fresh build output directory and a matching Linux cFE Makefiles build.

```bash
export B="$PWD/build/spp-flight" R=$(realpath ../bpsec-bplib-rust)
export CARGO_TARGET_DIR="$B/cargo" CMAKE_PREFIX_PATH="$QCBOR"
export LD_LIBRARY_PATH="$PWD/BSL/build/default/src:$QCBOR/lib:${LD_LIBRARY_PATH:-}"
python3 demo/five_node.py build --build-dir "$B" --spp --ltp --epp
make -C "$R" -f examples/Makefile.cfs cfs_bpnode_app BPNODE_PROFILE=release \
  RUST_TARGET_DIR="$CARGO_TARGET_DIR" BPNODE_SPP=1 BPNODE_PAUSE=0 BPNODE_STCP=0 BPNODE_TCPCL=0 \
  CFE_FLAGS="$B/cfs/native/default/apps/bpnode/CMakeFiles/bpnode.dir/flags.make" \
  BPNODE_FLAGS="-DRUST_BPNODE_SOURCE=40 -DRUST_BPNODE_DEST=50 -DRUST_BPNODE_DELIVERY_MID=0x19F0"
for trial in 1 2 3
do
  bash demo/moc/run_spp.sh "$B/bounded-$trial" 524288 4 32
done
for trial in 1 2 3
do
  bash demo/moc/run_spp.sh "$B/burst-$trial" 524288 32 1024
done
```

The [driver](../demo/spp_flight.py) generates a fresh mission under each
output directory. C contacts select BPLib_SPP_CLA with SppApid and SppType,
matching IP addresses and ports. Set BPNODE_DEMO_SPP and BPNODE_DEMO_SPP_TYPE
and provision the upstream and downstream BIB files for each role.
BPNODE_DEMO_SPP_NEXT_CUSTODIAN=40 on C node 20 selects the tested transit
policy. Rust uses the [startup table](https://github.com/banderson777/bpsec-bplib-rust/blob/main/docs/spp.md#native-cfe-contacts)
and the cFE Contacts enable mask. The runner reserves port offsets 2–5
and 12–15 from base 36100. The script checks fresh telemetry before source
release and after drain. After an immediate post-restore probe once received
HTTP 500, the runner now waits for a new monitor-ready event before probing.
If interrupted, verify `systemctl --user is-active dtn-moc` and run
`python3 demo/moc/probe.py`. Keep all work trees private. Only metrics.json
is intended for publication.

The final build passed all 53 CTest cases and 331 Rust workspace tests with
five driver-only tests ignored. The targeted checks include packet
framing, invalid contacts, direct-channel rejection, custody tampering and
the routed BIB. The mission probe is separate from these suites.
The standalone C, Rust and patched ION SPP matrix also passed 36 of 36
bundles across all nine directions. Both standalone adapters passed 18
round trips and 34 rejection cases each.

```bash
cmake -S integration -B "$B/integration" -DCFS_BUILD="$B/cfs" \
  -DBPNODE_ENABLE_SPP=ON -DBPNODE_ENABLE_EPP=ON -DBPNODE_ENABLE_LTP=ON
cmake --build "$B/integration" -j2
ctest --test-dir "$B/integration" --timeout 120 --output-on-failure
(cd "$R" && cargo test --locked --workspace --all-targets --features epp,spp,ltp,pq)
```

Integration changes and measurement data are under the [Apache 2.0
license](../LICENSE). ION and the original plugin retain their own notices.
