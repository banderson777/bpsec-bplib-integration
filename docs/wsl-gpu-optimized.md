# Five-node encrypted delivery after CUDA optimization

21 December 2026 UTC · [Standard trials](wsl-gpu-optimized.csv) · [Application trials](wsl-gpu-optimized-x25.csv) · [Confirmation, cap 1](wsl-gpu-optimized-confirm.csv) · [Confirmation, cap 4](wsl-gpu-optimized-confirm-4.csv)

**The GPU provider got faster at every tested size. The effect on delivery
depended on the workload.** On this Core i7-12700 and RTX 3070 Ti, the
[optimized Rust provider](https://github.com/banderson777/bpsec-bplib-rust/blob/0a96580edfe66a4894cdf57c1e4fbbc9f858c9a9/docs/gpu-gcm-optimized.md)
cut median GPU seal time by 27–46% and open time by 25–45%.
CPU-only AES-GCM was still faster in isolation. For four 1 MiB records,
the kernel fell from 1,450 to 233 µs per group. Upload and download
together now take about 653 µs. CPU authentication, packing and cleanup
also remain in the synchronous path.

## Standard results at a glance

Each standard transfer carried 32 MiB. The table compares live medians
and shows the fastest GPU cap selected **after** the three rounds.
Wins compare it to Rust CPU within matched rounds. Selecting the best
of three caps favors GPU. No GPU setting won all three rounds at any
segment size.

| Segment | C MiB/s | Rust CPU MiB/s | Best GPU MiB/s | GPU cap | GPU vs Rust CPU | Wins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 KiB | 2.430 | 2.376 | 2.410 | 16 | +1.4% | 2/3 |
| 64 KiB | 7.433 | 8.674 | 8.760 | 1 | +1.0% | 2/3 |
| 256 KiB | 15.848 | 21.510 | 22.294 | 4 | +3.6% | 2/3 |
| 1 MiB | 18.455 | 37.874 | 37.030 | 1 | −2.2% | 1/3 |

The 1 MiB results illustrate the remaining gap. Median time to first
publication was 178 ms on Rust CPU and 193 ms on GPU cap 1. Host CPU
cost was 0.0266 and 0.0284 seconds per MiB respectively. After a contact
interruption, Rust CPU took 0.751 s to finish from relay restart, against
0.836 s for the quickest GPU recovery (cap 4) and 1.254 s for C. The
ten-second outage reduces the apparent throughput difference. Rust CPU
won all 18 interrupted comparisons at 256 KiB and 1 MiB.

## Change since the previous sweep

Change in median mission throughput for **the same cap and workload**
against the [previous sweep](wsl-gpu-segments.md), computed as
100 × (current median / previous median − 1). Positive values are faster.
These are separate runs. The C and Rust CPU controls also moved, so the
differences cannot all be attributed to CUDA. For example, the unchanged
Rust CPU arm rose 5.8% at 64 KiB live. At 1 MiB live the GPU cap 1 median
rose 6.8% while Rust CPU fell 3.6%.

| KiB | Contact | C | Rust CPU | GPU 1 | GPU 4 | GPU 16 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 16 | live | -2.5% | +2.4% | +6.0% | +0.7% | +4.8% |
| 16 | gap | -6.1% | +2.0% | +6.2% | -0.9% | -1.2% |
| 64 | live | +0.5% | +5.8% | +6.3% | +1.0% | +0.8% |
| 64 | gap | -0.3% | -1.2% | +3.4% | +2.3% | +0.3% |
| 256 | live | -4.0% | -1.5% | -3.4% | -1.2% | -0.6% |
| 256 | gap | -0.7% | +0.0% | +0.7% | -0.2% | +0.7% |
| 1024 | live | -2.6% | -3.6% | +6.8% | +1.7% | -2.8% |
| 1024 | gap | +9.0% | -0.3% | +1.3% | +2.8% | +1.3% |

## Does the 256 KiB live advantage repeat?

**Keep Rust CPU as the default on this host.** The largest apparent
live GPU advantage in the primary matrix did not persist in the follow-up.
We repeated the original cap 1 comparison and added cap 4 because it had
the highest median at 256 KiB. Both follow-ups used eight pairs with
alternating order, the same binaries and the same 32 MiB fixture.
Cap 1 won two pairs and cap 4 won four. Both GPU medians were 1.3%
below their own CPU controls. These follow-ups ran separately. All
observations, including the slow CPU run at 14.470 MiB/s, were retained.

### Cap 1

| KiB | Contact | Build | MiB/s | vs CPU | Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 256 | live | Rust CPU | 22.004 | - | - | 14.470–23.187 | 86.5 | 1.454 | 1.456 | 60.7 | 0.0272 | - | - |
| 256 | live | GPU 1 | 21.719 | -1.3% | 2 | 20.125–22.041 | 93.5 | 1.473 | 1.531 | 66.4 | 0.0309 | - | 1.00 |

### Cap 4

| KiB | Contact | Build | MiB/s | vs CPU | Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 256 | live | Rust CPU | 22.696 | - | - | 20.843–23.838 | 81.5 | 1.410 | 1.489 | 62.8 | 0.0273 | - | - |
| 256 | live | GPU 4 | 22.399 | -1.3% | 4 | 21.808–23.350 | 88.7 | 1.429 | 1.496 | 67.3 | 0.0297 | - | 3.00 |

## Integrity and custody

All 192 five-node transfers passed, comprising 120 standard transfers,
40 checksummed application transfers and 32 live follow-ups. The 80
outages retained custody through a relay restart. Every run checked
byte-exact output and authenticated receipts, sustained drain, SQLite
integrity and absence of payload key files at the relays. All 32 C
runs had zero logged custody sequence lookup errors.

The independent Python archive check verified 160 Rust runs, 75,008
unique stored records, 150,016 GCM tags and 75,008 integrity blocks. It
checked original inputs and IV uniqueness within each transfer. The
112 GPU runs processed 110,448 source targets in 24,612 launches and
110,464 receive targets in 27,036 launches. Eight interrupted transfers
reauthenticated sequence zero with an explicit replay marker, accounting
for exactly 16 extra targets. The sink kept one archived copy each.

## Standard transfers

Each cell gives a median of three runs. The range gives minimum and
maximum MiB/s. Percentages and wins use the current sweep's Rust CPU
arm at the same size and contact. RX/group gives actual records per
receive launch, including EOF and verified replays. All builds ran
serially in rotating order.

| KiB | Contact | Build | MiB/s | vs CPU | Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | live | C | 2.430 | +2.3% | 3 | 2.421–2.451 | 144.6 | 13.171 | 13.577 | 73.3 | 0.3019 | - | - |
| 16 | live | Rust CPU | 2.376 | - | - | 2.344–2.394 | 46.6 | 13.469 | 13.575 | 21.7 | 0.0919 | - | - |
| 16 | live | GPU 1 | 2.318 | -2.4% | 1 | 2.267–2.369 | 41.4 | 13.802 | 13.803 | 27.2 | 0.1147 | - | 1.00 |
| 16 | live | GPU 4 | 2.330 | -1.9% | 1 | 2.239–2.380 | 52.3 | 13.734 | 13.839 | 24.8 | 0.1062 | - | 3.20 |
| 16 | live | GPU 16 | 2.410 | +1.4% | 2 | 2.279–2.456 | 47.1 | 13.279 | 13.383 | 24.0 | 0.0997 | - | 7.91 |
| 16 | gap | C | 1.341 | -7.8% | 0 | 1.327–1.435 | 145.8 | 23.865 | 24.275 | 52.3 | 0.3897 | 13.491 | - |
| 16 | gap | Rust CPU | 1.455 | - | - | 1.397–1.466 | 42.2 | 21.993 | 21.994 | 12.6 | 0.0869 | 11.945 | - |
| 16 | gap | GPU 1 | 1.426 | -2.0% | 1 | 1.404–1.427 | 42.0 | 22.446 | 22.553 | 16.5 | 0.1163 | 12.392 | 1.00 |
| 16 | gap | GPU 4 | 1.408 | -3.2% | 1 | 1.397–1.436 | 41.9 | 22.729 | 22.730 | 15.1 | 0.1062 | 12.681 | 3.19 |
| 16 | gap | GPU 16 | 1.412 | -2.9% | 1 | 1.403–1.418 | 47.1 | 22.661 | 22.662 | 13.9 | 0.0988 | 12.624 | 7.91 |
| 64 | live | C | 7.433 | -14.3% | 0 | 7.271–7.464 | 113.5 | 4.305 | 4.713 | 106.2 | 0.1434 | - | - |
| 64 | live | Rust CPU | 8.674 | - | - | 8.515–8.835 | 52.3 | 3.689 | 3.690 | 33.6 | 0.0394 | - | - |
| 64 | live | GPU 1 | 8.760 | +1.0% | 2 | 8.532–8.775 | 57.4 | 3.653 | 3.751 | 38.4 | 0.0444 | - | 1.00 |
| 64 | live | GPU 4 | 8.317 | -4.1% | 1 | 8.059–8.588 | 46.7 | 3.848 | 3.849 | 37.0 | 0.0434 | - | 3.17 |
| 64 | live | GPU 16 | 8.354 | -3.7% | 0 | 7.938–8.811 | 93.8 | 3.831 | 3.832 | 35.8 | 0.0428 | - | 7.66 |
| 64 | gap | C | 2.106 | -10.3% | 0 | 2.100–2.124 | 134.3 | 15.198 | 15.605 | 51.1 | 0.2428 | 4.839 | - |
| 64 | gap | Rust CPU | 2.348 | - | - | 2.246–2.392 | 41.9 | 13.631 | 13.734 | 9.8 | 0.0416 | 3.578 | - |
| 64 | gap | GPU 1 | 2.360 | +0.5% | 2 | 2.355–2.365 | 41.5 | 13.562 | 13.588 | 11.7 | 0.0497 | 3.509 | 1.00 |
| 64 | gap | GPU 4 | 2.344 | -0.2% | 1 | 2.278–2.372 | 47.2 | 13.654 | 13.655 | 11.2 | 0.0491 | 3.601 | 3.15 |
| 64 | gap | GPU 16 | 2.334 | -0.6% | 1 | 2.294–2.369 | 47.2 | 13.713 | 13.817 | 10.5 | 0.0453 | 3.654 | 7.66 |
| 256 | live | C | 15.848 | -26.3% | 0 | 14.625–16.481 | 129.1 | 2.019 | 2.427 | 137.7 | 0.0897 | - | - |
| 256 | live | Rust CPU | 21.510 | - | - | 21.053–22.903 | 78.1 | 1.488 | 1.489 | 58.7 | 0.0275 | - | - |
| 256 | live | GPU 1 | 21.898 | +1.8% | 2 | 21.588–22.801 | 93.7 | 1.461 | 1.507 | 67.7 | 0.0309 | - | 1.00 |
| 256 | live | GPU 4 | 22.294 | +3.6% | 2 | 22.145–22.512 | 93.8 | 1.435 | 1.446 | 66.1 | 0.0294 | - | 3.00 |
| 256 | live | GPU 16 | 21.776 | +1.2% | 1 | 19.588–22.830 | 99.5 | 1.470 | 1.471 | 66.0 | 0.0303 | - | 6.79 |
| 256 | gap | C | 2.456 | -13.6% | 0 | 2.440–2.464 | 108.2 | 13.030 | 13.436 | 46.1 | 0.1875 | 2.702 | - |
| 256 | gap | Rust CPU | 2.842 | - | - | 2.818–2.842 | 52.3 | 11.260 | 11.261 | 7.3 | 0.0256 | 1.200 | - |
| 256 | gap | GPU 1 | 2.778 | -2.2% | 0 | 2.764–2.784 | 52.1 | 11.517 | 11.518 | 9.8 | 0.0353 | 1.454 | 1.00 |
| 256 | gap | GPU 4 | 2.781 | -2.1% | 0 | 2.768–2.797 | 47.0 | 11.505 | 11.544 | 9.2 | 0.0331 | 1.446 | 2.95 |
| 256 | gap | GPU 16 | 2.797 | -1.6% | 0 | 2.784–2.801 | 51.8 | 11.439 | 11.440 | 9.1 | 0.0328 | 1.370 | 6.14 |
| 1024 | live | C | 18.455 | -51.3% | 0 | 17.239–18.956 | 217.6 | 1.734 | 2.145 | 151.7 | 0.0847 | - | - |
| 1024 | live | Rust CPU | 37.874 | - | - | 35.034–40.213 | 178.1 | 0.845 | 0.898 | 98.2 | 0.0266 | - | - |
| 1024 | live | GPU 1 | 37.030 | -2.2% | 1 | 36.513–38.074 | 192.6 | 0.864 | 0.944 | 103.8 | 0.0284 | - | 1.00 |
| 1024 | live | GPU 4 | 36.050 | -4.8% | 1 | 28.331–36.504 | 193.3 | 0.888 | 0.993 | 108.4 | 0.0297 | - | 2.54 |
| 1024 | live | GPU 16 | 34.066 | -10.1% | 1 | 31.933–36.213 | 204.7 | 0.939 | 0.940 | 106.4 | 0.0294 | - | 4.12 |
| 1024 | gap | C | 2.749 | -6.9% | 0 | 2.500–2.754 | 160.3 | 11.639 | 12.047 | 46.6 | 0.1762 | 1.254 | - |
| 1024 | gap | Rust CPU | 2.953 | - | - | 2.952–2.956 | 78.1 | 10.837 | 10.930 | 7.5 | 0.0253 | 0.751 | - |
| 1024 | gap | GPU 1 | 2.925 | -0.9% | 0 | 2.901–2.931 | 73.3 | 10.941 | 11.045 | 8.8 | 0.0300 | 0.867 | 1.00 |
| 1024 | gap | GPU 4 | 2.929 | -0.8% | 0 | 2.928–2.938 | 72.7 | 10.927 | 11.032 | 8.6 | 0.0294 | 0.836 | 2.43 |
| 1024 | gap | GPU 16 | 2.912 | -1.4% | 0 | 2.902–2.918 | 72.9 | 10.991 | 11.071 | 8.7 | 0.0300 | 0.906 | 4.12 |

## Checksummed application transfers

Each row is a single measurement. The first rate uses eight 1 MiB
application payloads divided by mission plus warmed encode and verify
times. The mission rate counts 8,389,064 framed bytes padded to the next
segment boundary and excludes application times. Controller staging and
reassembly are outside both clocks. GPU builds also performed two CRC
encode and eight CRC verification launches.

At 1 MiB, GPU cap 1 achieved 24.897 MiB/s against Rust CPU's 21.802
MiB/s live. The application stages took 15.43 ms on GPU and 44.93 ms
on CPU. The GPU mission itself was also quicker in that single run.
With only nine padded data records and one EOF at that size, a group
of 16 is impossible. The 14.2% serial lead includes CRC acceleration
and trial variation. It does not establish an AES crossover.

| KiB | Contact | Build | MiB/s | vs CPU | Mission MiB/s | Encode ms | Verify ms | Recovery s |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | live | C | 2.258 | -5.3% | 2.348 | 69.94 | 60.45 | - |
| 16 | live | Rust CPU | 2.383 | - | 2.420 | 27.78 | 17.57 | - |
| 16 | live | GPU 1 | 2.336 | -2.0% | 2.351 | 11.59 | 3.54 | - |
| 16 | live | GPU 4 | 2.267 | -4.9% | 2.283 | 14.97 | 2.72 | - |
| 16 | live | GPU 16 | 2.259 | -5.2% | 2.273 | 11.75 | 2.65 | - |
| 16 | gap | C | 0.585 | -2.5% | 0.592 | 68.84 | 59.55 | 3.173 |
| 16 | gap | Rust CPU | 0.600 | - | 0.603 | 27.74 | 17.62 | 3.244 |
| 16 | gap | GPU 1 | 0.596 | -0.8% | 0.598 | 12.51 | 4.09 | 3.356 |
| 16 | gap | GPU 4 | 0.606 | +1.0% | 0.608 | 11.50 | 2.99 | 3.134 |
| 16 | gap | GPU 16 | 0.600 | -0.1% | 0.602 | 11.53 | 3.16 | 3.260 |
| 64 | live | C | 5.876 | -23.0% | 6.543 | 69.41 | 59.77 | - |
| 64 | live | Rust CPU | 7.635 | - | 8.048 | 27.78 | 18.28 | - |
| 64 | live | GPU 1 | 7.597 | -0.5% | 7.777 | 13.09 | 3.26 | - |
| 64 | live | GPU 4 | 7.529 | -1.4% | 7.705 | 12.60 | 3.58 | - |
| 64 | live | GPU 16 | 7.221 | -5.4% | 7.378 | 11.99 | 3.13 | - |
| 64 | gap | C | 0.682 | -5.8% | 0.695 | 68.58 | 58.32 | 1.248 |
| 64 | gap | Rust CPU | 0.725 | - | 0.733 | 27.34 | 18.10 | 0.943 |
| 64 | gap | GPU 1 | 0.722 | -0.3% | 0.729 | 11.39 | 3.07 | 1.005 |
| 64 | gap | GPU 4 | 0.723 | -0.1% | 0.730 | 12.45 | 2.96 | 0.978 |
| 64 | gap | GPU 16 | 0.723 | -0.2% | 0.730 | 12.05 | 3.03 | 0.985 |
| 256 | live | C | 11.769 | -31.4% | 14.962 | 68.62 | 59.73 | - |
| 256 | live | Rust CPU | 17.158 | - | 19.543 | 26.36 | 17.76 | - |
| 256 | live | GPU 1 | 18.463 | +7.6% | 19.746 | 12.16 | 3.35 | - |
| 256 | live | GPU 4 | 17.207 | +0.3% | 18.365 | 12.67 | 3.04 | - |
| 256 | live | GPU 16 | 17.600 | +2.6% | 18.790 | 12.11 | 3.36 | - |
| 256 | gap | C | 0.701 | -8.0% | 0.731 | 67.90 | 62.17 | 0.923 |
| 256 | gap | Rust CPU | 0.761 | - | 0.789 | 27.58 | 17.85 | 0.405 |
| 256 | gap | GPU 1 | 0.757 | -0.6% | 0.782 | 13.31 | 3.53 | 0.494 |
| 256 | gap | GPU 4 | 0.762 | +0.1% | 0.787 | 11.08 | 2.92 | 0.434 |
| 256 | gap | GPU 16 | 0.762 | +0.1% | 0.787 | 12.25 | 2.68 | 0.420 |
| 1024 | live | C | 12.409 | -43.1% | 17.429 | 68.92 | 59.39 | - |
| 1024 | live | Rust CPU | 21.802 | - | 27.950 | 27.33 | 17.60 | - |
| 1024 | live | GPU 1 | 24.897 | +14.2% | 29.422 | 12.61 | 2.82 | - |
| 1024 | live | GPU 4 | 22.404 | +2.8% | 26.330 | 12.41 | 2.85 | - |
| 1024 | live | GPU 16 | 22.392 | +2.7% | 26.257 | 11.45 | 3.05 | - |
| 1024 | gap | C | 0.706 | -7.8% | 0.804 | 68.49 | 60.87 | 0.814 |
| 1024 | gap | Rust CPU | 0.766 | - | 0.865 | 28.22 | 17.50 | 0.316 |
| 1024 | gap | GPU 1 | 0.767 | +0.2% | 0.864 | 12.66 | 2.78 | 0.320 |
| 1024 | gap | GPU 4 | 0.767 | +0.2% | 0.864 | 12.45 | 2.93 | 0.337 |
| 1024 | gap | GPU 16 | 0.768 | +0.3% | 0.865 | 11.91 | 3.37 | 0.314 |

## Method and reproduction

The [original sweep method](wsl-gpu-segments.md#workload-and-interpretation)
applies with the same Ubuntu 22.04.5 WSL2 host, CUDA driver 621.14,
Rust 1.96.0, Clang 14, compiler flags, disposable C build profile,
fixture and timing boundaries. Only the optional Rust GPU AES-GCM
backend changed in the measured binaries. Pre-provisioned endpoint keys
protected every mission with AES-256-GCM and HMAC-SHA-512. Use this
experimental path only with trusted software keys, host, driver and GPU.
The GPU sees plaintext and expanded keys. No FIPS validation is implied.

Five processes used four loopback STCP links and persistent SQLite custody.
C used one-second retransmission and custody signal timers. Rust retried
failed forwards after one second, with the separate ten-second I/O timeout.
Rust retained its 16-frame source transaction limit and last-hop window.
The GPU cap is the number of bundles per launch. Cap 1 still groups two
independently authenticated targets. Active receiver groups can be smaller.

The controller stopped relay 4 after first publication in each gap trial,
released the rest of the input, checked offline custody, restarted relay 3
and verified retained IDs. Relay 4 stayed down for at least ten seconds.
Throughput and EOF run from release through verified completion. Recovery
starts when the controller requests relay 4's restart. Drain ends at the
start of six continuous seconds of empty custody. CPU % sums user and
system time over the five mission processes through EOF, including stopped
generations. One logical core is 100%. GPU execution time, energy and
application codec CPU are excluded.

Use the [prerequisites](wsl-gpu-segments.md#reproduce-on-ubuntu-wsl)
with the linked Rust checkout and a clean shell. Use private Linux storage
for all temporary keys, application data and archives.

```bash
umask 077
export OUT="$(mktemp -d /tmp/secure-optimized.XXXXXXXX)"
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
export RUSTUP_TOOLCHAIN=1.96.0 CUDA_CLANG=clang++-14
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
unset CCS_TRACE BPLIB_ORBIT_PROBE
GPU_GCM=batch LARGE_SEGMENTS=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
python3 scripts/run_segment_sweep.py "$OUT"
python3 scripts/run_segment_sweep.py --confirm "$OUT"
python3 scripts/run_segment_sweep.py --confirm-batch 4 --port 27500 "$OUT"
python3 scripts/audit_secure_gcm.py "$RUST_REPO" "$OUT"
```

Use the following commands to validate the published CSVs and regenerate
the four detailed tables. For a new run, use `sweep.csv`, `sweep-x25.csv`,
`confirm.csv` and `confirm-4.csv` in `$OUT` in the same order.

```bash
python3 scripts/report_segment_sweep.py docs/wsl-gpu-optimized.csv
python3 scripts/report_segment_sweep.py --nested docs/wsl-gpu-optimized-x25.csv
python3 scripts/report_segment_sweep.py --confirm docs/wsl-gpu-optimized-confirm.csv
python3 scripts/report_segment_sweep.py --confirm-batch 4 docs/wsl-gpu-optimized-confirm-4.csv
```
