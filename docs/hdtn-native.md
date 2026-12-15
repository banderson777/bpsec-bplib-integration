# Native HDTN interoperability, phases 4–6

## Which build to use

The [patch](../patches/hdtn-ccsds.patch) is a local Apache-2.0 derivative
of [NASA HDTN f92cec5](https://github.com/nasa/HDTN/tree/f92cec5cad507cb69a3a05188334ba29ffdbbf5e).
It modifies HDTN itself. The unmodified reference build and its
[original findings](hdtn-ground.md) remain useful negative controls.
The patch includes the new C++ sources and their CMake integration.
It requires no BPLib, BSL or Rust runtime at the HDTN node. The
[shared matrix](standards-profiles.md) identifies the applicable clauses,
DIG links, implementation paths and test boundaries.

Use dedicated instances for a security endpoint, a passive transit node
or an active custody relay. These are bounded lab profiles for nonfragmented
BPv7 and two-component IPN on an isolated network. Do not expose the test
listeners to untrusted peers. Bindings, EIDs and CRCs do not authenticate
the sender. The direct tests run unencrypted TCPCLv4 on the host with
end-to-end bundle security. A deployment needs separately authenticated
contacts, a trusted time source, protected keys and a protected database.
Restrict each relay to its configured neighbors and prevent concurrent
writers or other processes opening the same store.

## Rebuild and reproduce

Start with the [C quickstart](quickstart.md) and an installed native
five-node mission. Use the updated Rust checkout as a sibling. Reserve
UDP 4556, 4558 and 4559, TCP 40352–40355, HDTN control ports and the cFS
lab resources for one run. Install Ubuntu development packages for Boost,
ZeroMQ, OpenSSL, SQLite (3.31 or newer), Ninja and CMake. The commands use
a private working directory on disk because temporary RAM filesystems can
fill during linking. The tests create logs, databases, traffic and temporary
keys there. Never publish that directory. Run the Boost binary in its own
empty directory because its fixture clears relative logs and stats.

```sh
set -eu
umask 077
C=$PWD
R=$(cd ../bpsec-bplib-rust && pwd)
BUILD="$C/build/native"
work=$(mktemp -d "$HOME/hdtn-interop.XXXXXXXX")
export TMPDIR="$work"
ref=f92cec5cad507cb69a3a05188334ba29ffdbbf5e
git clone https://github.com/nasa/HDTN.git "$work/original"
git -C "$work/original" checkout --detach "$ref"
git clone --no-hardlinks "$work/original" "$work/extended"
git -C "$work/extended" checkout --detach "$ref"
git -C "$work/extended" apply --check "$C/patches/hdtn-ccsds.patch"
git -C "$work/extended" apply "$C/patches/hdtn-ccsds.patch"
for arm in original extended; do
  export HDTN_SOURCE_ROOT="$work/$arm"
  enabled=OFF
  if [ "$arm" = extended ]; then enabled=ON; fi
  cmake -S "$HDTN_SOURCE_ROOT" -B "$HDTN_SOURCE_ROOT/build" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG -g0" \
    -DENABLE_BPSEC=ON -DENABLE_OPENSSL_SUPPORT=ON -DUSE_WEB_INTERFACE=OFF \
    -DHDTN_ENABLE_CCSDS_CUSTODY="$enabled"
  cmake --build "$HDTN_SOURCE_ROOT/build" --target hdtn-one-process -j1
done
cmake --build "$work/extended/build" --target hdtn-interop-tests -j1
mkdir "$work/boost"
(cd "$work/boost" && HDTN_SOURCE_ROOT="$work/extended" "$work/extended/build/tests/unit_tests/hdtn-interop-tests")
. "$C/.venv/bin/activate"
(cd "$R" && cargo build --locked --example lab_bpsec && cargo test --locked --test standards_profiles)
cmake -S "$C/integration" -B "$BUILD/integration" \
  -DCFS_BUILD="$BUILD/cfs" -DPython3_EXECUTABLE="$C/.venv/bin/python" \
  -DHDTN_SOURCE_ROOT="$work/original" -DHDTN_CCS_ROOT="$work/extended" \
  -DHDTN_RUST_ROOT="$R" -DHDTN_CUSTODY_BUILD="$BUILD"
cmake --build "$BUILD/integration" -j2
ctest --test-dir "$BUILD/integration" -N -L interoperability
ctest --test-dir "$BUILD/integration" --timeout 180 --no-tests=error --output-on-failure
python docs/check_documentation.py
```

Check the listing for ten interoperability tests. The two historical
cases need the original build. The eight extended cases need the patched build,
the mission and both compiled peers. CTest runs them serially. The CMake
options are independent so ordinary integration builds still work without
HDTN. To run only the new group use `-R '^hdtn_(ccs_|standard_)'` with
CTest. Run with the HDTN profile variables below unset in the parent shell.

## Phase 4 — security roles

Set `HDTN_ENDPOINT_PROFILE` before starting the process. The four values
are `source-bib`, `accept-bib`, `source-bcb` and `accept-bcb`. Match the
role with the JSON policy supplied through `--bpsec-config-file`. See
[the test generator](../demo/test_hdtn_profiles.py) for complete examples.
It sets the security source to ipn:10.0, application source to ipn:10.1 and
destination to ipn:50.1. The source instance derives its EID from myNodeId
and myCustodialServiceId. The acceptor runs at node 40. Use exact policy
matches, a dedicated key per service and failBundleForwarding actions on
corrupt or misconfigured operations. The profile gates every processed
bundle. Use a different instance for ordinary transit.

Only payload 1 is protected, with full scope 7 HMAC-SHA-512 or AES-256-GCM.
The source removes the payload CRC before processing. The acceptor verifies
before forwarding, restores CRC-32C and copies the rendered bytes into the
asynchronous send buffer. The Rust BIB verifier authenticates header number
3 when HDTN has already allocated number 2 to Previous Node. It checks
the hop EID structure and CRC and consumes the hop for local delivery.
The hop itself is outside the payload HMAC.

The patched policy sender obtains each IV from OpenSSL and checks for
failure. Limit operations across all senders using the same key and retire
keys before the random-IV limit of 2^32 invocations. An eight-IV sample
cannot establish global uniqueness. The low-level API still requires the
caller to supply a fresh IV. The patch rejects multi-target GCM origination
and overlapping same-source BIB and BCB requests. Existing HDTN applications
depending on such generation must change policy. Published decryption vectors
remain receiver tests. Scope does not include a new combined security context.

## Phases 5 and 6 — type 13 and durable custody

The two type-13 namespaces are distinct. The CTEB is a canonical extension
block. A compressed custody signal (CCS) is an administrative record inside
payload 1. With neither custody variable set, HDTN retains its priority
interpretation of extension 13. Enable exactly one of the following modes.

* Set `HDTN_CCS_TRANSIT=1` for passive forwarding. The station checks the
  single CTEB shape, leaves it unchanged and never accepts custody. An
  integer priority body is invalid in this mode. No custody decision can
  be inferred from simple delivery through this instance.
* Set `HDTN_CCS_DB` to an absolute file path in a private directory for
  a dedicated relay. Set `HDTN_CCS_UPSTREAM` and `HDTN_CCS_DOWNSTREAM` to
  distinct positive decimal node numbers. Set myCustodialServiceId to
  zero, disable enforceBundlePriority and fragment generation, omit
  endpoint policy, and use one TCPCLv4 induct and one TCPCLv4 outduct with
  opportunistic receive enabled. The configured next hop must match the
  downstream node. The return CCS is sent over the upstream duplex contact.
  An acceptance can release only a matching offered sequence from the
  downstream return path. Configure a single trusted upstream peer.
* `HDTN_CCS_RETRY_MS` defaults to 30000. Range 100–86400000. The tests
  use 3000 for TCPCL. `HDTN_CCS_MAX_HELD` defaults to 1024 live bundles.
  Positive counts through signed 64-bit maximum are accepted. Size storage
  for the maximum wire size, SQLite overhead, WAL and replay history.
  This count does not impose a disk byte quota.
* `HDTN_CCS_TRUSTED_UDP_TEST=1` exists only for isolated negative controls.
  It permits input of synthetic CCS on a UDP induct and requires two
  loopback UDP outducts. Never use it for operations. It cannot provide
  the contact binding of the TCPCL tests.

The SQLite binding records the three node IDs. A different binding fails
startup. A FULL-synchronous WAL transaction allocates a local sequence,
replaces the incoming CTEB, and saves protected bytes before acceptance.
A capacity refusal returns −1. A failed database write rolls back and
returns no success. The upstream custodian retains the original on silence.
The station owns stream 1 and uses monotonically allocated positive SQLite
IDs. Keep the database across restarts. Never reset or roll back a live
authority's sequence space. Incoming stream zero includes the destination
in the replay identity. Replay checks use a digest of the primary and
immutable blocks. A duplicate generates another CCS without requeueing.

A separate worker charges residence time to Bundle Age, retries missed
acceptances and purges expired records. It starts after the first outduct
capabilities update. It releases the store mutex before calling HDTN
routing. The SQLite queue remains the sole ingress retention queue for
these offers when a contact is absent. A TCPCL transfer ACK does not
release custody. A valid downstream CCS clears the live frame, leaving a
replay identity until expiry. The receiver bounds each disposition to 256
triples, 255 run elements per triple and 512 included intervals overall.
Only local stream 1 is releasable. Overlap, overflow, a different peer,
an expired signal and an unsupported layout leave the offer held.

## Validation record

December 14, 2026. Ubuntu 26.04 under WSL2, GCC 15, OpenSSL 3.5.5,
Boost 1.83, ZeroMQ 4.3.5, Rust 1.100.1 and Python 3.14.4. Single host,
loopback, no artificial propagation delay, 600-second planned contacts
and no intentional fragmentation. The 10 Mbit/s plan is a routing input.
TCPCL does not enforce that rate in this run. These are functional checks,
not a hardware performance or flight qualification.

| Case | Acceptance criteria and outcome |
|---|---|
| hdtn_standard_endpoints | Both directions for C and Rust, BIB and BCB, passed. Missing service, changed security source, damaged data and already protected input to the source were rejected. Forwarded plaintext matched, including its CRC. Eight unique GCM IVs observed across two process starts using the same key. |
| hdtn_ccs_controls | Passive transit preserved the CTEB. Invalid and duplicate CTEBs were dropped. A forced SQLite abort left zero rows. Capacity refusal, duplicate acceptance, abrupt restart, lost response, retransmission, invalid or conflicting signals, sparse and compact release, and expiry passed. |
| hdtn_ccs_c | C → C → HDTN → C → C with BIB. |
| hdtn_ccs_rust_upstream | C → Rust → HDTN → C → C with BCB. |
| hdtn_ccs_rust_downstream | C → C → HDTN → Rust → C with BCB. |

The three additional tests with suffix `_appended` use BCB with the
source tag after the ciphertext. The harness sets `BPNODE_DEMO_APPEND_AUTHTAG=1`
only for node 1, verifies that the source exercised the option and performs
the same checks. The UDP endpoint tests independently compare both layouts
and reject altered tags. See the [placement guide](standards-profiles.md).

All six native runs use IPN nodes 10, 20, 30, 40 and 50. Each requires a
1,024-byte segment and EOF, one exact publication, one application receipt,
zero live frames at HDTN with two replay identities, zero custody in each
C store, and zero live Rust frames, retries, protected copies, offers,
handoffs and pending acceptances. There is no TCPCL proxy or CTEB rewrite
by the driver. The original archived controls use the older transport
adapter and are reported separately. The dedicated HDTN Boost target
covers BPv7 codec, CRC, BPSec policy and context tests. It passed 28 cases
and 9,468 assertions. It does not run every NASA application test.

### Admission and shutdown boundaries

The station sizes the rewritten offer before it signals acceptance. For a
Bundle Age block, the unsigned CBOR value may need additional octets by
the final live millisecond. Without that allowance an accepted bundle
could become too large to retransmit and delay later work. With a 1,024-byte
test ceiling, changing the custodian from 20 to 30 adds one byte and aging
past 255 ms adds two more. A 1,023-byte input now rolls back without
acceptance. A 1,021-byte input was retried at exactly 1,024 bytes after
a missed response, then released on a matching signal.

On both routes with a C node immediately downstream, HDTN formerly logged
a TCP reset after delivery. The established-session dispatcher now reads
the flags and reason, replies once with the same reason and closes the
contact. An interrupted sender cannot mistake this for a transfer ACK.
The socket tests cover reserved bits, a partial message, a reply and an
interrupted transfer. Both live C contacts logged the termination ACK.
This check covers peer-initiated shutdown. It does not test every possible
simultaneous close sequence or impose the same idle-contact lifetime on Rust.

The December 14 CTest run passed all 52 cases in 156.66 seconds. Seven HDTN
cases took 151.27 seconds, including the archived controls. Independent
post-shutdown SQLite quick checks passed in all 17 stores across the three
routes. Each route had zero retained payloads under custody.

On December 15 all 55 CTests passed, including ten interoperability
cases. Six live routes passed post-shutdown checks across 34 databases.
The current patch has SHA-256
`f10a2365bdb208d6a74b876a40827f98b8790eb40b06a41a47daaecd99d58744`.
Applying it to the original sources reproduced the thirteen modified or
added files byte for byte. The delivered file in each native route has SHA-256
`785b0751fc2c53dc14a4ce3d800e69ef9ce1009eb327ccf458afe09c242c26c9`.

## Related December 15 regression evidence

The separate C lunar tests have machine-readable reports from
[after the dependency merges](validation-nasa-2026-12-15/after-merge.json)
and [after rebuilding the bridge](validation-nasa-2026-12-15/rebuilt.json).
Both include per-node releases, delivery audits and latencies. The
[BSL measurements](validation-nasa-2026-12-15/crypto.csv) are CPU and
wall nanoseconds per benchmark iteration. See the [qualification
record](standards-profiles.md) for workload and timing limitations.

## References

* [CCSDS 734.6-O-1 §§3–4](https://ccsds.org/publications/orangebooks/entry/4868/) defines the CTEB, sequence collections and custody decisions.
* [RFC 9171 §4.2.5](https://www.rfc-editor.org/rfc/rfc9171.html#section-4.2.5) defines the null report-to representation used by HDTN.
* [RFC 9172 §3.9](https://www.rfc-editor.org/rfc/rfc9172.html#section-3.9) and [RFC 9173](https://www.rfc-editor.org/rfc/rfc9173.html) govern security combinations and target CRC handling.
* [NIST SP 800-38D §8.3](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-38d.pdf#page=29) gives the per-key random IV invocation limit.
* [RFC 9171 §4.4.2](https://www.rfc-editor.org/rfc/rfc9171.html#section-4.4.2) defines Bundle Age.
* [RFC 9174 §6.1](https://www.rfc-editor.org/rfc/rfc9174.html#section-6.1) defines session termination and its reply.
* [RFC 9174 §5](https://www.rfc-editor.org/rfc/rfc9174.html#section-5) describes TCPCLv4 session messages and transfer acknowledgment.
