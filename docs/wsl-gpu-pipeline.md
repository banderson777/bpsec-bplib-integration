# Host pipeline performance on five encrypted DTN nodes

21 December 2026 UTC · [Standard](wsl-gpu-pipeline.csv) · [Application](wsl-gpu-pipeline-x25.csv) · [Cap 1](wsl-gpu-pipeline-confirm.csv) · [Cap 4](wsl-gpu-pipeline-confirm-4.csv) · [Stream pairs](wsl-gpu-pipeline-pairs.csv) · [Pipeline controls](wsl-gpu-pipeline-controls.csv)

**The four-hop pipeline won all 12 matched GPU pairs.** Median
throughput improved by 263.8% at 16 KiB, 80.4% at 256 KiB and 21.2%
at 1 MiB. Time to first publication also fell at each size. At 16 KiB
the five processes used 48.8% of a CPU during delivery, up from 23.6%,
but consumed 43% fewer CPU seconds per MiB.

**Rust CPU still led the repeated mission tests.** With the same host
changes it delivered the highest median live throughput and shortest
median recovery at every size. Keep CPU as the default on this host.
The strongest case for GPU in these measurements was the separate
application workload with accelerated CRC processing. It needs more
repetitions before choosing a deployment configuration.

[Profiles of the Rust endpoints and relays](https://github.com/banderson777/bpsec-bplib-rust/blob/c7e31a5a51ffbbebf70e3365bc35b3f60a47359f/docs/gpu-pipeline.md)
identified file publication, per-frame SQLite commits and waiting for
ACKs as the next bottlenecks. At 16 KiB in an 8 MiB diagnostic,
publication took 2669 ms and sink admission took 722 ms, compared
with 45 ms to open the protected groups. With the changes, publication
fell to 733 ms and admission to 129 ms. This motivated measuring the
same host changes with both CPU and GPU protection.

## What the host changes bought

Each pair used the same GPU binaries, 32 MiB input, two configured
streams and bundle cap. The order alternated across four live rounds
per size. `pipeline_hops=1` uses the previous final-hop window,
per-record admission at relays and sink, and serial publication.
`pipeline_hops=4` windows all hops, takes ready groups without a fill
delay, commits each group and stages files concurrently. The sink
syncs each new file and both directories before acknowledging data.
The C value is zero. A larger window can raise instantaneous CPU use,
so compare total CPU seconds per MiB as well as utilization.

| KiB | Cap | Windowed hops | MiB/s | Range | Gain | First ms | EOF s | CPU % | CPU s/MiB | Wins |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 16 | 1 | 2.293 | 2.272–2.315 | - | 62.6 | 13.958 | 23.6 | 0.1030 | 0/4 |
| 16 | 16 | 4 | 8.342 | 7.892–8.504 | +263.8% | 42.0 | 3.836 | 48.8 | 0.0586 | 4/4 |
| 256 | 4 | 1 | 23.059 | 23.018–23.174 | - | 88.7 | 1.388 | 69.2 | 0.0300 | 0/4 |
| 256 | 4 | 4 | 41.602 | 41.114–43.518 | +80.4% | 70.6 | 0.769 | 125.4 | 0.0295 | 4/4 |
| 1024 | 1 | 1 | 38.539 | 34.288–39.031 | - | 190.9 | 0.830 | 110.0 | 0.0284 | 0/4 |
| 1024 | 1 | 4 | 46.703 | 46.130–49.232 | +21.2% | 174.6 | 0.685 | 133.9 | 0.0278 | 4/4 |

Gain uses the ratio of median throughput. First measures the time to
first published segment. Wins count matched rounds. These controls
measure the combined changes under continuous contact. They do not
isolate individual changes or establish the effect during an outage.

## C and Rust with continuous contact

Every standard transfer carried 32 MiB plus a protected EOF. These are
medians of three rotating rounds. The GPU entry selects the fastest
median of three caps after measurement, which favors GPU. CPU means
Rust CPU. The last two columns compare the two Rust builds.

| KiB | C MiB/s | CPU MiB/s | GPU MiB/s | GPU cap | GPU vs CPU | GPU wins | First ms CPU / GPU | CPU s/MiB CPU / GPU |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 2.483 | 8.940 | 8.858 | 16 | -0.9% | 1/3 | 36.4 / 36.3 | 0.0519 / 0.0569 |
| 64 | 7.445 | 25.352 | 24.668 | 4 | -2.7% | 1/3 | 37.0 / 47.3 | 0.0312 / 0.0353 |
| 256 | 16.484 | 46.814 | 44.477 | 4 | -5.0% | 0/3 | 73.0 / 73.2 | 0.0250 / 0.0281 |
| 1024 | 19.367 | 48.583 | 46.301 | 1 | -4.7% | 1/3 | 156.9 / 182.6 | 0.0250 / 0.0278 |

At 1 MiB the GPU cap of one was fastest. Its first segment arrived
25.7 ms later than Rust CPU and its CPU cost was 0.0278 versus
0.0250 seconds per MiB. The throughputs overlapped in individual
trials. At 256 KiB, even the fastest GPU observation was below the
slowest Rust CPU observation in these three rounds.

## Interrupted contacts

Here the GPU entry uses the shortest median recovery time, which can
select a different cap. Rates include the ten-second interruption.
The recovery clock starts when the controller requests relay 4 restart.

| KiB | C recovery s | CPU recovery s | GPU recovery s | GPU cap | C MiB/s | CPU MiB/s | GPU MiB/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 12.893 | 3.449 | 4.057 | 16 | 1.377 | 2.373 | 2.268 |
| 64 | 4.746 | 1.159 | 1.287 | 16 | 2.118 | 2.857 | 2.823 |
| 256 | 2.581 | 0.587 | 0.697 | 16 | 2.473 | 3.007 | 2.977 |
| 1024 | 2.376 | 0.647 | 0.709 | 1 | 2.503 | 2.986 | 2.966 |

Rust CPU had the shortest median recovery at all four sizes. At
256 KiB the difference to the fastest GPU setting was 110 ms.
The fixed outage dominates throughput at larger segment sizes.

## Integrity and custody

All 232 transfers passed, including 80 interrupted contacts. The
120 standard, 40 application, 32 confirmation, 16 stream and 24 host
pipeline trials used distinct private run trees. Each checked exact
output and receipts, SQLite integrity, sustained custody drain and
absence of payload key files on relays. Outages verified retained
records through restart and no delivery through a stopped relay.
All 32 native C trials reported zero custody sequence lookup errors.

The independent Python reference peer validated all 200 Rust archives
against the original inputs, including 93,224 records, 186,448 GCM
tags, 93,224 HMAC integrity blocks and per-transfer IV uniqueness.
These include 48 Rust CPU and 152 Rust GPU transfers. GPU sources
processed 146,880 targets in 28,471 launches with 1,771 splits. Sinks
processed 146,902 in 31,684 launches with 1,452 splits. Eleven
interrupted trials replayed the first authenticated record, accounting
for the 22 additional targets. Each archive held one copy per ID.

The Rust workspace and hardware tests, invalid-group and lost-ACK
drivers and Clippy passed. The [Rust regression notes](https://github.com/banderson777/bpsec-bplib-rust/blob/c7e31a5a51ffbbebf70e3365bc35b3f60a47359f/docs/gpu-pipeline.md#regression-checks)
list commands and exclusions. The comparison driver checked the
pipeline activation log for every Rust process generation. The report
validator rejected altered hop counts, windows, stream counts and
archive sizes in negative checks.

## Additional live pairs

### 256 KiB with cap 1

| KiB | Contact | Build | MiB/s | vs CPU | Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 256 | live | Rust CPU | 42.431 | - | - | 41.231–43.284 | 73.1 | 0.754 | 0.766 | 108.0 | 0.0253 | - | - |
| 256 | live | GPU 1 | 39.826 | -6.1% | 0 | 38.901–40.718 | 78.1 | 0.803 | 0.806 | 119.3 | 0.0297 | - | 1.00 |

### 256 KiB with cap 4

| KiB | Contact | Build | MiB/s | vs CPU | Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 256 | live | Rust CPU | 41.235 | - | - | 40.028–42.602 | 73.2 | 0.776 | 0.777 | 105.3 | 0.0255 | - | - |
| 256 | live | GPU 4 | 39.920 | -3.2% | 1 | 37.684–40.718 | 78.4 | 0.802 | 0.803 | 116.9 | 0.0297 | - | 3.00 |

Both sets used eight alternating live pairs. CPU led in 15 of 16
pairs. At cap 1 neither endpoint split a group. At cap 4, full
groups of four data records could use two streams. GPU median
throughput was 6.1% below CPU at cap 1 and 3.2% below CPU at cap 4.
Both builds slowed relative to the main sweep. The repeated pairs
provide a better comparison than rates across separate runs.

### One versus two CUDA streams

Eight alternating GPU pairs at 1 MiB and cap 1 changed only the stream
count. One stream issued 33 launches at each endpoint. Two streams
split each data record and left the EOF whole for 65 launches each.

| Streams | MiB/s | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Wins |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 45.002 | 39.941–47.128 | 174.4 | 0.711 | 0.809 | 129.1 | 0.0283 | 2/8 |
| 2 | 45.232 | 41.688–47.438 | 172.4 | 0.708 | 0.811 | 128.3 | 0.0284 | 6/8 |

Two streams led in six of eight pairs. The median gain was 0.51%
and ranges overlapped. Stream count had little effect on this
particular end-to-end workload.

## Actual stream use

Group counts cover the GPU arms of the 120 standard transfers across
both contact modes. A logical group issues one kernel launch plus a
second when the combined target data reaches 1 MiB. The cap limits
records per group. At 64 KiB and cap 16 the source split 189 of 198
groups while the sink split none of 402. The receiver takes queued
records without waiting for a full group.

| KiB | Cap | TX groups | TX split | RX groups | RX split |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 1 | 12294 | 0 | 12294 | 0 |
| 16 | 4 | 3078 | 0 | 3849 | 0 |
| 16 | 16 | 774 | 0 | 1550 | 0 |
| 64 | 1 | 3078 | 0 | 3079 | 0 |
| 64 | 4 | 774 | 0 | 975 | 0 |
| 64 | 16 | 198 | 189 | 402 | 0 |
| 256 | 1 | 774 | 0 | 775 | 0 |
| 256 | 4 | 198 | 189 | 258 | 143 |
| 256 | 16 | 54 | 48 | 118 | 48 |
| 1024 | 1 | 198 | 192 | 198 | 192 |
| 1024 | 4 | 54 | 51 | 77 | 76 |
| 1024 | 16 | 18 | 15 | 45 | 45 |

## Full standard results

Medians with minimum and maximum throughput. Wins count faster rounds
than the corresponding Rust CPU trial. RX/group includes EOF and
replayed records. Drain marks the beginning of sustained empty custody.

| KiB | Contact | Build | MiB/s | vs CPU | Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | live | C | 2.483 | -72.2% | 0 | 2.476–2.505 | 133.9 | 12.888 | 13.294 | 72.7 | 0.2928 | - | - |
| 16 | live | Rust CPU | 8.940 | - | - | 8.756–9.155 | 36.4 | 3.579 | 3.581 | 45.7 | 0.0519 | - | - |
| 16 | live | GPU 1 | 7.999 | -10.5% | 0 | 7.759–8.436 | 41.8 | 4.001 | 4.002 | 58.2 | 0.0750 | - | 1.00 |
| 16 | live | GPU 4 | 8.232 | -7.9% | 1 | 8.157–8.909 | 36.7 | 3.887 | 3.924 | 52.3 | 0.0600 | - | 3.20 |
| 16 | live | GPU 16 | 8.858 | -0.9% | 1 | 7.930–8.922 | 36.3 | 3.613 | 3.614 | 49.9 | 0.0569 | - | 7.94 |
| 16 | gap | C | 1.377 | -41.9% | 0 | 1.348–1.392 | 113.9 | 23.231 | 23.638 | 50.5 | 0.3675 | 12.893 | - |
| 16 | gap | Rust CPU | 2.373 | - | - | 2.349–2.384 | 26.5 | 13.486 | 13.487 | 11.8 | 0.0503 | 3.449 | - |
| 16 | gap | GPU 1 | 2.235 | -5.8% | 0 | 2.220–2.265 | 36.6 | 14.319 | 14.320 | 18.5 | 0.0831 | 4.276 | 1.00 |
| 16 | gap | GPU 4 | 2.262 | -4.7% | 0 | 2.249–2.275 | 36.4 | 14.147 | 14.148 | 16.2 | 0.0722 | 4.102 | 3.19 |
| 16 | gap | GPU 16 | 2.268 | -4.4% | 0 | 2.266–2.309 | 31.1 | 14.110 | 14.111 | 15.0 | 0.0656 | 4.057 | 7.94 |
| 64 | live | C | 7.445 | -70.6% | 0 | 7.144–7.464 | 119.3 | 4.298 | 4.705 | 103.8 | 0.1394 | - | - |
| 64 | live | Rust CPU | 25.352 | - | - | 24.101–26.129 | 37.0 | 1.262 | 1.263 | 81.7 | 0.0312 | - | - |
| 64 | live | GPU 1 | 23.799 | -6.1% | 1 | 23.198–24.283 | 52.0 | 1.345 | 1.381 | 87.8 | 0.0369 | - | 1.00 |
| 64 | live | GPU 4 | 24.668 | -2.7% | 1 | 22.922–24.854 | 47.3 | 1.297 | 1.298 | 86.3 | 0.0353 | - | 3.15 |
| 64 | live | GPU 16 | 24.356 | -3.9% | 1 | 23.899–25.145 | 46.7 | 1.314 | 1.315 | 84.5 | 0.0344 | - | 7.66 |
| 64 | gap | C | 2.118 | -25.8% | 0 | 2.101–2.145 | 123.9 | 15.106 | 15.516 | 47.2 | 0.2247 | 4.746 | - |
| 64 | gap | Rust CPU | 2.857 | - | - | 2.827–2.860 | 31.4 | 11.202 | 11.306 | 8.3 | 0.0291 | 1.159 | - |
| 64 | gap | GPU 1 | 2.794 | -2.2% | 0 | 2.769–2.796 | 41.7 | 11.454 | 11.549 | 11.7 | 0.0419 | 1.406 | 1.00 |
| 64 | gap | GPU 4 | 2.778 | -2.8% | 0 | 2.776–2.778 | 31.3 | 11.520 | 11.522 | 11.1 | 0.0400 | 1.483 | 3.17 |
| 64 | gap | GPU 16 | 2.823 | -1.2% | 1 | 2.812–2.845 | 36.4 | 11.335 | 11.336 | 10.0 | 0.0356 | 1.287 | 7.66 |
| 256 | live | C | 16.484 | -64.8% | 0 | 15.685–16.937 | 129.1 | 1.941 | 2.346 | 148.7 | 0.0900 | - | - |
| 256 | live | Rust CPU | 46.814 | - | - | 45.757–46.824 | 73.0 | 0.684 | 0.700 | 117.1 | 0.0250 | - | - |
| 256 | live | GPU 1 | 42.498 | -9.2% | 0 | 30.562–44.088 | 73.8 | 0.753 | 0.856 | 130.9 | 0.0306 | - | 1.00 |
| 256 | live | GPU 4 | 44.477 | -5.0% | 0 | 42.272–44.727 | 73.2 | 0.719 | 0.721 | 125.8 | 0.0281 | - | 3.00 |
| 256 | live | GPU 16 | 43.449 | -7.2% | 0 | 42.587–44.359 | 73.1 | 0.736 | 0.738 | 124.9 | 0.0288 | - | 6.14 |
| 256 | gap | C | 2.473 | -17.8% | 0 | 2.463–2.484 | 134.1 | 12.938 | 13.343 | 42.3 | 0.1716 | 2.581 | - |
| 256 | gap | Rust CPU | 3.007 | - | - | 3.006–3.012 | 41.6 | 10.640 | 10.648 | 7.3 | 0.0244 | 0.587 | - |
| 256 | gap | GPU 1 | 2.953 | -1.8% | 0 | 2.935–2.954 | 52.5 | 10.836 | 10.837 | 9.8 | 0.0331 | 0.782 | 1.00 |
| 256 | gap | GPU 4 | 2.974 | -1.1% | 0 | 2.946–2.977 | 40.5 | 10.759 | 10.863 | 9.3 | 0.0316 | 0.710 | 3.07 |
| 256 | gap | GPU 16 | 2.977 | -1.0% | 0 | 2.968–2.993 | 41.9 | 10.750 | 10.854 | 8.8 | 0.0297 | 0.697 | 6.84 |
| 1024 | live | C | 19.367 | -60.1% | 0 | 18.629–19.648 | 191.4 | 1.652 | 2.058 | 156.7 | 0.0806 | - | - |
| 1024 | live | Rust CPU | 48.583 | - | - | 46.079–51.328 | 156.9 | 0.659 | 0.696 | 121.9 | 0.0250 | - | - |
| 1024 | live | GPU 1 | 46.301 | -4.7% | 1 | 43.034–46.324 | 182.6 | 0.691 | 0.797 | 128.8 | 0.0278 | - | 1.00 |
| 1024 | live | GPU 4 | 43.670 | -10.1% | 0 | 40.597–46.216 | 182.6 | 0.733 | 0.835 | 129.6 | 0.0291 | - | 2.54 |
| 1024 | live | GPU 16 | 40.559 | -16.5% | 0 | 39.830–42.150 | 199.1 | 0.789 | 0.864 | 117.9 | 0.0284 | - | 3.67 |
| 1024 | gap | C | 2.503 | -16.2% | 0 | 2.486–2.547 | 155.0 | 12.783 | 13.193 | 41.3 | 0.1650 | 2.376 | - |
| 1024 | gap | Rust CPU | 2.986 | - | - | 2.980–2.995 | 62.0 | 10.716 | 10.822 | 8.4 | 0.0281 | 0.647 | - |
| 1024 | gap | GPU 1 | 2.966 | -0.7% | 0 | 2.917–2.966 | 67.8 | 10.789 | 10.894 | 8.9 | 0.0300 | 0.709 | 1.00 |
| 1024 | gap | GPU 4 | 2.954 | -1.1% | 0 | 2.927–2.962 | 72.6 | 10.834 | 10.936 | 9.5 | 0.0322 | 0.750 | 2.75 |
| 1024 | gap | GPU 16 | 2.944 | -1.4% | 0 | 2.801–2.953 | 73.4 | 10.870 | 10.942 | 9.2 | 0.0316 | 0.785 | 5.50 |

## Checksummed application results

One transfer per configuration. The first rate divides eight 1 MiB
application payloads by the sum of mission, warmed encode and verify
times. Mission rate uses 8,389,064 framed bytes padded to a segment
boundary and excludes codec time. Neither clock includes controller
staging and reassembly. Every GPU transfer also verified two transmit
and eight receive CRC launches.

The fastest live GPU observation at each size was 6.6–10.9% ahead of
Rust CPU on the combined rate. At 256 KiB, cap 1, the codec stages
took 14.87 ms against 46.14 ms on Rust CPU. That savings offset
a slower encrypted mission (30.667 versus 31.047 MiB/s). A single
application observation cannot establish a repeatable advantage or
attribute it to AES offload.

| KiB | Contact | Build | MiB/s | vs CPU | Mission MiB/s | Encode ms | Verify ms | Recovery s |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | live | C | 2.259 | -67.4% | 2.348 | 67.68 | 59.66 | - |
| 16 | live | Rust CPU | 6.937 | - | 7.251 | 28.05 | 19.68 | - |
| 16 | live | GPU 1 | 7.320 | +5.5% | 7.490 | 19.73 | 2.99 | - |
| 16 | live | GPU 4 | 7.484 | +7.9% | 7.621 | 13.48 | 3.66 | - |
| 16 | live | GPU 16 | 7.308 | +5.3% | 7.436 | 13.59 | 3.17 | - |
| 16 | gap | C | 0.587 | -18.5% | 0.594 | 66.89 | 59.86 | 3.129 |
| 16 | gap | Rust CPU | 0.721 | - | 0.725 | 27.42 | 17.61 | 0.986 |
| 16 | gap | GPU 1 | 0.712 | -1.2% | 0.714 | 13.39 | 2.98 | 1.179 |
| 16 | gap | GPU 4 | 0.722 | +0.1% | 0.724 | 12.94 | 3.26 | 1.035 |
| 16 | gap | GPU 16 | 0.722 | +0.1% | 0.724 | 11.46 | 2.84 | 1.029 |
| 64 | live | C | 6.406 | -64.2% | 7.199 | 67.79 | 61.06 | - |
| 64 | live | Rust CPU | 17.883 | - | 20.050 | 26.96 | 18.27 | - |
| 64 | live | GPU 1 | 19.841 | +10.9% | 20.827 | 13.15 | 2.94 | - |
| 64 | live | GPU 4 | 19.377 | +8.4% | 20.319 | 12.80 | 3.25 | - |
| 64 | live | GPU 16 | 19.675 | +10.0% | 20.594 | 12.08 | 3.03 | - |
| 64 | gap | C | 0.630 | -18.0% | 0.641 | 67.22 | 59.15 | 2.233 |
| 64 | gap | Rust CPU | 0.768 | - | 0.778 | 27.17 | 17.69 | 0.317 |
| 64 | gap | GPU 1 | 0.762 | -0.8% | 0.769 | 13.33 | 3.20 | 0.436 |
| 64 | gap | GPU 4 | 0.765 | -0.5% | 0.772 | 13.25 | 3.06 | 0.395 |
| 64 | gap | GPU 16 | 0.766 | -0.4% | 0.773 | 11.71 | 2.78 | 0.380 |
| 256 | live | C | 10.870 | -57.6% | 13.789 | 76.71 | 60.98 | - |
| 256 | live | Rust CPU | 25.653 | - | 31.047 | 28.35 | 17.79 | - |
| 256 | live | GPU 1 | 28.180 | +9.9% | 30.667 | 11.69 | 3.18 | - |
| 256 | live | GPU 4 | 24.316 | -5.2% | 26.517 | 15.03 | 2.85 | - |
| 256 | live | GPU 16 | 26.742 | +4.2% | 29.042 | 11.16 | 3.93 | - |
| 256 | gap | C | 0.699 | -9.6% | 0.729 | 67.95 | 59.07 | 0.969 |
| 256 | gap | Rust CPU | 0.773 | - | 0.801 | 27.22 | 17.65 | 0.242 |
| 256 | gap | GPU 1 | 0.771 | -0.3% | 0.796 | 11.78 | 2.83 | 0.309 |
| 256 | gap | GPU 4 | 0.774 | +0.1% | 0.800 | 11.69 | 3.47 | 0.263 |
| 256 | gap | GPU 16 | 0.773 | -0.1% | 0.798 | 11.51 | 2.90 | 0.284 |
| 1024 | live | C | 12.710 | -47.6% | 17.987 | 68.67 | 60.40 | - |
| 1024 | live | Rust CPU | 24.251 | - | 31.620 | 27.43 | 17.82 | - |
| 1024 | live | GPU 1 | 25.751 | +6.2% | 30.514 | 12.24 | 3.49 | - |
| 1024 | live | GPU 4 | 25.846 | +6.6% | 30.481 | 11.44 | 2.82 | - |
| 1024 | live | GPU 16 | 24.503 | +1.0% | 28.867 | 11.80 | 2.92 | - |
| 1024 | gap | C | 0.710 | -7.6% | 0.808 | 67.42 | 59.50 | 0.747 |
| 1024 | gap | Rust CPU | 0.768 | - | 0.868 | 26.52 | 18.04 | 0.295 |
| 1024 | gap | GPU 1 | 0.769 | +0.0% | 0.866 | 11.61 | 3.15 | 0.300 |
| 1024 | gap | GPU 4 | 0.767 | -0.2% | 0.864 | 15.44 | 3.05 | 0.332 |
| 1024 | gap | GPU 16 | 0.764 | -0.6% | 0.860 | 11.47 | 2.75 | 0.321 |

## Workload and reproduction

This repeats the [previous encrypted comparison](wsl-gpu-streams.md#workload-and-reproduction)
on Ubuntu 22.04.5 under WSL2 with the same Core i7-12700, GeForce RTX
3070 Ti, NVIDIA driver 621.14, Rust 1.96.0 and Clang 14. C used the
unchanged disposable large-segment build. Rust CPU and GPU shared the
16-record source transaction limit, 16-frame windows across all four
hops and grouped publication except for the final-hop controls. The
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
`GPU_GCM=batch` still selects the previous one-stream path. `GPU_GCM=streams` selects
two streams for GPU endpoints. `GPU_GCM=pipeline` adds the host
changes for both Rust builds. `--final-hop-only` in the GPU control
restores the earlier forwarding and publication policy. A control
still includes the new staging-file safeguard. Do not export `BPNODE_*` variables in the controller.

```bash
umask 077
export OUT="$(mktemp -d /tmp/secure-pipeline.XXXXXXXX)"
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
export RUSTUP_TOOLCHAIN=1.96.0 CUDA_CLANG=clang++-14
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
unset CCS_TRACE BPLIB_ORBIT_PROBE
GPU_GCM=pipeline LARGE_SEGMENTS=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
python3 scripts/run_segment_sweep.py "$OUT"
python3 scripts/run_segment_sweep.py --confirm "$OUT"
python3 scripts/run_segment_sweep.py --confirm-batch 4 --port 27500 "$OUT"
python3 scripts/compare_streams.py --build "$OUT"
python3 scripts/compare_pipeline.py --build "$OUT"
python3 scripts/audit_secure_gcm.py "$RUST_REPO" "$OUT"
```

Recheck the public measurements with the following commands. New runs
use `sweep.csv`, `sweep-x25.csv`, `confirm.csv`, `confirm-4.csv`,
`stream-pairs.csv` and `pipeline-pairs.csv` in `$OUT` in that order. Keep the private run trees
and keys out of published data.

```bash
python3 scripts/report_segment_sweep.py docs/wsl-gpu-pipeline.csv
python3 scripts/report_segment_sweep.py --nested docs/wsl-gpu-pipeline-x25.csv
python3 scripts/report_segment_sweep.py --confirm docs/wsl-gpu-pipeline-confirm.csv
python3 scripts/report_segment_sweep.py --confirm-batch 4 docs/wsl-gpu-pipeline-confirm-4.csv
python3 scripts/compare_streams.py --csv docs/wsl-gpu-pipeline-pairs.csv
python3 scripts/compare_pipeline.py --csv docs/wsl-gpu-pipeline-controls.csv
```
