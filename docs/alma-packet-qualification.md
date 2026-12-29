<!-- SPDX-License-Identifier: Apache-2.0 -->
# AlmaLinux qualification of LTP and SPP changes

**29 December 2026 UTC.** The two final unpinned sweeps passed **85/85 and 29/29** on AlmaLinux 10.3. All 5,472 timed payloads passed CRC checks. Including one warm-up per case, the peers delivered 5,586 bundles. Four earlier 29-case sweeps each had a TCPCL failure. They are retained below. No individual results were substituted into either passing sweep.

The C sources accompany this report. The [Rust build](https://github.com/banderson777/bpsec-bplib-rust/commit/e9ff774c3ee01f8f6074dc06fd36b5d21d9d71cf) and C build started from b9af18a and 96f0f81 respectively. The changed transport sources and packet tests matched the VM by SHA-256. The C tree used BSL fdfa66c0, BPLib 851ac1ef and BPNode 2bae3eca. The VM had four shared x86-64 vCPUs, FIPS enabled and SELinux enforcing. The test account ran in `unconfined_t`. These results cover the lab processes. They do not qualify a confined service, a physical space link or a cryptographic module.

Read the [operating profile and conformance exceptions](packet-profile.md) before enabling service 4. The default remains service 1 for HDTN and ION. Use `BPNODE_LTP_CLIENT_SERVICE=4` on **both** C and Rust peers for the [CCSDS experimental BP binding, Annex B2.1.4](https://ccsds.org/wp-content/uploads/gravity_forms/5-448e85c647331d9cbaf66c096458bdd5/2025/06/734x20o1.pdf). The HDTN and ION runs used service 1 exclusively.

## What the tests establish

| Finding from the previous review | Change in both implementations | Evidence |
|---|---|---|
| Session, checkpoint and report IDs shared an overly broad random range | Use a nonzero 32-bit session counter with random start and initial serials in 1–16,383. Advance distinct serials by one. Preserve serials on retry. Cancel on serial exhaustion. | [Wire observations](alma-packet-qualification/wire.json) for initial values, report progression and repeat. Full rollover by inspection. |
| Extension count had to be zero | Skip structurally valid unknown extensions in either location. Reject truncated fields, unsupported authentication and cookie tags. | Positive and negative probes in [test_ltp_requirements.py](../demo/test_ltp_requirements.py) |
| Type 1 with trigger zero was ignored. Split report scopes were rejected. | Report an intermediate checkpoint, acknowledge valid scopes, require complete coverage for progress and retry only outstanding partitions. | Both senders acknowledged two complementary reports. Both receivers split 69 claims, used relative offsets and repeated the unacknowledged part. |
| Retry exhaustion could leave the peer waiting | Initiate sender cancellation on window exhaustion and track receiver cancellation through acknowledgment or bounded expiry. | Lost first sender cancel in each window test, repeated receiver cancels on missing report ACK and [28/28 mixed lunar cases](alma-packet-qualification/lunar.txt) with one admission each |
| Raw service 1 alone could not carry the service 4 CBOR sequence | Add an explicit bounded adapter. Check every item boundary before first admission. Require all admissions before final positive report. | Two-item blocks in both directions over UDP and EPI 1, truncated sequence rejected before delivery. [Eight five-node service 4 cases](alma-packet-qualification/missions.txt) delivered exact bytes and drained signed custody. |
| SPP counter reset on channel open | Keep a synchronized count per sending APID for the life of the process. Advance only after local send success. | Native C and Rust reopen tests plus [nine standalone directions](alma-packet-qualification/spp.txt) between C, Rust and ION. Four BPv7 bundles each, checked for identity, payload and CRCs. |

The standalone SPP matrix supplies an explicit count to each transmitting codec. The native channel tests separately exercise automatic continuity. Each standalone peer also passed 18 packet round trips and 34 negative cases. Sequence state does not survive process restart. LTP remains a bounded all-red implementation. Generic service 2 aggregation, a complete management information base, all client indications and mission allocation of engine IDs remain outside this qualification.

## Regression evidence

* [Named tests](alma-packet-qualification/tests.csv) include 51 C integration and 322 distinct Rust tests. [BPNode and BPLib](alma-packet-qualification/components.csv) passed 39/39 component suites in each of the default and packet builds. Three Rust documentation tests, 34 minimal-feature tests and three paired EPP checks passed.
* The [packet driver](../scripts/check_packet_bindings.sh) ran 25 Rust library checks, three Rust window checks, nine C LTP checks, the C SPP API test, the standalone vectors, the wire probes and the 28 mixed scenarios. Some tests also occur in the larger suites. Counts must not be summed as unique coverage.
* BSL ran 358 tests across 16 executables with zero Memcheck errors. The CCSDS fixture matched. BIB and BCB each passed eight exchanges in each direction and the negative checks. BCB used 16 distinct IVs. HDTN to Rust mutual TLS accepted valid sessions and rejected absent, unknown and wrong-node clients. Transport ACKs do not grant custody.
* [All 21 mission and driver groups](alma-packet-qualification/missions.txt) passed, including the drivers for all five normally ignored Rust tests. Coverage included SQLite upgrade, HDTN custody, a 48-bundle constellation, restart, expiry, storage, disconnection, direct EPP, both LTP bearers, signed response loss and endpoint restarts. The added service 4 runs used Rust endpoints together, relay, source and sink with C peers over each bearer.
* Four standards review tests, six qualification tests and four expansion driver tests passed. This run did not reassess every DIG requirement.

## Interoperability

[Main sweep](alma-packet-qualification/original.jsonl) · [Expansion](alma-packet-qualification/expanded.jsonl) · [Performance and resource measurements](alma-packet-qualification/metrics.csv)

LTP over UDP passed all 16 ordered pairs. The table shows the measured `mbps` field, rounded to two decimals, for short loopback transfers. Rows are senders. These are application payload rates under shared host load. They do not predict sustained encrypted flight throughput.

| Sender ↓ / Receiver → | C | Rust | HDTN | ION |
|---|---:|---:|---:|---:|
| C | 491.40 | 465.48 | 230.56 | 54.15 |
| Rust | 442.03 | 547.82 | 328.31 | 77.51 |
| HDTN | 486.11 | 528.35 | 517.43 | 87.84 |
| ION | 99.98 | 94.46 | 94.19 | 63.26 |

All four C/Rust LTP over EPP pairs passed. The lab peer builder uses adjacent data ports, a separate ION return port and a 31-bit initial session seed for that peer. These adaptations are isolated to test copies. The native packet tests use unmodified transport sources. The HDTN build used [aac08558](https://github.com/banderson777/HDTN/commit/aac08558acf105edfd9a899022d3c8d43144ff2e) with local metering. ION used the existing qualified VM installation. Its exact source revision was not independently established here.

The CSV includes CPU, latency, useful byte fraction at the measured boundary, memory, throughput and diagnostic signals, security checks, processes, threads, descriptors and writes. A delivery result alone establishes no cryptographic protection. See the [metric definitions and host limitations](alma-qualification.md#reading-the-results). One-minute load at case start ranged from 0.268 to 2.098 across the two passing sweeps.

### Repeatability and setup

**Follow-up.** The [TCPCL investigation](alma-tcpcl-progress.md) reproduced these failures, identified two Unibo-BP scheduling defects and tested the fixes. The observations below describe the original run.

| Complete expansion attempt | Result | Observation |
|---|---:|---|
| [First](alma-packet-qualification/complete29.jsonl) | 28/29 | µD3TN → Unibo-BP TCPCLv3 timed out after 38 deliveries |
| [Second](alma-packet-qualification/repeat29.jsonl) | 28/29 | Unibo-BP → C TCPCLv4 timed out |
| [Third](alma-packet-qualification/single29.jsonl) | 28/29 | µD3TN → Unibo-BP TCPCLv3 timed out after 41 deliveries with the main sweep stopped |
| [Fourth](alma-packet-qualification/pinned29.jsonl) | 28/29 | With affinity to CPU 1, Unibo-BP → HDTN TCPCLv3 failed the unexpected or duplicate delivery check |
| [Fifth](alma-packet-qualification/expanded.jsonl) | 29/29 | Original affinity, other qualification jobs stopped |

The intermittent TCPCL failures remain unexplained. The data do not isolate a host contention effect. No LTP or SPP failure appeared in those attempts. The successful sweep used the same checks and deadlines.

During preparation, a stale embedded cFS application failed the service 4 test until the mission was rebuilt. Running different Rust cFS feature builds concurrently against one target directory also produced an initialization failure. Sequential runs passed. The SQLite migration driver needed history for its old writer. An initial HDTN build lacked the required local counters for three cases. Rebuilding with the metering patch before the full sweep restored those measurements.

## Reproduce

1. Follow the [standards build and driver instructions](standards-review.md#reproduce-the-review) for dependencies, both component builds, BSL with Memcheck, core suites and the separate mission drivers. Start with fresh C and Rust trees with Git history. Set `C`, `R`, `B` and `T` to absolute paths for the C checkout, Rust checkout, native build and private test directory. Rebuild the entire cFS mission after changing its embedded CLA. Run the mission variants sequentially.
2. With the qualified ION install, source and library paths in `I`, `IS` and `ION_BSL`, run the additional checks below. Use a new output directory per run and the default Rust target location.
3. Use the [seven-peer setup and sweep commands](alma-qualification.md#reproduction) with the updated [lab peer builder](../scripts/build_relay_pairs.sh). Apply the [HDTN meter](../scripts/meter_hdtn_local.py) before compilation on a disposable checkout. Run both sweeps sequentially without affinity overrides. Save each complete attempt separately.
4. To revalidate only the published matrix, copy this report's evidence directory to a writable temporary location and run `python3 demo/report_qualification.py /path/to/copy` from the C checkout with the matrix dependencies available. The validator checks the case set and regenerates the CSV.

```bash
set -euo pipefail
unset BPNODE_LTP_CLIENT_SERVICE CARGO_TARGET_DIR
cd "$C"
bash scripts/check_packet_bindings.sh "$R" "$T/bindings"
python3 demo/check_spp.py --peer "$T/bindings/spp-peer" \
  --peer "$R/target/debug/examples/spp_peer" --ion-root "$I" \
  --ion-source "$IS" --ion-libs "$ION_BSL" --base 35400
python3 scripts/test_standards_review.py
python3 demo/test_qualification.py
python3 demo/test_expanded.py
cd "$R"
for link in udp epp; do
  BPNODE_LTP_CLIENT_SERVICE=4 python3 examples/check_mixed_epp.py \
    "$C" "$B" --ltp "$link" --base 32000 --evidence "$T/client4-$link"
done
```

Project additions are available under Apache-2.0. Upstream dependencies retain their respective licenses and notices.
