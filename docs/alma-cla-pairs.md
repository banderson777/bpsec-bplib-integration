# Two-node CLA performance on AlmaLinux 10.3

See the [uncapped two-node comparison](alma-uncapped.md) for sustained
adapter tests without application encryption and custody writes.

23 December 2026 UTC · [546 raw trials](alma-cla-pairs.csv) · [Native LTP comparison](wsl-ltp-ccs.md) · [Earlier 20-node route](mixed20.md)

**All 182 configurations passed in each of three shuffled rounds.**
The two logical nodes delivered 8,736 authenticated 4 KiB payloads.
Of these, 7,536 also required a verified acceptance and durable source
release. Across the 25 symmetric comparisons, the median of the
per-configuration goodput reductions with custody was **65.9%**.
The sender waits after each bundle in the custody runs. That result
includes serialization and extra durable writes. It cannot predict the
cost with a pipelined sender or aggregated custody signals.

| Cases | Count | Median of cell medians, Mbit/s | Range of cell medians |
| --- | ---: | ---: | ---: |
| Custody off | 25 | 17.395 | 14.732–21.471 |
| Custody on, same return CLA | 25 | 5.938 | 4.811–6.423 |
| Custody on, all ordered paths | 157 | 5.957 | 4.811–6.889 |

For the reduction, compute 100 × (1 − on / off) for each matching
pair of medians, then take the median. Three samples per cell give
limited resolution. Small differences and the fastest individual cell
should be checked on the target host before choosing a CLA.

## What was tested

The row identifies the **data** CLA. The column identifies the
**return** CLA for the signed compressed custody signal (CCS). The
implementation names indicate which transport adapter each endpoint
uses for both directions. Each table entry is median application Mbit/s.
There is one off case per data path because custody off sends no BP
response. Transport ACKs and reports still run where required.

| Label | Link |
| --- | --- |
| udp | One BP bundle per connected loopback UDP datagram, C or Rust socket control |
| stcp | Four-byte length prefix on TCP |
| v4 | TCPCLv4, 512-byte segment MRU, 17,000-byte transfer MRU |
| tls | Rust TCPCLv4 with mutually verified TLS certificates and IPN identities |
| epp | Direct BP in EPP, EPI 4 |
| ltp | LTP over UDP, one all-red segment per block |
| ltpepp | LTP in EPP, EPI 1 |

The grid covers the shared C/Rust lab adapters plus UDP controls and
Rust-only TLS. TCPCLv3 was an ION/HDTN link in the earlier 20-node
route. Neither C nor Rust provides that adapter here. The test uses
neither of those external relays. The two threads have distinct sockets,
node IDs and SQLite stores in one process. Common Rust BPv7, BPSec and
custody code holds application behavior constant. The C adapter calls
use the integration sources directly through a small FFI wrapper.
The UDP control uses ordinary socket calls. These measurements do
not exercise native cFS scheduling or C custody batching. For that
comparison use the [full-node measurements](wsl-ltp-ccs.md).

## Median payload goodput

### C → C

| Data | off | udp | stcp | v4 | epp | ltp | ltpepp |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| udp | 18.252 | 5.920 | 6.276 | 5.040 | 6.001 | 6.077 | 5.686 |
| stcp | 16.764 | 5.474 | 6.029 | 6.087 | 6.004 | 5.857 | 6.086 |
| v4 | 15.515 | 5.526 | 5.716 | 4.811 | 5.631 | 5.574 | 5.740 |
| epp | 17.354 | 6.262 | 5.743 | 6.015 | 6.074 | 5.321 | 5.961 |
| ltp | 17.729 | 5.167 | 6.060 | 5.545 | 6.057 | 6.163 | 5.771 |
| ltpepp | 17.708 | 6.123 | 6.058 | 5.348 | 5.934 | 5.976 | 5.960 |

### C → Rust

| Data | off | udp | stcp | v4 | epp | ltp | ltpepp |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| udp | 16.143 | 6.423 | 6.204 | 5.689 | 5.696 | 6.034 | 6.216 |
| stcp | 18.654 | 6.279 | 6.225 | 5.580 | 6.334 | 6.151 | 6.043 |
| v4 | 14.815 | 5.675 | 5.731 | 5.538 | 4.824 | 5.591 | 5.255 |
| epp | 17.195 | 5.957 | 6.220 | 6.192 | 5.893 | 5.807 | 6.146 |
| ltp | 17.395 | 5.472 | 6.132 | 5.931 | 6.116 | 5.561 | 5.904 |
| ltpepp | 17.736 | 6.021 | 6.331 | 5.327 | 6.193 | 5.278 | 5.635 |

### Rust → C

