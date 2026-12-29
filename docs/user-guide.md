# DTN lab user guide

Use this lab to send data through a network that may lose contact, store it at intermediate nodes, and check that the destination receives the original data. The lunar demo adds moving contacts, simulated science and telemetry, and three helmet cameras. All participants run on the lab computer. Use test data only.

## Pick your starting point

| I want to… | Start here |
| --- | --- |
| Watch or run the installed lunar mission | Follow the next five steps inside the AlmaLinux VM |
| Try a simple file transfer on a new computer | [Ubuntu or Windows with WSL setup](quickstart.md) and [five-node quick start](../README.md#quick-start--run-a-five-node-transfer) |
| Build or update the lunar lab | [Installation checklist](#installation-checklist) |
| See BPNode telemetry and issue commands | [OpenC3 COSMOS mission operations](cosmos-moc.md) |
| Explore the software or verify a standard | [Code guide](code-guide.md), [security and custody profiles](standards-profiles.md), [LunaNet coverage](lunanet-v5.md) |

## Run the 18-node mission

1. On the VM open [COSMOS](http://127.0.0.1:2900/), sign in and choose **Live Video → Agency video**. You can also open the [viewer](http://127.0.0.1:46882/video) directly. These addresses point to the computer running the browser.
2. Click **Configure & launch** to open the [scenario console](http://127.0.0.1:46882/) in a separate tab.
3. Choose **Import JSON**. From `~/dtn-moc/Scenarios/` select `Mixed-links-4K30.json` for the 5 Mbps experiment, or `Agency-4K30.json` for the 20 Mbps reference. If those guest files are missing, download [mixed links](lunar-interfaces.json) or [reference](lunar-agencies.json). The **NASA · ESA · JAXA** button also loads the reference.
4. Choose **cFS flight**. Set **Source duration (s)** to **30**. The repository presets start at 3 seconds. Leave **Playback target (ms)** blank. Click **Launch scenario** once and return to the viewer. The three cameras should start together after application startup and about 2.5 seconds of buffering on the mixed profile.
5. Allow custody replies to finish after the sources stop. Look for **complete**, all records received, and zero outstanding custody in the console. Use **Save evidence** before starting another run. Use **Save JSON** to keep the editable configuration. The two files serve different purposes.

The preset uses three suits, one rover, Moonbase, six orbiters, four ground stations and three mission operations centers (MOCs). Each camera goes to one MOC. Every node sends telemetry to all three. Surface nodes send science to ESA and JAXA. A MOC can record its own telemetry locally.

**Houston video** switches back to the separate adaptive mission with an animated contact map. Its start and disconnect controls affect that viewer. A console flight runs for the configured duration even if you close the agency viewer. For comparable timing, disconnect Houston before starting an agency flight and avoid other heavy work on the VM.

## What is moving?

A bundle is a message that can wait at a node until a usable link opens. A convergence layer adapter (CLA) carries it across one link. Custody means that a node retains a stored copy until the next holder accepts responsibility and returns a valid acknowledgment.

* **Agency video** shows the latest delivered video bundle's route per feed. Expand **Confirmed transfers by hop** for actual accepted data and custody totals. Each row has a direction. A video frame may take several bundles and those bundles may take different routes. Counts update in batches. A route stays visible until another delivery replaces it.
* **Houston video** shows an animated overview. Moving lines summarize sampled activity. They do not trace individual bundles in real time. Some late replies appear in the reports after the contact has disappeared from the map. See the [map legend and controls](lunar-wall.md).
* **The network** uses real processes, local sockets, protected payloads and per-node SQLite storage. The lab schedules contacts, propagation and bandwidth in software. A simulation second advances orbital geometry by an hour. Transfer clocks and propagation use wall time. Camera clips loop. The three 4K30 inputs are decoded into 1080p previews. The browser samples those previews and can skip intermediate pictures.
* **Security** depends on the profile. The agency controller provisions temporary keys for endpoints and custody peers. Houston has a separate signed post-quantum setup. Do not expose these loopback services to a public network or use production secrets.

In the agency console, **Actual links and negotiated limits** describes scheduled traffic. Use the viewer's receipt table to see what reached each next node. A successful 30-second mixed run ends with 5,894 deliveries, including 90 local telemetry receipts, and 900 frames per feed. Changing the settings changes the totals.

## Design your own mission

| Setting | How to choose |
| --- | --- |
| Runtime | Use **cFS flight** for live video. **Components** runs lighter standalone checks. |
| Topology | Choose 0–3 suits, 1–6 orbiters, 1–4 stations and 1–3 MOCs. Rover and Moonbase stay enabled. |
| Worker | Choose C or Rust per node. **Reset to C** restores the starter layout with video off. HDTN, ION and µD3TN are transit choices with a C companion for protected custody. |
| Owner and recipients | Ownership labels do not route traffic. Choose telemetry destinations on each node, science destinations on surface nodes and video destinations on suits. Multiple destinations consume extra bandwidth. |
| Routing | Choose one relay, parallel relays, or parallel relays with direct Earth delivery. A selected path still needs visibility and compatible links. |
| Links & storage | Click the node's button. Select send and receive CLAs separately. Enable each transmit and receive band and enter its Mbps limit. Set a whole-number database quota in MiB. |
| Timing | Generate 1–60 seconds of traffic. Leave playback on Auto first. An explicit 1,500–5,500 ms target changes preview latency only. |

For example, a relay can receive X-band at 50 Mbps while sending Ka-band at 500 Mbps and S-band at 10 Mbps. A station accepting only S-band at 5 Mbps limits that leg to 5 Mbps. Give the station a return transmitter compatible with the relay, such as X-band, for custody. Each station shares its own receiving budget among all sources on that band. Several visible stations can receive concurrently.

See [scenario settings and JSON fields](lunar-scenarios.md) for the eight CLAs, six bands, limits and command-line operation. The [experiment report](lunar-firefox.md) explains the seven performance and security measurements.

## Other lab tasks

- **Run a simpler Houston pass.** In Live Video select the number of orbiters, routing and C or Rust route selector. Click **Start simulation**. Expand **Compressed bundle reports** to inspect activity. Disconnect when done.
- **Inspect a BPNode.** In COSMOS select scope `DEFAULT`, target `MOC`. In Command Sender send `BPNODE_CMD_SEND_STORAGE_HK`. In Packet Viewer select `BPNODE_STORAGE_HK` and check that `CCSDS_SEQUENCE` advances. This operates the separate MOC test target. It does not command every simulated agency node.
- **Run a regression or interoperability test.** Start with the [five-node lab](../README.md#quick-start--run-a-five-node-transfer). For focused tests use [LTP](ltp-interop.md), [EPP](epp-interop.md), [SPP with ION](spp.md), [native SPP with COSMOS](spp-flight.md) or [post-quantum transfers](alma10-pq.md).

## Installation checklist

**Already installed?** Open a terminal as the guest service owner and check the services before rebuilding anything.

```bash
systemctl --user is-active moc-podman moc-cosmos dtn-moc lunar-video lunar-scenarios
curl -fsS http://127.0.0.1:46882/status | python3 -c 'import json,sys; print(json.load(sys.stdin)["state"])'
```

Expect five `active` lines and a scenario state such as `idle` or `complete`. The standalone console and viewer need only the staged runtime and `lunar-scenarios` at run time. COSMOS and Houston add the other services.

**New installation.** The lunar scripts are specific to a prepared Linux lab. The ordinary Ubuntu quick start does not install COSMOS or the media. Use an idle AlmaLinux 10.3 x86-64 guest, a non-root account, Linux user namespaces, systemd user services, rootless Podman, Python with GObject, GStreamer with VP9 and JPEG support, Firefox, SQLite, OpenSSL, C and Rust build tools. The measurements used four vCPUs. Follow these steps in order from the integration checkout.

1. [Provision COSMOS and the MOC](cosmos-moc.md#reproduce-on-a-fresh-x86-64-lab-account) and verify storage housekeeping. Keep the generated operator credential private.
2. [Prepare the lunar dependencies](lunar11.md), including the HDTN build and µD3TN. [Stage the initial camera runtime](lunar-live.md#reproduce). Check `~/dtn-moc/lunar-live/pass.sh --verify`.
3. Use a **fresh disposable build directory** with exported C and Rust sources and µD3TN. Follow the [crew build](lunar13.md) and [current flight prerequisites](lunar-flight.md#repeat-the-checks). Keep `T` exported for `bash demo/lunar/run.sh --crew` and the installer. The wrapper applies patches to disposable copies. Keep the original repository intact.
4. [Generate the camera fixtures](live-video.md#operation-and-reproduction) using FFmpeg and libvpx. Check for all three original IVF files and six 4K30 renditions under `demo/lunar/cameras/`. Review the paths in [the console unit](../demo/lunar/crew/lunar-scenarios.service) and [Houston unit](../demo/lunar/crew/lunar-video.service) for this host.
5. On a matching fresh guest run `bash demo/lunar/crew/install.sh` once. This stages `~/dtn-moc/live-video13`, installs the Live Video tool and enables the two lunar services. Use the checks above and try the 3-second preset first. The installer refuses an existing installation.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Missing Agency video button | Open **Live Video**, not the older Lunar Live tool. Refresh with Ctrl+Shift+R. Check for plugin 1.7.0. |
| Viewer says waiting | Open the console, choose flight mode, enable video recipients and launch. Opening the viewer alone starts no agency run. |
| No route or no delivery | Check the selected CLAs and bands in both directions. Allow time for contact and custody drain. |
| Low preview rate | Disconnect the other simulation, keep the viewing tab visible and check host CPU load. Compare server frame intervals with panel update intervals. |
| Store full | Increase that node's quota or shorten the run. SQLite retains records for verification. Leave disk space for journals, media and temporary flight trees. |
| Launch refused or service offline | Check the current run and service status. One console mission runs at a time. Save the evidence before restarting an idle service. |

```bash
systemctl --user status lunar-scenarios lunar-video --no-pager
journalctl --user -u lunar-scenarios -n 40 --no-pager
df -h /var/tmp
```

The user journal may be unavailable on some hosts. Service status and the console error remain useful. For detailed maintenance, see the [Houston runbook](lunar-wall.md) and [agency flight build](lunar-flight.md).

Original project work is available under [Apache 2.0](../LICENSE). Third-party components and media retain their own licenses.
