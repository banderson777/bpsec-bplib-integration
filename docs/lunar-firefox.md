# COSMOS Firefox playback and bundle routes

[User guide](user-guide.md) · [Trial evidence](lunar-firefox.json) · [Previous investigation](lunar-playback.md)

**The matched baseline reproduced a 208 ms ESA panel pause and a 242 ms NASA pause. The two deployed runs peaked at 114 and 169 ms across all three feeds.** Intervals over 100 ms fell from 27 to 3 and 8 per run. This reduced visible jitter at the cost of about 135 ms of additional request-to-display latency and a slightly lower preview rate, about 16 updates per second instead of 17. Each MOC still received and decoded all 900 original 4K30 frames. Both deployed trials reached frame 900 on all three 1080p panels while preserving the 5 Mbps limit at each receiving station.

## What really travels between nodes?

The agency mission runs nine C and nine Rust cFE applications using the [mission contact driver](lunar-flight.md). A transfer uses a stored offer from the upstream node, a scheduled local socket exchange through the selected CLA, receiver validation, and a separately authenticated return signal. The controller models visibility, transmission time, bandwidth, propagation and routing. The per-hop records are real implementation exchanges on one VM. They do not establish performance on physical space links. Each ground station has its own shared S-band receive calendar. Independent stations can receive concurrently.

**Agency video** now lists the last delivered video bundle route for each camera. Expand **Confirmed transfers by hop** for totals in each direction. The display reads periodic committed snapshots. Until the next delivery a route can show an earlier contact. A video frame split into several bundles can use several routes. The separate **Houston** animation groups recent activity into moving lines. A dot is not a unique tracked bundle.

The monitor checked all three canvases and read back these totals from the expanded table in both final trials.

| Traffic | Delivered records | Accepted hops |
| --- | ---: | ---: |
| Video | 3,974 | 18,547 |
| Science | 300 | 1,218 |
| Telemetry | 1,620 | 3,450 |
| All data | 5,894 | 23,215 |
| Reverse custody | — | 23,215 |

The 90 local telemetry receipts use no link. The audit reconstructed the other 5,804 records' paths from per-identity handoffs and verified endpoint counts and reverse totals per edge. The deployed runs had 606 and 599 distinct combinations of path and traffic class. In the first, the last NASA video bundle went from suit 1 through the rover, Moonbase, orbiter 2 and Canberra. In the repeat, its ground station was White Sands. The JSON stores path counts, not media, keys or individual message bodies.

## Why Firefox paused

The prior loop waited for a new HTTP request, JPEG decode and canvas copy before scheduling its next update. The ESA pause included 144 ms fetching a preview. During the same disturbance NASA waited about 145 ms just to start another fetch and JAXA spent 104 ms decoding. Server publication maxima for those feeds were 59, 70 and 57 ms respectively. This locates the matched stalls downstream of publication. It does not identify a particular browser garbage collection or OS scheduling event.

The deployed viewer keeps a local HTTP connection open for frame requests and uses one outstanding fetch per panel. Each panel predecodes at most three images, starts after a 140 ms initial fill and independently draws fresh images on an opaque canvas. It closes consumed bitmaps, skips superseded previews and drains the queue at the end. It keeps the existing 2.5 s server target and original source files. Trials with offscreen workers and direct image replacement produced more long intervals. Their code is excluded from the release.

Firefox 153.9.0esr ran signed in to COSMOS in a private headless profile on the four-vCPU AlmaLinux 10.3 VM. The monitor sampled draw counter changes with the same browser clock as the earlier tests and also captured per-request timing. The measurements track browser submissions, not monitor scanout. The Houston viewer was disconnected. The guest's initial one-minute load still reflected earlier activity. These shared-host trials do not prove a real-time bound or isolate the contribution of each change.

## Firefox measurements

| Trial | Network drain, s | Mbps | Max publication gap, ms | Publication gaps over 100 ms | Max panel gap, ms | Panel gaps over 100 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Instrumented baseline | 32.670 | 5.049 | 70.5 | 0 | 242 | 27 |
| Offscreen workers | 32.673 | 5.048 | 183.9 | 6 | 340 | 121 |
| Decoded image replacement | 32.681 | 5.047 | 276.1 | 17 | 204 | 81 |
| Queued opaque canvases | 32.657 | 5.051 | 79.1 | 0 | 109 | 3 |
| Deployed build | 32.814 | 5.027 | 74.3 | 0 | 114 | 3 |
| Deployed repeat | 32.674 | 5.048 | 88.9 | 0 | 169 | 8 |

