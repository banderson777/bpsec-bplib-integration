# GPU recovery outlier and live CPU use on Ubuntu WSL

22 December 2026 UTC · [400 transfers](wsl-gpu-delay.csv) · [48 matched controls](wsl-gpu-delay-pairs.csv) · [Previous sweep](wsl-gpu-host-cost.md) · [Rust implementation and delay experiments](https://github.com/banderson777/bpsec-bplib-rust/blob/1a00ff495eae27870724db1298f35cd2c1a0863e/docs/gpu-delay.md)

See the [sink publication and recovery follow-up](wsl-gpu-publication.md).

**The 7.438 s recovery did not recur.** The same trial (2 MiB
bundles, 16 KiB segments, batch cap 1, round 2) recovered in 2.216 s,
using 0.98 sink CPU seconds. The five matching rounds ranged from
2.178 to 2.374 s. In a separate set of eight alternating pairs, the
updated GPU build used less CPU in every interrupted transfer. Median
recovery was essentially unchanged at 2.271 s versus 2.276 s, with
four wins per build. Neither build reproduced the original spike
without a deliberately added delay.

**A delayed CUDA event could keep a host thread busy for the entire
stall.** With 4.4 seconds of delay inserted before one sink completion
event, the previous build used 5.36 CPU seconds at the sink. The
updated build used 1.04. Both waited for completed, authenticated
output. The original release logs contained no CUDA event trace.
The trigger for that historical stall remains unknown.

**Live CPU improvements depend on the workload.** In alternating
controls, the updated application used less CPU time per useful MiB
in 11 of 16 live pairs and lower utilization in 10. At 64 KiB the
median fell from 143.01% to 136.52%. At 1 MiB the application used
slightly less CPU time per MiB but ran faster and averaged 139.60%
versus 138.45%. The larger sweep showed higher median utilization
at three of four segment sizes compared with the prior session.
The measurements do not support a general reduction in live CPU load.

## Choosing a configuration

- For sustained checksummed throughput, **256 KiB segments, cap 4**
  gave 54.279 MiB/s with 2 MiB bundles. Rust CPU delivered 44.033
  and C delivered 13.191. The GPU configuration used 161.7% versus
  143.6% on Rust CPU, yet required 0.0296 CPU s/MiB versus 0.0320.
  Higher throughput can raise average utilization even when a transfer
  consumes fewer CPU seconds.
- For a lower live CPU load on the GPU path with 2 MiB bundles,
  **1 MiB segments, cap 1** gave 48.109 MiB/s at 139.5% and 0.0286
  CPU s/MiB. This trades throughput and first-publication latency
  for lower host demand.
- For restart latency, **Rust CPU** recovered sooner in 117 of 120
  comparisons. With 2 MiB bundles and 256 KiB segments it took
  434 ms, GPU cap 4 took 464 ms and C took 1.873 s. Including the
  checksums, GPU won 113 live and 72 interrupted application
  comparisons against Rust CPU. The median GPU recovery delay
  across all caps increased from 62.6 to 82.5 ms between sweeps.

## Why the wait changed

The previous engine polled a CUDA completion event 64 times before
synchronizing. A 20 ms controlled delay exposed 14.596 ms of median
thread CPU use, most of it in the driver after polling ended. The
new wait checks readiness until success or error. It sleeps 25 µs on
the first eight misses, then backs off to a maximum requested sleep
of 1 ms. It checks final synchronization before reading output.
Median thread CPU fell to 0.326 ms in the delay experiment. A stalled
GPU can still delay the transfer. The driver cannot safely publish
unfinished results.

A [preliminary schedule](wsl-gpu-delay-early.csv) doubled the sleep
interval after the first miss. Median recovery in its eight pairs
increased from 2.296 to 2.394 s. It was discarded before the full
comparison. These 48 preliminary transfers and the diagnostic holds
are outside the 448 final measurements.

The engine now uses one explicit completion event per stream without
automatic dependency events between independent allocations. The
source avoids copying plaintext behind the custody ID before sealing.
The checksum encoder can borrow tiles directly from a singleton frame.
The protocol, validation, archive, file syncs and timers are unchanged.

## Matched controls

Old is Rust `2506fb2`. New is `1a00ff4`. Each uses its own release
mission and application codec. Older recovery studies held the codec
fixed. Each pair uses identical application bytes, a separate database
and private keys per transfer, and alternating build order. There are
eight pairs at the original interruption setting and four per live
setting. Columns are medians except for the largest recovery time.

Open and Sync measure CPU seconds on the sink's receive and file-sync
threads over the mission. With `DTN_SINK_CPU=1` the controller also
records main and admission worker CPU in the CSV. It samples Linux
`/proc` thread counters immediately before release and just after EOF.
Short per-thread intervals may round to zero at the host tick
resolution. These fields exclude driver helper threads. Whole-process
counters remain the source for utilization and CPU cost. One logical
CPU running throughout is 100%.

| Contact | KiB | Cap | Bundle MiB | Build | Recovery s | Max s | MiB/s | CPU % | CPU s/MiB | Open CPU s | Sync CPU s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gap | 16 | 1 | 2 | Old | 2.276 | 2.397 | 2.586 | 18.50 | 0.07147 | 0.310 | 0.315 |
| gap | 16 | 1 | 2 | New | 2.271 | 2.409 | 2.586 | 17.91 | 0.06937 | 0.290 | 0.305 |
| live | 16 | 1 | 2 | Old | – | – | 13.685 | 107.19 | 0.07569 | 0.290 | 0.315 |
| live | 16 | 1 | 2 | New | – | – | 13.926 | 103.94 | 0.07497 | 0.270 | 0.325 |
| live | 64 | 16 | 4 | Old | – | – | 34.167 | 143.01 | 0.04128 | 0.095 | 0.145 |
| live | 64 | 16 | 4 | New | – | – | 34.574 | 136.52 | 0.03810 | 0.090 | 0.135 |
| live | 256 | 4 | 2 | Old | – | – | 51.462 | 161.58 | 0.03155 | 0.090 | 0.000 |
| live | 256 | 4 | 2 | New | – | – | 51.602 | 161.32 | 0.03172 | 0.090 | 0.000 |
| live | 1024 | 16 | 4 | Old | – | – | 45.388 | 138.45 | 0.03047 | 0.110 | 0.000 |
| live | 1024 | 16 | 4 | New | – | – | 46.380 | 139.60 | 0.03035 | 0.105 | 0.000 |

## Comparison with the previous full sweep

Each row groups 30 GPU runs across all three caps and both payload
sizes. Rate and first-publication changes are medians of per-trial
differences relative to the earlier sweep. Lower cost counts transfers
using fewer CPU seconds per useful MiB. The sweeps ran at different
times. The alternating controls above better isolate the build change.

| KiB | Contact | Previous CPU % | Updated CPU % | Previous CPU s/MiB | Updated CPU s/MiB | Lower cost | Median rate change | Median first change ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | live | 94.5 | 93.5 | 0.0638 | 0.0655 | 6/30 | -3.3% | +0.4 |
| 16 | gap | 16.0 | 16.4 | 0.0609 | 0.0627 | 16/30 | +0.0% | +0.1 |
| 64 | live | 136.4 | 137.3 | 0.0384 | 0.0380 | 14/30 | +0.8% | -0.0 |
| 64 | gap | 10.4 | 10.5 | 0.0353 | 0.0358 | 9/30 | -0.3% | +5.2 |
| 256 | live | 159.7 | 161.5 | 0.0304 | 0.0305 | 15/30 | -0.7% | -5.3 |
| 256 | gap | 9.4 | 9.3 | 0.0310 | 0.0307 | 16/30 | -0.1% | -5.0 |
| 1024 | live | 137.6 | 139.9 | 0.0288 | 0.0291 | 15/30 | +1.3% | -8.3 |
| 1024 | gap | 9.1 | 9.0 | 0.0305 | 0.0299 | 18/30 | -0.2% | -5.5 |

Gap is GPU recovery minus the corresponding Rust CPU recovery.
Positive values favor CPU. Three caps share the CPU measurement
within a round. Wins use this sweep only.

| KiB | Previous gap ms | Updated gap ms | CPU recovery wins | GPU live app wins | GPU gap app wins |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 145.8 | 177.4 | 30/30 | 23/30 | 8/30 |
| 64 | 89.6 | 120.5 | 30/30 | 30/30 | 14/30 |
| 256 | 36.4 | 56.3 | 28/30 | 30/30 | 24/30 |
| 1024 | 31.2 | 52.3 | 29/30 | 30/30 | 26/30 |
| All | 62.6 | 82.5 | 117/120 | 113/120 | 72/120 |

## Full five-node comparison

Five rounds rotate the execution order through every position.
The first two tables give median application MiB/s. Best cap is
selected after measurement. Codec saving is CPU minus GPU encode
and verify time. Mission cost is GPU minus CPU mission time. Net
saving is the within-round difference. Independent medians need
not add up. The fixed-cap table pools both payload sizes. The final
table shows every configuration with observed rate ranges. CPU
denotes Rust CPU and GPU numbers denote batch caps.

### Continuous contact

| Bundle MiB | Segment KiB | C | Rust CPU | GPU 1 | GPU 4 | GPU 16 | Best cap | vs CPU | Wins | Codec saving ms | Mission cost ms | Net saving ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | 2.361 | 13.831 | 13.845 | 14.345 | 14.250 | 4 | +3.7% | 5/5 | 118.5 | +22.1 | +93.2 |
| 2 | 64 | 6.482 | 33.234 | 35.606 | 36.655 | 36.342 | 4 | +10.3% | 5/5 | 121.5 | +16.3 | +105.6 |
| 2 | 256 | 13.191 | 44.033 | 52.252 | 54.279 | 51.614 | 4 | +23.3% | 5/5 | 120.1 | -4.6 | +128.4 |
| 2 | 1024 | 14.496 | 42.472 | 48.109 | 48.151 | 47.919 | 4 | +13.4% | 5/5 | 122.8 | +17.1 | +101.7 |
| 4 | 16 | 2.393 | 13.766 | 13.907 | 14.255 | 14.224 | 4 | +3.6% | 4/5 | 112.3 | +25.4 | +86.9 |
| 4 | 64 | 6.569 | 32.506 | 35.595 | 36.313 | 36.010 | 4 | +11.7% | 5/5 | 111.2 | +26.1 | +87.5 |
| 4 | 256 | 13.110 | 45.586 | 53.034 | 52.687 | 52.697 | 1 | +16.3% | 5/5 | 115.5 | +5.8 | +107.4 |
| 4 | 1024 | 14.525 | 42.678 | 47.872 | 48.852 | 47.244 | 4 | +14.5% | 5/5 | 116.8 | +19.3 | +98.3 |

### Interrupted contact

| Bundle MiB | Segment KiB | C | Rust CPU | GPU 1 | GPU 4 | GPU 16 | Best cap | vs CPU | Wins | Codec saving ms | Mission cost ms | Net saving ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | 1.313 | 2.623 | 2.598 | 2.627 | 2.636 | 16 | +0.5% | 3/5 | 115.5 | +114.1 | +0.6 |
| 2 | 64 | 2.178 | 2.939 | 2.931 | 2.934 | 2.955 | 16 | +0.5% | 5/5 | 120.4 | +67.4 | +48.0 |
| 2 | 256 | 2.511 | 3.006 | 3.010 | 3.032 | 3.027 | 4 | +0.9% | 5/5 | 119.5 | +29.5 | +90.0 |
| 2 | 1024 | 2.436 | 2.978 | 2.998 | 2.990 | 2.998 | 16 | +0.7% | 5/5 | 126.2 | +59.4 | +61.3 |
| 4 | 16 | 1.352 | 2.628 | 2.598 | 2.616 | 2.630 | 16 | +0.1% | 2/5 | 112.7 | +121.6 | -9.1 |
| 4 | 64 | 2.175 | 2.942 | 2.934 | 2.938 | 2.948 | 16 | +0.2% | 4/5 | 113.0 | +77.8 | +38.7 |
| 4 | 256 | 2.348 | 3.008 | 3.006 | 3.026 | 3.029 | 16 | +0.7% | 5/5 | 115.4 | +43.0 | +71.6 |
| 4 | 1024 | 2.564 | 2.982 | 3.001 | 3.011 | 2.982 | 4 | +1.0% | 5/5 | 117.5 | +9.4 | +105.3 |

### GPU wins with a fixed batch cap

| Segment KiB | Cap | Live application | Live mission | Gap application | Gap recovery |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 1 | 5/10 | 0/10 | 0/10 | 0/10 |
| 16 | 4 | 9/10 | 2/10 | 3/10 | 0/10 |
| 16 | 16 | 9/10 | 1/10 | 5/10 | 0/10 |
| 64 | 1 | 10/10 | 1/10 | 1/10 | 0/10 |
| 64 | 4 | 10/10 | 3/10 | 4/10 | 0/10 |
| 64 | 16 | 10/10 | 4/10 | 9/10 | 0/10 |
| 256 | 1 | 10/10 | 1/10 | 5/10 | 0/10 |
| 256 | 4 | 10/10 | 4/10 | 9/10 | 2/10 |
| 256 | 16 | 10/10 | 2/10 | 10/10 | 0/10 |
| 1024 | 1 | 10/10 | 2/10 | 10/10 | 0/10 |
| 1024 | 4 | 10/10 | 3/10 | 9/10 | 0/10 |
| 1024 | 16 | 10/10 | 3/10 | 7/10 | 1/10 |

### All configurations

| MiB | KiB | Mode | Build | App MiB/s | Range | Wins | Encode ms | Check ms | Mission MiB/s | First ms | EOF s | Recovery s | CPU % | CPU s/MiB |
| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | live | C | 2.361 | 2.352–2.373 | 0 | 258.9 | 241.2 | 2.454 | 118.8 | 13.045 | - | 74.5 | 0.3147 |
| 2 | 16 | live | CPU | 13.831 | 13.195–14.010 | - | 97.3 | 71.3 | 14.927 | 47.0 | 2.145 | - | 89.7 | 0.0642 |
| 2 | 16 | live | GPU 1 | 13.845 | 13.291–14.174 | 4 | 39.6 | 10.6 | 14.174 | 52.1 | 2.259 | - | 103.2 | 0.0743 |
| 2 | 16 | live | GPU 4 | 14.345 | 14.187–14.836 | 5 | 40.1 | 10.0 | 14.685 | 46.9 | 2.180 | - | 92.9 | 0.0654 |
| 2 | 16 | live | GPU 16 | 14.250 | 13.698–14.951 | 5 | 40.8 | 10.2 | 14.580 | 47.0 | 2.196 | - | 92.1 | 0.0633 |
| 2 | 16 | gap | C | 1.313 | 1.295–1.350 | 0 | 260.1 | 241.7 | 1.341 | 144.6 | 23.876 | 13.538 | 52.8 | 0.3913 |
| 2 | 16 | gap | CPU | 2.623 | 2.619–2.642 | - | 96.3 | 71.2 | 2.661 | 37.0 | 12.033 | 1.987 | 15.9 | 0.0607 |
| 2 | 16 | gap | GPU 1 | 2.598 | 2.564–2.607 | 0 | 39.2 | 10.9 | 2.609 | 36.6 | 12.269 | 2.219 | 18.0 | 0.0689 |
| 2 | 16 | gap | GPU 4 | 2.627 | 2.600–2.638 | 2 | 40.2 | 10.2 | 2.639 | 36.6 | 12.133 | 2.085 | 16.3 | 0.0619 |
| 2 | 16 | gap | GPU 16 | 2.636 | 2.616–2.643 | 3 | 41.2 | 10.2 | 2.648 | 31.1 | 12.088 | 2.046 | 15.8 | 0.0599 |
| 2 | 64 | live | C | 6.482 | 6.408–6.686 | 0 | 258.5 | 246.1 | 7.236 | 129.0 | 4.431 | - | 104.2 | 0.1595 |
| 2 | 64 | live | CPU | 33.234 | 31.286–33.749 | - | 98.0 | 71.5 | 40.496 | 52.4 | 0.792 | - | 131.7 | 0.0395 |
| 2 | 64 | live | GPU 1 | 35.606 | 34.015–36.705 | 5 | 40.6 | 10.5 | 37.783 | 63.1 | 0.849 | - | 138.5 | 0.0392 |
| 2 | 64 | live | GPU 4 | 36.655 | 35.347–37.330 | 5 | 39.7 | 9.9 | 39.017 | 68.7 | 0.822 | - | 136.9 | 0.0377 |
| 2 | 64 | live | GPU 16 | 36.342 | 34.009–36.664 | 5 | 39.3 | 9.9 | 38.760 | 62.9 | 0.827 | - | 133.5 | 0.0372 |
| 2 | 64 | gap | C | 2.178 | 2.019–2.195 | 0 | 258.1 | 240.7 | 2.259 | 124.6 | 14.192 | 3.811 | 49.0 | 0.2380 |
| 2 | 64 | gap | CPU | 2.939 | 2.927–2.943 | - | 97.5 | 71.9 | 2.992 | 41.6 | 10.717 | 0.664 | 10.7 | 0.0364 |
| 2 | 64 | gap | GPU 1 | 2.931 | 2.915–2.937 | 0 | 40.1 | 11.0 | 2.951 | 36.9 | 10.866 | 0.817 | 10.9 | 0.0373 |
| 2 | 64 | gap | GPU 4 | 2.934 | 2.923–2.946 | 2 | 49.5 | 10.2 | 2.956 | 42.2 | 10.847 | 0.794 | 10.9 | 0.0372 |
| 2 | 64 | gap | GPU 16 | 2.955 | 2.928–2.963 | 5 | 41.0 | 10.4 | 2.975 | 42.0 | 10.778 | 0.725 | 10.2 | 0.0346 |
| 2 | 256 | live | C | 13.191 | 13.131–13.446 | 0 | 256.4 | 240.4 | 16.742 | 139.8 | 1.926 | - | 140.3 | 0.1059 |
| 2 | 256 | live | CPU | 44.033 | 43.830–46.260 | - | 95.3 | 71.7 | 57.981 | 115.4 | 0.556 | - | 143.6 | 0.0320 |
| 2 | 256 | live | GPU 1 | 52.252 | 46.672–54.992 | 5 | 38.8 | 10.4 | 56.930 | 130.2 | 0.566 | - | 160.8 | 0.0302 |
| 2 | 256 | live | GPU 4 | 54.279 | 53.200–54.711 | 5 | 37.7 | 10.5 | 59.619 | 110.1 | 0.541 | - | 161.7 | 0.0296 |
| 2 | 256 | live | GPU 16 | 51.614 | 47.907–52.658 | 5 | 37.9 | 10.7 | 56.344 | 130.5 | 0.572 | - | 158.0 | 0.0306 |
| 2 | 256 | gap | C | 2.511 | 2.335–2.543 | 0 | 256.8 | 240.4 | 2.634 | 149.9 | 12.245 | 1.873 | 49.4 | 0.1979 |
| 2 | 256 | gap | CPU | 3.006 | 3.000–3.008 | - | 96.3 | 71.9 | 3.078 | 46.8 | 10.478 | 0.434 | 9.3 | 0.0311 |
| 2 | 256 | gap | GPU 1 | 3.010 | 3.006–3.018 | 4 | 37.9 | 9.8 | 3.048 | 41.6 | 10.581 | 0.528 | 9.1 | 0.0304 |
| 2 | 256 | gap | GPU 4 | 3.032 | 3.013–3.036 | 5 | 37.8 | 10.4 | 3.069 | 47.1 | 10.507 | 0.464 | 9.4 | 0.0311 |
| 2 | 256 | gap | GPU 16 | 3.027 | 3.020–3.030 | 5 | 36.6 | 10.1 | 3.063 | 47.0 | 10.529 | 0.465 | 9.4 | 0.0312 |
| 2 | 1024 | live | C | 14.496 | 14.154–14.993 | 0 | 258.0 | 243.0 | 19.490 | 207.3 | 1.693 | - | 149.2 | 0.0999 |
| 2 | 1024 | live | CPU | 42.472 | 36.946–42.649 | - | 96.5 | 73.3 | 56.619 | 256.0 | 0.583 | - | 131.2 | 0.0308 |
| 2 | 1024 | live | GPU 1 | 48.109 | 45.607–49.156 | 5 | 36.2 | 9.7 | 53.224 | 283.7 | 0.620 | - | 139.5 | 0.0286 |
| 2 | 1024 | live | GPU 4 | 48.151 | 47.587–49.333 | 5 | 37.8 | 11.1 | 53.512 | 277.1 | 0.617 | - | 140.4 | 0.0286 |
| 2 | 1024 | live | GPU 16 | 47.919 | 46.344–47.948 | 5 | 36.6 | 9.9 | 53.084 | 287.1 | 0.622 | - | 143.2 | 0.0301 |
| 2 | 1024 | gap | C | 2.436 | 2.390–2.614 | 0 | 266.0 | 247.6 | 2.612 | 166.7 | 12.636 | 2.292 | 45.8 | 0.1751 |
| 2 | 1024 | gap | CPU | 2.978 | 2.952–2.984 | - | 97.3 | 75.7 | 3.122 | 57.0 | 10.571 | 0.503 | 9.7 | 0.0327 |
| 2 | 1024 | gap | GPU 1 | 2.998 | 2.985–3.000 | 5 | 37.9 | 11.7 | 3.106 | 62.7 | 10.625 | 0.545 | 8.9 | 0.0296 |
| 2 | 1024 | gap | GPU 4 | 2.990 | 2.896–2.992 | 4 | 38.8 | 10.1 | 3.096 | 57.3 | 10.659 | 0.585 | 9.1 | 0.0303 |
| 2 | 1024 | gap | GPU 16 | 2.998 | 2.992–3.004 | 5 | 37.5 | 12.4 | 3.105 | 67.6 | 10.626 | 0.550 | 9.1 | 0.0304 |
| 4 | 16 | live | C | 2.393 | 2.382–2.419 | 0 | 258.7 | 245.9 | 2.489 | 114.0 | 12.862 | - | 74.6 | 0.3131 |
| 4 | 16 | live | CPU | 13.766 | 13.581–14.345 | - | 90.6 | 73.5 | 14.819 | 46.8 | 2.160 | - | 89.4 | 0.0646 |
| 4 | 16 | live | GPU 1 | 13.907 | 13.326–14.240 | 1 | 41.4 | 11.3 | 14.245 | 52.4 | 2.247 | - | 103.1 | 0.0740 |
| 4 | 16 | live | GPU 4 | 14.255 | 13.880–14.365 | 4 | 40.8 | 10.5 | 14.589 | 47.1 | 2.195 | - | 93.2 | 0.0649 |
| 4 | 16 | live | GPU 16 | 14.224 | 13.360–14.498 | 4 | 39.8 | 11.4 | 14.566 | 46.9 | 2.198 | - | 89.3 | 0.0627 |
| 4 | 16 | gap | C | 1.352 | 1.291–1.396 | 0 | 258.2 | 244.9 | 1.383 | 88.2 | 23.147 | 12.814 | 52.5 | 0.4027 |
| 4 | 16 | gap | CPU | 2.628 | 2.621–2.641 | - | 92.8 | 73.8 | 2.666 | 31.3 | 12.010 | 1.967 | 15.9 | 0.0603 |
| 4 | 16 | gap | GPU 1 | 2.598 | 2.589–2.604 | 0 | 40.3 | 11.4 | 2.611 | 32.3 | 12.264 | 2.227 | 17.8 | 0.0684 |
| 4 | 16 | gap | GPU 4 | 2.616 | 2.578–2.642 | 1 | 40.3 | 10.8 | 2.629 | 36.2 | 12.179 | 2.131 | 16.3 | 0.0618 |
| 4 | 16 | gap | GPU 16 | 2.630 | 2.590–2.640 | 2 | 40.7 | 10.6 | 2.643 | 26.2 | 12.113 | 2.073 | 16.0 | 0.0605 |
| 4 | 64 | live | C | 6.569 | 6.433–6.729 | 0 | 262.1 | 245.1 | 7.385 | 129.4 | 4.341 | - | 104.9 | 0.1586 |
| 4 | 64 | live | CPU | 32.506 | 31.987–33.033 | - | 90.4 | 72.5 | 39.265 | 62.9 | 0.817 | - | 128.3 | 0.0394 |
| 4 | 64 | live | GPU 1 | 35.595 | 34.076–36.427 | 5 | 39.6 | 10.5 | 37.781 | 67.9 | 0.849 | - | 137.5 | 0.0393 |
| 4 | 64 | live | GPU 4 | 36.313 | 33.349–37.766 | 5 | 41.0 | 10.7 | 38.521 | 62.8 | 0.832 | - | 139.9 | 0.0377 |
| 4 | 64 | live | GPU 16 | 36.010 | 32.706–37.966 | 5 | 40.1 | 11.2 | 38.505 | 62.6 | 0.833 | - | 137.3 | 0.0367 |
| 4 | 64 | gap | C | 2.175 | 2.031–2.180 | 0 | 260.2 | 243.4 | 2.256 | 124.2 | 14.211 | 3.861 | 52.7 | 0.2458 |
| 4 | 64 | gap | CPU | 2.942 | 2.924–2.950 | - | 90.6 | 72.6 | 2.993 | 36.7 | 10.714 | 0.668 | 10.6 | 0.0359 |
| 4 | 64 | gap | GPU 1 | 2.934 | 2.920–2.941 | 1 | 40.0 | 11.2 | 2.953 | 41.8 | 10.858 | 0.808 | 10.9 | 0.0371 |
| 4 | 64 | gap | GPU 4 | 2.938 | 2.937–2.946 | 2 | 39.8 | 11.4 | 2.958 | 42.1 | 10.840 | 0.787 | 10.5 | 0.0355 |
| 4 | 64 | gap | GPU 16 | 2.948 | 2.943–2.955 | 4 | 39.1 | 10.4 | 2.968 | 36.7 | 10.804 | 0.756 | 10.1 | 0.0343 |
| 4 | 256 | live | C | 13.110 | 12.938–13.240 | 0 | 256.0 | 241.8 | 16.576 | 129.5 | 1.946 | - | 139.2 | 0.1057 |
| 4 | 256 | live | CPU | 45.586 | 44.136–46.211 | - | 89.6 | 73.3 | 59.704 | 109.9 | 0.540 | - | 141.9 | 0.0309 |
| 4 | 256 | live | GPU 1 | 53.034 | 52.303–54.940 | 5 | 36.5 | 11.2 | 58.039 | 125.0 | 0.556 | - | 161.3 | 0.0299 |
| 4 | 256 | live | GPU 4 | 52.687 | 47.981–55.857 | 5 | 39.7 | 11.0 | 57.894 | 120.1 | 0.557 | - | 162.0 | 0.0296 |
| 4 | 256 | live | GPU 16 | 52.697 | 50.470–55.265 | 5 | 36.3 | 10.7 | 57.436 | 125.5 | 0.561 | - | 162.4 | 0.0308 |
| 4 | 256 | gap | C | 2.348 | 2.338–2.532 | 0 | 258.2 | 242.8 | 2.457 | 129.1 | 13.128 | 2.795 | 50.8 | 0.2133 |
| 4 | 256 | gap | CPU | 3.008 | 2.999–3.018 | - | 90.0 | 72.8 | 3.078 | 36.4 | 10.478 | 0.419 | 9.6 | 0.0318 |
| 4 | 256 | gap | GPU 1 | 3.006 | 3.003–3.015 | 1 | 40.3 | 10.6 | 3.042 | 41.8 | 10.601 | 0.542 | 9.4 | 0.0313 |
| 4 | 256 | gap | GPU 4 | 3.026 | 2.993–3.036 | 4 | 35.7 | 11.6 | 3.063 | 46.9 | 10.528 | 0.475 | 9.1 | 0.0299 |
| 4 | 256 | gap | GPU 16 | 3.029 | 3.020–3.034 | 5 | 36.5 | 10.6 | 3.066 | 42.5 | 10.519 | 0.460 | 9.4 | 0.0311 |
| 4 | 1024 | live | C | 14.525 | 14.025–15.190 | 0 | 259.6 | 243.3 | 19.516 | 176.4 | 1.691 | - | 147.4 | 0.1000 |
| 4 | 1024 | live | CPU | 42.678 | 39.585–43.527 | - | 88.7 | 73.4 | 56.025 | 256.6 | 0.589 | - | 130.2 | 0.0302 |
| 4 | 1024 | live | GPU 1 | 47.872 | 47.103–49.497 | 5 | 36.1 | 10.2 | 53.115 | 272.1 | 0.621 | - | 135.3 | 0.0282 |
| 4 | 1024 | live | GPU 4 | 48.852 | 47.690–49.196 | 5 | 35.5 | 10.4 | 54.166 | 276.7 | 0.609 | - | 136.7 | 0.0280 |
| 4 | 1024 | live | GPU 16 | 47.244 | 46.975–49.183 | 5 | 37.0 | 11.3 | 52.628 | 282.7 | 0.627 | - | 142.4 | 0.0299 |
| 4 | 1024 | gap | C | 2.564 | 2.443–2.645 | 0 | 262.1 | 242.4 | 2.758 | 155.9 | 11.966 | 1.567 | 46.2 | 0.1852 |
| 4 | 1024 | gap | CPU | 2.982 | 2.981–2.993 | - | 93.3 | 72.8 | 3.123 | 62.5 | 10.567 | 0.487 | 9.2 | 0.0310 |
| 4 | 1024 | gap | GPU 1 | 3.001 | 2.984–3.014 | 5 | 37.1 | 10.4 | 3.108 | 62.3 | 10.619 | 0.540 | 8.8 | 0.0292 |
| 4 | 1024 | gap | GPU 4 | 3.011 | 3.006–3.014 | 5 | 36.3 | 10.2 | 3.119 | 57.1 | 10.582 | 0.519 | 8.8 | 0.0292 |
| 4 | 1024 | gap | GPU 16 | 2.982 | 2.958–3.005 | 2 | 36.3 | 10.5 | 3.088 | 62.1 | 10.685 | 0.617 | 9.0 | 0.0299 |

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

The final results contain 400 verified transfers and 48 matched
controls, including 216 interruptions. One earlier attempt at matrix
row 240 (Rust CPU, 4 MiB bundles, 256 KiB segments, gap, round 2)
passed byte comparison but failed the relay 3 startup evidence check
before the independent archive audit. It produced no CSV row.
The original private log was automatically discarded.

A regression test reproduced a counting error when termination
leaves a partial log line before the next startup marker. The driver
now checks exactly one marker per enabled generation using launch
offsets. It rejects misplaced, duplicate or missing markers. The
exact cause of the rejected attempt could not be confirmed. The
driver validated the 239-row prefix and resumed with a successful
fresh attempt at row 240 using the same binaries. Prior rows and
controls used the original whole-log count.

Each trial had private state and an isolated Linux IPC
namespace. Checks included byte-exact output, application CRCs, route
and sequence, receipts, SQLite consistency, sustained drain, custody
survival and blocked forwarding during the outage. C reported zero
custody sequence lookup errors. The updated matrix matched the input
hashes from the earlier study. The same payload layout matched between
matrix and controls.

The independent reference peer verified 218,240 archived records in
the matrix and 54,624 in the controls. Together these covered 272,864
records, 545,728 GCM tags and 272,864 integrity blocks across 368 Rust
archives, with per-transfer IV uniqueness checks. Thirty-two first-record
replays account for 64 additional receive targets. Each ID was archived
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
lab="$(mktemp -d /tmp/dtn-delay.XXXXXXXX)"
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = 1a00ff495eae27870724db1298f35cd2c1a0863e
export RUSTUP_TOOLCHAIN=1.96.0 CUDA_CLANG=clang++-14
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
unset CCS_TRACE BPLIB_ORBIT_PROBE
unshare --user --map-current-user --ipc -- true
mkdir "$lab/previous-src" "$lab/previous" "$lab/current"
git -C "$RUST_REPO" archive 2506fb2b2a7507b1ec2e94f7f292883f1fd74bb1 | tar -xf - -C "$lab/previous-src"
RUST_REPO="$lab/previous-src" OUT="$lab/previous" GPU_GCM=pipeline LARGE_SEGMENTS=1 bash scripts/build_secure.sh
export OUT="$lab/current"
GPU_GCM=pipeline LARGE_SEGMENTS=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
export DTN_SINK_CPU=1
python3 scripts/compare_recovery.py --tail --previous "$lab/previous" --build "$OUT" --rust "$RUST_REPO"
python3 scripts/compare_application.py --build "$OUT" --rust "$RUST_REPO"
```

Use `--resume` with the same binaries to validate a completed prefix
and continue. The drivers create `tail-pairs.csv` and
`application.csv` under the current build. Each successful Rust trial
is audited before its temporary state is released. The control driver
also retains individual measurement rows in the private build.

Regenerate all tables from the public CSVs and run the offline checks.

```bash
python3 scripts/compare_recovery.py --tail --csv docs/wsl-gpu-delay-pairs.csv --matrices docs/wsl-gpu-host-cost.csv docs/wsl-gpu-delay.csv
python3 scripts/compare_application.py --csv docs/wsl-gpu-delay.csv
python3 scripts/compare_recovery.py --tail --csv docs/wsl-gpu-delay-early.csv
python3 scripts/test_compare_application.py
python3 docs/check_documentation.py
```
