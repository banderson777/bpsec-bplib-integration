# Five-node BPv7 with CUDA receive validation on Ubuntu WSL

20 December 2026 | [Raw measurements](wsl-x25-rx.csv) | [Source-only baseline](wsl-x25.md) | [Rust implementation](https://github.com/banderson777/bpsec-bplib-rust/blob/afe940bef695be8919977d6394f8f162792ac914/src/bundle/batch.rs)

**The GPU build delivered 868.1 MiB/s at 1 MiB per bundle**, the highest
continuous median in the comparison. Rust CPU delivered 357.7 MiB/s and C
delivered 117.1 MiB/s. The GPU build also lowered p95 latency and CPU time
per GiB at every size during continuous forwarding.

![Throughput, p95 latency and CPU seconds per GiB for three builds and three bundle sizes](wsl-x25-rx.svg)

## What changed with receive validation

The current GPU worker uses CUDA at the source, all three relays and the
sink. The [previous measurements](wsl-x25.csv) used it only at the source.
Both runs used the same WSL host, payloads, four STCP loopback links and
six orders. The earlier results are a historical comparison. Only the
current C, CPU and GPU builds alternated within this run.

| Payload | Earlier GPU MiB/s | Current GPU MiB/s | Change vs earlier GPU | Speed vs current Rust CPU | Change in CPU s/GiB vs current Rust CPU |
| --- | ---: | ---: | ---: | ---: | ---: |
| 64 KiB | 395.4 | 808.4 | +104.4% | 3.12x | -57.4% |
| 1 MiB | 398.9 | 868.1 | +117.6% | 2.43x | -60.9% |
| 4 MiB | 336.6 | 652.6 | +93.9% | 1.99x | -52.1% |

* **Small frames trade first delivery for throughput.** A preliminary
  8 MiB smoke transfer at 64 KiB delivered 139 MiB/s with one device
  launch per frame. Grouping sixteen frames at each GPU receiver raised
  the smoke result to 485 MiB/s. The full 128 MiB comparison includes
  collection time. First delivery took 6.59 ms versus 2.25 ms in the
  source-only baseline. Median p95 nevertheless fell from 19.34 to 16.30 ms.
  The grouped result includes both the new CRC path and changed buffering.
* **Larger frames run individually.** At 1 MiB, p95 improved from 31.93
  ms in the earlier GPU run to 13.95 ms. Rust CPU measured 27.62 ms in
  this run. At 4 MiB, p95 was 28.35 ms with GPU versus 57.66 ms on Rust CPU.
  Source encoding itself took longer than in the previous run. The five
  processes share one device and the experiment does not isolate contention.
* **The scheduled hold still dominates tail latency.** With 64 KiB
  bundles the GPU took 5.53 ms to deliver the held bundle after reopening
  versus 1.93 ms for Rust CPU. It finished the transfer in 75.73 ms after
  reopening versus 224.58 ms on CPU. GPU throughput during the hold
  profile exceeded Rust CPU by 81.8%, 54.4% and 47.0% in ascending size order.
* **CPU utilization and CPU cost answer different questions.** At 64 KiB
  the continuous GPU run averaged 427% aggregate utilization versus 322%
  for Rust CPU, yet needed 5.40 versus 12.69 CPU seconds per GiB. The
  workers were active together for a shorter interval. GPU device time,
  energy and Windows host CPU usage are outside these measurements.

## How to read the results

Each row shows medians of six trials, with the observed minimum and maximum
throughput. Percent changes use unrounded medians. GPU throughput varied
more across trials than C throughput. These are local measurements on a
shared WSL host.

* Throughput counts payload bytes from the start of the first measured
  source batch through validation at the sink, including any scheduled hold.
  Latency starts before encoding each 4 MiB source batch. First is the
  first bundle's latency. p50 and nearest-rank p95 are computed per trial.
* CPU % uses the sum of all five process CPU times divided by elapsed
  time, multiplied by 100. One logical CPU is 100%. CPU s/GiB normalizes
  the same time by delivered bytes. The CSV records milliseconds per node.
  Encode is the sum of source preparation and wire encoding wall times.
* Resume is the time from reopening to delivery of the held bundle. Drain
  runs from reopening through final delivery, including remaining sends.
  See [metric definitions](wsl-x25.md#reading-the-tables) for the clock
  boundaries and exclusions.

## Continuous forwarding

| Payload | Build | MiB/s | Range | First ms | p50 ms | p95 ms | CPU % | CPU s/GiB | Source CPU ms | Encode ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 64 KiB | C | 80.7 | 80.3-82.3 | 33.67 | 49.01 | 63.96 | 324.93 | 41.08 | 1008.94 | 978.44 |
| 64 KiB | Rust CPU | 259.4 | 252.2-275.5 | 11.42 | 15.87 | 20.54 | 322.05 | 12.69 | 350.89 | 321.99 |
| 64 KiB | Rust GPU | 808.4 | 683.8-881.7 | 6.59 | 12.06 | 16.30 | 427.11 | 5.40 | 143.91 | 98.47 |
| 1 MiB | C | 117.1 | 111.4-119.0 | 63.02 | 79.23 | 92.82 | 467.15 | 40.94 | 1016.43 | 990.60 |
| 1 MiB | Rust CPU | 357.7 | 331.5-366.7 | 20.59 | 23.34 | 27.62 | 435.03 | 12.50 | 341.80 | 319.00 |
| 1 MiB | Rust GPU | 868.1 | 744.2-897.5 | 6.17 | 10.22 | 13.95 | 422.29 | 4.89 | 134.70 | 92.25 |
| 4 MiB | C | 108.7 | 105.8-110.0 | 164.28 | 167.38 | 171.58 | 436.77 | 41.19 | 1018.55 | 988.16 |
| 4 MiB | Rust CPU | 327.5 | 310.2-337.1 | 52.73 | 53.61 | 57.66 | 429.28 | 13.44 | 331.09 | 292.12 |
| 4 MiB | Rust GPU | 652.6 | 584.8-684.2 | 18.80 | 24.21 | 28.35 | 405.63 | 6.44 | 170.30 | 123.41 |

## 250 ms hold

| Payload | Build | MiB/s | Range | First ms | p50 ms | p95 ms | CPU % | CPU s/GiB | Source CPU ms | Encode ms | Resume ms | Drain ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 64 KiB | C | 70.4 | 69.7-71.1 | 33.37 | 49.37 | 64.82 | 282.89 | 40.96 | 1003.05 | 974.64 | 4.31 | 751.36 |
| 64 KiB | Rust CPU | 175.7 | 173.3-179.7 | 11.00 | 16.00 | 264.18 | 216.58 | 12.58 | 344.07 | 317.13 | 1.93 | 224.58 |
| 64 KiB | Rust GPU | 319.4 | 312.4-325.4 | 6.33 | 11.54 | 263.06 | 159.56 | 5.17 | 134.49 | 89.77 | 5.53 | 75.73 |
| 1 MiB | C | 96.0 | 95.0-96.5 | 61.99 | 98.23 | 321.82 | 380.34 | 40.61 | 1007.64 | 980.67 | 20.78 | 522.27 |
| 1 MiB | Rust CPU | 211.8 | 206.9-214.2 | 20.62 | 25.44 | 276.10 | 260.25 | 12.57 | 345.70 | 321.74 | 10.07 | 163.07 |
| 1 MiB | Rust GPU | 327.0 | 317.7-334.8 | 5.80 | 12.65 | 265.81 | 152.83 | 4.73 | 123.08 | 84.43 | 3.74 | 66.78 |
| 4 MiB | C | 89.2 | 88.8-90.4 | 161.42 | 173.01 | 418.73 | 359.54 | 41.07 | 1013.65 | 981.90 | 65.54 | 553.76 |
| 4 MiB | Rust CPU | 198.3 | 194.2-202.7 | 51.72 | 66.05 | 307.26 | 261.48 | 13.50 | 327.57 | 294.26 | 22.23 | 182.44 |
| 4 MiB | Rust GPU | 291.5 | 269.2-297.0 | 17.74 | 30.31 | 278.15 | 174.21 | 6.09 | 160.46 | 110.88 | 11.30 | 84.39 |

## Validation and scope

All **108 transfers** delivered 128 MiB each, totaling **13.5 GiB** in
79,488 bundles. The controller rotated all six build orders within each
size and profile. All five processes started fresh per transfer, completed
a 4 MiB warmup and waited at a barrier. The first warmup wire SHA-256
matched across builds and matched the earlier CSV for every trial.

On the 36 GPU transfers the source reported **1,152** timed encoding
launches. The four receivers reported **13,824** validation launches
covering **105,984** received bundles including relay visits. Every
measured and warmup GPU operation required a successful device launch.
The controller checks source and individual receiver counters. The CSV
columns `cuda_rx2` through `cuda_rx5` count launches at each downstream
node. Each GPU receiver performed 128, 128 or 32 launches per transfer in
ascending size order. C and CPU runs recorded zero CUDA work.

The C worker still uses BSL mock BPA codecs and the BPLib STCP adapter.
Rust uses the same primary block and payload parser in both builds.
The CPU checks the primary CRC, validates the frame structure and compares
the calculated payload CRC with the wire. Only complete 64-byte tiles of
the X-25 payload block are processed on the device. Each frame has an
independent checksum. The worker checks the route, sequence and every
payload byte and releases a group only after all of its members pass.
The worker knows the frame count in advance. On an open-ended contact
applications should flush partial groups by a deadline or validate a
single wire immediately.

The hold profile gates node three for 250 ms halfway through the transfer
and writes the first held frame to an ext4 temporary file, syncs it and
reads it back. With 64 KiB GPU frames the other fifteen validated group
members wait in memory. The TCP connection stays open. These tests cover
a scheduled forwarding pause. They exclude reconnection, persistent
custody, retransmission timers, cFS scheduling, BPSec and physical link
delays. CRC checking does not authenticate a peer. The measurements do
not imply GPU gains for encrypted mission traffic or FIPS qualification.

## Reproduce

The test used Ubuntu 22.04.5 under WSL2, an Intel Core i7-12700 with
20 logical CPUs and a GeForce RTX 3070 Ti with 8 GiB, driver 621.14.
Use the [same build prerequisites](wsl-x25.md#reproduce-on-ubuntu-wsl)
with this integration revision and
[Rust afe940b](https://github.com/banderson777/bpsec-bplib-rust/commit/afe940bef695be8919977d6394f8f162792ac914).
The C worker and dependencies are unchanged from integration `2c68d64`.
From the integration checkout, set the absolute QCBOR and MLIB paths
below and use fresh output paths.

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
python3 scripts/report_x25.py --require-rx "$OUT/results.csv"
```

To regenerate these tables directly, run
`python3 scripts/report_x25.py --require-rx docs/wsl-x25-rx.csv`.
The original source-only CSV is still readable without the flag.

In the Rust checkout, `cargo test --locked --release --tests` passed
159 tests and the same command with `--features gpu` passed 165.
The native HDTN custody and SQLite upgrade tests require external
drivers and were ignored in both runs. The GPU documentation test
and strict CUDA encoder example passed. The new receiver tests cover
all 64 tile remainders, truncation, invalid CRCs, corruption within a
group, context reuse, mixed CRCs and CPU fallback.
