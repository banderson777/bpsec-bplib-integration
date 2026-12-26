# Two-node throughput across C, Rust, HDTN and ION

See the [85-case resource comparison](alma-cla-resources.md) for per-direction CPU, memory, latency, efficiency and security with the combined HDTN fork.

For the later [HDTN client certificate fix and successful mutual TLS rerun](alma-hdtn-mtls.md), build HDTN with the linked patch before using the current driver. The results below use the original HDTN build.

The four implementations exchanged BPv7 traffic in **all 16 directions**
on each of UDP, STCP and LTP/UDP, including self-pairs. The table
values below are median **application Mbit/s** with the observed
minimum and maximum in parentheses. Rows send and columns receive.
Each table contains the full ordered product for its supported profile.
[Raw attempts](alma-relays.jsonl) include failures and corrected retries.

**These are short, warm relay bursts on one shared development host.**
The 16-bundle bursts carry only 64 KiB. Some finish in under a
millisecond. Scheduler delays can dominate, especially with a busy
host. For example HDTN to HDTN TCPCLv4 ranged from 12.35 to
646.69 Mbit/s. Three bursts on the same session are not independent
deployments. Do not use the best cells as sustained link capacity.

The [encrypted LTP custody comparison](alma-ltp-mixed.md) measures a
different service. This grid uses clear BPv7 with payload CRC, no BP
custody and no BPSec, with TLS only in the TLS rows. It measures data
delivery across two relays, including test ingress and egress. No
application-level custody drain is timed. C and Rust run the repository
CLA adapters in dedicated peers. ION and HDTN run their native BP
forwarders, including routing and queueing. This difference limits
language and implementation comparisons.

The [backlog investigation and full rerun](alma-hdtn-ion-ltp.md)
explain the HDTN to ION stalls and C/Rust polling costs. This page
preserves the original measurements. To reproduce the former ION
receive limit with the current driver, add `--ion-backlog 10`.

## Measurements

84 of 85 configurations passed across 100 attempts.

### udp

| Sender | C | Rust | HDTN | ION |
| --- | ---: | ---: | ---: | ---: |
| C | 1689.34 (1317.69–1776.62) | 1086.05 (1082.53–1509.06) | 660.27 (623.40–670.35) | 109.14 (100.26–124.07) |
| Rust | 1588.71 (1490.22–1876.17) | 1807.83 (1524.66–1880.93) | 685.13 (427.55–774.10) | 111.49 (110.92–130.44) |
| HDTN | 997.64 (736.95–1104.95) | 827.23 (351.85–917.77) | 727.51 (613.10–796.56) | 135.19 (128.75–162.63) |
| ION | 154.04 (130.08–161.21) | 158.74 (129.05–166.17) | 126.17 (112.13–129.61) | 80.95 (73.99–84.91) |

### stcp

| Sender | C | Rust | HDTN | ION |
| --- | ---: | ---: | ---: | ---: |
| C | 1348.67 (1191.30–1525.33) | 1576.05 (1255.93–1585.67) | 1090.52 (962.45–1181.42) | 136.88 (104.10–138.43) |
| Rust | 1342.37 (1248.00–1489.06) | 1094.79 (974.30–1675.13) | 901.92 (875.40–1009.66) | 120.04 (112.61–129.00) |
| HDTN | 838.67 (805.26–907.22) | 812.03 (719.70–940.38) | 746.28 (705.43–812.76) | 105.78 (11.48–120.34) |
| ION | 125.67 (103.74–151.59) | 178.36 (130.44–197.92) | 180.01 (178.35–188.36) | 83.14 (81.24–102.03) |

### v4

| Sender | C | Rust | HDTN |
| --- | ---: | ---: | ---: |
| C | 81.57 (69.98–89.26) | 103.70 (76.64–108.36) | 45.79 (45.46–48.79) |
| Rust | 80.63 (75.88–93.86) | 93.52 (88.67–94.24) | 42.10 (34.83–45.13) |
| HDTN | 837.62 (693.77–859.97) | 465.60 (385.90–470.21) | 518.01 (12.35–646.69) |

### tcp

| Sender | HDTN | ION |
| --- | ---: | ---: |
| HDTN | 438.33 (11.98–452.05) | 12.24 (12.18–12.36) |
| ION | 11.91 (11.64–163.71) | 60.18 (60.12–65.09) |

