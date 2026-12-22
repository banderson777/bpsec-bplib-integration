# Five-node recovery latency and host CPU use on Ubuntu WSL

22 December 2026 UTC · [400 application trials](wsl-gpu-host-cost.csv) · [32 alternating controls](wsl-gpu-host-cost-pairs.csv) · [Previous study](wsl-gpu-recovery.md) · [Rust implementation and profiles](https://github.com/banderson777/bpsec-bplib-rust/blob/2506fb2b2a7507b1ec2e94f7f292883f1fd74bb1/docs/gpu-host-cost.md)

See the [delayed CUDA completion follow-up](wsl-gpu-delay.md) for the next comparison.

**The updated GPU build recovered faster and used less host CPU in
all 16 alternating pairs.** Depending on segment size, median restart
latency fell 7.6–13.2% and CPU seconds per padded MiB fell 8.0–20.9%.
Average mission CPU utilization also fell at every size during these
interrupted transfers. Retransmission timers stayed at one second.

**For the shortest recovery, Rust CPU-only still leads.** It recovered
first in 116 of 120 comparisons. Both Rust builds share the new host
scheduling. The median GPU delay relative to Rust CPU increased from
47.6 to 62.6 ms across sweeps even though 110 of 120 GPU recovery
times improved. Only the 1 MiB segment group narrowed that delay.

**For checksummed throughput, try 256 KiB segments with a GPU batch
cap of 4.** This setting beat Rust CPU in all ten live and ten
interrupted application comparisons. With 2 MiB bundles it reached
52.848 MiB/s live versus 44.953 on Rust CPU and 13.183 on C. With
4 MiB bundles the corresponding rates were 52.666, 44.896 and 13.454.
The GPU advantage shrank to about 0.9% with the outage included.
Recovery took 451 and 456 ms on GPU versus 433 and 439 ms on Rust CPU.

## What changed

In the [diagnostic runs](https://github.com/banderson777/bpsec-bplib-rust/blob/2506fb2b2a7507b1ec2e94f7f292883f1fd74bb1/docs/gpu-host-cost-stages.csv),
the original sink used 313 ms of thread CPU in 313 ms of CUDA waits
at 16 KiB and cap 16. The updated sink used 39 ms in 199 ms of waits.
Each stream now records a completion event after download and device
wipe. Short bounded sleeps reduce spinning before the mandatory
checked wait. A failure still prevents release of results.

SQLite admission no longer waits for the previous group's files
to be published. A dedicated worker validates and commits whole
groups in order. Up to eight reusable workers sync temporary files
while the publisher retains responsibility for ordering, directory
barriers, replay checks and EOF. The extra pipeline stage can hold
one more group of up to 16 frames. Relays hand off queued groups
when they reach 4 MiB or 16 frames, whichever comes first. No
additional delay is used to fill groups. These controls measure
the combined changes. Individual profiles include instrumentation
and cannot assign a share of the improvement to each change.

## Matched GPU controls

Each size had four pairs of 16 × 2 MiB transfers at cap 16. Both
builds ran first twice and used identical application codecs.
`updated=0` is Rust `fbfb875`. Recovery measures relay 4 restart
request to verified EOF. Reduction compares medians. Paired saving
is the median of within-pair differences. CPU time sums the five
mission processes including stopped generations, from release
through EOF, divided by padded MiB or elapsed mission time. This
window includes the outage and excludes the codecs. A win requires
a strict improvement. Faster and lower cost requires both reduced
recovery time and fewer CPU seconds per padded MiB in the same pair.

| Segment KiB | Previous s | Updated s | Reduction | Paired saving ms | Wins | Previous CPU s/MiB | Updated CPU s/MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 2.356 | 2.044 | 13.2% | 297.9 | 4/4 | 0.0726 | 0.0575 |
| 64 | 0.796 | 0.721 | 9.4% | 73.8 | 4/4 | 0.0393 | 0.0332 |
| 256 | 0.486 | 0.449 | 7.6% | 29.3 | 4/4 | 0.0316 | 0.0282 |
| 1024 | 0.594 | 0.536 | 9.8% | 54.7 | 4/4 | 0.0305 | 0.0280 |

| KiB | Previous CPU % | Updated CPU % | CPU s/MiB change | Lower CPU % | Lower CPU s/MiB | Faster and lower cost |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 18.73 | 15.19 | -20.9% | 4/4 | 4/4 | 4/4 |
| 64 | 11.63 | 9.89 | -15.5% | 4/4 | 4/4 | 4/4 |
| 256 | 9.68 | 8.66 | -10.8% | 4/4 | 4/4 | 4/4 |
| 1024 | 9.38 | 8.72 | -8.0% | 4/4 | 4/4 | 4/4 |

## Comparing the full application sweeps

The two sweeps ran at different times. Host load and storage variation
can affect these numbers. Each row below matches 30 GPU trials by
segment, contact, payload, round and batch cap. CPU columns give
medians including codecs per useful MiB or as a percentage of elapsed
application time. Rate and first publication changes are medians of
per-trial changes. A negative first change means earlier publication.

GPU CPU cost fell in 109 of 120 live and 111 of 120 interrupted
transfers. **Live utilization increased at 16, 64 and 256 KiB** as
more data moved per second. The 1 MiB live group saw both lower
utilization and earlier first publication. At 256 KiB the first
publication took about 5 ms longer in both contact modes.

| KiB | Contact | Previous CPU % | Updated CPU % | Previous CPU s/MiB | Updated CPU s/MiB | Lower cost | Median rate change | Median first change ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | live | 89.0 | 94.5 | 0.0707 | 0.0638 | 28/30 | +15.5% | -2.9 |
| 16 | gap | 19.8 | 16.0 | 0.0774 | 0.0609 | 29/30 | +2.3% | -2.5 |
| 64 | live | 130.6 | 136.4 | 0.0408 | 0.0384 | 26/30 | +10.9% | -0.1 |
| 64 | gap | 12.8 | 10.4 | 0.0438 | 0.0353 | 30/30 | +0.8% | -0.4 |
| 256 | live | 157.8 | 159.7 | 0.0323 | 0.0304 | 29/30 | +7.5% | +5.3 |
| 256 | gap | 10.2 | 9.4 | 0.0337 | 0.0310 | 29/30 | +0.1% | +5.1 |
| 1024 | live | 140.6 | 137.6 | 0.0301 | 0.0288 | 26/30 | +2.2% | -102.4 |
| 1024 | gap | 9.5 | 9.1 | 0.0317 | 0.0305 | 23/30 | +0.5% | +0.6 |

The gap below is GPU recovery minus Rust CPU recovery. Positive
values favor CPU. Win counts use the current sweep. Three GPU caps
share a single CPU reference per round, payload, segment and contact.
The full application includes the accelerated checksum stages. GPU
won 116 live and 88 interrupted application comparisons, down from
108 interrupted wins in the previous sweep. Small segments were
the main exception to the throughput advantage.

| KiB | Previous gap ms | Updated gap ms | CPU recovery wins | GPU live app wins | GPU gap app wins |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 95.8 | 145.8 | 27/30 | 28/30 | 9/30 |
| 64 | 44.0 | 89.6 | 30/30 | 28/30 | 22/30 |
| 256 | 26.6 | 36.4 | 30/30 | 30/30 | 27/30 |
| 1024 | 55.8 | 31.2 | 29/30 | 30/30 | 30/30 |
| All | 47.6 | 62.6 | 116/120 | 116/120 | 88/120 |

### Slowest GPU restart

At 16 KiB, cap 1, 2 MiB bundles, trial 2, recovery took 7.438 s.
The sink used 5.36 CPU seconds and ran 2,050 receive launches.
The matching archive had 2,050 records with no first-record replay.
The median across the ten 16 KiB cap 1 gap transfers was 2.271 s.
The outlier remains in all calculations. The release build recorded
aggregate CPU counters, so the cause of that individual stall remains
uncertain. Cap 4 and cap 16 both stayed below 2.231 s at this size.

## Full five-node comparison

Each table uses five rounds per cell. The build order rotates through
every position. The first two tables give median application MiB/s.
Selecting the best GPU median after measurement favors GPU. Codec
saving compares Rust CPU encode and verify time with GPU. Mission
cost is extra GPU time in the encrypted chain. Net saving subtracts
that cost within each round. Independent medians need not add up.
The fixed-cap table pools both payload sizes. The last table includes
every configuration with observed application rate ranges. CPU
denotes Rust CPU and GPU numbers give batch caps.

### Continuous contact

| Bundle MiB | Segment KiB | C | Rust CPU | GPU 1 | GPU 4 | GPU 16 | Best cap | vs CPU | Wins | Codec saving ms | Mission cost ms | Net saving ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | 2.384 | 13.900 | 14.109 | 14.714 | 14.459 | 4 | +5.9% | 5/5 | 121.0 | +26.8 | +96.7 |
| 2 | 64 | 6.623 | 32.686 | 35.646 | 35.382 | 35.335 | 1 | +9.1% | 5/5 | 120.3 | +48.6 | +71.7 |
| 2 | 256 | 13.183 | 44.953 | 52.058 | 52.848 | 52.948 | 16 | +17.8% | 5/5 | 117.0 | +8.3 | +108.7 |
| 2 | 1024 | 14.699 | 41.969 | 46.853 | 48.056 | 45.982 | 4 | +14.5% | 5/5 | 115.9 | +18.5 | +97.3 |
| 4 | 16 | 2.416 | 14.033 | 14.323 | 14.959 | 14.638 | 4 | +6.6% | 5/5 | 109.6 | -17.4 | +126.6 |
| 4 | 64 | 6.439 | 32.278 | 34.799 | 35.749 | 35.741 | 4 | +10.8% | 5/5 | 112.8 | +39.7 | +70.0 |
| 4 | 256 | 13.454 | 44.896 | 53.411 | 52.666 | 52.160 | 1 | +19.0% | 5/5 | 108.4 | -5.3 | +113.7 |
| 4 | 1024 | 14.554 | 41.916 | 46.831 | 47.658 | 47.104 | 4 | +13.7% | 5/5 | 108.4 | +16.4 | +92.0 |

### Interrupted contact

| Bundle MiB | Segment KiB | C | Rust CPU | GPU 1 | GPU 4 | GPU 16 | Best cap | vs CPU | Wins | Codec saving ms | Mission cost ms | Net saving ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | 1.307 | 2.630 | 2.587 | 2.627 | 2.628 | 16 | -0.1% | 2/5 | 122.1 | +132.4 | -16.6 |
| 2 | 64 | 2.133 | 2.940 | 2.939 | 2.950 | 2.949 | 4 | +0.3% | 5/5 | 121.3 | +68.5 | +52.8 |
| 2 | 256 | 2.341 | 3.003 | 3.004 | 3.031 | 3.031 | 4 | +0.9% | 5/5 | 117.0 | +23.9 | +89.9 |
| 2 | 1024 | 2.458 | 2.980 | 3.005 | 3.006 | 3.000 | 4 | +0.9% | 5/5 | 114.9 | +23.4 | +91.3 |
| 4 | 16 | 1.378 | 2.629 | 2.585 | 2.627 | 2.627 | 16 | -0.1% | 2/5 | 111.1 | +152.1 | -41.0 |
| 4 | 64 | 2.166 | 2.941 | 2.935 | 2.945 | 2.957 | 16 | +0.5% | 5/5 | 114.5 | +67.3 | +49.7 |
| 4 | 256 | 2.536 | 3.005 | 3.010 | 3.033 | 3.029 | 4 | +0.9% | 5/5 | 109.0 | +18.4 | +90.6 |
| 4 | 1024 | 2.598 | 2.984 | 3.006 | 3.002 | 2.995 | 1 | +0.7% | 5/5 | 107.4 | +37.1 | +68.2 |

### GPU wins with a fixed batch cap

| Segment KiB | Cap | Live application | Live mission | Gap application | Gap recovery |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 1 | 8/10 | 0/10 | 0/10 | 0/10 |
| 16 | 4 | 10/10 | 5/10 | 5/10 | 1/10 |
| 16 | 16 | 10/10 | 4/10 | 4/10 | 2/10 |
| 64 | 1 | 10/10 | 1/10 | 3/10 | 0/10 |
| 64 | 4 | 8/10 | 3/10 | 9/10 | 0/10 |
| 64 | 16 | 10/10 | 3/10 | 10/10 | 0/10 |
| 256 | 1 | 10/10 | 5/10 | 7/10 | 0/10 |
| 256 | 4 | 10/10 | 2/10 | 10/10 | 0/10 |
| 256 | 16 | 10/10 | 2/10 | 10/10 | 0/10 |
| 1024 | 1 | 10/10 | 2/10 | 10/10 | 1/10 |
| 1024 | 4 | 10/10 | 2/10 | 10/10 | 0/10 |
| 1024 | 16 | 10/10 | 1/10 | 10/10 | 0/10 |

### All configurations

| MiB | KiB | Mode | Build | App MiB/s | Range | Wins | Encode ms | Check ms | Mission MiB/s | First ms | EOF s | Recovery s | CPU % | CPU s/MiB |
| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | live | C | 2.384 | 2.299–2.421 | 0 | 257.3 | 239.0 | 2.476 | 113.4 | 12.929 | - | 74.8 | 0.3138 |
| 2 | 16 | live | CPU | 13.900 | 13.724–14.199 | - | 98.3 | 71.4 | 15.021 | 46.7 | 2.131 | - | 89.5 | 0.0632 |
| 2 | 16 | live | GPU 1 | 14.109 | 13.746–14.410 | 4 | 39.1 | 10.0 | 14.433 | 52.5 | 2.218 | - | 102.5 | 0.0735 |
| 2 | 16 | live | GPU 4 | 14.714 | 14.327–14.874 | 5 | 39.5 | 10.3 | 15.066 | 46.7 | 2.125 | - | 94.1 | 0.0643 |
| 2 | 16 | live | GPU 16 | 14.459 | 13.901–14.850 | 5 | 38.8 | 10.3 | 14.841 | 46.9 | 2.157 | - | 90.7 | 0.0623 |
| 2 | 16 | gap | C | 1.307 | 1.243–1.467 | 0 | 262.6 | 238.5 | 1.335 | 114.0 | 23.981 | 13.644 | 52.3 | 0.3907 |
| 2 | 16 | gap | CPU | 2.630 | 2.559–2.635 | - | 97.5 | 70.7 | 2.668 | 31.2 | 12.001 | 1.958 | 15.7 | 0.0598 |
| 2 | 16 | gap | GPU 1 | 2.587 | 1.827–2.601 | 0 | 40.0 | 10.6 | 2.599 | 31.1 | 12.319 | 2.265 | 17.9 | 0.0692 |
| 2 | 16 | gap | GPU 4 | 2.627 | 2.598–2.638 | 3 | 39.6 | 10.6 | 2.639 | 37.2 | 12.133 | 2.080 | 15.9 | 0.0608 |
| 2 | 16 | gap | GPU 16 | 2.628 | 2.596–2.646 | 2 | 39.0 | 11.7 | 2.640 | 36.5 | 12.128 | 2.075 | 15.6 | 0.0590 |
| 2 | 64 | live | C | 6.623 | 6.505–6.766 | 0 | 256.3 | 242.9 | 7.405 | 108.4 | 4.330 | - | 105.2 | 0.1593 |
| 2 | 64 | live | CPU | 32.686 | 31.618–33.102 | - | 97.6 | 70.6 | 39.812 | 57.7 | 0.805 | - | 128.9 | 0.0389 |
| 2 | 64 | live | GPU 1 | 35.646 | 32.158–36.018 | 5 | 38.8 | 11.2 | 37.748 | 62.4 | 0.849 | - | 142.7 | 0.0412 |
| 2 | 64 | live | GPU 4 | 35.382 | 28.194–37.016 | 3 | 40.2 | 11.4 | 37.698 | 68.0 | 0.851 | - | 137.5 | 0.0391 |
| 2 | 64 | live | GPU 16 | 35.335 | 34.336–37.383 | 5 | 43.2 | 10.5 | 37.754 | 62.6 | 0.849 | - | 133.6 | 0.0378 |
| 2 | 64 | gap | C | 2.133 | 2.014–2.205 | 0 | 259.7 | 246.0 | 2.218 | 109.4 | 14.455 | 4.096 | 46.3 | 0.2288 |
| 2 | 64 | gap | CPU | 2.940 | 2.924–2.950 | - | 97.6 | 73.2 | 2.992 | 31.4 | 10.714 | 0.672 | 10.7 | 0.0365 |
| 2 | 64 | gap | GPU 1 | 2.939 | 2.933–2.953 | 3 | 40.0 | 11.8 | 2.961 | 36.2 | 10.830 | 0.792 | 10.8 | 0.0364 |
| 2 | 64 | gap | GPU 4 | 2.950 | 2.948–2.954 | 5 | 38.6 | 10.9 | 2.969 | 36.6 | 10.800 | 0.750 | 10.1 | 0.0342 |
| 2 | 64 | gap | GPU 16 | 2.949 | 2.940–2.963 | 5 | 41.3 | 11.5 | 2.971 | 36.5 | 10.794 | 0.746 | 10.0 | 0.0339 |
| 2 | 256 | live | C | 13.183 | 12.969–13.398 | 0 | 251.3 | 237.0 | 16.612 | 134.4 | 1.941 | - | 136.4 | 0.1035 |
| 2 | 256 | live | CPU | 44.953 | 41.120–46.188 | - | 94.7 | 69.4 | 58.763 | 124.9 | 0.549 | - | 144.5 | 0.0322 |
| 2 | 256 | live | GPU 1 | 52.058 | 51.308–53.955 | 5 | 41.1 | 10.6 | 57.366 | 130.8 | 0.562 | - | 163.6 | 0.0306 |
| 2 | 256 | live | GPU 4 | 52.848 | 51.684–53.836 | 5 | 39.1 | 9.9 | 57.984 | 130.9 | 0.556 | - | 157.6 | 0.0298 |
| 2 | 256 | live | GPU 16 | 52.948 | 52.567–55.040 | 5 | 37.5 | 10.4 | 57.964 | 130.5 | 0.556 | - | 163.2 | 0.0306 |
| 2 | 256 | gap | C | 2.341 | 2.336–2.530 | 0 | 254.6 | 234.5 | 2.449 | 113.4 | 13.168 | 2.839 | 51.1 | 0.2024 |
| 2 | 256 | gap | CPU | 3.003 | 3.001–3.014 | - | 95.4 | 70.5 | 3.075 | 46.7 | 10.488 | 0.433 | 9.3 | 0.0311 |
| 2 | 256 | gap | GPU 1 | 3.004 | 2.998–3.011 | 3 | 39.7 | 10.4 | 3.044 | 46.9 | 10.596 | 0.534 | 9.6 | 0.0317 |
| 2 | 256 | gap | GPU 4 | 3.031 | 3.028–3.032 | 5 | 38.7 | 10.6 | 3.069 | 52.5 | 10.508 | 0.451 | 9.3 | 0.0307 |
| 2 | 256 | gap | GPU 16 | 3.031 | 3.021–3.034 | 5 | 39.7 | 10.3 | 3.069 | 47.1 | 10.509 | 0.454 | 9.4 | 0.0311 |
| 2 | 1024 | live | C | 14.699 | 14.094–15.070 | 0 | 252.1 | 234.9 | 19.508 | 216.7 | 1.692 | - | 144.7 | 0.0985 |
| 2 | 1024 | live | CPU | 41.969 | 38.076–43.520 | - | 94.6 | 69.4 | 55.234 | 257.2 | 0.597 | - | 131.1 | 0.0313 |
| 2 | 1024 | live | GPU 1 | 46.853 | 43.282–48.688 | 5 | 39.4 | 10.4 | 51.951 | 298.2 | 0.635 | - | 136.1 | 0.0286 |
| 2 | 1024 | live | GPU 4 | 48.056 | 47.181–49.012 | 5 | 38.7 | 10.4 | 53.427 | 281.5 | 0.618 | - | 138.4 | 0.0289 |
| 2 | 1024 | live | GPU 16 | 45.982 | 43.334–48.543 | 5 | 40.0 | 9.8 | 51.069 | 298.9 | 0.646 | - | 140.2 | 0.0295 |
| 2 | 1024 | gap | C | 2.458 | 2.437–2.612 | 0 | 250.5 | 232.6 | 2.632 | 145.2 | 12.540 | 2.169 | 53.7 | 0.2182 |
| 2 | 1024 | gap | CPU | 2.980 | 2.973–2.986 | - | 94.3 | 69.6 | 3.121 | 68.7 | 10.574 | 0.491 | 9.5 | 0.0319 |
| 2 | 1024 | gap | GPU 1 | 3.005 | 3.001–3.010 | 5 | 39.0 | 10.2 | 3.113 | 67.9 | 10.601 | 0.521 | 9.0 | 0.0298 |
| 2 | 1024 | gap | GPU 4 | 3.006 | 3.001–3.006 | 5 | 38.6 | 10.5 | 3.114 | 68.2 | 10.597 | 0.523 | 9.3 | 0.0311 |
| 2 | 1024 | gap | GPU 16 | 3.000 | 2.993–3.005 | 5 | 40.7 | 10.2 | 3.108 | 67.9 | 10.619 | 0.541 | 9.3 | 0.0311 |
| 4 | 16 | live | C | 2.416 | 2.337–2.437 | 0 | 256.7 | 242.7 | 2.513 | 139.0 | 12.738 | - | 74.3 | 0.3072 |
| 4 | 16 | live | CPU | 14.033 | 13.731–14.123 | - | 89.6 | 71.4 | 15.103 | 42.0 | 2.120 | - | 87.5 | 0.0627 |
| 4 | 16 | live | GPU 1 | 14.323 | 13.883–14.483 | 4 | 40.2 | 10.2 | 14.661 | 51.8 | 2.184 | - | 103.6 | 0.0724 |
| 4 | 16 | live | GPU 4 | 14.959 | 14.526–15.115 | 5 | 40.5 | 10.4 | 15.310 | 47.0 | 2.091 | - | 93.9 | 0.0628 |
| 4 | 16 | live | GPU 16 | 14.638 | 14.573–15.151 | 5 | 39.3 | 10.3 | 14.983 | 42.3 | 2.137 | - | 89.6 | 0.0609 |
| 4 | 16 | gap | C | 1.378 | 1.295–1.398 | 0 | 258.5 | 245.4 | 1.411 | 113.8 | 22.693 | 12.359 | 52.8 | 0.3849 |
| 4 | 16 | gap | CPU | 2.629 | 2.620–2.641 | - | 89.3 | 71.1 | 2.666 | 31.1 | 12.011 | 1.963 | 15.3 | 0.0580 |
| 4 | 16 | gap | GPU 1 | 2.585 | 2.536–2.603 | 0 | 39.1 | 11.0 | 2.598 | 36.3 | 12.325 | 2.277 | 18.0 | 0.0697 |
| 4 | 16 | gap | GPU 4 | 2.627 | 2.620–2.639 | 2 | 39.4 | 10.4 | 2.639 | 31.4 | 12.131 | 2.077 | 16.0 | 0.0610 |
| 4 | 16 | gap | GPU 16 | 2.627 | 2.620–2.655 | 2 | 39.5 | 10.0 | 2.640 | 36.7 | 12.128 | 2.086 | 15.5 | 0.0590 |
| 4 | 64 | live | C | 6.439 | 6.210–6.623 | 0 | 258.9 | 245.9 | 7.173 | 123.8 | 4.470 | - | 106.5 | 0.1655 |
| 4 | 64 | live | CPU | 32.278 | 30.396–33.532 | - | 89.5 | 75.6 | 39.360 | 62.9 | 0.815 | - | 123.6 | 0.0384 |
| 4 | 64 | live | GPU 1 | 34.799 | 33.820–35.802 | 5 | 41.1 | 10.8 | 36.913 | 68.1 | 0.869 | - | 137.6 | 0.0392 |
| 4 | 64 | live | GPU 4 | 35.749 | 34.728–36.297 | 5 | 40.6 | 11.0 | 38.045 | 67.6 | 0.843 | - | 131.8 | 0.0369 |
| 4 | 64 | live | GPU 16 | 35.741 | 35.253–35.985 | 5 | 40.1 | 10.6 | 38.033 | 62.7 | 0.843 | - | 130.3 | 0.0362 |
| 4 | 64 | gap | C | 2.166 | 1.893–2.181 | 0 | 256.8 | 250.8 | 2.246 | 103.6 | 14.273 | 3.926 | 46.1 | 0.2161 |
| 4 | 64 | gap | CPU | 2.941 | 2.936–2.956 | - | 92.7 | 71.8 | 2.994 | 36.5 | 10.710 | 0.662 | 10.5 | 0.0358 |
| 4 | 64 | gap | GPU 1 | 2.935 | 2.917–2.937 | 0 | 40.3 | 13.3 | 2.954 | 36.4 | 10.853 | 0.808 | 10.6 | 0.0360 |
| 4 | 64 | gap | GPU 4 | 2.945 | 2.936–2.959 | 4 | 41.9 | 10.9 | 2.969 | 41.8 | 10.800 | 0.751 | 10.4 | 0.0354 |
| 4 | 64 | gap | GPU 16 | 2.957 | 2.951–2.968 | 5 | 40.8 | 10.7 | 2.976 | 36.7 | 10.773 | 0.724 | 9.9 | 0.0334 |
| 4 | 256 | live | C | 13.454 | 13.018–13.577 | 0 | 254.5 | 239.7 | 17.052 | 129.1 | 1.891 | - | 139.1 | 0.1037 |
| 4 | 256 | live | CPU | 44.896 | 43.630–46.872 | - | 87.3 | 71.2 | 58.121 | 125.5 | 0.555 | - | 143.4 | 0.0317 |
| 4 | 256 | live | GPU 1 | 53.411 | 50.164–53.929 | 5 | 39.7 | 11.2 | 58.684 | 135.8 | 0.550 | - | 160.7 | 0.0306 |
| 4 | 256 | live | GPU 4 | 52.666 | 51.418–54.020 | 5 | 40.0 | 10.3 | 57.870 | 125.5 | 0.557 | - | 156.3 | 0.0300 |
| 4 | 256 | live | GPU 16 | 52.160 | 49.105–53.713 | 5 | 40.6 | 10.5 | 57.320 | 131.4 | 0.563 | - | 156.3 | 0.0300 |
| 4 | 256 | gap | C | 2.536 | 2.337–2.538 | 0 | 255.6 | 239.1 | 2.659 | 129.2 | 12.130 | 1.778 | 53.3 | 0.2101 |
| 4 | 256 | gap | CPU | 3.005 | 2.997–3.012 | - | 87.9 | 71.2 | 3.075 | 42.7 | 10.487 | 0.439 | 9.4 | 0.0311 |
| 4 | 256 | gap | GPU 1 | 3.010 | 3.007–3.018 | 4 | 40.3 | 11.0 | 3.048 | 46.8 | 10.580 | 0.521 | 9.2 | 0.0306 |
| 4 | 256 | gap | GPU 4 | 3.033 | 3.015–3.035 | 5 | 39.0 | 10.5 | 3.071 | 41.8 | 10.502 | 0.456 | 9.0 | 0.0298 |
| 4 | 256 | gap | GPU 16 | 3.029 | 3.027–3.031 | 5 | 39.9 | 10.5 | 3.069 | 41.7 | 10.509 | 0.456 | 9.5 | 0.0314 |
| 4 | 1024 | live | C | 14.554 | 14.320–14.930 | 0 | 252.8 | 238.2 | 19.416 | 196.7 | 1.700 | - | 143.3 | 0.0983 |
| 4 | 1024 | live | CPU | 41.916 | 40.878–42.447 | - | 87.9 | 71.2 | 54.633 | 262.2 | 0.604 | - | 129.4 | 0.0305 |
| 4 | 1024 | live | GPU 1 | 46.831 | 46.473–48.228 | 5 | 39.2 | 10.8 | 52.180 | 281.6 | 0.632 | - | 131.4 | 0.0278 |
| 4 | 1024 | live | GPU 4 | 47.658 | 46.865–48.197 | 5 | 39.4 | 10.7 | 53.189 | 283.1 | 0.620 | - | 135.3 | 0.0284 |
| 4 | 1024 | live | GPU 16 | 47.104 | 46.642–47.930 | 5 | 39.1 | 10.8 | 52.684 | 288.6 | 0.626 | - | 138.3 | 0.0296 |
| 4 | 1024 | gap | C | 2.598 | 2.444–2.616 | 0 | 249.8 | 235.2 | 2.789 | 159.8 | 11.832 | 1.444 | 54.5 | 0.2147 |
| 4 | 1024 | gap | CPU | 2.984 | 2.982–2.987 | - | 88.1 | 70.6 | 3.124 | 63.2 | 10.564 | 0.490 | 9.3 | 0.0311 |
| 4 | 1024 | gap | GPU 1 | 3.006 | 3.000–3.008 | 5 | 39.6 | 11.3 | 3.114 | 67.8 | 10.596 | 0.517 | 9.0 | 0.0298 |
| 4 | 1024 | gap | GPU 4 | 3.002 | 2.997–3.008 | 5 | 38.7 | 11.2 | 3.112 | 62.6 | 10.604 | 0.530 | 9.1 | 0.0303 |
| 4 | 1024 | gap | GPU 16 | 2.995 | 2.991–3.003 | 5 | 41.8 | 10.8 | 3.104 | 67.7 | 10.630 | 0.551 | 9.3 | 0.0310 |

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
archives, with per-transfer IV uniqueness checks. Twenty-four first-record
replays account for 48 additional receive targets. Each ID was archived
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
lab="$(mktemp -d /tmp/dtn-host-cost.XXXXXXXX)"
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = 2506fb2b2a7507b1ec2e94f7f292883f1fd74bb1
export RUSTUP_TOOLCHAIN=1.96.0 CUDA_CLANG=clang++-14
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
unset CCS_TRACE BPLIB_ORBIT_PROBE
unshare --user --map-current-user --ipc -- true
mkdir "$lab/previous-src" "$lab/previous" "$lab/current"
git -C "$RUST_REPO" archive fbfb87596ed2f5eb9480d6978f126c48809277ef | tar -xf - -C "$lab/previous-src"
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
python3 scripts/compare_recovery.py --csv docs/wsl-gpu-host-cost-pairs.csv --host-cost --matrices docs/wsl-gpu-recovery.csv docs/wsl-gpu-host-cost.csv
python3 scripts/compare_application.py --csv docs/wsl-gpu-host-cost.csv
python3 scripts/test_compare_application.py
python3 docs/check_documentation.py
```
