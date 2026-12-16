# JPL ION interoperability on AlmaLinux

On December 15, 2026 the live BPv7/UDP matrix delivered **69 of 69 cases**
on AlmaLinux 10.3. The [original run](ion-alma10.json) delivered 57.
The [updated results](ion-alma10-fixed.json) cover exactly the same routes,
profiles and sizes. The debug build and the all-feature release build
produced identical results with fresh random payloads and keys.
These counts describe compatibility checks, not a loss rate.

## What worked

Each cell counts exact payload deliveries at 32, 256 and 1,024 bytes.
A dash between nodes in the JSON denotes the order of processing.

| Path | BIB HMAC-SHA-512 | BCB AES-256-GCM |
| --- | ---: | ---: |
| C → ION | 3/3 | 3/3 |
| Rust → ION | 3/3 | 3/3 |
| ION → C | 3/3 | 3/3 |
| ION → Rust | 3/3 | 3/3 |
| ION → HDTN → ION | 3/3 | 3/3 |
| C → Rust directly | 3/3 | 3/3 |
| Rust → C directly | 3/3 | 3/3 |
| C → ION → Rust | 3/3 | 3/3 |
| Rust → ION → C | 3/3 | 3/3 |
| C → ION → HDTN → Rust | 3/3 | 3/3 |
| Rust → ION → HDTN → C | 3/3 | 3/3 |

Three additional plaintext ION echo controls passed. The 69 cases include
12 direct C/Rust controls. Of the 57 cases involving ION, all 57 passed.
For each service and each sender, ION also received a damaged payload.
All four elicited no echo, logged a security deletion and were followed
by successful valid traffic. The C and Rust receivers each rejected 24 corrupted copies.
Rust had to report an authentication failure without creating an output file.
These 52 negative checks are separate from the table.

## Interpretation

The [driver](../demo/test_ion.py) uses the compiled [C BSL bridge](../integration/bplib_bsl_security.c)
and Rust `lab_bpsec` CLI for security processing. Python creates the test
input, drives loopback UDP and checks delivery. ION runs native `udpcli`,
`ipnfw`, `udpclo` and, at endpoints, `bpecho`. An unprotected request to
`ipn:10.1` causes ION to originate a protected reply to `ipn:50.1`.
At node 50 the clear echo to node 10 proves application delivery.
The test uses one payload service at a time, scope 7, security source
`ipn:10.0`, no key wrap and independently generated ephemeral keys.

The keyless ION relay at node 30 sends directly to the receiver or to
native HDTN node 40 on port 4556. HDTN forwards to UDP 4558. The separate
ION → HDTN → ION control captures and resends each datagram unchanged
at both boundaries. The test compares the primary, security and payload
blocks across transit. It allows added hop metadata and passes the received
wire image to each endpoint without normalization.

* ION sources initially emitted a payload CRC. Both lab receivers rejected
  these protected frames. The source configuration now sets `m payloadcrc 0`
  before transmission. The primary retains its CRC.

## Why Rust rejected 12 cases

The failures were layout rejections before authentication. C authenticated
the same received bytes in every case.

* Three ION BIBs used primary flags 64 (report status time), encoded as
  two CBOR bytes. The original BIB parser expected a one-byte value.
* Three ION BCBs used payload flags 1 (replicate in every fragment).
  The old parser and AES-GCM additional authenticated data assumed 0.
  ION's BIBs use the same payload flag. Both services use security block
  number 7 in the captures.
* Six C BIBs crossed ION, half also crossing HDTN. ION inserted CRC-free
  Previous Node 3 and Bundle Age 4 between BIB 2 and payload 1. The
  original Rust verifier recognized a different HDTN layout.

Rust now checks the received primary CRC and deterministic ION primary,
validates Previous Node, the default type-193 quality-of-service block
and Bundle Age, then uses the actual target flags and security block
number for HMAC or GCM. For C BIBs it consumes the validated relay pair
for local delivery. Hop metadata can change and cannot authorize a
security source. The trusted key selects the service. No alternate
authentication is attempted on failure. Source, endpoints, scope 7,
algorithm, target, result length, block uniqueness and final framing
remain checked. Local payload flags and CRC are restored only after
successful native ION authentication.