### ltp

| Sender | C | Rust | HDTN | ION |
| --- | ---: | ---: | ---: | ---: |
| C | 16.06 (15.59–17.85) | 17.86 (16.86–20.67) | 259.20 (218.31–260.47) | 68.64 (67.06–68.73) |
| Rust | 19.30 (18.92–19.33) | 17.63 (17.44–19.60) | 253.10 (181.70–286.35) | 68.76 (61.72–74.05) |
| HDTN | 378.47 (277.44–499.58) | 438.30 (388.62–572.62) | 350.12 (289.82–416.48) | 0.22 (0.22–0.22) |
| ION | 102.99 (101.57–119.46) | 106.47 (95.47–117.95) | 100.91 (82.09–120.73) | 66.74 (66.34–72.99) |

### tls

| Sender | Rust | HDTN |
| --- | ---: | ---: |
| Rust | 84.21 (69.85–85.30) | 40.50 (36.31–41.84) |
| HDTN | Failed | 458.31 (12.26–471.16) |

### epp

| Sender | C | Rust | ION |
| --- | ---: | ---: | ---: |
| C | 737.36 (727.67–1193.01) | 543.09 (405.46–661.61) | 96.65 (93.21–120.91) |
| Rust | 616.68 (492.12–862.99) | 408.88 (356.94–495.32) | 117.05 (113.12–124.46) |
| ION | 123.76 (113.06–140.68) | 113.47 (107.24–161.27) | 78.91 (77.98–85.47) |

### ltpepp

| Sender | C | Rust |
| --- | ---: | ---: |
| C | 18.20 (17.87–19.43) | 15.99 (15.00–16.12) |
| Rust | 17.43 (17.07–18.73) | 16.83 (14.92–21.88) |

### ipc

| Sender | HDTN |
| --- | ---: |
| HDTN | 701.60 (613.03–706.18) |

### encap

| Sender | HDTN |
| --- | ---: |
| HDTN | 811.38 (774.26–1044.50) |

### ltpencap

| Sender | HDTN |
| --- | ---: |
| HDTN | 591.15 (501.68–598.92) |

### dgr

| Sender | ION |
| --- | ---: |
| ION | 1.29 (0.80–1.92) |

### spp

| Sender | ION |
| --- | ---: |
| ION | 85.06 (81.91–88.44) |

### file

| Sender | ION |
| --- | ---: |
| ION | 77.87 (74.89–81.57) |

### bibe

| Sender | ION |
| --- | ---: |
| ION | 62.62 (51.82–68.17) |

## Scope and counting

* UDP, STCP, LTP over UDP and TCPCLv3 (`tcp`) use loopback. `v4`
  is clear TCPCLv4. `tls` is TCPCLv4 with mandatory TLS. `epp` and
  `ltpepp` use the lab datagram channel for BP and LTP encapsulation.
  ION uses its native EPP induct and outduct and the C lab packet
  provider. HDTN uses its own Unix stream for these services
  (`encap` and `ltpencap`), plus LTP shared memory (`ipc`).
* ION-only profiles are DGR, SPP with its FIFO loopback provider,
  file CLA with a shared private file, and BIBE over UDP. The BIBE
  plan requests encapsulation for node 50. Delivery verification
  does not independently decode the outer routing hop. Local streams,
  shared memory, files and provider simulations are local transports.
  There was no serial device for HDTN SLIP, no Windows named pipe and
  no physical space link. A missing peer in a table means there is no
  matching adapter and carrier in this lab. The test does not insert
  a protocol translator, reverse custody route or third forwarding node.
* The supervisor sends one warm-up bundle, then three bursts of 16
  unique 4096-byte payloads. Its UDP feeder injects to node 16, which
  forwards to node 17 using the selected CLA. Node 17 outputs to the
  supervisor's UDP collector. There are two live DTN nodes and no
  Python forwarding hop. The clock starts immediately before the first
  UDP injection and stops at the last complete output datagram.
  Each burst rate is 524288 bits divided by elapsed seconds, scaled
  to Mbit/s. Connection setup, traffic generation, payload checking
  and shutdown are outside the window.
* Every completed burst matches the source and destination EIDs,
  creation tuples and payload bytes in any order, with a short extra
  datagram check after the last burst. A passing cell covers 48 timed
  bundles and one warm-up. The 84 passing cells represent **4,032**
  timed deliveries. The raw record pairs each burst duration in ns
  with the SHA-256 of its concatenated input frames. The timing does
  not establish absence of later transport retries or durable retention.