Gaps are measured between successive updates, including the normal frame period. Counts sum the three feeds. Only the last two trials use the final code. The worker and image replacement trials were rejected. Triple values below are minimum / arithmetic mean / maximum.

| Trial and camera | Draws | Panel gap, ms | p95, ms | Over 100 ms | Fetch, ms | Decode, ms | Request to draw, ms |
| --- | ---: | --- | ---: | ---: | --- | --- | --- |
| base NASA | 515 | 20.0 / 58.3 / 242.0 | 86 | 7 | 3.0 / 20.1 / 83.0 | 5.0 / 13.7 / 40.0 | 11.0 / 37.3 / 106.0 |
| base ESA | 511 | 17.0 / 58.8 / 208.0 | 88 | 12 | 2.0 / 20.4 / 144.0 | 5.0 / 12.2 / 58.0 | 11.0 / 36.0 / 164.0 |
| base JAXA | 512 | 23.0 / 58.6 / 161.0 | 89 | 8 | 3.0 / 20.0 / 65.0 | 5.0 / 13.7 / 104.0 | 11.0 / 37.0 / 149.0 |
| final NASA | 478 | 54.0 / 62.8 / 112.0 | 76 | 2 | 2.0 / 15.7 / 117.0 | 6.0 / 11.8 / 61.0 | 54.0 / 170.9 / 266.0 |
| final ESA | 477 | 54.0 / 62.9 / 99.0 | 75 | 0 | 2.0 / 16.5 / 120.0 | 5.0 / 11.6 / 67.0 | 60.0 / 169.9 / 234.0 |
| final JAXA | 478 | 53.0 / 62.8 / 114.0 | 77 | 1 | 2.0 / 15.8 / 93.0 | 5.0 / 11.7 / 80.0 | 73.0 / 170.6 / 238.0 |
| repeat NASA | 480 | 54.0 / 62.5 / 149.0 | 74 | 2 | 3.0 / 15.4 / 209.0 | 5.0 / 11.3 / 48.0 | 63.0 / 173.0 / 293.0 |
| repeat ESA | 481 | 54.0 / 62.5 / 169.0 | 74 | 3 | 2.0 / 14.8 / 236.0 | 5.0 / 10.9 / 60.0 | 60.0 / 172.7 / 290.0 |
| repeat JAXA | 481 | 48.0 / 62.4 / 113.0 | 74 | 3 | 2.0 / 15.1 / 239.0 | 5.0 / 10.7 / 53.0 | 42.0 / 171.9 / 269.0 |

The request-to-draw interval starts at the browser request. It excludes the separate 2,500 ms source-to-publication target. The 1080p panels sample the most recent image. Published frames and panel draws therefore have different counts. The repeat included a fetch lasting 239 ms. Buffering covers only bounded stalls.

### Resources and latency

Triples are minimum / mean / maximum. CPU and RSS sum the cFE processes sampled about every 400 ms. One core is 100%. Shared mappings can be counted multiple times. Decoder CPU includes publication. Browser and COSMOS resource use is outside these process counters. Nonlocal generation-to-verified-receipt means are weighted by record count.

