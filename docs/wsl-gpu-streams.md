# Asynchronous CUDA streams on five encrypted DTN nodes

21 December 2026 UTC · [Standard CSV](wsl-gpu-streams.csv) · [Application CSV](wsl-gpu-streams-x25.csv) · [Cap 1 confirmation](wsl-gpu-streams-confirm.csv) · [Cap 4 confirmation](wsl-gpu-streams-confirm-4.csv) · [GPU stream pairs](wsl-gpu-streams-pairs.csv)

The [Rust backend and hardware measurements](https://github.com/banderson777/bpsec-bplib-rust/blob/5ac936d1606ed71eaa69186f251f539ce7595033/docs/gpu-gcm-streams.md)
showed overlapping transfer and kernel intervals in all 128 diagnostic
observations. In the separate provider sweep, groups that split across
two streams took 5.5–9.4% less time to seal and 2.4–11.6% less time to
open. End-to-end delivery includes CPU authentication, custody, disk I/O
and forwarding. The largest **live standard** GPU lead over Rust CPU
was 3.9% at 64 KiB and cap 16. This is a comparison between entire
builds. The separate GPU pairs test the effect of changing only stream
count.

## Standard results at a glance

Each standard trial carried the same 32 MiB fixture plus a protected
EOF. These are medians of three live transfers per configuration. The
fastest GPU cap was selected after measuring the three candidates, which
favors GPU. Wins count paired rounds faster than Rust CPU.

| Segment | C MiB/s | Rust CPU MiB/s | Best GPU MiB/s | GPU cap | GPU vs Rust CPU | Wins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 KiB | 2.275 | 2.211 | 2.206 | 4 | −0.3% | 1/3 |
| 64 KiB | 6.513 | 7.328 | 7.612 | 16 | +3.9% | 3/3 |
| 256 KiB | 16.055 | 22.957 | 23.204 | 16 | +1.1% | 2/3 |
| 1 MiB | 18.850 | 37.557 | 38.108 | 1 | +1.5% | 1/3 |

At 64 KiB the GPU cap 16 live range was 7.539–7.671 MiB/s versus
7.230–7.495 on Rust CPU. The GPU build took 67.6 ms to publish the first
segment and used 0.0434 CPU seconds per MiB, versus 52.4 ms and 0.0400
on CPU. A throughput lead can come with higher latency and CPU cost.

Rust CPU won all 18 interrupted comparisons at 256 KiB and 1 MiB.
At 1 MiB it finished 0.753 s after relay restart, versus 0.853 s for
the fastest GPU recovery (cap 4) and 2.233 s on C. The fixed outage
makes differences in gap throughput appear smaller.

## One versus two GPU streams

**Keep two streams opt-in.** We alternated order within eight additional
live pairs, using identical binaries, the same 32 MiB fixture, 1 MiB
segments and cap 1. Each GPU call still handled the payload and BIB.
With two streams every data record split, while the EOF stayed on one
stream. Each endpoint reported 65 physical launches per two-stream
transfer and 33 per single-stream transfer.

| Streams | MiB/s | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Wins |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 37.836 | 32.759–39.064 | 182.9 | 0.846 | 0.891 | 108.2 | 0.0286 | 3/8 |
| 2 | 37.785 | 35.170–38.792 | 191.1 | 0.847 | 0.932 | 109.8 | 0.0289 | 5/8 |

Two streams won five pairs, but the median rate was 0.13% lower and
the ranges overlapped. Median first publication took 8.2 ms longer.
There was no clear end-to-end gain for this workload. The 64 KiB cap 16
result above warrants a separate matched study before changing defaults.
The 1 MiB pairs do not isolate the effect at other sizes or during outages.

## Actual stream use

Totals for the 120 standard trials, grouped by size and GPU cap and
combining both contacts. Each nonempty logical group launches one
kernel, plus one if split. A cap is an upper bound on bundles in one
logical group. Two streams share a group of at least 1 MiB of combined
target data. They never wait for more input to reach that threshold.

| KiB | Cap | TX groups | TX split | RX groups | RX split |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 1 | 12294 | 0 | 12296 | 0 |
| 16 | 4 | 3078 | 0 | 3850 | 0 |
| 16 | 16 | 774 | 0 | 1555 | 0 |
| 64 | 1 | 3078 | 0 | 3080 | 0 |
| 64 | 4 | 774 | 0 | 978 | 0 |
| 64 | 16 | 198 | 189 | 405 | 0 |
| 256 | 1 | 774 | 0 | 774 | 0 |
| 256 | 4 | 198 | 189 | 259 | 140 |
| 256 | 16 | 54 | 48 | 122 | 51 |
| 1024 | 1 | 198 | 192 | 199 | 193 |
| 1024 | 4 | 54 | 51 | 78 | 77 |
| 1024 | 16 | 18 | 15 | 52 | 52 |

At 64 KiB and cap 16, 189 of 198 source groups split and none of the
405 receive groups did. At 1 MiB all groups containing at least one
data record split. Shorter receiver groups explain why setting the same
cap at both endpoints does not ensure identical launch counts.

## Integrity and custody

The 192-transfer comparison and 16 matched GPU controls all passed.
The 80 outage trials verified retained custody and no traffic across a
stopped relay. Each run checked byte-exact output, receipts, sustained
drain, SQLite integrity and absence of payload key files on relays.
The 32 C runs had zero logged custody sequence lookup errors.

The independent Python reference peer verified 176 Rust archives against
their original inputs, checking 75,536 records, 151,072 GCM tags,
75,536 integrity blocks and IV uniqueness per transfer. Across 128 GPU
runs the source transformed 111,504 targets in 26,399 launches, including
1,259 split groups. The receiver transformed 111,520 targets in 28,587
launches, including 1,011 split groups. Eight interrupted runs logged
an authenticated replay of the first record. Each contributed two extra
receive targets with one unique archived copy.

## 256 KiB follow-ups

These repeat the previous study's eight alternating pairs at each cap.
At cap 1 neither endpoint split a group. At cap 4 every full group of
four data records qualified. The GPU cap 4 median was 1.2% higher,
although GPU won just two of eight pairs. The CPU baseline was separate
for each cap. We kept these runs separate from the primary matrix.

### Cap 1

| KiB | Contact | Build | MiB/s | vs CPU | Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 256 | live | Rust CPU | 22.205 | - | - | 21.426–23.023 | 83.6 | 1.441 | 1.443 | 60.7 | 0.0275 | - | - |
| 256 | live | GPU 1 | 21.572 | -2.9% | 1 | 20.372–22.048 | 99.1 | 1.483 | 1.559 | 68.3 | 0.0316 | - | 1.00 |

### Cap 4

| KiB | Contact | Build | MiB/s | vs CPU | Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 256 | live | Rust CPU | 22.390 | - | - | 21.358–23.011 | 83.4 | 1.430 | 1.456 | 61.2 | 0.0272 | - | - |
| 256 | live | GPU 4 | 22.667 | +1.2% | 2 | 19.901–23.086 | 94.0 | 1.412 | 1.460 | 66.9 | 0.0298 | - | 3.00 |

## Standard trials

Medians of three rounds, with minimum and maximum throughput. The GPU
number is the bundle cap. Percentages and wins compare to Rust CPU
within each size and contact mode. RX/group uses logical groups, with
any authenticated replays and EOF included.

| KiB | Contact | Build | MiB/s | vs CPU | Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | live | C | 2.275 | +2.9% | 3 | 1.854–2.302 | 129.0 | 14.067 | 14.473 | 69.2 | 0.3041 | - | - |
| 16 | live | Rust CPU | 2.211 | - | - | 1.703–2.239 | 52.3 | 14.471 | 14.577 | 20.6 | 0.0934 | - | - |
| 16 | live | GPU 1 | 2.166 | -2.0% | 0 | 1.670–2.206 | 57.3 | 14.772 | 14.773 | 24.6 | 0.1178 | - | 1.00 |
| 16 | live | GPU 4 | 2.206 | -0.3% | 1 | 1.895–2.231 | 57.4 | 14.507 | 14.508 | 23.5 | 0.1081 | - | 3.19 |
| 16 | live | GPU 16 | 2.183 | -1.3% | 1 | 2.166–2.209 | 52.5 | 14.657 | 14.658 | 22.6 | 0.1037 | - | 7.91 |
| 16 | gap | C | 1.315 | -4.9% | 1 | 1.300–1.438 | 140.0 | 24.326 | 24.733 | 51.3 | 0.3900 | 14.001 | - |
| 16 | gap | Rust CPU | 1.383 | - | - | 1.351–1.390 | 41.8 | 23.137 | 23.138 | 12.2 | 0.0884 | 13.078 | - |
| 16 | gap | GPU 1 | 1.330 | -3.9% | 0 | 1.322–1.342 | 46.7 | 24.066 | 24.067 | 16.1 | 0.1216 | 14.012 | 1.00 |
| 16 | gap | GPU 4 | 1.362 | -1.5% | 1 | 1.351–1.374 | 41.8 | 23.496 | 23.602 | 14.8 | 0.1084 | 13.443 | 3.19 |
| 16 | gap | GPU 16 | 1.346 | -2.6% | 0 | 1.346–1.368 | 36.6 | 23.766 | 23.767 | 13.8 | 0.1013 | 13.715 | 7.91 |
| 64 | live | C | 6.513 | -11.1% | 0 | 6.447–6.610 | 139.2 | 4.913 | 5.320 | 96.9 | 0.1481 | - | - |
| 64 | live | Rust CPU | 7.328 | - | - | 7.230–7.495 | 52.4 | 4.367 | 4.368 | 29.1 | 0.0400 | - | - |
| 64 | live | GPU 1 | 7.335 | +0.1% | 2 | 7.236–7.483 | 62.3 | 4.363 | 4.424 | 33.5 | 0.0462 | - | 1.00 |
| 64 | live | GPU 4 | 7.231 | -1.3% | 2 | 6.982–7.787 | 58.1 | 4.425 | 4.426 | 32.8 | 0.0437 | - | 3.15 |
| 64 | live | GPU 16 | 7.612 | +3.9% | 3 | 7.539–7.671 | 67.6 | 4.204 | 4.205 | 33.0 | 0.0434 | - | 7.54 |
| 64 | gap | C | 2.076 | -9.2% | 0 | 2.028–2.117 | 128.9 | 15.412 | 15.820 | 46.8 | 0.2213 | 5.070 | - |
| 64 | gap | Rust CPU | 2.285 | - | - | 2.270–2.329 | 42.0 | 14.002 | 14.099 | 9.4 | 0.0403 | 3.946 | - |
| 64 | gap | GPU 1 | 2.254 | -1.4% | 1 | 2.250–2.273 | 41.4 | 14.199 | 14.223 | 12.3 | 0.0544 | 4.146 | 1.00 |
| 64 | gap | GPU 4 | 2.262 | -1.0% | 1 | 2.240–2.348 | 42.2 | 14.144 | 14.145 | 11.3 | 0.0500 | 4.085 | 3.15 |
| 64 | gap | GPU 16 | 2.290 | +0.2% | 2 | 2.250–2.373 | 46.9 | 13.971 | 14.075 | 10.7 | 0.0459 | 3.917 | 7.66 |
| 256 | live | C | 16.055 | -30.1% | 0 | 15.967–16.633 | 134.2 | 1.993 | 2.400 | 144.5 | 0.0900 | - | - |
| 256 | live | Rust CPU | 22.957 | - | - | 22.626–24.037 | 83.2 | 1.394 | 1.496 | 61.6 | 0.0259 | - | - |
| 256 | live | GPU 1 | 22.361 | -2.6% | 1 | 22.316–23.934 | 88.6 | 1.431 | 1.432 | 68.3 | 0.0303 | - | 1.00 |
| 256 | live | GPU 4 | 22.756 | -0.9% | 1 | 22.600–23.843 | 93.5 | 1.406 | 1.417 | 69.2 | 0.0306 | - | 3.00 |
| 256 | live | GPU 16 | 23.204 | +1.1% | 2 | 23.008–23.571 | 94.0 | 1.379 | 1.463 | 68.5 | 0.0291 | - | 6.45 |
| 256 | gap | C | 2.454 | -13.3% | 0 | 2.453–2.481 | 118.7 | 13.042 | 13.450 | 39.0 | 0.1591 | 2.684 | - |
| 256 | gap | Rust CPU | 2.831 | - | - | 2.824–2.842 | 46.6 | 11.301 | 11.303 | 7.1 | 0.0250 | 1.247 | - |
| 256 | gap | GPU 1 | 2.790 | -1.5% | 0 | 2.789–2.802 | 46.6 | 11.469 | 11.522 | 9.9 | 0.0356 | 1.404 | 1.00 |
| 256 | gap | GPU 4 | 2.811 | -0.7% | 0 | 2.806–2.816 | 51.7 | 11.382 | 11.384 | 8.7 | 0.0309 | 1.334 | 3.00 |
| 256 | gap | GPU 16 | 2.789 | -1.5% | 0 | 2.787–2.823 | 52.1 | 11.475 | 11.578 | 8.5 | 0.0303 | 1.412 | 6.14 |
| 1024 | live | C | 18.850 | -49.8% | 0 | 17.885–19.439 | 186.4 | 1.698 | 2.103 | 154.3 | 0.0819 | - | - |
| 1024 | live | Rust CPU | 37.557 | - | - | 37.160–40.377 | 177.3 | 0.852 | 0.862 | 99.9 | 0.0256 | - | - |
| 1024 | live | GPU 1 | 38.108 | +1.5% | 1 | 36.720–38.119 | 187.7 | 0.840 | 0.841 | 103.6 | 0.0272 | - | 1.00 |
| 1024 | live | GPU 4 | 37.349 | -0.6% | 1 | 36.601–38.351 | 203.6 | 0.857 | 0.858 | 104.1 | 0.0284 | - | 2.54 |
| 1024 | live | GPU 16 | 36.113 | -3.8% | 0 | 35.833–37.800 | 208.6 | 0.886 | 0.894 | 104.1 | 0.0288 | - | 3.67 |
| 1024 | gap | C | 2.541 | -14.0% | 0 | 2.531–2.703 | 134.2 | 12.591 | 12.998 | 40.2 | 0.1572 | 2.233 | - |
| 1024 | gap | Rust CPU | 2.954 | - | - | 2.944–2.960 | 73.9 | 10.832 | 10.935 | 7.5 | 0.0253 | 0.753 | - |
| 1024 | gap | GPU 1 | 2.917 | -1.3% | 0 | 2.822–2.944 | 82.8 | 10.971 | 11.077 | 8.7 | 0.0297 | 0.892 | 1.00 |
| 1024 | gap | GPU 4 | 2.927 | -0.9% | 0 | 2.926–2.928 | 72.4 | 10.932 | 11.036 | 8.4 | 0.0288 | 0.853 | 2.54 |
| 1024 | gap | GPU 16 | 2.920 | -1.1% | 0 | 2.918–2.923 | 72.5 | 10.958 | 10.968 | 8.8 | 0.0300 | 0.872 | 4.12 |

## Checksummed application trials

One observation per configuration. The first throughput column uses
eight 1 MiB application payloads divided by mission time plus warmed
application encode and check times. The mission column counts 8,389,064
framed bytes padded to a segment boundary and excludes codec time.
Controller staging and reassembly are excluded from both clocks.
GPU cases also used two encode and eight receive CRC launches.

At 1 MiB with cap 16 the GPU serial rate was 24.140 MiB/s versus
22.794 on CPU. GPU application stages took 15.32 ms versus 45.11 ms.
The encrypted mission itself was slower at 28.473 versus 29.425 MiB/s.
This result combines CRC acceleration with mission timing and does not
establish a gain from concurrent AES execution alone.

| KiB | Contact | Build | MiB/s | vs CPU | Mission MiB/s | Encode ms | Verify ms | Recovery s |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | live | C | 2.244 | -2.6% | 2.332 | 67.43 | 59.93 | - |
| 16 | live | Rust CPU | 2.304 | - | 2.340 | 27.96 | 18.03 | - |
| 16 | live | GPU 1 | 2.175 | -5.6% | 2.191 | 17.09 | 2.83 | - |
| 16 | live | GPU 4 | 2.242 | -2.7% | 2.257 | 13.11 | 2.93 | - |
| 16 | live | GPU 16 | 2.334 | +1.3% | 2.349 | 11.46 | 3.26 | - |
| 16 | gap | C | 0.594 | -2.0% | 0.601 | 67.16 | 59.77 | 2.998 |
| 16 | gap | Rust CPU | 0.606 | - | 0.609 | 27.05 | 17.47 | 3.105 |
| 16 | gap | GPU 1 | 0.596 | -1.7% | 0.598 | 13.57 | 2.94 | 3.355 |
| 16 | gap | GPU 4 | 0.601 | -0.8% | 0.603 | 11.77 | 2.84 | 3.238 |
| 16 | gap | GPU 16 | 0.602 | -0.7% | 0.604 | 12.14 | 2.68 | 3.211 |
| 64 | live | C | 5.953 | -25.8% | 6.630 | 68.20 | 59.41 | - |
| 64 | live | Rust CPU | 8.019 | - | 8.467 | 27.43 | 18.00 | - |
| 64 | live | GPU 1 | 7.539 | -6.0% | 7.710 | 12.76 | 2.73 | - |
| 64 | live | GPU 4 | 7.806 | -2.7% | 7.988 | 11.88 | 3.64 | - |
| 64 | live | GPU 16 | 8.005 | -0.2% | 8.187 | 11.62 | 2.91 | - |
| 64 | gap | C | 0.685 | -5.6% | 0.698 | 68.46 | 58.86 | 1.218 |
| 64 | gap | Rust CPU | 0.726 | - | 0.734 | 27.53 | 17.56 | 0.922 |
| 64 | gap | GPU 1 | 0.723 | -0.3% | 0.730 | 12.10 | 2.96 | 0.988 |
| 64 | gap | GPU 4 | 0.724 | -0.2% | 0.731 | 12.76 | 3.76 | 0.979 |
| 64 | gap | GPU 16 | 0.726 | +0.1% | 0.733 | 11.61 | 2.93 | 0.947 |
| 256 | live | C | 10.391 | -37.7% | 13.096 | 80.82 | 59.11 | - |
| 256 | live | Rust CPU | 16.678 | - | 18.981 | 26.63 | 18.41 | - |
| 256 | live | GPU 1 | 16.719 | +0.2% | 17.822 | 11.74 | 3.83 | - |
| 256 | live | GPU 4 | 16.562 | -0.7% | 17.596 | 11.18 | 2.99 | - |
| 256 | live | GPU 16 | 16.842 | +1.0% | 18.005 | 12.60 | 4.19 | - |
| 256 | gap | C | 0.702 | -7.9% | 0.732 | 68.11 | 60.02 | 0.900 |
| 256 | gap | Rust CPU | 0.762 | - | 0.789 | 27.36 | 17.92 | 0.395 |
| 256 | gap | GPU 1 | 0.761 | -0.2% | 0.786 | 13.37 | 2.92 | 0.442 |
| 256 | gap | GPU 4 | 0.762 | -0.0% | 0.787 | 14.15 | 2.76 | 0.426 |
| 256 | gap | GPU 16 | 0.762 | -0.0% | 0.787 | 12.08 | 2.90 | 0.425 |
| 1024 | live | C | 11.189 | -50.9% | 15.318 | 67.94 | 59.53 | - |
| 1024 | live | Rust CPU | 22.794 | - | 29.425 | 27.25 | 17.86 | - |
| 1024 | live | GPU 1 | 23.363 | +2.5% | 27.555 | 12.66 | 3.14 | - |
| 1024 | live | GPU 4 | 23.270 | +2.1% | 27.545 | 13.95 | 3.10 | - |
| 1024 | live | GPU 16 | 24.140 | +5.9% | 28.473 | 12.17 | 3.15 | - |
| 1024 | gap | C | 0.706 | -8.0% | 0.804 | 68.56 | 59.56 | 0.779 |
| 1024 | gap | Rust CPU | 0.768 | - | 0.867 | 28.32 | 17.66 | 0.306 |
| 1024 | gap | GPU 1 | 0.766 | -0.2% | 0.863 | 12.14 | 5.46 | 0.336 |
| 1024 | gap | GPU 4 | 0.764 | -0.4% | 0.861 | 13.78 | 2.93 | 0.360 |
| 1024 | gap | GPU 16 | 0.768 | -0.0% | 0.865 | 11.52 | 2.94 | 0.319 |

## Workload and reproduction

This repeats the [previous encrypted comparison](wsl-gpu-optimized.md#method-and-reproduction)
on Ubuntu 22.04.5 under WSL2 with the same Core i7-12700, GeForce RTX
3070 Ti, NVIDIA driver 621.14, Rust 1.96.0 and Clang 14. C used the
unchanged disposable large-segment build. Rust CPU and GPU shared the
16-record source transaction limit and 16-frame last-hop window. The
five processes used four loopback STCP links, fresh provisioned keys,
AES-256-GCM, HMAC-SHA-512 and SQLite custody. No PQ handshake was used.
Rust ACK1 assumes a trusted link. The optional GPU backend exposes
software keys and plaintext to the driver and device. These are lab
measurements without FIPS validation or flight qualification.

C retained one-second retransmission and custody signal timers. Rust
retried failed forwards after one second, separately from its ten-second
I/O deadline. Gap runs stopped relay 4 after first publication, released
the remaining input, restarted relay 3 with pending custody and verified
retained IDs. Relay 4 remained offline for at least ten seconds. Throughput
includes the outage. Recovery measures the interval from the request to
restart relay 4 through verified EOF. Release starts the clock for first
segment, EOF and the beginning of sustained drain. Six seconds of empty
custody confirm drain outside the measured intervals.

CPU % sums user and system time for all five mission processes, including
stopped generations, from release through EOF. One logical CPU is 100%.
The controller, application codecs, device execution time and energy are
excluded. All trials ran serially. We retained slow runs as well as fast
ones. Compare builds within this run. The workstation's performance
varies between sessions even for the unchanged C and CPU controls.

Use the [prerequisites](wsl-gpu-segments.md#reproduce-on-ubuntu-wsl) and
linked Rust revision with a clean shell, initialized submodules and private
Linux storage. The integration driver sets process-specific options.
`GPU_GCM=batch` still selects the previous one-stream path. The new
`GPU_GCM=streams` selects the same features and enables two streams
for GPU endpoints. Do not export `BPNODE_*` variables in the controller.

```bash
umask 077
export OUT="$(mktemp -d /tmp/secure-streams.XXXXXXXX)"
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
export RUSTUP_TOOLCHAIN=1.96.0 CUDA_CLANG=clang++-14
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
unset CCS_TRACE BPLIB_ORBIT_PROBE
GPU_GCM=streams LARGE_SEGMENTS=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
python3 scripts/run_segment_sweep.py "$OUT"
python3 scripts/run_segment_sweep.py --confirm "$OUT"
python3 scripts/run_segment_sweep.py --confirm-batch 4 --port 27500 "$OUT"
python3 scripts/compare_streams.py --build "$OUT"
python3 scripts/audit_secure_gcm.py "$RUST_REPO" "$OUT"
```

Recheck the public measurements with the following commands. New runs
use `sweep.csv`, `sweep-x25.csv`, `confirm.csv`, `confirm-4.csv` and
`stream-pairs.csv` in `$OUT` in that order. Keep the private run trees
and keys out of published data.

```bash
python3 scripts/report_segment_sweep.py docs/wsl-gpu-streams.csv
python3 scripts/report_segment_sweep.py --nested docs/wsl-gpu-streams-x25.csv
python3 scripts/report_segment_sweep.py --confirm docs/wsl-gpu-streams-confirm.csv
python3 scripts/report_segment_sweep.py --confirm-batch 4 docs/wsl-gpu-streams-confirm-4.csv
python3 scripts/compare_streams.py --csv docs/wsl-gpu-streams-pairs.csv
```
