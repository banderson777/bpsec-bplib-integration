# Interrupted-contact recovery in the encrypted five-node application

21 December 2026 UTC · [400 application transfers](wsl-gpu-recovery.csv) · [32 GPU controls](wsl-gpu-recovery-pairs.csv) · [Previous study](wsl-gpu-application.md) · [Rust implementation and timings](https://github.com/banderson777/bpsec-bplib-rust/blob/fbfb87596ed2f5eb9480d6978f126c48809277ef/docs/gpu-recovery.md)

See the [host CPU and recovery follow-up](wsl-gpu-host-cost.md) for the next comparison.

**The updated Rust GPU build recovered sooner in all 16 matched
old/new pairs.** Median recovery time fell by 39.3% at 16 KiB, 36.4%
at 64 KiB, 29.3% at 256 KiB and 14.7% at 1 MiB. All one-second
retransmission settings were retained. The faster pipeline used
more host CPU time per padded MiB in the matched controls.

**Rust CPU still reached EOF sooner after restart in 111 of 120
comparisons.** The median GPU delay across those 120 paired
observations was 47.6 ms, down from 174.6 ms in the prior study.
For applications that include the checksum stages, GPU had higher
throughput in 108 of 120 interrupted comparisons and 113 of 120 live
comparisons. A faster checksum stage can compensate for slower recovery.

## What changed

In a 16 KiB diagnostic with batch cap 16 the old sink spent 488 ms
opening protected groups on GPU and 76 ms on CPU. Both spent about
2.8 seconds publishing data. Opening, SQLite admission and file
publication ran serially. Forwarding also waited for every ACK in
a window before refilling it. The [stage measurements](https://github.com/banderson777/bpsec-bplib-rust/blob/fbfb87596ed2f5eb9480d6978f126c48809277ef/docs/gpu-recovery-stages.csv)
explain why both builds benefit from the changes.

The updated pipeline queues connections in bursts of up to eight
ready records and refills available slots within a 16-link limit.
The sink can read and authenticate the next group while the single
writer commits and publishes the previous one. Up to eight workers
stage and sync data files, up from four. The writer still validates
whole groups, checks replayed data, syncs directories and publishes
the EOF marker before its ACK. The changes leave the crypto provider,
CUDA kernel, one-second retry and durable custody checks intact.

## Which setting to use

- For **restart latency**, the lowest Rust CPU median was 0.460 s
  with 2 MiB bundles and 256 KiB segments. The fastest GPU median was
  0.471 s with 4 MiB bundles, 256 KiB segments and cap 4. At that
  same setting Rust CPU took 0.464 s. C took 2.819 s.
- For **checksummed throughput** on this workstation, try 256 KiB
  segments and cap 4. GPU won all ten live and all ten interrupted
  application comparisons across the two payload sizes, and two
  of those ten recovery comparisons. Live rates reached 49.689 and
  49.568 MiB/s versus 42.474 and 43.794 on Rust CPU. The interrupted
  rate advantage was about 1% including the ten-second outage.
- For **CPU provisioning**, at 2 MiB per bundle, 256 KiB segments
  and cap 4, live host utilization reached 158.1% on GPU and 140.8%
  on Rust CPU. The faster GPU application used 0.0317 CPU seconds
  per useful MiB against 0.0332 on CPU. The matched recovery cost
  below has a different denominator and excludes the application codecs.

## Recovery measurements

The first table alternates the previous and updated GPU mission
binaries in four pairs per size, with the same application codecs,
2 MiB bundles, 32 MiB of useful data, cap 16 and two CUDA streams.
Each build went first twice. `updated=0` identifies the previous build.
Reduction compares medians. Paired saving is the median of the four
within-pair differences. The CPU columns sum mission process CPU time
from release to EOF per padded MiB, including the outage and stopped
generations. These are the direct controls for the combined code change.

The second table compares the two complete application studies. Gap in
milliseconds means GPU recovery time minus matching Rust CPU recovery
time, grouped by mission segment size. Positive values favor CPU.
The win columns use the updated study. Every GPU cap shares the same
CPU measurement for a given round, segment, payload and contact.
The two studies ran at different times, so changes between them also
reflect workstation variability. The paired GPU controls reduce that
source of variation.

| Segment KiB | Previous s | Updated s | Reduction | Paired saving ms | Wins | Previous CPU s/MiB | Updated CPU s/MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 3.876 | 2.352 | 39.3% | 1524.7 | 4/4 | 0.0640 | 0.0722 |
| 64 | 1.249 | 0.794 | 36.4% | 437.3 | 4/4 | 0.0354 | 0.0393 |
| 256 | 0.672 | 0.475 | 29.3% | 196.7 | 4/4 | 0.0298 | 0.0322 |
| 1024 | 0.697 | 0.594 | 14.7% | 103.8 | 4/4 | 0.0303 | 0.0309 |

| KiB | Previous gap ms | Updated gap ms | CPU recovery wins | GPU live app wins | GPU gap app wins |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 691.0 | 95.8 | 29/30 | 28/30 | 20/30 |
| 64 | 249.8 | 44.0 | 26/30 | 28/30 | 29/30 |
| 256 | 103.2 | 26.6 | 26/30 | 28/30 | 30/30 |
| 1024 | 108.0 | 55.8 | 30/30 | 29/30 | 29/30 |
| All | 174.6 | 47.6 | 111/120 | 113/120 | 108/120 |

## Full comparison

The first two tables give median application MiB/s from five rotating
rounds. Best cap and the percentage versus Rust CPU select the highest
GPU median after measurement, which favors GPU. Codec saving is CPU
minus GPU encode and verify time. Mission cost is GPU minus CPU mission
time. Net saving subtracts mission cost from codec saving within each
round. Medians are computed separately and need not add up.

The fixed-cap table counts GPU wins across both payload sizes. A
mission win measures just the encrypted chain. A recovery win measures
from the relay 4 restart request to verified EOF. The full table
includes all configurations, observed application rate ranges and
the median of each remaining metric. CPU denotes Rust CPU. GPU numbers
denote mission batch caps.

### Continuous contact

| Bundle MiB | Segment KiB | C | Rust CPU | GPU 1 | GPU 4 | GPU 16 | Best cap | vs CPU | Wins | Codec saving ms | Mission cost ms | Net saving ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | 2.405 | 12.162 | 12.338 | 12.423 | 12.703 | 16 | +4.5% | 5/5 | 116.5 | +1.5 | +117.0 |
| 2 | 64 | 6.686 | 28.296 | 31.510 | 31.442 | 32.431 | 16 | +14.6% | 5/5 | 120.2 | -10.8 | +132.1 |
| 2 | 256 | 13.255 | 42.474 | 48.402 | 49.689 | 48.652 | 4 | +17.0% | 5/5 | 118.1 | +11.9 | +106.2 |
| 2 | 1024 | 14.755 | 41.170 | 47.709 | 46.840 | 46.321 | 1 | +15.9% | 5/5 | 117.5 | +15.1 | +101.9 |
| 4 | 16 | 2.384 | 12.283 | 12.225 | 12.583 | 12.614 | 16 | +2.7% | 5/5 | 110.8 | +24.1 | +88.9 |
| 4 | 64 | 6.632 | 29.431 | 31.810 | 31.917 | 31.681 | 4 | +8.4% | 5/5 | 111.2 | +17.3 | +95.1 |
| 4 | 256 | 13.279 | 43.794 | 47.962 | 49.568 | 48.583 | 4 | +13.2% | 5/5 | 111.1 | +15.3 | +95.2 |
| 4 | 1024 | 14.371 | 41.805 | 47.082 | 45.833 | 45.979 | 1 | +12.6% | 5/5 | 107.8 | +30.6 | +82.3 |

### Interrupted contact

| Bundle MiB | Segment KiB | C | Rust CPU | GPU 1 | GPU 4 | GPU 16 | Best cap | vs CPU | Wins | Codec saving ms | Mission cost ms | Net saving ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | 1.336 | 2.548 | 2.547 | 2.562 | 2.571 | 16 | +0.9% | 5/5 | 118.6 | +67.1 | +45.4 |
| 2 | 64 | 2.174 | 2.909 | 2.919 | 2.926 | 2.927 | 16 | +0.6% | 5/5 | 117.5 | +46.8 | +69.9 |
| 2 | 256 | 2.349 | 2.995 | 3.011 | 3.026 | 3.023 | 4 | +1.0% | 5/5 | 116.6 | +9.8 | +108.8 |
| 2 | 1024 | 2.423 | 2.969 | 2.990 | 2.987 | 2.985 | 1 | +0.7% | 5/5 | 115.9 | +39.1 | +76.7 |
| 4 | 16 | 1.452 | 2.562 | 2.545 | 2.569 | 2.564 | 4 | +0.3% | 5/5 | 109.5 | +39.8 | +68.4 |
| 4 | 64 | 2.176 | 2.904 | 2.918 | 2.924 | 2.927 | 16 | +0.8% | 5/5 | 113.0 | +24.9 | +86.1 |
| 4 | 256 | 2.342 | 2.997 | 3.010 | 3.024 | 3.022 | 4 | +0.9% | 5/5 | 107.1 | +10.9 | +95.7 |
| 4 | 1024 | 2.447 | 2.973 | 2.983 | 2.983 | 2.985 | 16 | +0.4% | 5/5 | 111.5 | +76.8 | +34.5 |

### GPU wins with a fixed batch cap

| Segment KiB | Cap | Live application | Live mission | Gap application | Gap recovery |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 1 | 8/10 | 0/10 | 3/10 | 0/10 |
| 16 | 4 | 10/10 | 4/10 | 9/10 | 0/10 |
| 16 | 16 | 10/10 | 2/10 | 8/10 | 1/10 |
| 64 | 1 | 10/10 | 4/10 | 9/10 | 1/10 |
| 64 | 4 | 10/10 | 2/10 | 10/10 | 1/10 |
| 64 | 16 | 8/10 | 4/10 | 10/10 | 2/10 |
| 256 | 1 | 10/10 | 0/10 | 10/10 | 0/10 |
| 256 | 4 | 10/10 | 1/10 | 10/10 | 2/10 |
| 256 | 16 | 8/10 | 1/10 | 10/10 | 2/10 |
| 1024 | 1 | 10/10 | 2/10 | 10/10 | 0/10 |
| 1024 | 4 | 9/10 | 1/10 | 9/10 | 0/10 |
| 1024 | 16 | 10/10 | 1/10 | 10/10 | 0/10 |

### All configurations

| MiB | KiB | Mode | Build | App MiB/s | Range | Wins | Encode ms | Check ms | Mission MiB/s | First ms | EOF s | Recovery s | CPU % | CPU s/MiB |
| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | live | C | 2.405 | 2.294–2.438 | 0 | 257.5 | 239.4 | 2.500 | 129.2 | 12.808 | - | 74.6 | 0.3100 |
| 2 | 16 | live | CPU | 12.162 | 11.803–12.319 | - | 96.4 | 71.7 | 12.988 | 47.1 | 2.465 | - | 82.6 | 0.0685 |
| 2 | 16 | live | GPU 1 | 12.338 | 12.226–12.541 | 5 | 38.9 | 10.1 | 12.581 | 47.6 | 2.545 | - | 100.5 | 0.0815 |
| 2 | 16 | live | GPU 4 | 12.423 | 12.085–12.943 | 5 | 40.7 | 10.0 | 12.694 | 47.1 | 2.522 | - | 89.1 | 0.0714 |
| 2 | 16 | live | GPU 16 | 12.703 | 12.487–12.900 | 5 | 39.6 | 10.0 | 12.984 | 47.9 | 2.466 | - | 87.2 | 0.0685 |
| 2 | 16 | gap | C | 1.336 | 1.300–1.459 | 0 | 256.7 | 239.1 | 1.365 | 145.3 | 23.453 | 13.110 | 52.4 | 0.3998 |
| 2 | 16 | gap | CPU | 2.548 | 2.544–2.571 | - | 96.7 | 71.2 | 2.583 | 36.9 | 12.395 | 2.346 | 16.7 | 0.0657 |
| 2 | 16 | gap | GPU 1 | 2.547 | 2.542–2.571 | 2 | 39.0 | 10.4 | 2.559 | 36.6 | 12.509 | 2.460 | 23.4 | 0.0909 |
| 2 | 16 | gap | GPU 4 | 2.562 | 2.558–2.584 | 4 | 41.0 | 10.2 | 2.575 | 42.0 | 12.432 | 2.384 | 19.9 | 0.0775 |
| 2 | 16 | gap | GPU 16 | 2.571 | 2.550–2.580 | 5 | 40.5 | 10.3 | 2.583 | 31.2 | 12.397 | 2.359 | 18.8 | 0.0735 |
| 2 | 64 | live | C | 6.686 | 6.621–6.712 | 0 | 257.6 | 240.2 | 7.481 | 129.2 | 4.286 | - | 105.6 | 0.1586 |
| 2 | 64 | live | CPU | 28.296 | 28.112–29.549 | - | 97.6 | 72.0 | 33.337 | 57.7 | 0.962 | - | 116.3 | 0.0411 |
| 2 | 64 | live | GPU 1 | 31.510 | 30.383–32.020 | 5 | 41.0 | 11.5 | 33.293 | 68.2 | 0.963 | - | 135.0 | 0.0427 |
| 2 | 64 | live | GPU 4 | 31.442 | 30.075–32.473 | 5 | 40.7 | 9.9 | 33.141 | 62.9 | 0.967 | - | 130.5 | 0.0408 |
| 2 | 64 | live | GPU 16 | 32.431 | 31.861–33.188 | 5 | 40.1 | 10.2 | 34.240 | 62.9 | 0.936 | - | 129.8 | 0.0399 |
| 2 | 64 | gap | C | 2.174 | 2.165–2.182 | 0 | 256.6 | 240.0 | 2.254 | 145.3 | 14.222 | 3.853 | 52.0 | 0.2392 |
| 2 | 64 | gap | CPU | 2.909 | 2.905–2.915 | - | 97.3 | 72.3 | 2.960 | 36.7 | 10.831 | 0.782 | 11.0 | 0.0380 |
| 2 | 64 | gap | GPU 1 | 2.919 | 2.904–2.932 | 4 | 41.1 | 10.0 | 2.938 | 36.7 | 10.913 | 0.864 | 13.8 | 0.0474 |
| 2 | 64 | gap | GPU 4 | 2.926 | 2.920–2.935 | 5 | 40.7 | 10.4 | 2.945 | 42.0 | 10.887 | 0.834 | 12.8 | 0.0440 |
| 2 | 64 | gap | GPU 16 | 2.927 | 2.925–2.937 | 5 | 40.2 | 10.1 | 2.947 | 36.9 | 10.879 | 0.820 | 11.9 | 0.0406 |
| 2 | 256 | live | C | 13.255 | 12.325–13.298 | 0 | 256.0 | 242.0 | 16.791 | 124.3 | 1.921 | - | 137.5 | 0.1046 |
| 2 | 256 | live | CPU | 42.474 | 42.434–43.465 | - | 95.7 | 71.1 | 55.488 | 109.4 | 0.581 | - | 140.8 | 0.0332 |
| 2 | 256 | live | GPU 1 | 48.402 | 47.257–49.776 | 5 | 39.1 | 9.8 | 52.643 | 125.1 | 0.613 | - | 159.2 | 0.0329 |
| 2 | 256 | live | GPU 4 | 49.689 | 49.175–50.721 | 5 | 39.0 | 9.8 | 54.379 | 115.6 | 0.593 | - | 158.1 | 0.0317 |
| 2 | 256 | live | GPU 16 | 48.652 | 32.155–51.253 | 3 | 39.6 | 10.0 | 52.880 | 130.9 | 0.610 | - | 154.7 | 0.0320 |
| 2 | 256 | gap | C | 2.349 | 2.336–2.532 | 0 | 255.3 | 238.2 | 2.456 | 124.7 | 13.132 | 2.792 | 43.8 | 0.1836 |
| 2 | 256 | gap | CPU | 2.995 | 2.990–2.998 | - | 96.1 | 70.4 | 3.066 | 41.7 | 10.518 | 0.460 | 9.6 | 0.0320 |
| 2 | 256 | gap | GPU 1 | 3.011 | 3.005–3.013 | 5 | 40.0 | 9.9 | 3.048 | 41.8 | 10.579 | 0.526 | 11.4 | 0.0377 |
| 2 | 256 | gap | GPU 4 | 3.026 | 3.012–3.032 | 5 | 38.9 | 9.8 | 3.063 | 41.4 | 10.527 | 0.485 | 10.0 | 0.0330 |
| 2 | 256 | gap | GPU 16 | 3.023 | 3.018–3.028 | 5 | 39.2 | 10.2 | 3.060 | 41.5 | 10.538 | 0.485 | 10.0 | 0.0329 |
| 2 | 1024 | live | C | 14.755 | 13.945–15.043 | 0 | 255.0 | 238.5 | 19.776 | 222.4 | 1.669 | - | 146.6 | 0.0990 |
| 2 | 1024 | live | CPU | 41.170 | 40.008–42.184 | - | 95.5 | 70.8 | 53.976 | 357.7 | 0.611 | - | 131.5 | 0.0319 |
| 2 | 1024 | live | GPU 1 | 47.709 | 45.953–48.308 | 5 | 39.9 | 9.9 | 53.025 | 373.8 | 0.622 | - | 140.3 | 0.0298 |
| 2 | 1024 | live | GPU 4 | 46.840 | 46.335–47.547 | 5 | 41.0 | 10.5 | 52.230 | 389.0 | 0.632 | - | 142.8 | 0.0305 |
| 2 | 1024 | live | GPU 16 | 46.321 | 42.285–47.944 | 5 | 39.7 | 10.7 | 51.493 | 394.4 | 0.641 | - | 141.8 | 0.0305 |
| 2 | 1024 | gap | C | 2.423 | 2.411–2.645 | 0 | 256.6 | 240.3 | 2.596 | 133.9 | 12.713 | 2.361 | 45.1 | 0.1845 |
| 2 | 1024 | gap | CPU | 2.969 | 2.963–2.975 | - | 96.5 | 70.1 | 3.110 | 62.4 | 10.611 | 0.531 | 9.6 | 0.0323 |
| 2 | 1024 | gap | GPU 1 | 2.990 | 2.985–2.994 | 5 | 40.7 | 9.9 | 3.099 | 62.3 | 10.649 | 0.575 | 9.6 | 0.0320 |
| 2 | 1024 | gap | GPU 4 | 2.987 | 2.979–2.996 | 5 | 39.4 | 10.2 | 3.096 | 62.8 | 10.660 | 0.581 | 9.5 | 0.0317 |
| 2 | 1024 | gap | GPU 16 | 2.985 | 2.977–2.987 | 5 | 39.4 | 10.2 | 3.093 | 67.6 | 10.671 | 0.591 | 9.4 | 0.0314 |
| 4 | 16 | live | C | 2.384 | 2.350–2.414 | 0 | 256.9 | 242.3 | 2.478 | 113.4 | 12.918 | - | 73.8 | 0.3097 |
| 4 | 16 | live | CPU | 12.283 | 12.122–12.380 | - | 90.2 | 70.6 | 13.091 | 46.9 | 2.446 | - | 83.1 | 0.0684 |
| 4 | 16 | live | GPU 1 | 12.225 | 10.706–12.625 | 3 | 40.9 | 10.1 | 12.492 | 47.3 | 2.563 | - | 101.0 | 0.0815 |
| 4 | 16 | live | GPU 4 | 12.583 | 12.396–12.930 | 5 | 41.1 | 10.6 | 12.855 | 47.3 | 2.491 | - | 88.8 | 0.0706 |
| 4 | 16 | live | GPU 16 | 12.614 | 12.432–12.798 | 5 | 40.2 | 10.3 | 12.880 | 47.4 | 2.486 | - | 87.1 | 0.0693 |
| 4 | 16 | gap | C | 1.452 | 1.299–1.465 | 0 | 260.9 | 243.0 | 1.487 | 119.4 | 21.534 | 11.205 | 53.4 | 0.3655 |
| 4 | 16 | gap | CPU | 2.562 | 2.550–2.564 | - | 90.6 | 73.1 | 2.597 | 42.2 | 12.330 | 2.276 | 16.5 | 0.0642 |
| 4 | 16 | gap | GPU 1 | 2.545 | 2.527–2.562 | 1 | 40.2 | 10.4 | 2.556 | 36.5 | 12.523 | 2.475 | 23.5 | 0.0924 |
| 4 | 16 | gap | GPU 4 | 2.569 | 2.563–2.578 | 5 | 41.9 | 10.6 | 2.581 | 36.5 | 12.403 | 2.355 | 19.7 | 0.0765 |
| 4 | 16 | gap | GPU 16 | 2.564 | 2.559–2.570 | 3 | 41.9 | 10.6 | 2.576 | 37.0 | 12.427 | 2.373 | 18.9 | 0.0737 |
| 4 | 64 | live | C | 6.632 | 6.570–6.705 | 0 | 257.4 | 243.3 | 7.431 | 124.3 | 4.314 | - | 105.4 | 0.1589 |
| 4 | 64 | live | CPU | 29.431 | 28.731–29.920 | - | 90.6 | 72.6 | 34.659 | 57.7 | 0.925 | - | 119.3 | 0.0405 |
| 4 | 64 | live | GPU 1 | 31.810 | 30.936–32.330 | 5 | 41.3 | 10.6 | 33.723 | 63.0 | 0.951 | - | 134.5 | 0.0423 |
| 4 | 64 | live | GPU 4 | 31.917 | 29.962–32.841 | 5 | 40.8 | 10.9 | 33.714 | 62.7 | 0.951 | - | 131.8 | 0.0406 |
| 4 | 64 | live | GPU 16 | 31.681 | 25.675–32.685 | 3 | 41.6 | 11.4 | 33.500 | 63.5 | 0.957 | - | 123.5 | 0.0400 |
| 4 | 64 | gap | C | 2.176 | 2.025–2.184 | 0 | 256.3 | 244.0 | 2.258 | 124.3 | 14.202 | 3.863 | 53.6 | 0.2452 |
| 4 | 64 | gap | CPU | 2.904 | 2.814–2.913 | - | 90.9 | 73.9 | 2.954 | 41.7 | 10.856 | 0.802 | 10.9 | 0.0377 |
| 4 | 64 | gap | GPU 1 | 2.918 | 2.914–2.928 | 5 | 43.5 | 11.1 | 2.939 | 36.5 | 10.909 | 0.859 | 13.4 | 0.0457 |
| 4 | 64 | gap | GPU 4 | 2.924 | 2.913–2.924 | 5 | 41.0 | 10.6 | 2.943 | 36.8 | 10.893 | 0.845 | 12.6 | 0.0431 |
| 4 | 64 | gap | GPU 16 | 2.927 | 2.913–2.934 | 5 | 42.4 | 11.1 | 2.948 | 42.0 | 10.878 | 0.824 | 11.9 | 0.0407 |
| 4 | 256 | live | C | 13.279 | 13.001–13.401 | 0 | 255.1 | 243.4 | 16.840 | 129.1 | 1.915 | - | 138.6 | 0.1052 |
| 4 | 256 | live | CPU | 43.794 | 41.757–44.298 | - | 89.0 | 73.6 | 56.802 | 111.2 | 0.568 | - | 142.1 | 0.0327 |
| 4 | 256 | live | GPU 1 | 47.962 | 44.359–49.226 | 5 | 41.6 | 10.7 | 52.505 | 130.8 | 0.614 | - | 159.7 | 0.0328 |
| 4 | 256 | live | GPU 4 | 49.568 | 47.678–50.839 | 5 | 41.4 | 10.3 | 54.419 | 115.6 | 0.593 | - | 158.7 | 0.0319 |
| 4 | 256 | live | GPU 16 | 48.583 | 47.775–50.128 | 5 | 41.5 | 10.3 | 53.457 | 120.1 | 0.603 | - | 155.4 | 0.0312 |
| 4 | 256 | gap | C | 2.342 | 2.331–2.514 | 0 | 256.5 | 242.6 | 2.451 | 124.0 | 13.159 | 2.819 | 42.7 | 0.1832 |
| 4 | 256 | gap | CPU | 2.997 | 2.992–2.998 | - | 89.2 | 72.1 | 3.066 | 41.9 | 10.517 | 0.464 | 9.8 | 0.0327 |
| 4 | 256 | gap | GPU 1 | 3.010 | 3.006–3.020 | 5 | 40.3 | 10.7 | 3.051 | 41.4 | 10.570 | 0.511 | 11.0 | 0.0365 |
| 4 | 256 | gap | GPU 4 | 3.024 | 3.006–3.026 | 5 | 41.2 | 10.2 | 3.063 | 46.8 | 10.530 | 0.471 | 10.1 | 0.0334 |
| 4 | 256 | gap | GPU 16 | 3.022 | 3.018–3.035 | 5 | 41.5 | 10.8 | 3.060 | 41.8 | 10.538 | 0.485 | 9.9 | 0.0328 |
| 4 | 1024 | live | C | 14.371 | 14.248–15.180 | 0 | 260.0 | 242.1 | 19.108 | 176.1 | 1.727 | - | 148.1 | 0.0995 |
| 4 | 1024 | live | CPU | 41.805 | 39.441–42.273 | - | 89.5 | 72.7 | 54.506 | 351.0 | 0.605 | - | 132.4 | 0.0315 |
| 4 | 1024 | live | GPU 1 | 47.082 | 44.740–47.816 | 5 | 40.2 | 11.8 | 52.501 | 371.6 | 0.629 | - | 138.3 | 0.0294 |
| 4 | 1024 | live | GPU 4 | 45.833 | 41.763–46.749 | 4 | 42.3 | 10.5 | 51.050 | 391.3 | 0.646 | - | 147.5 | 0.0322 |
| 4 | 1024 | live | GPU 16 | 45.979 | 44.375–46.750 | 5 | 39.7 | 11.3 | 51.399 | 397.5 | 0.642 | - | 139.7 | 0.0303 |
| 4 | 1024 | gap | C | 2.447 | 2.428–2.610 | 0 | 255.9 | 240.9 | 2.623 | 139.9 | 12.579 | 2.218 | 43.5 | 0.1672 |
| 4 | 1024 | gap | CPU | 2.973 | 2.965–2.977 | - | 89.1 | 72.6 | 3.113 | 62.8 | 10.601 | 0.535 | 9.5 | 0.0321 |
| 4 | 1024 | gap | GPU 1 | 2.983 | 2.977–2.990 | 5 | 41.8 | 10.7 | 3.091 | 62.5 | 10.677 | 0.600 | 9.7 | 0.0324 |
| 4 | 1024 | gap | GPU 4 | 2.983 | 2.964–2.986 | 4 | 41.3 | 10.7 | 3.091 | 62.7 | 10.675 | 0.598 | 9.2 | 0.0312 |
| 4 | 1024 | gap | GPU 16 | 2.985 | 2.981–2.987 | 5 | 40.8 | 10.4 | 3.093 | 62.5 | 10.669 | 0.595 | 9.5 | 0.0318 |

## Workload, timing and assurance

The [previous application workload](wsl-gpu-application.md#workload-and-clocks)
ran on the same Ubuntu 22.04.5 WSL2 host with a Core i7-12700,
RTX 3070 Ti, NVIDIA driver 621.14, Rust 1.96.0 and Clang 14.
C used the unchanged large-segment native mission. Five local nodes
used four STCP contacts, fresh pre-provisioned keys, AES-256-GCM,
HMAC-SHA-512 and SQLite custody. C startup logs confirmed the 1000 ms
timer. Rust retries failed forwards after one second with a separate
ten-second I/O deadline. The two Rust builds shared the same updated
host scheduling. The GPU build also used accelerated application CRCs
and two configured CUDA streams for GCM.

Each transfer delivered 16 × 2 MiB or 8 × 4 MiB checksummed BPv7
application bundles. Application rate divides 32 MiB by the sum of
warmed encode, encrypted mission and warmed verification time. The
codecs include their local socket interface. Timing excludes startup,
a 4 MiB warmup, controller staging, reassembly and the archive audit.
Mission rate counts padded data from release to verified EOF. First
publication uses the same start. Gap runs stopped relay 4 after first
publication, released remaining input, restarted relay 3 with pending
records and held relay 4 offline for at least ten seconds. A six-second
empty custody check confirmed drain outside the measured interval.

In the full table CPU % sums user and system CPU time for all five
nodes and the two codec processes, including stopped generations,
and divides by serial application time. One logical CPU is 100%.
CPU s/MiB uses useful bytes. The CSV's `cpu_pct` and `cpu_s_mib`
measure the mission alone. Device time, energy and controller CPU
are excluded. This trusted loopback lab uses unauthenticated ACK1
and exposes software keys and data to the CUDA driver. It does not
establish FIPS validation or flight suitability.

All 400 matrix transfers and 32 controls passed, including 232
interruptions. Each trial had private state and an isolated Linux IPC
namespace. Checks included byte-exact output, application CRCs, route
and sequence, receipts, SQLite consistency, sustained drain, custody
survival and blocked forwarding during the outage. C reported zero
custody sequence lookup errors. The updated matrix matched the input
hashes from the earlier study. The same payload layout matched between
matrix and controls.

The independent reference peer verified 218,240 archived records in
the matrix and 21,824 in the controls. Together these covered 240,064
records, 480,128 GCM tags and 240,064 integrity blocks across 352 Rust
archives, with per-transfer IV uniqueness checks. Thirty first-record
replays account for 60 additional receive targets. Each ID was archived
once. The publication contains timings, digests and counts. Temporary
keys, databases and payloads were kept private.

## Reproduction

Use the [build prerequisites](wsl-gpu-segments.md#reproduce-on-ubuntu-wsl)
and initialized submodules in a clean shell without `BPNODE_*` overrides.
The Rust checkout must include both revisions. The driver uses Linux
user and IPC namespaces. The two builds require separate private paths.
The example builds the previous GPU control from a clean source archive
and the updated binaries from a checkout of the linked revision.

```bash
set -euo pipefail
umask 077
lab="$(mktemp -d /tmp/dtn-recovery.XXXXXXXX)"
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = fbfb87596ed2f5eb9480d6978f126c48809277ef
export RUSTUP_TOOLCHAIN=1.96.0 CUDA_CLANG=clang++-14
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
unset CCS_TRACE BPLIB_ORBIT_PROBE
unshare --user --map-current-user --ipc -- true
mkdir "$lab/previous-src" "$lab/previous" "$lab/current"
git -C "$RUST_REPO" archive c7e31a5a51ffbbebf70e3365bc35b3f60a47359f | tar -xf - -C "$lab/previous-src"
RUST_REPO="$lab/previous-src" OUT="$lab/previous" GPU_GCM=pipeline LARGE_SEGMENTS=1 bash scripts/build_secure.sh
export OUT="$lab/current"
GPU_GCM=pipeline LARGE_SEGMENTS=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
python3 scripts/compare_recovery.py --previous "$lab/previous" --build "$OUT" --rust "$RUST_REPO"
python3 scripts/compare_application.py --build "$OUT" --rust "$RUST_REPO"
```

Use `--resume` with the same binaries to validate a completed prefix
and continue. The drivers create `recovery-pairs.csv` and
`application.csv` under the current build. Each successful Rust trial
is audited before its temporary state is released. The control driver
also retains individual measurement rows in the private build.

Regenerate all tables from the public CSVs and run the offline checks.

```bash
python3 scripts/compare_recovery.py --csv docs/wsl-gpu-recovery-pairs.csv --matrices docs/wsl-gpu-application.csv docs/wsl-gpu-recovery.csv
python3 scripts/compare_application.py --csv docs/wsl-gpu-recovery.csv
python3 scripts/test_compare_application.py
python3 docs/check_documentation.py
```