| Metric | Baseline | Final | Repeat |
| --- | ---: | ---: | ---: |
| cFE CPU, % | 0.0 / 39.3 / 119.8 | 5.0 / 38.1 / 94.3 | 0.0 / 38.0 / 159.9 |
| cFE RSS, MiB | 400.9 / 433.4 / 442.8 | 400.9 / 433.1 / 442.5 | 401.4 / 433.6 / 442.9 |
| Controller CPU, s | 4.56 | 4.80 | 4.73 |
| Video CPU, s | 46.3 | 46.1 | 45.4 |
| Sum of video process peaks, MiB | 316.6 | 315.7 | 316.1 |
| SQLite files incl. sidecars, bytes | 215,915,504 | 217,087,392 | 216,464,800 |
| Largest sampled held count | 242 | 244 | 242 |
| Commit barrier, ms | 0.4 / 2.6 / 46.6 | 0.5 / 2.4 / 43.7 | 0.5 / 2.3 / 58.2 |
| Source lag, ms | 0.0 / 5.7 / 69.6 | 0.0 / 5.0 / 86.0 | 0.0 / 4.5 / 75.5 |
| Video chunk latency, ms | 1545 | 1547 | 1538 |
| Telemetry latency, ms | 964 | 963 | 961 |
| Science latency, ms | 1514 | 1516 | 1506 |
| Guest one-minute load | 9.62 → 8.19 | 3.39 → 5.46 | 4.53 → 4.79 |
| Suit 1 → rover, ms | 3.4 / 17.2 / 103.8 | 3.2 / 17.8 / 119.8 | 3.2 / 16.2 / 109.1 |
| Rover → Moonbase, ms | 3.6 / 16.1 / 101.1 | 3.6 / 16.7 / 116.9 | 3.1 / 15.1 / 106.0 |
| Moonbase → orbiter 2, ms | 19.1 / 31.8 / 104.2 | 18.3 / 30.6 / 120.3 | 18.9 / 30.2 / 109.3 |
| Orbiter 2 → White Sands, ms | 1253.2 / 1310.5 / 1365.1 | 1254.7 / 1313.5 / 1512.5 | 1250.5 / 1308.0 / 1365.9 |
| White Sands → NASA, ms | 30.7 / 39.7 / 104.6 | 30.7 / 40.4 / 255.6 | 30.7 / 38.1 / 109.5 |

Adjacent latency starts at dispatch and ends with the native response before the next commit barrier. See the JSON for every directed leg.

### Bandwidth efficiency by transmitting CLA

Useful forwarded bytes as a percentage of serialized BP bytes, including reverse custody on its transmitting CLA. These are workload shares within each protocol, excluding link framing and lower-layer control.

| CLA | Baseline | Final | Repeat |
| --- | ---: | ---: | ---: |
| EPP | 94.455 | 94.455 | 94.455 |
| LTP/EPP | 93.573 | 93.589 | 93.573 |
| LTP/UDP | 93.686 | 93.676 | 93.686 |
| MTCP | 93.774 | 93.782 | 93.786 |
| SPP | 96.18 | 96.184 | 96.184 |
| STCP | 96.085 | 96.082 | 96.084 |
| TCPCLv4 | 93.76 | 93.76 | 93.76 |
| UDPCL | 89.008 | 88.999 | 88.999 |
| All | 93.852 | 93.852 | 93.852 |

## Security and deployment

Both final runs used all eight CLAs and the unchanged 30-second mixed configuration. Aggregate goodput counts nonlocal source application bytes divided by network drain time. The audit verified charged bytes against busy time at 5 Mbps on each ground receiver. All 18 applications reached OPERATIONAL. Endpoint protection, authenticated releases, matching video SHA-256 digests, SQLite integrity and zero held custody passed. FIPS was enabled and SELinux enforcing. The mission ran in `unconfined_t`, with the existing trusted controller and ephemeral keys. This is not evidence of application domain confinement or cryptographic module certification.

Allow memory for up to three decoded preview images per feed in addition to canvas, decoder and cFE resources. At four bytes per pixel nine 1920×1080 images occupy about 71 MiB before browser overhead. This is an estimate. CPU samples sum process ticks and can exceed 100% briefly due to quantization and timing across processes even with the flight workers sharing one processor. Review sustained utilization and avoid concurrent viewers when comparing changes.

## Repeat and verify

Use the [operator steps](user-guide.md#run-the-18-node-mission) with the scenario service restarted after updating its Python files and the viewer refreshed. For automated evidence, use the [staged environment](lunar-scenarios.md#reproduce-without-the-gui) and the guest's existing private test credential. In a terminal in the staged directory run the following.

```bash
export T="$(mktemp -d)"
WALL_AGENCY=1 python3 -B crew/watch_wall.py
```

At **Agency ready**, launch the 30-second mixed flight in the standalone console. Save evidence as `trial.json` in the working directory. Once the monitor exits, run the following.

```bash
cp "$T/agency-wall.json" trial-wall.json
python3 -B crew/audit_agency.py trial.json > checked.json
```

The checker compares completed paths, directional receipts, station budgets, CLA coverage, video sequences and the browser's final table. To compare hashes and configurations across trials, give it multiple matching pairs of files using the same naming convention. The baseline had no path table. Earlier monitor formats with no traces retain their original coverage. Keep raw traces and guest credentials private.

Validation included 80 Ubuntu WSL tests, 45 AlmaLinux tests, service origin and configuration checks, and six full 18-node experiments. New work is licensed under [Apache 2.0](../LICENSE).
