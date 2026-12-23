# LTP over UDP on AlmaLinux — receiver backlog and polling

On 2026-12-23, **HDTN → ION delivered 76.22 Mbit/s** in the full
[relay comparison](#full-comparison), up from [0.22 Mbit/s](alma-relays.md#ltp).
HDTN recorded **zero checkpoint expirations**, down from nine. All 16 LTP
directions passed. The [C and Rust receiver experiment](#why-the-crust-pairs-are-slower)
isolates a separate delay in the test peers.

## Where the 2.4 seconds went

The 16-bundle burst can leave 16 complete LTP blocks pending delivery to
the ION client. HDTN allows 50 bundles in its pipeline. ION defaults to
10 queued deliveries even though the span allows 64 import sessions.
These limits govern different stages.

1. ION accepts the UDP datagram. When the pending delivery list is
   full, ION increments `IN_SEG_TOO_FAST` and discards the red segment
   before generating a report. See `ltp/library/libltpP.c` lines 1788
   and 7155–7167 in ION bf306f1.
2. Each 4 KiB bundle fits in one all-red segment carrying a checkpoint.
   Without a report, HDTN waits twice the sum of the configured 1,000 ms
   one-way light time and 200 ms margin. See `common/ltp/src/LtpEngine.cpp`
   line 50 in HDTN f92cec5.
3. The receiver has time to drain before the retransmission. Multiple
   expirations can overlap. One late bundle holds up the entire burst.
   Dividing 524,288 payload bits by 2.4 seconds gives 0.218 Mbit/s.

A first untraced repeat delivered all 49 bundles with four expirations.
Only one burst stalled (2,403 ms). In a separate system-call trace the
same checkpoint reached ION twice. Relative to HDTN's initial send, the
first receive completed at 51.4 ms, HDTN resent at 2,401.9 ms and ION
sent the first matching report at 2,410.8 ms. The trace perturbs timing
and is excluded from performance estimates. The original nine expirations
had no matching ION snapshot. The repeated tests below establish the
mechanism in the same workload.

### Matched backlog test

Each row represents a fresh pair, one warm-up and three measured bursts.
The [eight runs](alma-ltp-backlog.jsonl) alternate the order in successive
pairs. The control omitted the override, using ION's default of 10.
All runs recorded 49 acknowledged bundles, 49 completed imports and
zero failed sends. The guest's UDP input and receive buffer error
counters did not increase. Load is the guest's one-minute average at start.

| Run | Blocks | Load | Elapsed ms, in order | Median Mbit/s | ION discards | HDTN expirations |
| ---: | ---: | ---: | --- | ---: | ---: | ---: |
| 1 | 10 | 1.08 | 2402.756, 2402.542, 2403.930 | 0.22 | 12 | 12 |
| 2 | 16 | 0.92 | 5.016, 5.888, 5.810 | 90.24 | 0 | 0 |
| 3 | 16 | 0.85 | 6.354, 5.476, 6.109 | 85.82 | 0 | 0 |
| 4 | 10 | 0.78 | 6.221, 2405.786, 2403.616 | 0.22 | 8 | 8 |
| 5 | 16 | 0.66 | 6.718, 7.745, 5.378 | 78.05 | 0 | 0 |
| 6 | 10 | 0.69 | 2406.056, 2402.804, 2402.225 | 0.22 | 14 | 14 |
| 7 | 10 | 0.58 | 2410.936, 2401.504, 2407.811 | 0.22 | 10 | 10 |
| 8 | 16 | 0.49 | 8.024, 9.753, 7.563 | 65.34 | 0 | 0 |

With 10 slots, 11 of 12 bursts stalled and the counts matched at 44
discards and 44 expirations. With 16 slots, none stalled or expired.
The pooled median across 12 bursts per setting rose from **0.22 to
84.17 Mbit/s**. The full grid below is an independent run.

The driver now writes `m maxbacklog 16` before adding the span on
receiving ION engines. The value follows the burst size. The collector
receives the entire burst before the next is sent. A deployment with
overlapping sources, larger blocks or slower downstream clients needs
its own queue and memory budget. No changes to ION or HDTN binaries,
timers, segment sizes, authentication or payload verification were needed.

## Why the C/Rust pairs are slower

The relay peers combine two behaviors on the critical path.

* A C or Rust sender waits for the LTP report and sends the report
  acknowledgment before starting the next bundle. A receiver delay
  therefore also delays the next transmission.
* Both test receivers poll one datagram at a time. An empty socket
  **or a processed report acknowledgment** returns no bundle. The
  outer loop sleeps for 1 ms in either case. A receiver can wake up,
  handle the acknowledgment and sleep again with data already queued.
  See [the C peer](../integration/mixed_cla_peer.c) and
  [the Rust peer](https://github.com/banderson777/bpsec-bplib-rust/blob/db9611e7f2df233f72173d20e568c5e34c2af8f6/examples/mixed_cla_peer.rs).

The sensitivity test changed the requested idle sleep in disposable
relay peers. Four fresh runs per setting gave 12 bursts per direction.
The last column comes from a separate counter run with the original
1 ms wait. It counts sleeps between the 16 arrivals in each burst,
excluding the first receive in each burst and warm-up (45 gaps total).

| Sender → receiver | 1 ms median Mbit/s | 100 µs median Mbit/s | Sleeps in 45 gaps |
| --- | ---: | ---: | ---: |
| C → C | 16.91 | 142.34 | 78 |
| C → Rust | 17.07 | 123.05 | 72 |
| Rust → C | 16.86 | 137.16 | 69 |
| Rust → Rust | 17.41 | 136.00 | 67 |
| HDTN → C | — | — | 0 |
| HDTN → Rust | — | — | 0 |
| ION → C | — | — | 9 |
| ION → Rust | — | — | 8 |

HDTN can pipeline the burst. ION also kept the receiving peers supplied
more consistently in this test. With an external receiver the C/Rust
sender still serializes its sends, but the peer's fixed polling sleep
is absent. The main grid measured 229–238 Mbit/s toward HDTN and
56–67 Mbit/s toward ION from those senders.

These measurements explain the relay fixture's behavior. They do not
establish a throughput limit for either language or for BPNode with
persistent custody. A shorter sleep increases polling frequency and may
cost CPU. CPU consumption was not measured in this experiment. The
production adapters and default wait remain unchanged. A candidate for
further testing is to drain queued control packets up to a bounded limit
and wait on socket readiness or the next protocol deadline when idle.

## Full comparison

[All 85 attempts](alma-ltp-grid.jsonl) used one four-vCPU AlmaLinux 10.3
guest with FIPS enabled, SELinux enforcing and an unconfined guest login.
The host was shared with other projects. Guest load averages cannot
exclude host contention. Compare the distributions, especially for
sub-millisecond bursts. Avoid interpreting a single cell as sustained
physical link capacity.

Rows send and columns receive. Values are median application Mbit/s
(minimum–maximum) over three bursts of 16 × 4,096 bytes, timed from
the first UDP feeder send until the final UDP collector receive. The
middle hop uses the indicated adapter. Each case verifies source and
destination, creation tuple and payload, and checks for extra delivery.
The [original profiles](alma-relays.md) use clear BPv7 with payload CRC,
no BP custody or BPSec and TLS on the TLS rows only. HDTN → Rust TLS
again failed because the client supplied no certificate. HDTN logged
`tlsv13 alert certificate required` and Rust logged `peer did not return a certificate`.
Mutual authentication remains required by Rust.

The full run's HDTN → ION counters showed 49 sends, acknowledgments,
received checkpoints, positive reports and completed imports, with no
discards or timer expirations. Two other ION snapshots (C and Rust
senders) initially showed zero imports despite complete delivery.
ION's `ltpclock` flushes statistics to SDR once per second. The final
driver waits 1.2 seconds **outside the timed window** before sampling.
[All four inbound ION cases](alma-ltp-checks.jsonl) were repeated with
this change. Each recorded 49 completed imports and zero backlog drops.
HDTN → ION measured 83.92 Mbit/s with zero expirations. These checks
are separate from the original 85 results.

84 of 85 configurations passed across 85 attempts.

### udp

| Sender | C | Rust | HDTN | ION |
| --- | ---: | ---: | ---: | ---: |
| C | 1606.51 (1476.49–1677.59) | 1513.79 (1456.99–1644.23) | 760.32 (731.31–838.81) | 127.12 (110.56–141.87) |
| Rust | 1583.61 (1130.03–1641.61) | 1242.35 (965.10–1597.76) | 724.36 (542.07–766.71) | 116.97 (113.91–163.97) |
| HDTN | 1131.56 (1025.89–1236.46) | 771.54 (693.77–831.98) | 620.97 (578.41–641.94) | 105.71 (87.57–111.10) |
| ION | 105.72 (93.26–109.34) | 184.91 (151.17–195.87) | 162.60 (113.57–193.82) | 87.65 (82.18–104.30) |

### stcp

| Sender | C | Rust | HDTN | ION |
| --- | ---: | ---: | ---: | ---: |
| C | 1049.78 (538.89–1051.36) | 1144.63 (572.82–1216.34) | 801.57 (801.14–983.10) | 97.83 (94.92–106.25) |
| Rust | 1351.17 (1150.80–1473.19) | 1332.34 (1197.36–1433.72) | 931.10 (830.64–987.34) | 123.55 (118.76–133.91) |
| HDTN | 754.64 (12.70–953.04) | 852.77 (752.67–1016.07) | 273.60 (12.55–463.91) | 103.79 (12.01–121.12) |
| ION | 148.22 (144.70–151.41) | 115.72 (74.02–147.25) | 117.68 (88.03–143.16) | 48.37 (45.49–49.70) |

### v4

| Sender | C | Rust | HDTN |
| --- | ---: | ---: | ---: |
| C | 43.57 (38.37–44.80) | 39.72 (36.63–42.71) | 21.64 (19.18–25.64) |
| Rust | 38.40 (38.26–39.41) | 37.42 (35.58–38.71) | 41.77 (41.32–43.26) |
| HDTN | 618.78 (560.69–643.90) | 332.52 (325.48–346.55) | 596.47 (12.43–605.38) |

### tcp

| Sender | HDTN | ION |
| --- | ---: | ---: |
| HDTN | 314.04 (12.23–390.25) | 12.31 (12.15–12.34) |
| ION | 140.64 (107.38–145.65) | 58.17 (57.31–68.19) |

### ltp

| Sender | C | Rust | HDTN | ION |
| --- | ---: | ---: | ---: | ---: |
| C | 17.52 (17.00–22.17) | 17.88 (15.89–19.45) | 237.70 (228.79–247.81) | 55.59 (53.72–66.95) |
| Rust | 15.05 (15.01–16.64) | 15.10 (15.01–15.11) | 228.96 (174.02–281.55) | 66.83 (60.56–67.92) |
| HDTN | 241.85 (49.25–321.93) | 453.78 (361.94–547.00) | 457.15 (425.45–598.65) | 76.22 (62.71–94.36) |
| ION | 101.81 (95.19–115.76) | 105.29 (88.57–110.81) | 112.60 (98.14–117.09) | 66.87 (62.22–68.25) |

### tls

| Sender | Rust | HDTN |
| --- | ---: | ---: |
| Rust | 74.54 (62.59–82.67) | 36.55 (34.14–41.57) |
| HDTN | Failed | 523.47 (12.45–527.73) |

### epp

| Sender | C | Rust | ION |
| --- | ---: | ---: | ---: |
| C | 888.80 (570.22–1027.29) | 483.10 (432.36–646.40) | 114.41 (99.79–114.43) |
| Rust | 711.10 (481.72–820.50) | 512.97 (502.33–635.44) | 120.94 (107.27–124.26) |
| ION | 138.68 (90.07–145.84) | 108.18 (94.32–143.47) | 68.52 (64.45–72.46) |

### ltpepp

| Sender | C | Rust |
| --- | ---: | ---: |
| C | 16.38 (15.73–18.12) | 15.73 (15.49–16.44) |
| Rust | 15.62 (14.93–16.20) | 16.44 (16.21–16.54) |

### ipc

| Sender | HDTN |
| --- | ---: |
| HDTN | 662.43 (636.50–857.74) |

### encap

| Sender | HDTN |
| --- | ---: |
| HDTN | 840.87 (602.21–880.77) |

### ltpencap

| Sender | HDTN |
| --- | ---: |
| HDTN | 429.69 (393.60–572.10) |

### dgr

| Sender | ION |
| --- | ---: |
| ION | 1.28 (0.79–1.75) |

### spp

| Sender | ION |
| --- | ---: |
| ION | 79.63 (69.49–91.76) |

### file

| Sender | ION |
| --- | ---: |
| ION | 77.35 (69.32–87.14) |

### bibe

| Sender | ION |
| --- | ---: |
| ION | 58.09 (56.98–63.55) |

## Reproduce

Use the [original build and environment instructions](alma-relays.md#reproduce)
with the C integration tree based on f7814a0, Rust db9611e, HDTN f92cec5
and ION bf306f1. Include `ltpstats` in the ION install for the live check.
Use new output directories and free loopback ports. Run from the
integration checkout with the variables set in those instructions.

```bash
common=(--ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H"
        --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer")
python3 demo/compare_relays.py "${common[@]}" --port 38000 --out "$T/grid"
python3 demo/report_relays.py "$T/grid/results.jsonl"
python3 demo/report_relays.py --check-hdtn-ion "$T/grid/results.jsonl"

n=0
for q in 10 16 16 10 16 10 10 16; do
    out="$T/backlog-$n"
    python3 demo/compare_relays.py "${common[@]}" --port "$((36000+100*n))" \
        --out "$out" --select ltp-HDTN-ION --ion-backlog "$q"
    if [ "$q" = 16 ]; then
        python3 demo/report_relays.py --check-hdtn-ion "$out/results.jsonl"
    else
        grep numCheckpointTimerExpiredCallbacks "$out/ltp-HDTN-ION/16/console.log"
        grep in_seg_too_fast "$out/ltp-HDTN-ION/17/ion.log"
    fi
    n=$((n+1))
done
python3 demo/report_relays.py docs/alma-ltp-grid.jsonl
python3 demo/test_report_relays.py
```

The live check requires a successful HDTN → ION result and exactly
one summary per endpoint. It fails on missing counters, wrong counts,
failed sends, drops or checkpoint expirations. The control may escape
the backlog limit if the receiver drains quickly. Inspect the actual
counters on each host. The three samples in each JSON record contain
elapsed nanoseconds and SHA-256 of the concatenated input frames.

### Repeating the polling experiment

Work only on disposable copies under `$T/peers`. In
`integration/mixed_cla_peer.c` change the receive loop's `usleep(1000)`
to use 100 µs when `SHORT_WAIT` is set and 1,000 µs otherwise. Apply
the same choice using `Duration::from_micros` at the single sleep in
`rust/examples/mixed_cla_peer.rs`. Choose the duration once per process.
Increment a local counter before each sleep and print the sum after the
last send. The [polling data](alma-ltp-polling.jsonl) records two scopes.

* Runs 1–8 stored `post_warmup_sleeps` after resetting the count at the
  end of warm-up. These include time spent waiting for the feeder to
  generate subsequent bursts. Only the timed samples enter the medians.
* Run 9 stored `within_burst_sleeps` by resetting the counter after each
  send and accumulating only when the zero-based bundle index satisfies
  `i != 0 && i % 16 != 1`. This excludes feeder preparation waits.
  Rebuild the instrumented peers for this run and unset `SHORT_WAIT`.
  Add `ltp-HDTN-C ltp-HDTN-Rust ltp-ION-C ltp-ION-Rust` to the selection.

```bash
cmake --build "$T/peers/build" --target mixed_cla_peer
(cd "$T/peers/rust" && CARGO_TARGET_DIR="$T/peers/target" cargo build \
    --release --locked --features ltp,epp --example mixed_cla_peer)
observed="$T/peers/target/release/examples/mixed_cla_peer"
n=0
for delay in 1000 100 100 1000 100 1000 1000 100; do
    unset SHORT_WAIT
    if [ "$delay" = 100 ]; then export SHORT_WAIT=1; fi
    python3 demo/compare_relays.py --ion-root "$I" --ion-libs "$ION_BSL" \
        --hdtn-root "$H" --c-peer "$T/peers/build/mixed_cla_peer" \
        --rust-peer "$observed" --out "$T/poll-$n" --port "$((32000+100*n))" \
        --select ltp-C-C ltp-C-Rust ltp-Rust-C ltp-Rust-Rust
    n=$((n+1))
done
unset SHORT_WAIT
```

Use a clean peer build for the published grid. The diagnostic builds
serve only to isolate the impact of the receive loop.
