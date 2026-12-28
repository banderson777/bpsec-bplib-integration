# Native TCPCLv4, BPSec and durable lunar reporting

These baseline results use the three-relay, single-path configuration at `0700c4d`. For the current COSMOS deployment see [multipath and direct-to-Earth routing](lunar-multipath.md).

The [COSMOS wall](lunar-wall.md) now sends pink type 14 compressed reception reports and yellow process telemetry over real TCPCLv4 connections. Select **Start simulation** in [Live Video](http://127.0.0.1:2900/tools/staticlivevideo/index.html) on AlmaLinux. The green camera and amber video custody paths keep their existing security and routing. The wall's low-priority totals count generated and delivered records. The independent audit below counts authenticated hop releases.

## Findings

Both final mixed runs delivered all **1,020 reports and 2,028 telemetry bundles** to Houston. All 8,404 hop custody acceptances verified. No auxiliary admission drops, pending custody, duplicate deliveries or video retransmissions remained in these two runs. The [comparison evidence](lunar-secure.json) includes all seven measurement categories. A separate [lost acceptance test](lunar-loss.json) exercised the one-second retry.

Three independent camera sources each sent 1,200 frames at 3840 × 2160 and 30 fps over five hops. The four comparison passes verified all 14,400 frames. The service publishes 1080p previews. In the four measured passes each preview averaged 30 fps and all publication gaps were below 100 ms. Frame readiness missed the playout deadline 41 times across the two mixed runs and 151 times in the controls. A late buffer arrival and a long gap between published pictures are different measures. These tests measure server publication, not browser paint rates.

| Pass | Aggregate video Mbps | High tier seconds by camera | CPU % | Mean / peak node RSS MiB | Shared efficiency | Video custody clear s | Auxiliary finish s |
|---|---:|---|---:|---:|---:|---:|---:|
| off_1 | 6.725 | 26 / 26 / 26 | 53.99 | 329.18 / 335.36 | 95.314% | 43.35 | — |
| off_2 | 6.764 | 27 / 27 / 27 | 52.77 | 329.31 / 335.49 | 95.316% | 43.41 | — |
| both_1 | 6.567 | 23 / 24 / 24 | 48.19 | 379.59 / 384.59 | 94.681% | 43.21 | 55.28 |
| both_2 | 6.571 | 24 / 24 / 24 | 46.16 | 380.47 / 385.75 | 94.681% | 43.25 | 55.33 |

Video goodput divides aggregate source bytes by time through Houston delivery, about 41.7 s. The 40-second sources were paced and adaptive. The mixed mean of 6.569 Mbps was 2.6% below the 6.745 Mbps control mean. Mixed passes used the higher tier less often. The host was shared, runs were sequential and only two per condition finished under the final configuration. This difference does not establish a capacity limit or a causal slowdown.

| Mixed pass | Kind | Delivered / generated | Mean latency s | p95 s | Maximum s |
|---|---|---:|---:|---:|---:|
| 1 | Reports | 510 / 510 | 3.087 | 9.208 | 20.041 |
| 1 | Telemetry | 1,008 / 1,008 | 3.097 | 10.669 | 20.414 |
| 2 | Reports | 510 / 510 | 2.454 | 6.802 | 17.705 |
| 2 | Telemetry | 1,020 / 1,020 | 2.684 | 8.846 | 17.763 |

All twelve remote nodes contributed telemetry. All nine intermediate receivers sent compressed reports from their observed media arrival windows. Houston's own reception observations remain local. Reports describe modeled reception at the switch. They do not by themselves prove application delivery.

## Implementation and security boundaries

* The C and Rust encoders run in the existing cFE processes. Rust rover and Australia workers use the Rust repository's TCPCLv4 and memory modules. C uses the integration repository's TCPCLv4 adapter, with private host-only BPLib status definitions. The HDTN and µD3TN stations use C companions for this channel. This is a mission integration build. It does not modify the generic flight apps or demonstrate auxiliary interoperability with third-party TCPCL peers.
* The isolated supervisor hands connected loopback TCP sockets to native peers. The endpoints negotiate TCPCLv4, exchange BP bundles directly and check transfer ACKs. The local sequenced-packet control descriptors convey measurements, scheduling tickets, SHA-256 transfer commitments and UI results. The switch models propagation before TCP transfer and schedules the reverse CCS on the return path. Sessions can span handovers. This is a model of contact service, with no TLS or physical link emulator. The extra digest check relies on the trusted local supervisor and is separate from BPSec.
* Both languages use the shared C/OpenSSL and SQLite layer. Each origin has its own AES-256-GCM key shared with Houston. The Context 2 BCB protects payload block 1 with scope 7, fresh 96-bit IVs and 128-bit detached tags. The primary block and both relevant headers are associated data. Reports use ipn:50.0 and telemetry uses ipn:50.2. Relays replace the type 13 custody extension with their own administrative endpoint and retain the original BCB and ciphertext. The mutable CTE has a CRC and the local transfer commitment. It is outside the payload BCB. No separate BIB was added.
* A successful SQLite FULL commit in WAL mode precedes issuance of a positive type 13 compressed custody signal. A separate pairwise BCB protects each reverse signal. The prior holder verifies peer, administrative addressing, BCB, sequence ID, sequence number and acceptance before committing release. A TCPCL acknowledgment alone leaves custody held. Released and delivered ciphertext and encrypted acceptances remain in the private pass database through teardown for duplicate handling and offline verification.
* A restart with the same private database, node, slots and key set can enumerate pending records. A previously committed duplicate replays the stored acceptance. The regression reopens the worker stores with fresh TCP sessions after losing the first response. The live service creates isolated per-pass directories and retires them at teardown. It does not migrate custody to a new pass or automatically recover a whole failed simulation. Keep the original private directory for restart tests. The supervisor provisions lab keys locally, with a mode-0700 directory and mode-0600 key file. Video retains its independent signed post-quantum setup. The auxiliary keys are symmetric lab keys.
* The tested guest reported AlmaLinux 10.3, four vCPUs, FIPS mode 1 and SELinux Enforcing. The node process domain was `container_runtime_t`. This does not establish dedicated BPNode confinement, cryptographic module certification or formal standards qualification. An offline reader using Python cryptography and CBOR independently authenticated all 11,452 stored data copies and 8,404 reverse signals, compared immutable content, matched hop digests, checked SQLite integrity on 26 databases and reconciled every origin with Houston. The Rust and C mixed tests also rejected changed keys, malformed input, damaged GCM tags and corrupted acceptances.

## Performance and resources

**CPU and memory.** CPU is summed per-node process time divided by sampled duration, with 100% equal to one core. A roughly ten-second longer tail after video custody drain lowers the mixed averages. Do not interpret them as CPU savings. Sampled mixed CPU peaked at 118.75%. The native auxiliary workers used 2.84 and 2.75 CPU seconds, included in those node samples. Separate switch CPU was 10.50 and 10.22 seconds versus 8.15 and 8.04 in the controls. The three preview receivers together used about 64–65 CPU seconds per pass. Summed mean node RSS grew approximately 51 MiB, including external companions. Shared pages can be counted more than once. The JSON includes per-node CPU, RSS and thread ranges, plus per-camera peak RSS.

**Adjacent latency and bandwidth.** The following ranges use two-run averages per exercised forward edge. The JSON includes per-link video timing, acknowledgment timing, auxiliary forward latency and class byte totals. Shared efficiency uses distinct useful video bytes divided by charged BP bytes in both directions, including all auxiliary data and CCS. The mixed runs charged 1,213,066 and 1,222,402 additional bytes across the network. Reverse CCS accounted for 552,830 and 557,054 bytes. These are BP-layer counts excluding TCPCL framing, TCP/IP, Ethernet and supervisor traffic. This run tested TCPCLv4 auxiliary sessions only. Existing external video adapters retain their previous paths.

| Segment | Mean video hop ms | Shared efficiency |
|---|---:|---:|
| Suits → rover | 3.70–3.78 | 94.54–94.56% |
| Rover → Moonbase | 6.90 | 95.12% |
| Moonbase → orbiters | 6.48–6.58 | 94.96–94.97% |
| Orbiters → Earth | 1,263.33–1,266.82 | 93.92–94.75% |
| White Sands → Houston | 12.53 | 94.10% |
| Germany → Houston | 63.04 | 94.39% |
| Spain → Houston | 59.76 | 94.29% |
| Australia → Houston | 105.34 | 94.45% |

**Bottlenecks and deployment.** The lunar crossing dominates video latency. Waiting for orbiter contacts and carrying unconfirmed sender copies dominated the auxiliary queue. The highest observed admission-credit occupancy was 114 out of 128, counting in-flight reservations. No video reservation found an auxiliary frame still serializing. Auxiliary SQLite files including WAL and shared memory occupied 46,679,752 and 46,761,744 bytes at the final sample, alongside 65,370,176 and 64,173,928 bytes in the video stores. The C library was 41,808 bytes, Rust library 5,424,912 and companion 42,520. They require OpenSSL, SQLite and Linux sockets. One-minute guest load ranged from 5.45 to 6.93 at the end of the comparison runs.

For small satellites and rovers, budget for database sync latency, power-loss-safe storage, threads and WAL growth as well as slots. Slot limits bound outstanding records, not cumulative disk usage. Moonbase and orbiters need capacity for contact gaps plus the return propagation time. At ground stations, in the cloud and at the MOC, size decoding, COSMOS and switch resources separately. Long missions require retention and key-management policies beyond this finite lab.

## Failures and recovery

A pilot timed out when the contact calendar stopped advancing after the video finished. The auxiliary scheduler now advances it independently through drain. Disk waits and TCP exchanges run outside the video event loop. A subsequent single-dispatch run reached 128 queued records at Moonbase, dropped 18 new reports and 29 telemetry samples and retried 661 times. The scheduler now accounts for both the sender's outstanding copies and the receiver's pending arrivals, reserves local headroom and services up to four rounds per tick. It rechecks serializer availability before each send. Both final runs kept the same 128 slots and needed zero retries. A separate White Sands startup attempt timed out before video release. A clean relaunch passed. None of those incomplete or superseded runs are included in the final means.

In the additional 40-second loss experiment, the switch withheld one CCS. One second after modeled transport confirmation the sender scheduled the original protected copy again. The receiver suppressed the duplicate and replayed its acceptance. All 519 reports and 1,032 telemetry records arrived once, 4,277 releases verified, and all 3,600 camera frames passed. Camera 1 had two preview intervals over 100 ms, with a maximum of 131.74 ms. Cameras 2 and 3 had none. The guest load was 7.74. This separate run cannot attribute the long intervals to the retry.

## Reproduction

Use a guest with the [three-camera runtime and fixtures](lunar-wall.md), C11 compiler, OpenSSL and SQLite development headers, Rust, Python cryptography, cbor2 and GStreamer. Start in this repository with [the Rust checkout](https://github.com/banderson777/bpsec-bplib-rust/tree/b9af18a919aeddf19a8446d776de1180e9146ee7) alongside it. Use an idle service or note other load.

```bash
set -euo pipefail
umask 077
export RUST_REPO="$(realpath ../bpsec-bplib-rust)" CLA_ROOT="$PWD/integration"
lab=$(mktemp -d /var/tmp/lunar-secure.XXXXXXXX)
root="$lab/experiment"
cp -a "$HOME/dtn-moc/live-video13" "$root"
cp demo/lunar/{mission,contact,routing}.py "$root/"
cp -a demo/lunar/crew/. "$root/crew/"
bash "$root/crew/build_aux.sh" "$root"
cd "$lab"
while read -r line; do export $line; done < <(sed -n 's/^Environment=//p' "$root/crew/lunar-video.service")
export CREW_SECONDS=40 LUNAR_AUX_SLOTS=128 LUNAR_NATIVE_AUX=1 LUNAR_AUX_BURST=4 LUNAR_REQUIRE_AUX_CUSTODY=1
export PYTHONPATH="$root:$root/runtime/src/demo:$root/runtime/src/scripts:$root/runtime/pylib:$HOME/dtn-8c1c832/bpsec-bplib-integration/.venv/lib/python3.12/site-packages"
python3 -B -m unittest crew.test_native
for n in off_1 off_2 both_1 both_2; do
    mkdir "$n"
    LUNAR_AUX=${n%_*} bash "$root/crew/pass.sh" "$PWD/$n" >"$n.log" 2>&1
done
python3 -B "$root/crew/compare_downlink.py" >lunar-secure.json
mkdir both_loss
LUNAR_AUX=both LUNAR_AUX_LOSE_CCS=1 bash "$root/crew/pass.sh" "$PWD/both_loss" >both_loss.log 2>&1
python3 -B - <<'PY' >lunar-loss.json
import json
from pathlib import Path
from crew.compare_downlink import reduce_case
result = reduce_case(Path("both_loss"))
assert result["downlink"]["duplicates"] == result["downlink"]["retries"] == 1
print(json.dumps(result, indent=2))
PY
```

Use `LUNAR_AUX=off`, `report`, `telemetry` or `both`. Burst rounds range from 1 to 16. The baseline used 128 slots, 20 Mbps per directed serializer and a one-second retry interval after modeled confirmation. The loss switch is for dedicated tests only. Keep databases, keys, decoded media and logs private. The 55 local checks and six AlmaLinux native tests passed. Source and reduced measurements are available under [Apache 2.0](../LICENSE).
