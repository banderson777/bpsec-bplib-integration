# Lunar scenario console

[Lab user guide](user-guide.md) · [Agency hop counts and Firefox timing](lunar-firefox.md)

SPDX-License-Identifier: Apache-2.0

## Run a mission

Open [Scenario console](http://127.0.0.1:46882/) **inside AlmaLinux**. You can also open it in a separate tab from **Live Video → Scenario console** in version 1.7.0 of the COSMOS Live Video plugin. The local web service, JSON format and command line work without a running COSMOS server. The address always means the browser's computer.

1. Choose 0–3 suits, 1–6 orbiters, any 1–4 ground stations and any subset of NASA, ESA and JAXA MOCs. Rover and Moonbase remain enabled. **Reset to C** restores the original 13-node layout and ten-second duration.
2. Pick a worker for each node. **C** is the default everywhere. Select the owner of each non-MOC node independently. Ownership is an operator label, not access control or an instruction to route traffic.
3. For each node select one or more telemetry recipients. MOCs can record their own telemetry locally or exchange it with other centers. All surface nodes can send science. Each suit can send video to any combination of active MOCs. Deselect all science or video recipients to turn that source off. The default generates science and telemetry with video off.
4. Choose **One relay at a time**, **Parallel relays** or **Parallel + direct**. Select **Launch scenario**. Watch the live PID, worker type, CPU, RSS, held custody and sampled peak for each node. Open delivery counts for each source, recipient and traffic class. Allow time for initial router startup, loss of contact, one-way propagation and return signals after the source stops.
5. **Save JSON** exports the editor settings. **Save evidence** downloads the last completed result including the configuration actually run. Import the configuration file to reproduce it. An edit affects the next launch. The service allows one campaign at a time. Use separate runs for performance measurements on a shared VM.

Choose **NASA · ESA · JAXA** to load [the six-orbiter example](lunar-agencies.json). With **cFS flight** selected, open **Agency video** in COSMOS or the [standalone viewer](http://127.0.0.1:46882/video) before launch. Orbiter 1 belongs to JAXA, 2–3 to ESA and 4–6 to NASA. Three independent suit feeds go to NASA, ESA and JAXA respectively. Every node sends telemetry to all three centers and all five surface nodes send science to ESA and JAXA. Switch workers to compare the same layout with a different implementation mix.

**Playback target (ms)** sets the source-to-preview delay in flight mode. Leave it blank for automatic selection. Three feeds on the mixed profile use 2,500 ms. The reference uses 2,250 ms. The optional JSON field `playout_ms` accepts an integer from 1,500 to 5,500. See [the 5 Mbps playback experiment](lunar-playback.md) for timing, resource costs and CPU placement.

## Configure links and storage

Click a node's button under **Links & storage**. Choose transmit and receive CLAs separately. Each direction uses the first sender choice accepted at the receiver. The editor lists TCPCLv4, UDPCL, STCP, MTCP, SPP, EPP, LTP/UDP and LTP/EPP in preference order. Use a single outgoing choice to force a CLA. Check the reverse direction for custody. The scheduler excludes incompatible paths. No compatible return path means the contact is unusable.

Independently enable WiFi, S-band, X-band, Ka-band, Optical/Laser and Fiber for transmission and reception. Enter decimal Mbps per enabled direction (0.001 through 1,000,000). Each band has one transmit and one receive budget per node shared across peers. Independent bands can operate concurrently. Each record reserves the common band that can finish first at the lower endpoint limit. The budgets model full duplex and charge BP bytes. They do not configure real radios, model interference or predict physical line rate. **Save evidence** includes the actual selected band, CLA, ceiling, busy time and bytes per direction.

For example, a relay can receive X-band at 50 and transmit Ka-band at 500 and S-band at 10. A station receiving only S-band at 5 limits that leg to 5 Mbps. To return custody the station also needs a compatible transmitter such as X-band. This is the optional `radio` field of a node with those relay capabilities.

```json
{
  "send": ["TCPCLv4", "UDPCL"],
  "receive": ["UDPCL", "TCPCLv4"],
  "tx": {"Ka-band": 500, "S-band": 10},
  "rx": {"X-band": 50},
  "storage_mib": 64
}
```

Storage is an integer from 1 to 1,048,576 MiB. The limit applies to SQLite database pages, including indexes, receipts and released records retained for audit. Space is allocated as needed. Allow extra capacity for WAL, temporary files, application images and video. Exhaustion fails the run. Omitting `radio` selects TCPCLv4, S-band at 20 Mbps each way and 256 MiB. Import [the mixed example](lunar-interfaces.json) for a complete configuration.

## What actually runs

**cFS flight** starts one cFE process per configured node with a C or Rust BPNode application and mission contact driver. **Components** uses the standalone binaries below. External transit implementations run alongside their C companion. Read the [18-node measurements and flight build details](lunar-flight.md) for limitations and verification.

| Choice | Roles | Executed data path |
| --- | --- | --- |
| C | All | One native `scenario_c` process with BPLib TCPCL and C record encoding |
| Rust | All | One native `scenario_rust` process linked to Rust BPNode TCPCL and record encoding |
| HDTN + C | Rover, base, orbiters and stations | HDTN one-process BPv7 forwarding over UDP |
| ION + C | Same transit roles | ION BPv7 forwarding over UDP |
| µD3TN + C | Same transit roles | µD3TN BPv7 forwarding over MTCP |

Both runtimes share C BPSec, custody, SQLite and additional CLA adapters. Third-party transit choices add an isolated real router to the C worker. A private namespace separates its network, processes and IPC. The worker exports a sealed, peer-pinned offer. The router forwards it inside an outer BPv7 bundle. The bridge verifies the returned primary block, payload and digest. The sender requires the actual returned bytes to match its durable offer before sending them over the selected CLA. The C companion originates telemetry and handles custody. Neither endpoint security nor custody is attributed to the external router. The reported PID, CPU and RSS are for the native worker only. A missing router, changed payload or unused selected router fails the run. There is no fallback to a different implementation.

The [Houston profile](lunar-wall.md) retains its own signed post-quantum setup, adaptive playback and map. Agency video follows the selected suit and MOC subscriptions in flight mode.

## Model and verification

* One process per enabled node, individual SQLite stores with FULL synchronization, 2,048 outstanding slots per worker and a 2,000-slot transit admission threshold. Stores live for the campaign. A completed run requires matching generation, receipts, verified delivery bytes and authenticated custody release counts, no pending offers and successful SQLite quick checks. Self telemetry is sealed and verified locally without a network hop. This launcher does not recover an entire simulation across a host reboot.
* Each source makes a separate AES-256-GCM BCB-protected copy for each subscribed destination. The primary block including its destination is authenticated. Scenario sessions use ephemeral keys shared by endpoint pairs and separate pairwise custody keys. The controller provisions keys and checks the plaintext at the endpoints. This is a trusted local simulation. It does not model mutually distrustful agencies.
* Telemetry samples elapsed milliseconds, process CPU milliseconds, RSS bytes, threads and held records once per source second. Science contains an instrument ID, sample number and a 1 KiB test ramp. The video source replays the staged 1.6 Mbps VP9 clips at 30 frames per source second with bounded chunks. Latency starts at record generation and ends at verified receipt. It includes waiting for contact. Local self-delivery counts as zero. Hop totals count serialized BP records and signals, excluding extra router envelopes, link framing and operating system overhead.
* The contact clock uses 3,600× geometry and wall-clock propagation, per-interface serialization, a 10° station mask and a modeled 30 ms ground-to-MOC or inter-MOC leg. A single selected station can be below the horizon. The contact scheduler selects from the configured subset, retains records while unavailable and allows initiated transactions to finish. Individual campaigns generate 1–60 seconds of traffic with a 120-second drain allowance. Oversubscribed fan-out can exhaust the bounded stores or the drain deadline. A failed campaign is not a successful performance sample.

## Reproduce without the GUI

From the staged lunar directory on the guest, use the same environment as the unit. The runner does not read COSMOS credentials.

```bash
cd "$HOME/dtn-moc/live-video13"
while read -r line; do export "${line//%h/$HOME}"; done < <(
    sed -n 's/^Environment=//p' crew/lunar-scenarios.service | tr ' ' '\n')
python3 -B crew/scenario.py >mission.json
python3 -B crew/scenario.py mission.json >run.jsonl
tail -1 run.jsonl
curl -fsS http://127.0.0.1:46882/agencies | python3 -c 'import json,sys; print(json.dumps(dict(json.load(sys.stdin),seconds=30)))' >flight.json
curl -fsS -H 'Origin: http://127.0.0.1:46882' -H 'Content-Type: application/json' --data-binary @flight.json http://127.0.0.1:46882/flight
systemctl --user status lunar-scenarios
journalctl --user -u lunar-scenarios -n 40
```

Use a fresh runner process per configuration. JSON uses integer node IDs encoded as strings. Suit order is 1, 12, 13. Relay order is 4, 5, 6, 14, 15, 16. Rover and Moonbase are 2 and 3. Stations are 7–10 and MOCs 11, 17, 18. Use `single`, `multi` or `hybrid` for routing. The loopback service accepts GET `/default`, `/agencies` and `/status`. POST `/validate`, `/flight` (cFS) and `/launch` (components) require a JSON body, the exact local Host and matching Origin. The loopback interface assumes trusted local users. Do not publish it as a remote control endpoint.

For a new installation follow the [lunar staging instructions](lunar-wall.md). The build adds both workers through `crew/build_aux.sh`. The unit file records this testbed's runtime and dependency paths. Adjust those paths for another host. External choices require the selected binaries, their libraries, Linux user namespaces, `unshare`, `ip` and the comparison drivers. The console can run directly with `python3 -B crew/scenario_server.py` from a staged tree. Run `WALL_SCENARIO=1 python3 -B crew/watch_wall.py` on an idle service for a real Firefox launch test.

## Earlier AlmaLinux component launch checks


[Launch evidence](lunar-scenarios.json) records configurations, worker counters, per-hop BP bytes and minimum, mean and maximum generation-to-MOC latency. Counts include each subscriber's copy and local MOC receipts. These brief checks exercise configuration and real forwarding. They are not throughput rankings.

| Test | Processes for configured nodes | Delivered / generated | Custody releases |
| --- | ---: | ---: | ---: |
| Default C | 13 | 180 / 180 | 490 |
| C and Rust, six orbiters, all three agencies | 18 | 499 / 499 | 1,900 |
| No suits, one station, one relay, NASA | 5 | 14 / 14 | 30 |
| Firefox launch, no suits, ESA only | 8 | 8 / 8 | 11 |
| ION rover, HDTN White Sands, µD3TN Germany | 13 | 36 / 36 | 98 |

The mixed case sent 90 frames per suit. The selected external routers forwarded 16, 28 and 2 protected offers respectively. All stores passed integrity checks and drained. Invalid input returned 400, cross-origin launch 403 and parallel launch 409. These checks cover representative selections. The VM has four vCPUs, and launching many additional routers can exhaust the service limits. The current flight unit allows 1,024 tasks and 2 GiB.

New work is available under [Apache 2.0](../LICENSE). Third-party software and media retain their own licenses.