| Data | off | udp | stcp | v4 | epp | ltp | ltpepp |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| udp | 17.826 | 5.158 | 6.330 | 5.380 | 6.323 | 5.961 | 5.452 |
| stcp | 17.618 | 5.352 | 5.984 | 5.945 | 6.030 | 5.637 | 6.207 |
| v4 | 14.732 | 5.637 | 5.989 | 5.905 | 5.660 | 5.832 | 5.600 |
| epp | 16.418 | 6.127 | 5.933 | 6.081 | 5.930 | 6.233 | 5.960 |
| ltp | 16.645 | 5.617 | 5.788 | 6.281 | 5.745 | 5.589 | 5.819 |
| ltpepp | 17.599 | 6.047 | 5.626 | 6.187 | 6.123 | 5.911 | 5.622 |

### Rust → Rust

| Data | off | udp | stcp | v4 | epp | ltp | ltpepp | tls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| udp | 17.155 | 6.318 | 5.602 | 5.985 | 6.278 | 5.657 | 5.901 | 6.857 |
| stcp | 17.457 | 6.018 | 5.989 | 6.050 | 6.013 | 5.712 | 6.013 | 6.738 |
| v4 | 15.604 | 5.804 | 5.661 | 5.707 | 5.037 | 5.687 | 5.855 | 6.889 |
| epp | 18.281 | 5.334 | 6.125 | 6.029 | 6.236 | 5.865 | 5.677 | 6.296 |
| ltp | 18.401 | 5.550 | 6.156 | 6.225 | 6.119 | 5.997 | 5.805 | 6.469 |
| ltpepp | 16.660 | 5.941 | 5.900 | 5.993 | 5.937 | 5.807 | 5.938 | 6.270 |
| tls | 21.471 | 6.604 | 5.664 | 6.716 | 6.541 | 6.467 | 6.137 | 5.983 |

## Workload and validation

Each trial starts a fresh process. IPN 10.1 sends 16 different
4,096-byte payloads to 50.1 with AES-256-GCM protection, fresh lab
keys and a five-minute bundle lifetime. A barrier follows key loading,
session negotiation, store opening and payload preparation. The
numerator is 524,288 application bits. The denominator runs from
source release through the later endpoint completion in seconds.
It includes encoding, security, link processing and durable sink
acceptance. The sink checks every payload, metadata field and expected
custody block. Reopening both stores after timing must find 16 retained
sink records and an empty sender queue.

With custody, the source commits the offer and protected retry image,
arms a one-second deadline and waits for one CCS before advancing.
The sink commits before signing. The source verifies HMAC-SHA-512 with
full scope, administrative endpoints, sequence and acceptance, then
releases the exact offered frame. LTP checkpoint timers are one second.
The longest whole trial took 151 ms rounded. The harness fails on
missing responses under its watchdog and does not implement a BP retry
worker. No disruption or loss was injected. With custody off the
sender can proceed after transport completion without a source store
commit. Both packet pollers back off 50 µs on idle. UDP and EPP use
the loopback MTU. No radio, physical NIC, WAN or flight bearer is in
the path.

AlmaLinux 10.3, x86-64, kernel 6.12.0-264.24.1.el10_3, four vCPUs,
GCC 14.4.1, Rust 1.100.1, OpenSSL 3.5.10. The kernel reported FIPS
enabled and SELinux enforcing. The guest shell ran as `unconfined_t`.
This exercise does not qualify `bpnode_t` confinement or certify the
Rust software provider as a validated cryptographic module.

## Reproduction

Use this integration checkout with pinned submodules and an adjacent
[Rust checkout](https://github.com/banderson777/bpsec-bplib-rust/commit/8b588d6315bae7ec7d18e9dfe789cbc6d82d3264).
On Linux install GCC, Cargo, Python 3.10+, pkg-config, OpenSSL CLI and
development headers. Use a local filesystem, free loopback ports
18000–20183 and a fresh private tree. Allow Cargo to fetch locked
dependencies or use a populated cache. The build script adds an
example to the exported Rust tree only.

```bash
set -euo pipefail
umask 077
lab=$(mktemp -d "$HOME/cla-pairs.XXXXXXXX")
mkdir "$lab/rust"
git archive HEAD scripts/cla_pair.c scripts/cla_pair.rs scripts/build_cla_pairs.sh \
    demo/cla_certs.py demo/compare_cla.py integration | tar -xf - -C "$lab"
git -C bplib archive --prefix=bplib/ "$(git rev-parse HEAD:bplib)" | tar -xf - -C "$lab"
git -C ../bpsec-bplib-rust archive 8b588d6315bae7ec7d18e9dfe789cbc6d82d3264 | tar -xf - -C "$lab/rust"
(cd "$lab" && bash scripts/build_cla_pairs.sh &&
    python3 demo/compare_cla.py results.csv --binary pair-build/cla_pair)
python3 demo/compare_cla.py docs/alma-cla-pairs.csv
python3 demo/test_compare_cla.py
```

The supervisor refuses to overwrite a CSV. An incomplete run fails
validation. The offline tests verify coverage, ordering, counters and
the four tables above. The [driver](../demo/compare_cla.py) sets each
round's shuffle seed and uses a 20-second process watchdog.
