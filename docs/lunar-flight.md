# Three agency downlinks on AlmaLinux

[Lab user guide](user-guide.md) · [Agency hop counts and Firefox timing](lunar-firefox.md)

SPDX-License-Identifier: Apache-2.0

For current mixed-link operation, see the [5 Mbps playback fix, results and reproduction steps](lunar-playback.md). The measurements below predate the fix.

**Reference profile.** On AlmaLinux open [COSMOS](http://127.0.0.1:2900/) → **Live Video** → **Agency video** → **Configure & launch**. In the new tab select **NASA · ESA · JAXA**, keep **cFS flight**, set **Source duration (s)** from 3 to 30 and click **Launch scenario**. Return to Agency video immediately. The first frames publish about 2.25 s after traffic starts, while the 18 nodes are still forwarding. The Houston button returns to the independent adaptive mission. Refresh the tool if a cached version lacks Agency video.

Without COSMOS, open the [viewer](http://127.0.0.1:46882/video) and [console](http://127.0.0.1:46882/) on the guest. Use **Import JSON** with [mixed interfaces](lunar-interfaces.json) for a constrained run and again choose 30 s. See [link configuration](lunar-scenarios.md) for editing individual nodes. Export the evidence before launching another run.

## What was exercised

AlmaLinux 10.3, four vCPUs, three suits, rover, Moonbase, six orbiters, four stations and three MOCs. Nine C and nine Rust applications operated concurrently with hybrid relay and direct routing. Suit 1 went to NASA, 2 to ESA and 3 to JAXA. All nodes sent telemetry to all centers. Five surface nodes sent science to ESA and JAXA. Each 30 s trial delivered **3,974 video chunks, 1,620 telemetry records and 300 science records** including 90 local receipts. All 23,215 hop custody releases matched stored records. All 18 stores drained and passed SQLite checks. The unedited [3 s preset](lunar-agencies.json) also passed with 572 deliveries and 2,239 releases.

Each private cFE host loads a selected BPNode application. The runner checks OPERATIONAL, process module mappings and node startup. The mission build replaces the fixed demo egress loop with an in-app driver and an external contact scheduler. C decodes incoming bundles through its BPLib instance and Rust parses protected custody metadata in the flight crate. Each checks the addressing. The implementations use their respective TCPCL paths and share C mission security, storage and additional CLA adapters. These measurements apply to this mission build. They cannot qualify stock flight routing, independent Rust implementations of every CLA or physical radio hardware.

## Measurements

[Machine-readable results](lunar-flight.json) include per-worker, per-hop, band, MOC and playback measurements. Compare `final` (20 Mbps S-band TCPCLv4) and `fair` (mixed interfaces). `wall` and `radio` are earlier reference and constrained trials before ordering ready senders by queue age. `short` is the preset and `links` contains eight five-node checks. Triples are minimum / arithmetic mean / maximum. These are individual shared-host observations.

| Metric | Reference | Mixed |
| --- | ---: | ---: |
| Time from traffic start through drain, s | 32.696 | 38.694 |
| End-to-end aggregate goodput, Mbps | 5.045 | 4.263 |
| Useful bytes / serialized BP bytes, all hops | 93.85% | 93.85% |
| Sampled cFE CPU %, one core = 100 | 8.3 / 36.5 / 129.0 | 0 / 32.1 / 75.5 |
| Aggregate cFE RSS, MiB | 396.3 / 427.6 / 437.2 | 395.7 / 429.1 / 438.1 |
| Scheduler CPU seconds | 4.5 | 5.3 |
| Three video workers, CPU seconds | 45.0 | 43.6 |
| Store files including sidecars, bytes | 214,743,552 | 216,375,504 |
| Largest outstanding count on one node | 341 | 948 |
| Group commit barrier, ms | 0.53 / 3.53 / 50.13 | 0.49 / 2.50 / 42.60 |
| Guest one-minute load at start → finish | 2.83 → 5.34 | 0.87 → 3.95 |

Both runs offered 20,617,817 nonlocal application bytes including chunk metadata. Goodput divides their bits by elapsed time including drain. It is independent of hop count in the numerator. The per-hop totals count each forwarded copy. CPU and RSS cover the cFE processes, sampled about every 400 ms. RSS can count shared pages repeatedly. Budget separately for COSMOS, Firefox, controller, preview decoding, temporary mission trees and disk journals. Each run ended with 342 cFE threads. The preview pipeline consumed more CPU time than all cFE workers combined. Size a smaller deployment using fewer streams and test storage under actual media latency. The VM load varied substantially.

### Adjacent latency in milliseconds

From scheduler dispatch to native response, including serialization reservations, propagation and host processing. This excludes time waiting in the sender queue before dispatch and the subsequent commit barrier. These are selected directed legs from the 106 measured directions per run. The JSON includes all data and custody directions.

| Leg | Reference | Mixed |
| --- | --- | --- |
| Suit 1 → rover | 3.8 / 84.8 / 430.8 | 3.5 / 29.9 / 186.9 |
| Rover → Moonbase | 3.7 / 85.3 / 430.0 | 3.5 / 28.5 / 160.1 |
| Moonbase → orbiter 2 | 21.7 / 86.4 / 217.3 | 19.2 / 35.8 / 130.9 |
| Orbiter 2 → White Sands | 1251.3 / 1295.7 / 1495.5 | 1254.1 / 1294.1 / 1377.9 |
| White Sands → NASA | 31.5 / 112.4 / 332.8 | 31.0 / 49.9 / 131.6 |

### Mixed traffic by CLA

| CLA | BP bytes | Useful share |
| --- | ---: | ---: |
| TCPCLv4 | 43,960,058 | 93.76% |
| UDPCL | 9,967,641 | 88.75% |
| STCP | 8,742,655 | 96.21% |
| MTCP | 3,081,486 | 93.79% |
| SPP | 9,426,626 | 96.20% |
| EPP | 21,743,853 | 94.46% |
| LTP/UDP | 2,590,227 | 93.78% |
| LTP/EPP | 2,775,714 | 93.64% |

Sum directed payload bytes over BP bytes grouped by the transmitting CLA. Reverse custody signals count against the CLA that carried them. Individual JSON edge efficiency instead charges both directions to the forward payload. Different routes, traffic mixes and reverse loads prevent a protocol speed ranking. Framing, lower-layer acknowledgments, LTP control segments and RF overhead are excluded.

### Live playback and bottlenecks

Three fixed-rate VP9 fixtures replay at 3840×2160, 30 fps, nominal 1.6 Mbps each. The controller checks received chunks, reassembles in order and passes delivered bytes to GStreamer. All four 30 s trials produced matching per-camera SHA-256 values and published 900 frames per camera. The 1080p browser panels sample the latest preview, skipping intermediate frames by design. Signed-in Firefox drew 445 / 453 / 452 previews in the reference and 455 / 454 / 461 in the mixed trial. The browser test observed all three advancing during transmission.

| Camera | Reference mean publication lag / largest gap | Mixed mean lag / largest gap | Gaps over 100 ms, reference → mixed |
| --- | ---: | ---: | ---: |
| NASA | 2.255 s / 110 ms | 4.724 s / 309 ms | 1 → 42 |
| ESA | 2.253 s / 111 ms | 4.730 s / 295 ms | 1 → 45 |
| JAXA | 2.253 s / 111 ms | 4.736 s / 268 ms | 1 → 48 |

Fixed sender order let earlier relays repeatedly reserve the shared 5 Mbps station receiver. Serving older head records first reduced the mixed trial's worst publication gap from 11.10 s to 309 ms, maximum reorder backlog from 510 to 7 and drain completion from 50.688 to 38.694 s. More short gaps remained. The combined application load alone averaged 5.50 Mbps during generation. A single 5 Mbps receiving band cannot carry that continuously and lag reached 7.53 s. Increase the common receive capacity or spread traffic across compatible bands for viewing. The earlier reference had no publication gap over 100 ms. Neither trial establishes a hard real-time bound.

### Security and deployment

Host FIPS was enabled and SELinux enforcing. The test applications ran as **unconfined_t** in private network, IPC and PID namespaces. This is neither confined-domain evidence nor a FIPS module certification. Endpoint AES-256-GCM protection, authenticated custody, byte comparisons and SQLite FULL synchronization remained enabled. A barrier commits touched stores in parallel before the next exchange or video publication. The trusted local controller provisions ephemeral keys. The separate Houston profile retains signed post-quantum setup. Agency mode does not exercise that exchange. Campaign stores are temporary.

## Repeat the checks

Use the [staged environment](lunar-scenarios.md#reproduce-without-the-gui). Build the crew mission with the matching C checkout and Rust `b9af18a`. The staging script calls `build_flight.sh` using the GNU Make native build's flags, link recipe and Cargo target. Keep the prepared source trees, QCBOR, SQLite, OpenSSL and cFE build dependencies available until staging completes. Install the 1.7.0 Live Video tool and both user units. The flight service requires Linux user namespaces, iproute2, unshare, GStreamer VP9 and JPEG support and the three camera fixtures.

```bash
systemctl --user is-active lunar-scenarios lunar-video dtn-moc moc-cosmos
python3 -B crew/check_links.py
export T="$(mktemp -d)"
WALL_SCENARIO=1 python3 -B crew/watch_wall.py
WALL_AGENCY=1 python3 -B crew/watch_wall.py
```

For the last command, wait for **Agency ready** and launch the 30 s test from another tab. The Firefox probes require the guest test credentials. The five-node check writes agency-links.json in the working directory. Each CLA passed with seven records and 17 releases. The relay received X-band at a 50 Mbps limit and sent S-band at 5 Mbps despite 500 Mbps Ka-band capability. A separate component test passed with 64 MiB stores and failed closed with a 1 MiB rover limit. The console rejected malformed, cross-origin and overlapping launches. The lunar test selection passed 74 tests in Ubuntu WSL and the targeted selection passed 37 on AlmaLinux.

New work is available under [Apache 2.0](../LICENSE). Existing software and media retain their own licenses.
