# Lunar video through eleven concurrent DTN nodes

For live playback during delivery see [Lunar Live](lunar-live.md).

AlmaLinux 10.3, 28 December 2026 (guest clock) · [Raw measurements](lunar11.json) · [Mission kit](../demo/lunar/)

Houston reconstructed **73,764,301 bytes in 105.831 seconds** from one release of the 30-second lunar sample. The original and received MP4s compared byte for byte. Eight handovers took place with packets in flight. The first stable empty custody poll came at 106.248 s, about 417 ms after publication. This was a single run on a shared VM.

| Measure | Result |
|---|---:|
| End-to-end file goodput | 5.576 Mbps |
| Average rate needed for a 30 s real-time feed | 19.67 Mbps |
| Unique video segments at Houston | 9,605 |
| Application records including signed setup and completion | 9,607 |
| Largest number of simultaneous simulated flights | 329 |
| Total BP bytes across adjacent links, both directions | 387,568,485 |
| Five-hop application efficiency | 95.16% |
| Mean CPU, sum of 11 node processes | 85.73% of one core |
| Mean combined node RSS | 273.82 MiB |

## View the received video

On the AlmaLinux desktop, open [COSMOS](http://127.0.0.1:2900/), sign in and choose **Lunar Video** near the bottom of the left menu. Click the green **▶ Play video** button above the picture. Click again to pause. The video also has a scrubber and fullscreen control. A stale session may need Ctrl+Shift+R. The [standalone player](http://127.0.0.1:2900/tools/staticlunarvideo/index.html) uses the same local file. Loopback refers to the guest.

This is file replay after verification. The source was `client-test/moon-30s.mp4` used as simulated helmet footage. The received H.264/AAC original is in `~/Videos/Houston-11-node.mp4` on the guest. The separate local COSMOS 7.7.0 tool serves a 960 × 960 VP9/Opus WebM derived from that file for Firefox. We verified the menu, player frame, play and pause actions, advancing playback time and decoded frames in guest Firefox. The original SHA-256 is
`1a1eb8934cc072bdb14daa8f2bdb7390af56bdb722ac0e7cf38af1f478815e1e`.
The WebM is 10,456,472 bytes and its served SHA-256 matched the local conversion
`d1e520f4aca8ab5bd3a8cc4c1e7f7c08c6e5d0cfa5efea8db5aaac137a411416`.

**Keep this installation on loopback.** COSMOS static tool assets can be read without logging in. This demo uses the public test clip only. Sensitive imagery would need authenticated, authorized media delivery. A new mission requires a separate verified publication. The button replays the packaged run.

## Contact model and custody

All 11 processes ran together. Nine cFE instances ran native C or Rust BPNode applications. On every path the suit sent through the rover, Moonbase, one orbiter and one station to Houston. The lab switch selected the current pair at Moonbase ingress. It terminated local TCPCLv4 framing and emulated propagation in both directions. It did not generate BP custody reports. The C role aliases, reverse destination ranges, BSL logging threshold and Rust signed setup handling are scoped to [disposable builds](../demo/lunar/lab.patch).

Three circular equatorial orbiters at 300 km altitude were phased 120 degrees apart. The model uses a spherical Moon, near-side equatorial base, 384,400 km Earth–Moon separation, zero lunar declination and an apparent lunar day of 24.84 hours. A reservation search favors high Earth elevation, covers all sites and spacecraft each campaign and reserves Canberra for orbiter 6 to match its configured peer. Each 12-second slot advances the mission epoch to the next scheduled pass. Actual elevations at selection are in the JSON. The switch checks visibility at dispatch and retains return routes as new paths open. The plan is synthetic and compresses hours between passes. It does not emulate long blackouts, RF fading, bandwidth caps, actual ephemerides or handover decisions by autonomous flight routers.

| Elapsed s | Orbiter → ground | Packets already in flight |
|---:|---|---:|
| 0.094 | 4 → White Sands | 0 |
| 12.254 | 6 → Canberra | 38 |
| 24.071 | 5 → Weilheim | 96 |
| 36.004 | 6 → Madrid | 157 |
| 48.009 | 4 → White Sands | 140 |
| 60.002 | 6 → Canberra | 140 |
| 72.006 | 4 → Weilheim | 277 |
| 84.135 | 5 → Madrid | 149 |
| 96.170 | 6 → Canberra | 133 |

Per-hop custody used SQLite on the participating C and Rust nodes. HDTN (7) and µD3TN (8) were forwarding-only. The actual data went through their native UDP and MTCP inducts and outducts respectively. The switch checked returned primary and immutable blocks. On these two paths the orbiter retained custody until Houston responded. The switch returned Houston's report via the simulated ground legs without passing it through the external forwarders. Madrid and Canberra accepted custody themselves. Timers were **6 s on the orbiters** to cover a space round trip exceeding 2.5 s and **1 s elsewhere**. We did not power-cycle a custodian in this run.

## CPU, memory and deployment resources

The driver took 1,050 intervals of roughly 100 ms from release through the final quiet period. CPU is process time divided by elapsed time, with one core equal to 100%. The table uses duration-weighted CPU and sampled peaks. RSS includes shared mappings. Initial RSS is a startup snapshot before release. The JSON also has minimum, arithmetic mean and maximum for CPU, threads and RSS. Pending counts are sampled queue records across the node's stores, including both Rust databases. They need not represent distinct bundles.

| Node | Mean CPU % | Peak CPU % | Initial RSS MiB | Peak RSS MiB | Peak threads | Peak pending |
|---|---:|---:|---:|---:|---:|---:|
| 1 Suit, C | 7.66 | 39.85 | 24.61 | 31.11 | 25 | 65 |
| 2 Rover, Rust | 30.89 | 89.33 | 11.79 | 25.33 | 18 | 4463 |
| 3 Moonbase, C | 5.41 | 19.92 | 24.60 | 26.86 | 26 | 122 |
| 4 Orbiter, C | 2.86 | 19.92 | 24.90 | 27.82 | 26 | 373 |
| 5 Orbiter, C | 2.51 | 19.91 | 24.67 | 27.59 | 26 | 352 |
| 6 Orbiter, C | 3.28 | 19.92 | 24.82 | 27.84 | 26 | 326 |
| 7 White Sands, HDTN | 0.37 | 9.96 | 22.28 | 48.86 | 22 | — |
| 8 Weilheim, µD3TN | 0.28 | 19.71 | 2.54 | 2.79 | 11 | — |
| 9 Madrid, C | 2.42 | 19.92 | 24.82 | 26.19 | 26 | 69 |
| 10 Canberra, Rust | 2.16 | 39.82 | 11.77 | 15.13 | 18 | 500 |
| 11 Houston, C | 27.89 | 79.43 | 24.71 | 30.07 | 26 | 0 |

The shared guest exposed four CPUs and 26,380 MiB RAM. Node processes alone began at 221.52 MiB combined RSS. The sum of individual peaks was 289.60 MiB, an upper bound on the simultaneous sampled total. The run directory occupied about 438 MiB after shutdown including inputs, receipts and output. SQLite files and sidecars accounted for 183,541,432 apparent bytes. The rover's two main databases alone were about 125.5 MiB. Provision persistent storage for a contact outage, WAL growth and the pending workload. Allow extra capacity for the Python contact switch, OS caches, COSMOS containers and player, all excluded from node CPU and RSS. The switch caps in-flight messages at 8,192, egress queues at 4,096 each and external station queues at 2,048 each. Instrumentation retains per-packet readings in memory.

## Latency, bandwidth and bottlenecks

Surface links model 1 and 18 km. Lunar links use geometric distance and 299,792.458 km/s. Earth links use 1.35 times the great-circle distance to Houston at 200,000 km/s. These delays run at wall-clock scale. The observed column is mean dispatch-to-arrival callback time, including host timer jitter. ACK includes switch queuing and local receiving TCPCL confirmation. It excludes subsequent custody processing. Native ground turnaround is measured separately.

| Leg | Records | Model ms | Observed ms | Mean ACK ms | Efficiency % | Forward BP Mbps min / mean / max |
|---|---:|---:|---:|---:|---:|---:|
| 1 → 2 | 9,609 | 0.003 | 0.063 | 7.92 | 95.13 | 0.000 / 5.859 / 27.022 |
| 2 → 3 | 9,607 | 0.060 | 0.700 | 5.02 | 95.90 | 0.000 / 5.859 / 8.199 |
| 3 → 4 | 3,341 | 1.001 | 1.327 | 5.63 | 94.11 | 0.000 / 2.037 / 8.198 |
| 3 → 5 | 2,753 | 1.001 | 1.349 | 7.53 | 94.24 | 0.000 / 1.679 / 8.328 |
| 3 → 6 | 3,749 | 1.001 | 1.351 | 9.85 | 93.15 | 0.000 / 2.286 / 9.225 |
| 4 → 7 | 1,900 | 1257.583 | 1258.114 | — | 95.87 | 0.000 / 1.159 / 7.686 |
| 4 → 8 | 1,378 | 1261.189 | 1261.939 | — | 95.90 | 0.000 / 0.841 / 8.134 |
| 5 → 8 | 1,356 | 1261.177 | 1261.750 | — | 95.91 | 0.000 / 0.827 / 8.198 |
| 5 → 9 | 1,349 | 1259.369 | 1260.078 | 1265.98 | 95.88 | 0.000 / 0.823 / 8.200 |
| 6 → 9 | 1,359 | 1259.265 | 1259.860 | 1267.75 | 95.90 | 0.000 / 0.829 / 8.198 |
| 6 → 10 | 2,283 | 1258.358 | 1259.029 | 1263.78 | 95.06 | 0.000 / 1.392 / 8.200 |
| 7 → 11 | 1,900 | 7.733 | 8.236 | 27.36 | 95.68 | 0.000 / 1.161 / 7.829 |
| 8 → 11 | 2,734 | 58.740 | 59.412 | 237.86 | 95.90 | 0.000 / 1.668 / 10.248 |
| 9 → 11 | 2,708 | 53.986 | 54.660 | 127.84 | 95.89 | 0.000 / 1.652 / 8.200 |
| 10 → 11 | 2,282 | 95.000 | 95.716 | 216.73 | 95.88 | 0.000 / 1.377 / 5.252 |

Each arrow counts BP bytes before transport framing. Efficiency divides distinct application bytes on that link by forward plus reverse BP bytes. The JSON contains all 30 directed legs, min/mean/max for delay, observed flight and available ACKs, and forward BP Mbps per complete one-second interval including idle seconds. Across the network use five times file size divided by total BP bytes to avoid crediting retries that used a different orbiter. The total includes 872,536 reverse bytes. It excludes TCPCL, MTCP, IP, link headers, transport acknowledgments, local adapter copies and the COSMOS monitor. This measures BP utilization along the tested paths. It cannot establish physical line efficiency or rank the CLAs.

| Path grouping | BP bytes, both directions | Link-local useful fraction | Native turnaround ms, min / mean / max |
|---|---:|---:|---:|
| TCPCLv4 switch legs outside 7 and 8 | 313,324,853 | 95.13% | See ACK column |
| White Sands legs with UDP adapter | 30,455,700 | 95.77% | 0.246 / 0.576 / 8.727 |
| Weilheim legs with MTCP adapter | 43,787,932 | 95.90% | 0.163 / 0.485 / 17.378 |

The suit sent over a 24.18 s span. The rover forwarded for 100.93 s and accumulated 4,463 queued records. The largest sampled CPU consumers were the rover and Houston. The pattern points to downstream service rate and durable queuing. This run does not isolate crypto, SQLite or individual worker costs. The longest Canberra-to-Houston TCPCL confirmation reached 620.83 ms despite about 95 ms modeled propagation. The rover's backlog and MOC receive scheduling merit profiling before increasing source admission.

Three local transfers lacked TCPCL confirmation when sessions ended. The switch counted 19 closes at the rover and 17 at Canberra. Rust logged 30 temporary unavailability events and two short reads across those nodes. The suit-to-rover leg carried two extra media segments. Moonbase transmitted 9,843 records across its three outputs, 236 above the application count, including traffic that shifted paths. The station-to-Houston legs carried 9,624 records, 17 above the original count. Their application bytes summed to 73,894,861 before deduplication across stations. Houston retained just the 9,605 unique pieces. These counters do not identify which individual transfers were retried. HDTN reported an unconnected UDP shutdown and µD3TN reported an MTCP termination error during teardown. The transfer passed despite those diagnostics.

## Security and correctness checks

* The guest reported FIPS enabled, SELinux Enforcing and OpenSSL 3.5.10. The lab ran in a rootless user/IPC namespace on the COSMOS operator network. No separate assertion of per-process SELinux confinement or cryptographic module certification was made.
* The C source created one signed BPK1 package for the entire file using ML-KEM-768 and ML-DSA-65. The experimental combined profile uses AES-256-GCM and HMAC-SHA-512. Private signing and decapsulation material stayed at the source and destination respectively. The switch required both BIB and BCB block types on non-setup media. Rust used the public pins and session to verify signed setup. Relays forwarded protected payloads without needing plaintext.
* The received 4,485-byte package matched the source. The Rust verifier accepted the original and rejected eight byte changes, truncation, a different session and two alternative valid public keys. The monitor found no endpoint key files in the C/Rust relay directories. The delivered MP4 passed SHA-256 and direct comparison. These are lab checks of the experimental profile, not a certification of every relay or standard.
* The driver required nine live cFE and two external processes, empty pending custody counts, a two-second quiet check and SQLite `quick_check` on all 11 databases. The live COSMOS NOOP and storage housekeeping probes saw fresh 0x083A packets before release, after delivery and after restoring the usual MOC. A pilot exposed reuse of the cFE sequence number after restart, so the probe compares the monotonic telemetry field across commands.

## Reproduction on the existing guest

Use an idle [COSMOS MOC installation](cosmos-moc.md). The test temporarily stops the normal monitor under its lab lock, starts the MOC role for the test and restores the regular service on exit. Keep the guest development libraries, Podman store, cFS build tools, Python environment (including cbor2), OpenSSL 3.5, Rust toolchain and prepared HDTN runtime. The tested HDTN executable SHA-256 was `855e7d1bb7319b0e61dbddaaa361bc1197ea00c83e11f6eef522991b7d15d285`. Set HDTN_ROOT, MOC_STORE and VIDEO if their locations differ. The runner targets this guest's paths and user mapping.

Create a private, empty absolute work directory with `export T=$(mktemp -d /var/tmp/lunar.XXXXXXXX)`. Populate three **disposable exports without Git metadata** under it. The [patch](../demo/lunar/lab.patch) is applied inside this work directory only.

1. `$T/src` from integration a4b2021 including recursive submodule content (BPNode 2bae3ec, BPLib 851ac1e, BSL fdfa66c, cFS 38dc973).
2. `$T/rust` from bpsec-bplib-rust aa7f850.
3. `$T/micro` from µD3TN 4805f05 including TinyCBOR c0aad2f and nanopb cad3c18.

From the integration checkout containing the kit, run the following commands.

```bash
bash demo/lunar/run.sh
cat "$T/moon0/metrics.json"
systemctl --user is-active dtn-moc moc-cosmos moc-podman
```

The [driver](../demo/lunar/mission.py) uses [contact.py](../demo/lunar/contact.py) and the existing five-node/relay helpers. The [offline tests](../demo/lunar/test_lunar.py) check slot boundaries, visible paths and block requirements. Run them with the runner's Python paths and an optional full metrics JSON argument. The [negative test](../demo/lunar/verify_suit.rs) uses fresh alternate public keys. The kit consolidates the build and live commands used for this experiment. We repeated the build from fresh exports and checked the final formatted driver separately. With two-second slots, a 2 MiB smoke test ended after two routes and correctly failed the coverage gate. An 8 MiB repeat used every station and all three orbiters, delivering in 14.219 s with custody drained at 14.731 s. These isolated checks left COSMOS running independently. The full video figures come from the live run before packaging. The combined shell wrapper has not been rerun as a single uninterrupted invocation.

For replay, retain the received `$T/Houston-11-node.mp4` in the guest Videos folder. Run `bash demo/lunar/replay.sh` for validation or `bash demo/lunar/replay.sh --install` for validation and installation from a fresh run. This uses FFmpeg with libvpx-vp9 and libopus. On the tested guest we encoded on the host with the command in the script and returned the verified WebM as `$T/helmet.webm`. The installer accepts that prebuilt digest only. For a later run change the gem version in both the gemspec and replay script before replacing an installed version. The installer compares the served page and movie to the staged files.

Retain only reviewed evidence and intended media. The working directory contains private keys and cleartext. Retire it after the test. No generated private keys, guest passwords, video or binary builds are included in this change. The new lab code and documentation are provided under the repository's [Apache 2.0 license](../LICENSE). Upstream code and media retain their respective terms.
