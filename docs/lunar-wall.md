# Operator guide for the Houston video wall

[Lab user guide](user-guide.md) · [Agency hop counts and Firefox timing](lunar-firefox.md)

Use **Scenario console** in Live Video or [open the standalone launcher](http://127.0.0.1:46882/) on the VM to configure individual implementations, relay owners and agency recipients. For [custom runs](lunar-scenarios.md), choose **Agency video** and follow the [three-agency instructions](lunar-flight.md). The Houston wall below keeps its separate flight profile. See the [single-relay recovery results](lunar-recovery.md).

## Start the simulation

1. In Firefox **inside the AlmaLinux VM**, open [COSMOS](http://127.0.0.1:2900/), sign in and choose **Live Video**. The [direct viewer](http://127.0.0.1:2900/tools/staticlivevideo/index.html) opens the same panel. A hard refresh with Ctrl+Shift+R replaces a cached page. **Lunar Live** is the older single-camera tool.
2. Choose **Orbital relays** (1–6), **Routing** and **Route selector** (C or Rust). The defaults are three relays, **Parallel + direct to Earth** and C. Press **Start simulation** once. Expect **Acquiring feeds…** followed by **3 / 3 LIVE**. Allow time for node startup, key establishment, propagation and the playback buffer. No terminal, manual playback or file transfer is required. Matching viewers join the same pass. If another viewer already has a different configuration, the controls show that profile. Press Start again to join it. Disconnect before changing settings. A new configuration can start once all viewers have left.
3. Watch all three feeds side by side. Select a panel to enlarge it, then select it again to restore equal sizes. Each canvas is 1920×1080. The layout scales them to the available window. Time on the pictures comes from the source frame clock. A one-second gap in browser draws changes the affected panel to **SIGNAL PAUSED**.
4. Expand **Compressed bundle reports** under the tracker. Choose a node under **Inspect** to restrict the list to its inbound and outbound observations. Click **CBOR** to save that link’s reception record, which may cover several suits. The list retains up to 100 received records in memory for the current pass. Rows can roll out while the pass continues.
5. Press **Disconnect** to leave. The last pictures remain labeled offline. Other viewers continue. After the last viewer leaves for two seconds, the service requests close. In the installed continuous profile the cameras run for at least 28 seconds, even on an early disconnect. Traffic and custody then drain, which can take several more contacts with a single spacecraft. To see a fresh start, let the previous session finish. Staying connected renews the simulation automatically.

## Read the tracker

The map shows 10 fixed nodes and the selected spacecraft. See [routing options and measured throughput](lunar-multipath.md). Dots identify the three C suit sources (1, 12, 13), Rust rover (2), C Moonbase (3), C orbital relays (4–6, 14–16 as selected), HDTN White Sands (7), µD3TN Germany (8), C Spain (9), Rust Canberra (10) and C Houston (11). A ring indicates recent traffic. Hover for the implementation and available queue or site information.

* **Blue** marks reserved relay links. **Dashed teal** shows the direct Moonbase link. **Connected** and **Released** identify handovers. The path row shows Moonbase BP rates including setup. Houston ingress measures unique video arriving at the destination, with a separate pass average. The display clears the link on disconnect or stale telemetry.
* **Green** marks video and setup bundles. **Amber** marks native reverse custody signals. **Pink** marks compressed reception reports. **Yellow** marks telemetry. Native workers send both on a lower-priority channel over the simulated links. Motion indicates direction. Lines between relay and ground follow only the current contact. Late arrivals can still show up in the reports.
* **Continuous orbit** interpolates the simulated motion. **Sampled position** shows the last measured positions. Both use the same clock as the switch. At the installed 3,600× rate a full orbit relative to Moonbase takes 14.93 seconds. Dimmed relays are below the Moonbase elevation mask. Surface positions are schematic.
* To see a blackout, choose **1** and **One relay at a time**, then start. Watch for **No line of sight** and hover over Moonbase for the pending count. The queue grows until the next pass. Playback can pause during a real outage. With **Parallel + direct to Earth**, the teal route remains available from this near-side base even when every relay sets. Three evenly spaced spacecraft already provide overlapping coverage. See [visibility and playback tests](lunar-visibility.md).
* **Houston · low priority** distinguishes delivered bundles from all generated ones. The totals include items held for the next contact. Open **Node telemetry at Houston** for the most recent received CPU time, RSS, thread count and pending-record sample for each remote node. Age is relative to pass time. Look for older samples when an orbiter is waiting for Earth contact.
* **Compressed bundle reports** defaults to records delivered to Houston. **Observed at each hop** includes the local observations before forwarding. The sender of a report is the observing node and the source column identifies the original video source. The browser retains the latest 100 records per view. Clicking CBOR saves the administrative record body including its type. Gaps in the sequence can reflect other links or reporting windows.

The report uses the lab’s CBOR type 14 structure with reception event 0 and source identification. See the [compressed reporting draft, section 5](https://www.ietf.org/archive/id/draft-flentge-dtn-compressed-status-reporting-00.html#section-5) and the [archive profile](report-archive.md). The simulator uses zero-time BP creation sequences as its local numbering source. The [protected TCPCL traffic comparison](lunar-secure.md) explains how workers turn the observations into report bundles and measures their impact on the shared links. This display is a sampled view. The native custody and endpoint checks remain the authority for video delivery.

## Telemetry performance

See the [13-node telemetry investigation](lunar-telemetry.md) for measured latency, CPU and video continuity under browser load. The service defaults to four concurrent independent auxiliary exchanges and a Linux nice increment of two. The completed pass record includes server preview intervals and scheduler delay.

## Runtime and reproduction

Live Video 1.7.0 uses the [shared 4K30 profile](lunar13-triple.md) on AlmaLinux 10.3. Pre-encoded VP9 scenes from cropped, upscaled source clips loop at 3840×2160, 30 fps. The three independent sources use separate signed key setups, endpoint encryption and persistent custody. The rover uses FIFO admission. Per-suit targets are 2.4 and 1.6 Mbps. Houston decodes UHD, publishes JPEG previews at 1080p and keeps the most recent picture per camera. The installed profile sends up to 18 previews per second per panel. Browser paint cadence depends on available CPU. The shared guest has four vCPUs.

Follow the [installation instructions](live-video.md#operation-and-reproduction) on a matching fresh host. Use the Rust release module from `b9af18a` with the lab and independent-source patches plus the C multipath patch on this repository’s exported source and `software,pq,tcpcl,handoff-batching`. Keep the original three IVF inputs and add all six camera-specific shared fixtures. The installed service reads its settings from `~/.config/systemd/user/lunar-video.service`. The VM keeps the earlier runtime and its unit backup in `~/dtn-moc/live-video13-pre-uhd`. The previous 1.0.0 gem is in `~/dtn-moc/live-video/tool`. Restore matching client and service versions together during maintenance.

The local server binds to 127.0.0.1 port 46881. It accepts the COSMOS loopback origins at port 2900 on `/wall`, limits viewers to four and transmits length-prefixed records. Zero length is a heartbeat. Tag 0 is a JSON snapshot with base64 CBOR reports. Tags 1–3 carry camera number, frame number, pass ID and JPEG bytes. The old `/channel` route is disabled so a stale page cannot silently start a run. Use only on a trusted local guest with simulated footage. The origin check alone provides no user authentication.

For troubleshooting or verification, run these commands as guest from the integration checkout. The browser test uses a private Firefox profile and the existing guest COSMOS credential file. It starts a real simulation. Set `WALL_CHECK_SECONDS=207` on an idle service to exercise renewal. Keep temporary screenshots private. Inspect the latest completed run only after drain.

```bash
systemctl --user is-active lunar-video moc-cosmos dtn-moc
(cd demo/lunar && python3 -B -m unittest crew.test_tracker)
export T="$(mktemp -d)"
python3 -B demo/lunar/crew/watch_wall.py
ls -l "$XDG_RUNTIME_DIR/lunar-crew/last.json"
```

The tracker tests need `cbor2` in the Python environment. The final record includes source counts, decoder dimensions, publication totals, checksums, storage checks, last network snapshot and per-node resource usage. The mission’s `cosmos` flag refers to the optional telemetry takeover probe, which stays off during video viewing. Browser evidence is collected independently. New code and documentation are under [Apache 2.0](../LICENSE). Existing dependencies and footage retain their own terms.

## Local media transport

The first browser renewal test on the original local UDP path switched to the next network and then failed the Rust RTP sequence check. The receiver reported a discontinuity without identifying which datagram disappeared. The shared four-vCPU guest was heavily loaded. UDP allowed the producer to continue while the reader was delayed, with a 212,992-byte default receive buffer. The available evidence cannot isolate a particular kernel drop or scheduling event.

The user unit now selects `LUNAR_LOCAL_RTP=1`. Each simulated camera sends its packetized RTP through a dedicated bounded Unix datagram pair to the Rust input adapter. A full local queue applies backpressure. A five-second blocked source send fails the pass. Houston uses another private pair from the C output adapter to each decoder. There is no change to BP routing, over-network adapters, session keys, sequence validation or custody timers. UDP remains available with the option unset. Rebuild **both** adapters when upgrading. A 384-packet regression crosses the 16-bit wrap with deliberately small socket buffers and a paused output reader. Wrong-suit and gapped input checks still fail closed.

## Updating an existing installation

On this guest the new Gem replaces the existing Live Video tool in the DEFAULT scope. The runtime directory and unit have to match that Gem. For another matching installation, first build the independent native modules and generate both sets of fixtures as described above. Run these commands from the repository root with `T` set to the prepared build. Use a fresh staging directory. Close all viewers and wait for previous passes to retire before replacing the service. A service interruption can leave temporary keys and clear video in the abandoned pass directory.

```bash
set -euo pipefail
umask 077
M="$HOME/dtn-moc"
G="${MOC_STORE:-/var/tmp/dtn-moc-guest-28}"
export PATH="$M/bin:$PATH" DOCKER_HOST="unix://$XDG_RUNTIME_DIR/moc-podman.sock"
export OPENC3_USER_ID=0 OPENC3_GROUP_ID=0
next="$M/live-video13-next"
old="$M/live-video13-before-routing"
test ! -e "$old"
unit="$HOME/.config/systemd/user/lunar-video.service"
test ! -e "$old"
for i in 1 2 3; do
    for b in 1600 2400; do test -s "demo/lunar/cameras/$i-$b.ivf"; done
done
bash demo/lunar/crew/stage.sh "$next"
tool="$next/tool"
mkdir -p "$tool/tools/staticlivevideo"
cp demo/lunar/crew/{plugin.txt,openc3-cosmos-livevideo.gemspec} "$tool/"
cp demo/lunar/crew/index.html "$tool/tools/staticlivevideo/"
podman --root "$G/storage" --runroot "$XDG_RUNTIME_DIR/moc-run" run --rm --user 0:0 \
    -v "$tool:/project:Z" -w /project --entrypoint gem docker.io/openc3inc/openc3-operator:7.7.0 \
    build openc3-cosmos-livevideo.gemspec
for action in validate load; do
    (cd "$M/cosmos" && docker-compose --env-file .env --env-file .env.local -p dtnmoc \
        -f compose.yaml -f compose.override.yaml run --rm -T --no-deps \
        -v "$tool:/openc3/local:z" -w /openc3/local openc3-cosmos-cmd-tlm-api \
        ruby /openc3/bin/openc3cli "$action" /openc3/local/openc3-cosmos-livevideo-1.7.0.gem DEFAULT </dev/null)
done
curl -fsS http://127.0.0.1:2900/tools/staticlivevideo/index.html | cmp - demo/lunar/crew/index.html
test -z "$(ss -Htn state established '( sport = :46881 )')"
systemctl --user stop lunar-video
cp "$unit" "$M/live-video13/lunar-video.service.bak"
mv "$M/live-video13" "$old"
mv "$next" "$M/live-video13"
install -m 600 demo/lunar/crew/lunar-video.service "$unit"
systemctl --user daemon-reload
systemctl --user start lunar-video
systemctl --user is-active lunar-video dtn-moc moc-cosmos
```

## Earlier 1.1.0 verification on AlmaLinux 10.3

The [deployment measurements](lunar-wall.json) include the signed-in, 210-second Firefox test, both completed networks, installed file hashes, per-link latency, BP efficiency, CPU and memory samples summarized as minimum, mean and maximum. The VM ran with FIPS mode on and SELinux enforcing. All three services stayed enabled for the test. The new plugin validated and replaced 1.0.0 in the DEFAULT scope. The served page matched the staged HTML. Tests with missing and incorrect origins and the obsolete route received HTTP 403.

Firefox first showed pictures on all three panels at the 6.06 s observation. The next 182 observations, from 7.31 s through 210.06 s, all showed **3 / 3 LIVE**. Sampling at approximately one-second intervals cannot exclude shorter stalls. The browser saw all three orbiters, all four stations and eight distinct relay and station pairs. The test enlarged suit 2, checked advancement on all panels, restored the three-panel view, opened the report list, checked CBOR links, filtered on rover traffic and disconnected. The pass ID changed between observations at 180.59 and 181.81 s. A new network starts before the previous one finishes, so the earlier camera loops can close before 5,400 pictures each.

| Measurement | Initial network | Automatically renewed network |
|---|---:|---:|
| Full UHD frames decoded and published as previews, cameras 1 / 2 / 3 | 5,319 / 5,320 / 5,320 | 1,023 / 1,023 / 1,029 |
| Browser draws per second, cameras 1 / 2 / 3 | 15.91 / 15.93 / 15.85 | 14.23 / 13.63 / 14.23 |
| Local compressed reception records | 2,521 | 499 |
| Accepted orbital records / repeats | 17,431 / 0 | 3,425 / 0 |
| Unique goodput, Mbps | 5.382 | 5.143 |
| Delivery / custody drain after release, s | 182.24 / 183.89 | 37.44 / 37.74 |
| Mean node CPU, percent of one core | 50.57 | 46.96 |
| Peak node RSS, MiB | 352.22 | 333.24 |
| Guest one-minute load at end | 19.68 | 18.36 |

All 19,034 submitted frames passed the live channel's frame count, source identity and byte checks. Both runs used distinct keys, passed SQLite checks and ended with zero pending records. Server totals count every publication. Firefox displays the most recent available preview and skips intermediate images when busy. The observed browser rate uses the change in canvas draw counters over the corresponding first and last samples. Node CPU excludes Firefox, the media processes and simulator. This was a shared four-vCPU development VM under heavy load. These results do not establish 30 browser paints per second.

The final regression suite passed 43 offline checks in Ubuntu and seven media adapter tests on each of Ubuntu and AlmaLinux. A 20-second staged pass also completed before the service switch. The latest browser run used the bounded local adapters throughout.
