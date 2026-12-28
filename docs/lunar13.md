# Three independent lunar suits and one Houston MOC

See the [orbiter timing follow-up](lunar13-custody.md) and the [latest custody comparison](lunar13-comparison.md).
The results below describe the original configuration.

On 28 December 2026, the 13-node AlmaLinux 10.3 pass delivered **10,800 of 10,800 frames**.
Houston began decoding each view within 1.58 s of release. The three sources finished at 180.162 s,
all authenticated outputs completed by 181.724 s, and custody drained by 183.181 s.
[Measurements for both passes](lunar13.json) include all 13 node processes and every directed link.

In the guest, open [COSMOS Live Video](http://127.0.0.1:2900/tools/staticlivevideo/index.html)
or select **Live Video** in COSMOS. Choose **Start simulation**. See the [current controls](lunar-wall.md). Select a panel to enlarge it.
The cameras replay separate simulated work scenes in real time at 512 × 384 and 20 fps.
They are paced VP9/RTP sources using the existing private clips.

| Suit and scene | Process | Source | RTP packets | Data records | First RTP | First picture | First Firefox draw¹ |
|---|---:|---|---:|---:|---:|---:|---:|
| 01 Habitat | 1 | ipn:10.1 | 16,461 | 4,116 | 1.541 s | 1.566 s | 1.565 s |
| 02 Sampling | 12 | ipn:11.1 | 16,373 | 4,232 | 1.474 s | 1.570 s | 1.541 s |
| 03 Rover | 13 | ipn:12.1 | 15,799 | 4,191 | 1.530 s | 1.557 s | 1.585 s |

¹ First draw comes from a **separate signed-in Firefox run** of the installed service. Times start at source release,
excluding startup and login. The guest wall-clock to monotonic offset gives an approximate browser time.
All three panels advanced during selection of Astronaut 02. At the last sample Firefox had drawn 644, 649 and 645
pictures at source sequence numbers 649, 650 and 649. The viewer skips stale pictures. Houston decoded all 722,
722 and 721 frames sent in that run. Disconnect initiated drain, completed at 39.284 s. In JSON, "cosmos" is the
optional housekeeping probe switch. The regular MOC stayed active. The separate viewer test is under "browser_pass".

## What changed

The two additional C cFE processes retain the earlier relay numbers. Each suit has a private queue, session,
SQLite custody database, source window of 64, TCPCLv4 connection and its own pinned RTP SSRC (1001–1003).
The Rust rover (2, ipn:20.0) checks the incoming peer, original source and custodian. It forwards through C
Moonbase (3) and C orbiters (4–6). White Sands HDTN (7), Weilheim µD3TN (8), Madrid C (9) and Canberra Rust (10)
forward to one C Houston (11, ipn:50.1). The first two ground stations forward data only. The contact switch
carries return reports across those paths without having either station manufacture custody acknowledgments.
The rover sent 4,118, 4,234 and 4,193 administrative transfers on the respective suit links.
One setup and one EOF per source bring the original total to 12,545 bundles.

Each campaign generates three ML-DSA-65 signing pairs and three Houston ML-KEM-768 recipient pairs.
A signed BPK1 setup binds the session, both public-key fingerprints and endpoints. Each suit and Houston
derive their own AES-256-GCM and HMAC-SHA-512 keys. Relay verification uses public pins. The sink selects a
bounded key slot by source and checks BPSec identities, session and RTP source before publishing into separate
durable receipt and output trees. Replays are checked against the corresponding slot. Each decoder can consume
the first complete authenticated frame while other bundles remain in flight. Shared relay queues, the serialized
Houston security operation and physical host are still common dependencies.

## Seven deployment measurements

1. **CPU** — 1,800 intervals over release through drain confirmation. Summed process utilization
   min / mean / max was 0 / 39.03 / 109.21% of one vCPU, time-weighted 39.02%.
   Suit averages were 3.77 / 3.83 / 3.82%, rover 5.89%, Moonbase 4.41%, Houston 5.16%.
   CPU tick quantization affects short samples. Four vCPUs were available on a shared development VM.
2. **Adjacent latency** — The table reports ranges of link means in milliseconds, measured from scheduling
   through arrival at the next queue, including modeled propagation and event-loop delay. Local TCPCL confirmation
   adds queueing and processing. Mean time from scheduling through confirmation was 2.52–2.80 ms on the suit
   links and 10.93 ms from rover to base. Neither measurement is a custody round trip.
3. **Bandwidth** — 51,729,561 unique framed RTP bytes divided by 181.724 s gave **2.277 Mbps** aggregate
   end-to-end application throughput. Capture pace was 2.297 Mbps. This run measures paced video delivery.
   Stage efficiency divides those unique bytes once by forward plus reverse encoded BP bytes across the stage.
   Excludes TCP, UDP, MTCP, link framing and local TCPCL transfer confirmations. JSON link efficiencies deduplicate
   within each link, so a record rerouted across two links counts once on each. Rates use complete one-second bins.

| Forward stage | Mean arrival ms | Forward bundles | Two-way BP bytes | Stage efficiency |
|---|---:|---:|---:|---:|
| Suits → rover | 0.07–0.09 | 12,545 | 56,632,071 | 91.34% |
| Rover → Moonbase | 0.77 | 12,545 | 55,842,314 | 92.64% |
| Moonbase → orbiters | 1.31–1.35 | 12,995 | 57,844,301 | 89.43% |
| Orbiters → Earth | 1,258.10–1,261.93 | 12,643 | 56,478,924 | 91.59% |
| Earth → Houston | 8.29–95.57 | 12,643 | 56,330,709 | 91.83% |

Native BPNode links use TCPCLv4. The ground bridges exercise HDTN UDP and µD3TN MTCP.
For their respective Houston legs, unique per-link payload divided by two-way BP bytes measured 92.12% and 92.62%.
Madrid and Canberra measured 92.63% and 92.64%. These are BP-level path observations. The test did not
instrument physical CLA wire bytes. External process turnaround averaged 0.471 ms for HDTN and 0.487 ms for µD3TN.

4. **Memory** — Sum of node RSS min / mean / max was 270.21 / 324.79 / 333.33 MiB.
   Peak per-suit RSS was 30.4 / 30.4 / 30.6 MiB. The rover peaked at 19.4 MiB and Houston at 30.2 MiB.
   RSS can count shared pages more than once. CPU and RSS exclude cameras, adapters, decoders, contact simulator,
   browser and COSMOS services. The initial sample was taken before release.
5. **Bottlenecks** — Space propagation dominates first-frame delay. The largest extra forwarding load
   was at Moonbase, with 450 more transmissions than unique input, including one additional setup and 351
   same-link media repeats. Earth legs carried 98 more bundles than the original total. The measurements cannot
   attribute each repeat to a particular timeout. The switch observed four rover and 34 Canberra socket closes.
   Rust logs included temporary receive errors. No unrecovered record gaps were observed. Peak sampled pending
   counts reached 83 at the base and 205 on an orbiter. Peak modeled in-flight traffic was 203.
6. **Security and durability** — FIPS flag 1, SELinux Enforcing, all node labels container_runtime_t.
   This exercise used isolated user, network, IPC and PID namespaces under one guest account. It did not test
   dedicated per-suit SELinux isolation. The nodes share a filesystem trust boundary. Linux FIPS mode alone does
   not establish certification. The combined BIB/BCB profile is experimental. TCPCL loopback custody controls
   are peer-checked here without independent cryptographic CCS authentication. Private key placement, distinct
   sessions and keys, unchanged protected blocks at external relays, authenticated receipts, framed RTP digests,
   source/decoder counts, zero pending custody and SQLite quick_check passed. C decapsulation reproduced all
   three key sets and rejected 33 invalid cases. Rust rejected 45 cases including swapped sessions or public pins,
   truncation, wrong peers and modified packages. These are component checks. No crash or power-loss injection
   was attempted.
7. **Deployment** — 46 accelerated four-second contact slots, 45 changes. All three orbiters and all four
   stations were used. The geometry jumps between eligible passes while flight delays use the modeled ranges.
   Local retry timers stayed at one second and lunar orbiter outducts at six seconds for the space round trip.
   SQLite files including sidecars totaled 79,835,864 bytes. The private pass directory occupied 369,696,768
   allocated bytes at exit, including copied binaries, source queues and retained outputs. The installed channel
   occupied 46,112,768 allocated bytes excluding external dependencies. Budget for overlap at renewal. Flight sizing
   needs platform-specific power, flash endurance, isolation and link tests. The one-minute host load average
   reached 4.34 at final sampling, so small timing differences on this host may reflect contention.

## Reproduce

Use the [lunar build prerequisites](lunar11.md) and existing [single-camera runtime](lunar-live.md).
The integration checkout pins BPNode 2bae3ec, BPLib 851ac1e and BSL fdfa66c. Use Rust aa7f850.
Use a private, fresh absolute T with disposable src, rust and micro exports as for the eleven-node run.
Keep the lab scripts in a separate checkout. The crew build applies lab.patch first, then the crew patch,
without changing the production branches. Supply the same private fixtures under demo/lunar/cameras.
Run from the integration root on an idle guest with the HDTN and MOC dependencies configured.

```bash
set -eu
umask 077
export T=/absolute/path/to/private-build
export CARGO_TARGET_DIR="$T/mission/target"
bash demo/lunar/run.sh --crew
bash demo/lunar/crew/stage.sh "$T/kit"
mkdir "$T/full"
CREW_SECONDS=180 bash "$T/kit/crew/pass.sh" "$T/full"
cat "$T/full/pass/"{metrics,crew}.json
cc -shared -fPIC -Wall -Werror -O2 "$T/src/bpnode/fsw/src/bpnode_pq.c" -lcrypto -o "$T/check.so"
python3 demo/lunar/crew/check_keys.py "$T/check.so" "$T/full/pass/runtime"
cp demo/lunar/crew/verify_crew.rs "$T/rust/examples/"
(cd "$T/rust" && cargo build --locked --release --no-default-features --features software,pq,tcpcl --example verify_crew)
mkdir "$T/pins"
(cd "$T/pins" && "$CARGO_TARGET_DIR/release/examples/verify_crew" "$T/full/pass/runtime")
python3 demo/lunar/crew/test_results.py
```

The last command checks the published evidence offline. Use the [channel installer](live-video.md)
for a fresh COSMOS installation. For an already registered Live Video tool, stage into a fresh
$HOME/dtn-moc/live-video13 directory and install the updated user unit while idle, then reload the user
manager and restart lunar-video. Leave the existing plugin in place. Keep test workspaces private and
remove them after recording aggregate evidence. They contain private keys and clear media.
New lab code and documentation are available under [Apache 2.0](../LICENSE). External components and footage retain their own terms.
