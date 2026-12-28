# Moonbase multipath and direct-to-Earth routing

[Open Live Video on the AlmaLinux console](http://127.0.0.1:2900/tools/staticlivevideo/index.html) · [Operator guide](lunar-wall.md) · [Measurements for all 11 passes](lunar-multipath.json)

Select **Orbital relays**, **Routing** and **Route selector** before pressing **Start simulation**. Three relays give the original 13 nodes. Each additional spacecraft starts another C BPNode with its own native lower-priority worker and persistent stores. The total ranges from 11 to 16. The controls lock while connected. Disconnect to change the topology. The page shows any conflicting active configuration so a second viewer can join without changing the first viewer’s network.

| Routing | Reserved Moonbase links in a contact | What to watch |
|---|---|---|
| One relay at a time | One spacecraft | All suits move together at handover. |
| Parallel relays | Up to two spacecraft | Separate suit IDs on the two path counters. With one spacecraft all share it. |
| Parallel + direct to Earth | Up to two spacecraft plus the ground station | The dashed teal path skips the orbiter. With three available paths the third suit normally uses it. |

The C and Rust choices run [native C](../demo/lunar/crew/route.c) and [native Rust](../demo/lunar/crew/route.rs) policies inside the mission contact switch. Moonbase remains a C BPNode and the rover remains Rust. The choice changes next-hop selection for both video and low-priority traffic. It does not replace the whole network stack. These are mission-specific adapters and a lab patch, outside the general-purpose flight routing APIs.

[Follow-up measurements and scheduling changes](lunar-telemetry.md) address the 45.18 s live telemetry delay described below.

## What was measured

AlmaLinux 10.3, four shared vCPUs, FIPS enabled, SELinux enforcing. Each finite pass ran three independently secured VP9 sources for 40 seconds at 3840×2160 and 30 fps, with persistent custody, compressed reporting, telemetry and all four ground stations. The 1080p previews and server timings were measured without browser traffic. Each selector and routing combination at three relays ran once, followed here by the other relay counts. Rows identify distinct runs. C and Rust refer to the policy.

| Relays | Routing | Policy | Houston Mbps | Node CPU % | Node RSS mean / peak MiB | BP efficiency % | Mean preview ms | Longest interval ms |
|---:|---|---|---:|---:|---:|---:|---:|---:|
| 3 | Single | C | 7.146 | 52.55 | 380.5 / 389.7 | 94.73 | 2,259 | 86 |
| 3 | Single | Rust | 7.001 | 50.94 | 380.7 / 390.0 | 94.72 | 2,260 | 61 |
| 3 | Parallel | C | 6.459 | 54.16 | 379.8 / 390.0 | 94.60 | 2,328 | 63 |
| 3 | Parallel | Rust | 6.491 | 55.44 | 380.0 / 389.8 | 94.60 | 2,266 | 63 |
| 3 | Hybrid | C | 7.113 | 57.54 | 379.9 / 389.6 | 94.64 | 2,264 | 62 |
| 3 | Hybrid | Rust | 6.186 | 54.71 | 378.1 / 387.2 | 94.52 | 2,287 | 62 |
| 1 | Hybrid | C | 6.945 | 53.72 | 316.7 / 326.8 | 94.73 | 2,261 | 62 |
| 2 | Hybrid | Rust | 7.005 | 56.76 | 348.2 / 357.9 | 94.65 | 2,261 | 75 |
| 4 | Hybrid | C | 7.011 | 53.52 | 411.3 / 420.3 | 94.61 | 2,263 | 64 |
| 5 | Hybrid | Rust | 7.307 | 50.88 | 444.3 / 454.2 | 94.62 | 2,255 | 62 |
| 6 | Hybrid | Rust | 6.834 | 50.65 | 476.4 / 485.8 | 94.53 | 2,260 | 63 |

**All 39,600 frames passed the per-frame comparison** with no server publication interval over 100 ms. Every deployed spacecraft carried video. Each pass used its full configured path count within 11 distinct slots. In the three-relay hybrid cases, Moonbase sent 12,775,251 of 38,810,117 BP bytes directly with C and 11,161,678 of 33,750,209 with Rust (32.9% and 33.1%). The archive records the actual bytes for each source, next hop, site and slot. The reducer reconciles them with the measured Moonbase links.

### Reading the seven measurements

1. **CPU.** The table sums time-weighted process CPU across the DTN nodes, including the drain period. One busy vCPU is 100%. The archive includes sampled min/mean/max and per-node usage. Budget separately for the switch, decoding, COSMOS and Firefox. The three receivers together consumed 64.6 and 64.4 CPU seconds in the C and Rust three-relay hybrid trials. The switch used 10.5 and 9.9 CPU seconds.
2. **Adjacent latency.** In those two trials the mean suit-to-rover time was 3.6–3.7 ms and rover-to-base 6.9–7.1 ms. Orbital paths added 24.7–24.9 ms to the spacecraft and 1,257–1,263 ms to Earth. The direct leg took 1,264–1,267 ms. White Sands, Germany, Spain and Canberra onward to Houston averaged about 13, 64, 60 and 101 ms respectively. See `links.observed_ms`, `ack_ms` and `downlink.hop_ms` for individual links. The 2,250 ms playout target absorbs much of this variation.
3. **Bandwidth.** Houston Mbps is distinct source video bytes × 8 divided by elapsed time through final delivery, in decimal megabits per second. The wall’s live path counters include setup at Moonbase. The table’s efficiency sums useful video bytes over all hops and divides by all BP bytes including reverse signals, auxiliary records and retransmissions. The two hybrid runs with three relays had onward efficiency of 93.79–93.99% via HDTN UDP, 93.45–94.04% via µD3TN MTCP, 94.05–94.31% via C TCPCL and 94.40–94.43% via Rust TCPCL. Auxiliary traffic uses TCPCLv4. Link statistics exclude CLA framing, IP and the physical layer. These shared paths include ground processing.
4. **Memory.** Aggregate node RSS includes shared pages counted in individual processes. The one-to-six change added about 159 MiB at peak. Receiver peak KiB, thread counts and per-node ranges are in the JSON.
5. **Bottlenecks.** Three paths split the workload. They still share the rover, Moonbase ingress and a single station’s onward path. Each directed link has a 20 Mbps serializer. The cameras adapt between 1.6 and 2.4 Mbps per suit. In the C hybrid trial at three relays they spent 34/33/33 seconds at the high rate versus 17/17/16 with Rust. Guest one-minute load was 7.17 versus 8.21. Different offered loads and one trial per cell prevent a language speed ranking or a claim of increased capacity. Some lower-priority records waited nearly 20 seconds for service.
6. **Security and custody.** All 55,822 setup and video offers were accepted without a Moonbase repeat. Distinct source sessions and keys, delivery, frame integrity, custody extensions, final pending counts and storage integrity were checked. The independent [BPSec and custody audit](lunar-secure.md) checked 65,978 protected copies, 46,994 authenticated hop acceptances and 18,984 unique auxiliary deliveries (7,599 reports and 11,385 telemetry). The benchmark had zero auxiliary drops or retries. Nodes ran as `container_runtime_t`. Host FIPS and enforcing mode describe this environment and do not establish cryptographic module certification or a dedicated flight SELinux domain.
7. **Deployment.** Three-relay hybrid video databases occupied 61–65 MB and auxiliary SQLite files about 47 MB at the final sample, including side files. Peak auxiliary credits reached 115/128. Allow room for WAL growth, custody round trips, recovery and missed contacts on small spacecraft, rovers and Moonbase. Limit concurrently active radios to available power and hardware. Size ground station, cloud and MOC resources for decoding and viewers separately. No RF margin, real antenna pointing, energy or flash endurance was measured.

## Implementation and failure analysis

The [contact calendar](../demo/lunar/routing.py) reserves one Earth site per four-second window and skips unreserved epochs. It uses a near-side Moonbase with Earth overhead, 7,000 km circular orbital radius, even phase spacing except for a 90° pair at two relays, and synthetic visible arcs. Reservations require at least 11° lunar and 20° terrestrial elevation at opening. The runtime enforces visibility on forwarding. The direct link uses site slant range and a horizon check. A real mission would supply its own ephemerides, contact permissions and link budget. Orbit animation is schematic. Six deployed relays give more handover choices, with two simultaneous spacecraft reservations at most.

Each policy prefers the stream index modulo the available paths and switches to the least backed-up serializer when the preferred path exceeds its wait by more than `LUNAR_FLOW_TOLERANCE_MS` (default 100, allowed 0–10,000). Zero selects the shortest wait with stream affinity on ties. The switch retains per-offer routes across handovers. Reverse custody follows the accepting peer. Canberra has distinct peer channels. EIDs 45–47 extend the original 40–42 orbital set without reusing ground or Houston identities.

In early parallel trials a compressed custody signal from one path omitted sequence numbers sent on a different path. Interpreting those gaps as failures caused immediate retries. The C and Rust parallel pilots recorded 689 and 866 repeats. Hybrid pilots recorded 3,022 and 3,217. The [lab patch](../demo/lunar/crew/multipath.patch) skips excluded ranges only at Moonbase under parallel or hybrid policy. It leaves explicit acceptance, refusal and independent retransmission processing in place. Hybrid uses the existing **6 s space timeout** on Moonbase’s shared outbound contact, including traffic sent via a relay, because a direct round trip exceeds 2.5 s. Local-only Moonbase forwarding keeps 1 s, orbital Earth links use 6 s, and auxiliary retry is 1 s after transport confirmation.

A six-relay startup hit a System V IPC key collision. The launcher now reserves distinct low inode bits for the cFE key files and a regression forces a collision. A separate Rust hybrid run stopped before release when node 4 could not start its first contact. Port overlap was suspected but unproven. The launcher now uses base 20700 below the guest ephemeral range. The earlier successful tests used 40700, and the one-, two-, four- and five-relay runs plus the repeated three-relay Rust hybrid case used 20700. Failed and superseded passes are excluded.

## Live COSMOS verification

The 1.4.0 tool validated and replaced 1.3.0 on the guest. Its served HTML matched the repository. A signed-in Firefox test checked all six selectable relay counts, then started the three-relay hybrid **Rust** configuration. It checked advancement on all three panels, station handovers, three path rates, direct and orbital links, rotation and model position, report movement, CBOR download links, filtering and disconnect. The C and Rust live modules use the installed QCBOR after removal of the temporary build search path.

A 38-second browser check drained cleanly. A subsequent 30-second browser check at 128 auxiliary slots passed the display tests but dropped 19 newly generated reports and 11 telemetry records before durable admission. Four auxiliary retries occurred. All 3,251 video and setup records were accepted without a Moonbase repeat. The controlled 40-second runs above keep 128 slots for comparison.

The **deployed service now uses 256 auxiliary slots per node**. Video custody remains at 128. A [54-second signed-in repeat](lunar-multipath-live.json) delivered all 984 reports and 1,284 telemetry records with 5,349 confirmations, zero drops, zero retries and no final holdings. Houston received 5.689 Mbps. The one-minute guest load reached 10.03 at the final sample. The rover reached 256 credits and delayed new arrivals. Telemetry averaged 16.39 s and peaked at 45.18 s. This is a finite trial. The extra headroom cannot guarantee lossless lower-priority service during sustained contention. Monitor queue and age counters before using this profile for time-critical telemetry. The 59 host regression tests and 10 AlmaLinux native and routing tests passed.

## Reproduce on a provisioned AlmaLinux guest

Follow the [three-camera build and fixture instructions](live-video.md#operation-and-reproduction) and [wall guide](lunar-wall.md). Use disposable exports of this integration checkout and [the Rust baseline](https://github.com/banderson777/bpsec-bplib-rust/tree/b9af18a919aeddf19a8446d776de1180e9146ee7). Run `bash demo/lunar/run.sh --crew` in the prepared lab to apply lab, independent-source and multipath patches in order. Build and stage with `bash demo/lunar/crew/stage.sh "$HOME/dtn-moc/live-video13-next"` using the same build directory in `T`. The staging step removes a build-specific library search path from BPLib so it finds the installed QCBOR. Use the wall guide to install the matched 1.4.0 gem and runtime. Existing 1.3.0 binaries lack the new contact handling.

To reproduce the finite matrix on the upgraded host, start in this checkout as the guest user with Python cryptography, GStreamer bindings and cbor2 available. Run serially and record competing load. The page uses longer renewable passes. A direct invocation without routing options preserves the earlier three-relay geometry.

```bash
set -euo pipefail
umask 077
root="$HOME/dtn-moc/live-video13"
unit=demo/lunar/crew/lunar-video.service
while read -r settings; do export $settings; done < <(sed -n 's/^Environment=//p' "$unit")
export CREW_SECONDS=40 LUNAR_AUX_SLOTS=128 LUNAR_REQUIRE_AUX_CUSTODY=1
export RUST_REPO="$(realpath ../bpsec-bplib-rust)" CLA_ROOT="$PWD/integration"
export PYTHONPATH="$root:$root/runtime/src/demo:$root/runtime/src/scripts:$root/runtime/pylib:$HOME/dtn-8c1c832/bpsec-bplib-integration/.venv/lib/python3.12/site-packages"
lab=$(mktemp -d /var/tmp/routes.XXXXXXXX)
cd "$lab"
cases=(c-single-3 rust-single-3 c-multi-3-final rust-multi-3-final c-hybrid-3-final rust-hybrid-3-repeat c-hybrid-1-final rust-hybrid-2-final c-hybrid-4-final rust-hybrid-5-final rust-hybrid-6-final)
for name in "${cases[@]}"; do
    IFS=- read -r engine mode n tag <<< "$name"
    mkdir -p "$name/both_1"
    LUNAR_ENGINE="$engine" LUNAR_ROUTING="$mode" LUNAR_RELAYS="$n" \
        bash "$root/crew/pass.sh" "$lab/$name/both_1" >"$name.log" 2>&1
    grep ^PASS "$name.log"
done
python3 -B "$root/crew/compare_routes.py" "${cases[@]}" > lunar-multipath.json
```

Protect the temporary directories. They include key material, packet data and clear media. Retain only reviewed summaries, then retire the private experiment directory. New code, tests and documentation are available under [Apache License 2.0](../LICENSE). Existing software and media retain their respective licenses.
