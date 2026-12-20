# Five-node encrypted custody comparison on Ubuntu WSL

20 December 2026 | [Standard trials](wsl-secure.csv) | [Application bundle trials](wsl-secure-x25.csv)

> **Follow-up** — The [custody investigation and rerun](wsl-custody-replay.md)
> reproduced the late signals and recorded zero lookup errors after the fix.
> The measurements below preserve the original baseline.

**C had the highest median uninterrupted rate. Rust used substantially less
CPU time per MiB.** The three observed throughput ranges overlap. With a
ten-second interruption, median rates were within 2.3% of one another.

The standard encrypted mission has no CUDA-eligible payload checksum.
Compiling Rust with `gpu` did not accelerate encryption or custody.
A second comparison carried large CRC-protected BPv7 application bundles
through that same encrypted route. It exercised CUDA at the application
endpoints and measured the cost separately.

## Standard encrypted transfer

Each run carried 4 MiB as 1,024 deterministic 4,096-byte segments and one
authenticated end record. Each row shows the median of three runs and the
observed throughput range. Each build ran first, second and third once.

| Contact | Build | KiB/s | Range | First ms | EOF s | Drained s | CPU % | CPU s/MiB | Recovery s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 641.7 | 574.0-666.4 | 123.5 | 6.383 | 6.586 | 56.4 | 0.943 | - |
| live | Rust CPU | 617.8 | 483.9-620.3 | 47.3 | 6.630 | 6.631 | 19.2 | 0.338 | - |
| live | Rust GPU build | 598.6 | 520.8-609.7 | 46.7 | 6.842 | 6.843 | 19.0 | 0.328 | - |
| gap | C | 247.5 | 241.6-256.5 | 130.3 | 16.550 | 16.958 | 39.5 | 1.660 | 6.196 |
| gap | Rust CPU | 247.3 | 241.2-257.7 | 36.7 | 16.561 | 16.562 | 7.8 | 0.323 | 6.512 |
| gap | Rust GPU build | 252.9 | 248.6-253.3 | 42.4 | 16.193 | 16.301 | 7.6 | 0.310 | 6.139 |