In the Rust checkout run `cargo test --locked --test standards_profiles`
to replay three external ION wire captures. Direct Rust BIB library calls
now use the same ION policy checks as the CLI. The all-feature release run
reported 219 passes, zero failures and five ignored driver-dependent cases.
The eight standards-profile tests also passed without default features.

A separate regression exposed a pre-decryption rejection in the native
Rust TCPCL receiver. It used a custody relay parser that rejected ION
payload flags 1. The receiver now uses the endpoint decoder and checks
any custody request separately before committing the delivery.
Run `cargo test --locked --release --all-features --example cfs_bpnode_app tcpcl_ion_bcb_admission`
from the Rust checkout. Two Rust peers replay the ION BCB capture over
TCPCLv4 loopback. Only the authentic frame received an acknowledgment
and reached the inbox. A wrong key and a changed ciphertext yielded
neither an acknowledgment nor an inbox entry. This replay is outside
the 69 UDP cases and does not test a live ION TCPCL session.

This exercise covers
BPv7 UDP and the selected payload security services. It does not qualify
native cFS or Rust node transport, TCPCL, LTP, EPP, persistent custody,
post-quantum key distribution, contact recovery or throughput.

## Reproduce

Use an idle Linux test VM. The recorded host ran AlmaLinux 10.3 with
`/proc/sys/crypto/fips_enabled` equal to 1 and SELinux enforcing. The
login ran as `unconfined_t`. This run makes no claim about the dedicated
`bpnode_t` domain or cryptographic module certification.

The C build used `b6b6841` with BSL `360b8ff`. The original Rust build
used `f2dee9b`. Use the Rust checkout with the ION receiver changes
on top of `052493d` for the passing matrix. Use the [native build prerequisites](quickstart.md)
and the [unmodified HDTN build](hdtn-ground.md#reproduce) at `f92cec5`.
Set `HDTN_SOURCE_ROOT` to that absolute source path. Install Autoconf,
Automake, Libtool, pkg-config, Ninja, CMake, OpenSSL and Jansson development
files, and util-linux with `unshare` and `mount`. The staged dependencies
here included QCBOR 1.6.1 and M*LIB 0.8.1.

From the recursive C checkout with the Rust checkout alongside it, run the
following commands. Choose a new private directory without spaces for the
ION build. The [build script](../scripts/build_ion.sh) fetches
[JPL ION 4.2.1-a.2](https://github.com/nasa-jpl/ION-DTN/tree/bf306f1fb233561fc248c1d07565b10e7ecb3fb0)
and [BSL 2.0.1](https://github.com/NASA-AMMOS/BSL/tree/3e536c49f1d19301b07d0e6b3874f905a7bcf4e7),
verifies the commits and builds with `--with-bsl`. It keeps ION's BSL
installation separate from the integration checkout's BSL.

```bash
set -e
umask 077
bash scripts/bootstrap.sh --build-only
rust=$(cd ../bpsec-bplib-rust && pwd)
(cd "$rust" && cargo build --locked --example lab_bpsec)
lab="$HOME/ion-qualified"
bash scripts/build_ion.sh "$lab"
deps="$PWD/BSL/testroot/usr"
export LD_LIBRARY_PATH="$deps/lib64:$deps/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
.venv/bin/python demo/test_ion.py \
  --ion-root "$lab/ion" --ion-libs "$lab/bsl/lib64" \
  --hdtn-root "$HDTN_SOURCE_ROOT" \
  --library "$PWD/build/native/integration/libbplib_bsl_security.so" \
  --rust-cli "$rust/target/debug/examples/lab_bpsec" \
  >ion-results.json 2>ion-test.log
```

For the optimized run add `--release --all-features` to the Cargo build
and substitute `target/release/examples/lab_bpsec` in the command.
The harness fails on a rejected valid frame, lost datagram, changed
protected fields, failed tamper check or incomplete matrix. It no longer
permits known gaps. Keep diagnostics private and publish only the JSON.

The host must allow unprivileged user, IPC and mount namespaces. The runner
isolates System V shared memory and mounts a temporary private `/dev/shm`
for ION's named semaphores. It stops each node through its private ION node
list and removes the temporary files on normal exit or assertion failure.
Run only one copy at a time. HDTN uses its standard network and telemetry
ports in the VM's network namespace.
