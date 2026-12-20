# Five-node BPv7 performance on Ubuntu WSL

This is the source-only baseline. See the [receive-side CUDA results](wsl-x25-rx.md)
for the current worker. To repeat the original measurements, use integration
[2c68d64](https://github.com/banderson777/bpsec-bplib-integration/commit/2c68d64)
with Rust [8ea1856](https://github.com/banderson777/bpsec-bplib-rust/commit/8ea1856).

20 December 2026 | [Raw trials](wsl-x25.csv) | [Controller](../scripts/compare_x25.py) | [Table generator](../scripts/report_x25.py)

Rust with CUDA delivered the highest median throughput at all three payload
sizes during continuous forwarding. The advantage over Rust CPU was largest
at 64 KiB. At 4 MiB the main benefit was lower CPU cost. Rust CPU was faster
than C in every scenario tested here.

![Median throughput, p95 latency and CPU cost for all three builds](wsl-x25.svg)

## What changed with CUDA

* **64 KiB** throughput rose 45.2% from 272.3 to 395.4 MiB/s on the live
  path. Source CPU time fell 81.3%. Aggregate utilization rose from 328%
  to 400% because the other four workers processed data over a shorter
  interval. Total CPU cost fell from 12.30 to 10.30 CPU seconds per GiB.
* **1 MiB** delivered the highest live median at 398.9 MiB/s, up 8.9%.
  First delivery came 8.28 ms earlier, but median bundle latency rose
  16.9% and p95 rose 20.7%. The faster source can queue more work before
  the CPU receivers finish. For this size, Rust CPU had the lower p95
  in both profiles.
* **4 MiB** live throughput rose 2.3% and CPU seconds per GiB fell 14.1%.
  The throughput ranges overlap. With a 250 ms hold both Rust medians
  round to 201.3 MiB/s. The GPU saved CPU time but took longer to finish
  after the gate reopened.
* During the hold, 64 KiB Rust GPU transfers finished 164.02 ms after
  reopening versus 222.45 ms for Rust CPU. At 1 and 4 MiB the CPU build
  finished sooner. The hold affects fewer than 5% of bundles in some
  trials. For example, C at 64 KiB has a median trial maximum of 318.29 ms
  even though its median p95 is 65.17 ms. See `max_ms` in the CSV.

These ratios use the unrounded trial medians. The source encoder is only
one of five stages. At 1 MiB it took 49.45 ms with CUDA versus 313.28 ms
on CPU across an entire live transfer. Each downstream node still checks
every payload. Encoder-only speedups do not predict the transfer speedup.

## Reading the tables

All values are medians of six independent transfers except the throughput
range, which shows the minimum and maximum. Each trial contributes its own
median and nearest-rank 95th percentile. The tables do not pool bundles.
Small differences on a shared WSL host may reflect scheduling variability.

* **MiB/s** counts delivered payload bytes from the start of the first
  measured batch through final validation at node five. It includes socket
  backpressure and any scheduled hold. Headers and warmup bytes are excluded.
* **First, p50 and p95** use the time from the start of a bundle's 4 MiB
  source batch, before encoding, through its sink validation. First measures
  the first bundle. Later bundles in a batch include time spent behind
  earlier sends. Payload generation is outside the interval apart from
  stamping each sequence. The clocks use Linux `CLOCK_MONOTONIC`.
* **CPU %** is 100 times the sum of all five process CPU times divided by
  transfer wall time. 100% is one logical CPU. For example, 400% represents
  about 20% of the 20 logical CPUs visible to WSL. **CPU s/GiB** normalizes
  this work by delivered bytes. Each worker reads `CLOCK_PROCESS_CPUTIME_ID`
  around the measured loop. This counts user and system time charged to
  those processes, including host-side CUDA work. It excludes the controller,
  GPU device time, Windows host load, process startup and result printing.
  The CSV keeps all five CPU times in milliseconds.
* **Encode** sums source batch preparation and wire encoding wall time,
  including CUDA transfers, synchronization and assembly where applicable.
  Source CPU also includes transmission. **Resume** and **drain** measure
  from node three reopening to validation of the held bundle and the last
  bundle respectively. Drain includes sending the remaining half of the transfer.

## Continuous forwarding

| Payload | Build | MiB/s | Range | First ms | p50 ms | p95 ms | CPU % | CPU s/GiB | Source CPU ms | Encode ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 64 KiB | C | 81.4 | 81.1-81.8 | 32.50 | 48.58 | 63.44 | 323.24 | 40.65 | 996.21 | 970.34 |
| 64 KiB | Rust CPU | 272.3 | 268.9-274.3 | 10.50 | 15.29 | 19.74 | 327.65 | 12.30 | 329.36 | 309.06 |
| 64 KiB | Rust GPU | 395.4 | 393.5-400.8 | 2.25 | 13.66 | 19.34 | 400.02 | 10.30 | 61.48 | 42.68 |
| 1 MiB | C | 119.3 | 117.8-119.6 | 60.90 | 76.16 | 89.19 | 468.27 | 40.23 | 999.88 | 975.35 |
| 1 MiB | Rust CPU | 366.2 | 362.5-375.2 | 19.74 | 22.97 | 26.46 | 437.60 | 12.18 | 333.06 | 313.28 |
| 1 MiB | Rust GPU | 398.9 | 396.6-399.9 | 11.46 | 26.84 | 31.93 | 401.40 | 10.31 | 70.78 | 49.45 |
| 4 MiB | C | 109.5 | 109.0-110.8 | 157.96 | 174.05 | 190.59 | 435.57 | 40.77 | 1000.10 | 976.84 |
| 4 MiB | Rust CPU | 329.0 | 313.8-334.1 | 51.06 | 51.40 | 56.46 | 427.70 | 13.29 | 325.65 | 290.38 |
| 4 MiB | Rust GPU | 336.6 | 328.4-344.1 | 43.10 | 51.89 | 54.73 | 374.43 | 11.41 | 87.08 | 64.95 |

## 250 ms hold

| Payload | Build | MiB/s | Range | First ms | p50 ms | p95 ms | CPU % | CPU s/GiB | Source CPU ms | Encode ms | Resume ms | Drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 64 KiB | C | 70.3 | 69.9-71.1 | 32.98 | 49.50 | 65.17 | 282.02 | 41.06 | 1003.60 | 977.16 | 1.60 | 752.69 |
| 64 KiB | Rust CPU | 178.7 | 176.0-179.6 | 10.84 | 15.63 | 265.38 | 216.01 | 12.36 | 328.14 | 308.45 | 2.72 | 222.45 |
| 64 KiB | Rust GPU | 223.3 | 221.1-224.1 | 2.22 | 14.25 | 264.51 | 226.49 | 10.39 | 64.46 | 43.57 | 2.71 | 164.02 |
| 1 MiB | C | 95.7 | 95.5-96.9 | 61.10 | 92.80 | 323.32 | 379.98 | 40.62 | 1004.86 | 978.37 | 22.98 | 522.42 |
| 1 MiB | Rust CPU | 214.8 | 213.2-216.6 | 19.85 | 24.13 | 276.10 | 258.51 | 12.32 | 335.22 | 313.21 | 10.34 | 163.40 |
| 1 MiB | Rust GPU | 220.6 | 219.6-222.4 | 11.51 | 33.92 | 289.66 | 226.54 | 10.50 | 75.57 | 51.52 | 11.31 | 166.79 |
| 4 MiB | C | 90.3 | 90.0-91.2 | 158.74 | 181.26 | 430.85 | 359.33 | 40.64 | 1000.49 | 973.57 | 64.05 | 550.52 |
| 4 MiB | Rust CPU | 201.3 | 193.0-203.7 | 51.01 | 60.16 | 312.10 | 260.16 | 13.28 | 322.33 | 291.98 | 23.12 | 181.76 |
| 4 MiB | Rust GPU | 201.3 | 198.9-204.6 | 42.79 | 67.92 | 308.94 | 227.46 | 11.58 | 93.27 | 68.08 | 26.35 | 190.72 |

## Workload and validation

The matrix delivered **13.5 GiB in 79,488 measured bundles**. All 108 transfers
completed. Each cell uses all six permutations of the three build orders.
A transfer starts five fresh processes and four independent IPv4 loopback
TCP connections. Each worker finishes a 4 MiB warmup batch and waits at a
barrier before timing. The source then sends 128 MiB in 32 batches of
64, 4 or 1 bundles for payload sizes of 64 KiB, 1 MiB or 4 MiB respectively.
All 1,152 measured GPU batches reported successful CUDA execution.
The worker aborts on fallback, including during warmup.

1. Node one encodes two-block BPv7 bundles from `ipn:1.1` to `ipn:5.1`,
   with CRC-16/X-25 on both blocks. Each deterministic payload starts with
   its big-endian sequence. The timestamp is fixed for wire comparison.
2. Nodes two through four receive via STCP, decode, check both CRCs and
   compare the route, sequence and full payload before forwarding the wire.
   Node five repeats these checks and records completion. The driver requires
   time-ordered observations from all nodes and the same SHA-256 digest of
   the first warmup wire across all builds and trials for each size.
3. In the hold profile, node three closes its forwarding gate on the first
   bundle of the second half. It writes that bundle to a temporary file on
   WSL ext4, calls `fdatasync`, waits until 250 ms have elapsed since closing,
   then reads the file back and resumes. The socket remains connected.
   Backpressure limits upstream progress. This tests a scheduled pause
   with a disk round trip. It does not test crash recovery or reconnection.

The [C worker](../scripts/x25_node.c) uses the BSL mock BPA wire codecs and
the BPLib STCP adapter. The
[Rust worker](https://github.com/banderson777/bpsec-bplib-rust/blob/8ea18562f11c564a044cb08b0a60aa47886c9d68/examples/x25_node.rs)
uses `StcpConnection` and either `Bundle::encode_with_block_crcs` or
`X25Batch::cuda(0)`. Only source payload CRC computation moves to CUDA.
The default build excludes cudarc. These measurements characterize this
fixed route and these codecs. C uses the bitwise BSL implementation and
Rust CPU uses a table-driven CRC, so the C/Rust difference includes algorithm
and memory management choices. It cannot be attributed to language alone.

The test excludes cFS scheduling, route selection, BPSec, persistent
custody, retransmissions and physical network delay. The encrypted mission
profile omits this payload CRC, so these numbers do not establish a GPU
benefit for that profile. CRC checks detect transmission errors and do not
authenticate peers. This run makes no AlmaLinux or FIPS qualification claim.

## Reproduce on Ubuntu WSL

The test host ran Ubuntu 22.04.5 on WSL2 kernel 6.18.58.1, Intel Core
i7-12700 with 20 logical CPUs, and a GeForce RTX 3070 Ti with 8 GiB and
driver 621.14. Workers ran under normal scheduling without affinity.
Builds used GCC 11.4.0 at `-O3`, CMake 3.31.10, Rust 1.96.0 release,
Python 3.10.12, QCBOR 1.6.1, m-lib 0.8.1, Jansson 2.13.1 and OpenSSL 3.0.2.
The integration base was `8b3eae6` with BSL `6dd7aea` and BPLib `2ff9db7`.
The Rust worker is pinned above. Both arms use the same Cargo lockfile.

Start in this integration checkout with the [BSL dependencies](build-and-test.md)
installed and the Rust repository alongside it. Use CMake 3.23 or later.
Set QCBOR to the prefix containing `include/qcbor` and `lib/cmake/qcbor`,
and MLIB to the directory containing `m-core.h`. For staged Jansson, also
export JANSSON_HEADER as its include directory and JANSSON_LIB as the full
path to its library. Use a trusted WSL CUDA driver installation.

```bash
set -eu
git submodule update --init BSL bplib
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
export OUT="$(mktemp -d)"
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
export RUSTUP_TOOLCHAIN=1.96.0
nvidia-smi
bash scripts/build_x25.sh
export LD_LIBRARY_PATH="$OUT/bsl/src:$QCBOR/lib:/usr/lib/wsl/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
python3 scripts/compare_x25.py "$OUT" "$OUT/smoke.csv" --smoke
python3 scripts/compare_x25.py "$OUT" "$OUT/results.csv" --mib 128
python3 scripts/report_x25.py "$OUT/results.csv"
```

The smoke run uses one order and 8 MiB per transfer. Use fresh output paths.
The reporter rejects missing trials, inconsistent wire samples, unexpected
batch counts and inconsistent throughput or CPU accounting. To reproduce
the published tables directly, run `python3 scripts/report_x25.py docs/wsl-x25.csv`.
The three workers rebuilt in a fresh directory with matching executable
hashes and passed all 18 smoke transfers again. Rust batch equivalence,
tile remainder, lunar queue atomicity and strict CUDA example checks passed.
