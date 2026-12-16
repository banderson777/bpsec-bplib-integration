# HDTN and ION security review • December 15, 2026

**Decision. Keep these builds in the isolated interoperability lab.**
The evidence supports protected BPv7 payload exchange in the tested roles.
Before operating with persistent mission keys or external peers, require
the release checks below. Priorities indicate deployment decisions. They
are not CVSS ratings or claims of confirmed upstream vulnerabilities.

## Scope and evidence

Reviewed the security controls in the upstream [HDTN revision](https://github.com/nasa/HDTN/tree/f92cec5cad507cb69a3a05188334ba29ffdbbf5e)
and [ION 4.2.1-a.2 revision](https://github.com/nasa-jpl/ION-DTN/tree/bf306f1fb233561fc248c1d07565b10e7ecb3fb0)
used on AlmaLinux 10.3, including ION's integration with [BSL 2.0.1](https://github.com/NASA-AMMOS/BSL/tree/3e536c49f1d19301b07d0e6b3874f905a7bcf4e7).
Paths below are relative to those revisions. This review covers BPv7
security, identity, management, storage, resource controls and build
settings. Other revisions, modified HDTN custody builds, BPv6, embedded
ports, unrelated applications and dependency internals are outside scope.
This is a targeted defensive review, not a line-by-line audit, penetration
test, dependency advisory inventory or certification.

[Machine-readable evidence](hdtn-ion-security.json) records source commits,
ELF properties and binary SHA-256 digests, test assertion counts and the
digest of the [live matrix](ion-alma10-fixed.json). The host reported
FIPS mode 1 and SELinux Enforcing. The guest was unconfined_t. OpenSSL
listed FIPS, default, base and PKCS#11 providers. Provider availability
does not identify the provider used for each operation.

| Evidence collected | Result | Interpretation |
| --- | --- | --- |
| HDTN Boost tests | 19 selected of 219, 750/750 assertions passed | Four security context cases, seven HMAC/encryption cases, three IV cases, three policy/config cases and two management message cases. The other 200 were filtered out. |
| [Live ION matrix](ion-interop.md) | 69/69 valid cases, 57 involving ION | Includes three plaintext controls and 12 direct C/Rust controls. The rerun matched the saved JSON byte for byte. |
| Corruption controls | Four ION deletions, 24 C and 24 Rust rejections | These counts do not establish HDTN endpoint rejection. HDTN was a relay in this matrix. |
| ION BSL build | USING_BSL enabled, fixed test vectors undefined, plaintext logging off | The staged BSL build disabled unit tests. Its CTest inventory was empty. No independent BSL suite pass is claimed. |
| [Earlier mixed route](mixed20.md) | 48 protected deliveries | TLS was Rust to Rust. No HDTN or ION mutual TLS qualification follows from that link. |

## Release gates

### 1. Require explicit security policy at every endpoint • High, both

HDTN was built with ENABLE_BPSEC and ENABLE_OPENSSL_SUPPORT on.
`module/ingress/src/receive.cpp` lines 431–441 load a configured policy.
Lines 1235–1253 use the policy manager decision on ordinary BPv7 ingress.
`common/bpsec/src/BpSecPolicyManager.cpp` lines 317–447 distinguish
missing, corrupted and misconfigured operations and failure actions.
Policy content and the node's role are part of the security boundary.

ION's `bpv7/utils/bpadmin.c` lines 2275–2320 configure local identity,
key registry and policy. `bpv7/library/libbpP.c` lines 2019–2032,
7163–7180, 7647–7670, 10105–10120 and 12847–12865 distinguish BSL
initialization and the application and convergence-layer stages.
`bpv7/bsl/bsl.c` lines 72–97 explain why locally synthesized blocks
may be ineligible for protection before serialization.

The [lab policy](../demo/test_ion.py) selects one payload service at a time,
scope 7, IPN node pairs with wildcard services, no key wrap and deletion
on failure. The policies deliberately allow keyless relays. A verified
payload does not establish the origin of mutable routing metadata.
[The BPSec policy model](https://www.rfc-editor.org/rfc/rfc9172.html#section-7)
allows node-specific decisions.

**Acceptance.** Maintain an approved table of endpoint, service, security
source, key ID, target, scope, direction and required action. Check the
effective policy digest and key availability before enabling ingress.
Test correct traffic, missing protection, wrong identity, wrong key,
wrong target and failed policy loading for each endpoint role. Require
no application delivery or custody release on a failed check. Verify
that an authorized opaque relay still forwards protected bytes.
Include a live HDTN acceptor and separate ION application and CLA roles.

### 2. Preserve key and IV uniqueness across operational events • High, HDTN security sources

HDTN's [published known issues](https://github.com/nasa/HDTN/blob/f92cec5cad507cb69a3a05188334ba29ffdbbf5e/KnownIssues.md)
warn about clock changes. `common/bpsec/src/InitializationVectors.cpp`
lines 48–120 combine time and counters and serialize generator creation
using process-local state. The three passing IV tests establish local
behavior. They do not prove uniqueness across independent instances,
restores or key reuse after restart. This review did not measure IV reuse. [RFC 9173](https://www.rfc-editor.org/rfc/rfc9173.html) requires
unique per-invocation IV and key pairs for AES-GCM.

**Acceptance.** Give each encrypting instance a distinct key epoch.
Require a new epoch after restore unless uniqueness is guaranteed by
durable state outside the restored image. Have the key manager document
the invariant across parallel senders, restart, power loss and clock
correction. Verify it using disposable keys and a recorded uniqueness
check. This gate applies when HDTN originates encryption. It does not
imply keyless forwarding generates IVs.

### 3. Authenticate contacts and segregate management • High, both

HDTN `common/induct_manager/src/TcpclV4Induct.cpp` lines 46–66 configure
TLS credentials. `common/outduct_manager/src/TcpclV4Outduct.cpp` lines
64–77 and 181–220 cover chain and next-hop identity checks.
ION includes TCPCLv4 TLS and node ID checks in
`bpv7/tcp4/tcpclv4_tls.c` lines 315–353 and 1013 onward.
The tested ION installation had TCPCLv3 and STCP tools, with no TCP4
agent installed. Its configure script labels that optional build a
prototype. UDP, STCP and the tested TCPCLv3 contact do not provide the
peer assurance of the Rust mutual TLS contact.

HDTN's web interface was compiled out. Its
`module/telem_cmd_interface/src/TelemetryRunner.cpp` lines 151–153 and
`module/ingress/src/receive.cpp` lines 965–980 still warrant treating
management as privileged because the code handles security policy updates.
ION startup plans, policy files and key registries are privileged inputs.
External reachability and administrative authentication were not tested.

**Acceptance.** Document which peers may connect and carry each route.
For TLS contacts require trust, identity binding, expiration checks and
rejection of unauthorized fallback in both directions. Follow
[TCPCLv4 authentication requirements](https://www.rfc-editor.org/rfc/rfc9174.html#section-4.4.4).
For legacy links require an isolated or authenticated underlying network.
Separate operators from service accounts, restrict administration to a
managed network and record actor, old and new policy digests, approval
and rollback. Confirm management is inaccessible from the data network.

### 4. Protect persisted data and custody authority • High, both

Routing integrity, durable retention and authority to release a bundle
need separate evidence. HDTN ingress distinguishes storage administrative
records in `module/ingress/src/receive.cpp` lines 1228–1235.
ION's BSL integration separates acquisition, forwarding and delivery.
The earlier [native relay test](mixed20.md#companion-rust-results) included
a type-13 adapter boundary. Its result applies to the Rust relay.

**Acceptance.** Require authenticated custody signaling, correlation with
the authorized peer and pending offer, persistent replay state and exact
release accounting. Verify restart, duplicated signals, expired work and
unrelated acknowledgments leave the expected queue state. Protect queue
files, staging directories, backups, diagnostics and core dumps with
separate service identities, restrictive access and storage encryption
appropriate to the data. Test actual SELinux domains for each service.

### 5. Bound resource consumption and retain useful evidence • Medium, both

HDTN has bundle size controls in `common/config/src/HdtnConfig.cpp`,
pipeline byte and count limits in `module/ingress/src/receive.cpp`
lines 230–288 and capacity validation in
`common/config/src/StorageConfig.cpp` lines 159–167.
The ingress code at lines 1240–1250 suppresses repeated warnings per
thread. Log line counts alone cannot measure security failures.
ION's `ici/library/zco.c` maintains inbound and outbound accounting
for file, heap and bulk storage. `ici/library/ion.c` lines 963–971
derive heap limits and an occupancy ceiling.

**Acceptance.** Size queues from supported link rates and longest planned
outage. Reserve space for control traffic. Define admission, expiry,
backpressure, disk and memory limits per role. Check both implementations
under bounded representative workloads, including restart and recovery.
Export counters for receipt, security reason, refusal, expiration,
outstanding custody, disk high-water marks and successful drain.
Keep secrets and payloads out of logs. Compare counters with known
input totals and verify alarms during planned contact gaps.

### 6. Qualify release artifacts and keys • High before deployment, both

The nine sampled ELF executables used non-executable stacks and GNU RELRO.
All were ET_EXEC and none advertised immediate binding. The ION samples
had a lab-specific library RPATH. These are observations about local
artifacts, not general upstream compiler defaults. ION used the sample BSL
policy provider and a private, temporary JSON key registry. Base64 is an
encoding. Treat the registry as plaintext key material.

**Acceptance.** Build production executables as PIE with full RELRO,
immediate binding, appropriate stack protection and compiler fortification.
Verify the final installed artifacts and service-owned dependency paths.
Pin source, toolchain and dependencies, retain a signed inventory and
review supplier advisories for the exact release. Verify the selected
crypto provider for each operation under the intended deployment policy.
Keep fixed test vectors and plaintext logging off. Use managed key storage,
separate service and direction keys, rotation and retirement checks.
Run the BSL suite separately and repeat the live matrix after rebuilding.

## Reproduce the checks

Use the [ION setup](ion-interop.md#reproduce) and its release-mode
matrix command. Compare the output with `docs/ion-alma10-fixed.json`.
Use the HDTN build with the same staged dependency library path and
Boost test framework. From the HDTN source directory run

```bash
export HDTN_SOURCE_ROOT="$PWD"
cmake --build build --target unit-tests -j2
build/tests/unit_tests/unit-tests \
  --run_test='*BpSec*,*Bpsec*,*HmacSha*,*Encrypt*,*InitializationVector*' \
  --report_level=short
```

Record the source revisions with `git rev-parse HEAD`. Check the HDTN
and BSL CMake caches and the ION generated `config.h` against the build
settings above. Compare `sha256sum` and `readelf -hldW` for each installed
binary listed in the JSON. Distinguish a changed build from a test
failure. Repeat the tests in the intended service domains before sign-off.