The two Rust builds differ by 3.1% in median live throughput. Treat that
difference as run variation. The Rust source uses
[`encode_with_primary_crc`](https://github.com/banderson777/bpsec-bplib-rust/blob/afe940b/examples/full_endpoint.rs)
and the [combined security implementation](https://github.com/banderson777/bpsec-bplib-rust/blob/afe940b/src/combined.rs)
emits encrypted payload blocks with CRC type zero. The Rust relays store
and forward opaque frames. Neither mission executable calls the X-25
offload API. A demangled symbol check also found no CUDA implementation
in those binaries. The [unencrypted five-node results](wsl-x25-rx.md)
cover a different wire format and exclude durable custody.

## Encrypted carriage of checksummed application bundles

This additional workload used the existing C BSL and Rust X-25 benchmark
codecs as local producer and consumer. They ran before and after the same
five mission processes. The producer generated eight BPv7 bundles, each
with a 1 MiB payload. All three builds generated the same 8,389,064-byte
length-prefixed stream. Zero padding on the last record brought the total
to 2,049 full segments. The sink reassembled the authenticated output,
checked it against the padded input, stripped the padding and delivered
the actual received wires to the consumer. The consumer validated the
checksums, route, sequence and payload.

Rust GPU required two successful CUDA launches to encode and eight to
validate each transfer. The three relays remained ordinary encrypted
custody relays. The C and CPU workers reported zero launches. Each cell
below has **one observation**, in C, Rust CPU, Rust GPU order. Use these
as functional and timing observations. They cannot establish a repeatable
difference in encrypted throughput.

| Contact | Build | Mission KiB/s | Encode ms | Check ms | Serial KiB/s | CPU % | Recovery s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 684.6 | 64.08 | 57.72 | 677.3 | 56.5 | - |
| live | Rust CPU | 620.4 | 26.17 | 17.67 | 618.1 | 19.4 | - |
| live | Rust GPU build | 624.2 | 15.75 | 3.86 | 622.9 | 20.2 | - |
| gap | C | 359.0 | 68.88 | 59.82 | 356.8 | 41.3 | 12.497 |
| gap | Rust CPU | 365.3 | 28.93 | 17.28 | 364.3 | 11.1 | 12.391 |
| gap | Rust GPU build | 361.9 | 16.34 | 3.05 | 361.4 | 10.8 | 12.591 |

Mission KiB/s counts the padded segments during the encrypted interval.
Encode and Check measure warmed application stages, including the local
STCP handoff. Serial KiB/s divides the original 8 MiB by the sum of the
two application intervals and the encrypted transfer interval. Setup,
fixture staging, the controller's file reassembly, shutdown and the
six-second drain confirmation are excluded. The CSV separates the
application processes' CPU costs from the five-node mission CPU %.

In the live trial CUDA reduced the combined application stage from
43.84 to 19.61 ms against Rust CPU. Encrypted transfer took 13.21 s
with Rust CPU and 13.13 s with the GPU build. At the interrupted contact,
the Rust CPU and GPU serial rates were 364.3 and 361.4 KiB/s. Faster
application checksums accounted for only a small fraction of the run.

## Workload, clocks and custody checks

* The route was node 1 to 2 to 3 to 4 to 5, with four STCP contacts on
  IPv4 loopback. C used the native BPNode/cFS mission. Rust used
  `full_endpoint` and three `custody_node` processes with PAUSE disabled.
  All processes used SQLite stores on WSL ext4. The implementations
  have different acknowledgment and retirement paths. C processes custody
  signals and Rust uses durable, ID-correlated ACK1 replies on trusted
  links. The Rust ACK is unauthenticated.
* The existing experimental combined profile uses a full-scope
  HMAC-SHA-512 BIB and AES-256-GCM protection of the payload and BIB.
  Each run generated fresh endpoint key material and a fresh session.
  The test used pre-provisioned keys, without post-quantum negotiation.
  Only endpoints were configured with payload keys. All processes ran
  under one lab account. This run does not establish access isolation,
  FIPS compliance or SELinux confinement.
* A disposable C source copy applied the [timing controls](alma10-pq.md)
  with a 1,000 ms retransmission timeout and a 1,000 ms custody signal
  trigger. The controller required the logged timer on every launch.
  BSL logged errors and the hot per-segment print was removed. Normal
  mission defaults and pinned submodules were left unchanged. Rust waits
  one second after a failed forwarding attempt before retrying. Its
  separate 10-second socket I/O deadline remains in effect. A peer that
  silently stops replying could therefore take longer to retry. Here
  the experiment stopped the peer, so connections failed or closed.
* Live runs released the whole queue. Gap runs first delivered segment
  zero, then stopped node four, released the remaining input, waited for
  at least four committed records at node three and stopped node three.
  The controller read the stored IDs while it was down, restarted it on
  the same database and required every ID to survive. It checked for
  blocked delivery and relaunched node four ten seconds after its stop.
  This is a process interruption with persisted state. It does not
  simulate power loss or a physical radio link.
* Throughput is delivered segment KiB divided by monotonic seconds from
  source release to observed verified EOF. First measures release to
  publication of segment zero. The controller polls at 5 ms intervals.
  Recovery measures from the request to restart node four to EOF,
  including node startup. Drained measures from release to the start of
  six consecutive seconds of empty pending custody, sampled every 100 ms
  after EOF. It excludes those six seconds. The Rust destination archive
  is retained and counted separately.
* CPU % is the sum of Linux user and system CPU time over the five
  processes divided by elapsed time to EOF, multiplied by 100. One logical
  CPU is 100%. Measurements use process ticks from `/proc/PID/stat`.
  Initial boot, controller work, application codecs and the quiet period
  are excluded. Restarted processes count from startup. Each stopped
  generation is sampled just before termination, excluding final shutdown
  CPU. The gap includes idle time. CPU s/MiB normalizes work by delivered
  segment bytes. These results apply to this WSL host, these builds and
  these protocol choices.

## Integrity and diagnostic findings

All 24 transfers delivered all 30,726 segments. The controller verified
the SHA-256 manifest and compared every authenticated data receipt with
its input. Each run passed SQLite quick checks at all five nodes, the
six-second quiet test and a final pending-custody check after shutdown.
All 124 IDs sampled across the 12 node-three restarts survived, with 5 to
22 IDs per restart. Rust archived 20,500 frames including end records.
A separate read-only check found the expected host session prefix and
no visible plaintext record marker followed by that session in any
archived frame. This check only detects that specific plaintext pattern.

### C custody signal diagnostics

BPLib emitted 89
`BSC processing encountered an error` entries with disposition 1 and
status -17. The [sequence collection handler](https://github.com/banderson777/bplib/blob/2ff9db7e8cf5f70a33aae6745faeb71618d28c48/bpa/ct/src/bplib_ct_ccs.c)
reports `BPLIB_NOT_FOUND_ERR` when an included sequence has no corresponding
entry. Disposition 1 indicates custody accepted. The three standard live
C trials logged 32, 1 and 31 such events. Each standard gap logged two.
The nested live and gap runs logged 12 and 7 respectively. The
`missing_seq1` through `missing_seq5` CSV fields count log entries per
node. They are not counts of lost bundles. The logs cannot distinguish
late or repeated signals from other causes. Delivery and final drain
passed despite these events. Identifying their cause would require
correlating each signal with assignment and retirement of its sequence.

## Reproduce on Ubuntu WSL

The host ran Ubuntu 22.04.5 under WSL2 kernel 6.18.58.1 with a
Core i7-12700, 20 logical CPUs and a GeForce RTX 3070 Ti, driver 621.14.
The integration base was `250c229`, BSL `6dd7aea`, BPLib `2ff9db7`,
BPNode `b77e5c9` and cFS `38dc973`. The Rust revision was
[afe940b](https://github.com/banderson777/bpsec-bplib-rust/commit/afe940b).
The C build used GCC 11.4, CMake 3.31.10, the native simulator defaults
for BPNode and BPLib, Release BSL and OpenSSL 3.0.2. Rust 1.96.0 used
locked release builds without default features, with `software,stcp`
or `software,stcp,gpu`. Host load, storage sync latency, default build
optimizations and scheduling affect the rates.

Use a recursive integration checkout and the Rust checkout alongside it.
Follow the [dependency notes](build-and-test.md) with QCBOR 1.6.1, m-lib
0.8.1, Jansson, SQLite and OpenSSL development headers. For staged Jansson,
also export JANSSON_HEADER pointing to its include directory and JANSSON_LIB
pointing to its library file. Run one lab at a time on a trusted local host.
Use a fresh private directory and free loopback ports in the 28411-28585
and 29411-29465 ranges.

```bash
set -eu
umask 077
export OUT="$(mktemp -d)"
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
export RUSTUP_TOOLCHAIN=1.96.0
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
nvidia-smi
bash scripts/build_secure.sh
bash scripts/run_secure.sh standard
bash scripts/run_secure.sh nested
python3 scripts/report_secure.py "$OUT/standard.csv"
python3 scripts/report_secure.py --nested "$OUT/nested.csv"
```

A fresh build reproduced the Rust mission binaries and all three application
codecs byte for byte. Separate 32-segment C and Rust CPU live transfers
and a nested GPU live transfer passed with that build. These checks are
excluded from the tables.

The build helper uses a temporary source copy and keeps the timer changes
local to it. The standard driver requires a clean environment without
`BPNODE_*` overrides. The nested driver requires a working CUDA device
for the GPU arm and rejects fallback. The private run directories contain
session keys, databases and plaintext. Keep them private. To regenerate
the published tables without running the controllers, use

```bash
python3 scripts/report_secure.py docs/wsl-secure.csv
python3 scripts/report_secure.py --nested docs/wsl-secure-x25.csv
```