* The archive includes 81 initial cases, 16 follow-ups and three final
  retries. A cell is retried only after failure. Four additional ION
  link types entered in the follow-ups. The early wiring smoke test
  and subsequent clean-build checks are excluded. Port ranges and
  adapter settings were corrected between runs. No failed attempt
  counts as zero throughput. The [report generator](../demo/report_relays.py)
  rejects missing cells, duplicate passes and malformed samples.

## Interoperability findings

* The STCP-only ION keepalive reader was selected for all traffic
  entering C node 17. It now applies only to STCP. HDTN to C TCPCLv4
  needed an 8192-byte receive segment MRU in the test to fit each
  transfer without a fragmented transfer extension. C still rejects
  unsupported extensions. Other C and Rust test peers advertise a
  512-byte segment MRU. HDTN pipelines transfers and uses its own
  segment settings. These are different operating points.
* ION TCPCLv3 sends through threads managed by tcpcli. Starting a
  tcpclo task alone failed. The updated plan starts the listener.
* The disposable C and Rust LTP fixtures bind the adjacent UDP port
  for fixed return routing. When sending to ION they use nonzero
  32-bit-compatible random transport identifiers and pin receipt of
  reports to the port logged by ION's udplso. Data goes to udplsi.
  HDTN uses its 32-bit option for this peer. The production transport
  code in the repositories is unchanged. HDTN to ION LTP was unusually
  slow at 0.22 Mbit/s. HDTN recorded 49 acknowledgments including
  warm-up and nine checkpoint timer expirations. These relay settings
  use the external implementations' own timers. They are separate
  from the one-second custody comparison.
* HDTN verifies the IPN identity even at CA depth. The test pins a
  fresh self-signed server leaf with the expected IPN identity for
  HDTN clients and keeps both certificate and name checks enabled.
  **HDTN to Rust TLS failed.** HDTN verified the server but supplied
  no client certificate. Rust requires mutual authentication and
  rejected the session. Rust to Rust used mutual TLS. The HDTN
  server cases used server authentication. No checks were disabled.
* HDTN IPC exhausted the small private shared-memory mount using
  the stock ring sizes. The test sets 32 elements per side. The
  Unix BP induct also needs the remote node ID.

## Reproduce

Use a clean recursive checkout and the matching
[Rust test peer](https://github.com/banderson777/bpsec-bplib-rust/commit/db9611e7f2df233f72173d20e568c5e34c2af8f6).
The VM used AlmaLinux 10.3 with SELinux enforcing and FIPS mode enabled.
The guest session was unconfined. Install Python cbor2, OpenSSL and the
[ION and HDTN dependencies](ion-interop.md#reproduce). The tested builds
were ION bf306f1 with BSL 2.0.1 and HDTN f92cec5. Keep HDTN dependencies
on LD_LIBRARY_PATH and set IS to the ION source checkout. Use an
isolated lab with free loopback and management ports. ION runs in a
private user, IPC and mount namespace. The network namespace is shared.

Build the base C mission as in the [storage instructions](alma-ltp-mixed.md#reproduce-on-almalinux).
Keep that lab directory and switch RUST_REPO to the matching relay
checkout above. Set I to the ION install prefix, ION_BSL to its BSL
library directory and H to the HDTN source tree containing build/.
The build script uses tracked Rust working files and edits only the
disposable copies for the LTP fixture.

```bash
export T="$lab"
bash scripts/build_relay_pairs.sh
export LD_LIBRARY_PATH="$QCBOR/lib:$T/base/src/BSL/build/default/src:$T/peers/build:$LD_LIBRARY_PATH"
python3 demo/compare_relays.py --out "$T/run" --port 42000 \
    --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
    --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer"
python3 demo/report_relays.py "$T/run/results.jsonl"
python3 demo/report_relays.py docs/alma-relays.jsonl
python3 demo/test_report_relays.py
```

Use a fresh output directory each time. For a selected rerun append
`--select ltp-C-ION v4-HDTN-C`. The final driver incorporates the
fixes above. A new run does not need to repeat failed configurations.
The driver records a failed cell and continues to the next one, so
inspect the report's pass count even after normal process exit.
