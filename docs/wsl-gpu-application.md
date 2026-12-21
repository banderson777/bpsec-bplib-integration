# When GPU acceleration helps a checksummed five-node transfer

21 December 2026 UTC · [400 measured transfers](wsl-gpu-application.csv) · [Previous 8 MiB study](wsl-gpu-pipeline.md#checksummed-application-results) · [Rust pipeline revision](https://github.com/banderson777/bpsec-bplib-rust/blob/c7e31a5a51ffbbebf70e3365bc35b3f60a47359f/docs/gpu-pipeline.md)

**For continuous contacts, 64 KiB was the smallest tested mission
segment with a consistent GPU advantage.** With a fixed GPU batch cap
of 16, both application payload sizes beat Rust CPU in every live
round at 64, 256 and 1024 KiB. That is 30 wins in 30 comparisons.
The same configuration won only four of those comparisons on the
encrypted mission clock alone. The difference came primarily from
encoding and checking the application bundles.

**For recovery after an interruption, choose Rust CPU on this host.**
It reached verified EOF sooner after relay restart in all 120 paired
comparisons against GPU. GPU recovery took an additional 31–906 ms.
At 256 KiB and 1 MiB, the faster application stages sometimes offset
this delay in total throughput. The best median GPU advantage during
interrupted contact was only 0.5%, including the outage.

## Choosing a batch cap

The application payload is the useful data in one checksummed BPv7
bundle. The mission segment is the unit sent through the encrypted
custody chain. The GPU cap limits the number of mission records in
one AES-GCM group. All transfers carried **32 MiB of useful data**.

| Mission segment | Live contact result with one fixed setting for both payload sizes |
| --- | --- |
| 16 KiB | At cap 16 the GPU lead was 1.1–1.2% and it won 7 of 10 rounds. Cap 1 lost on both medians. The small lead varied by round. |
| 64 KiB | Cap 16 won 10 of 10 rounds, with 6.3–7.2% higher median throughput. |
| 256 KiB | Every cap won all 10 rounds. Cap 16 led Rust CPU by 8.6–8.9%. |
| 1 MiB | Cap 4 won 10 of 10 rounds and led Rust CPU by 12.2–12.9%. Cap 1 reached the highest individual configuration median but lost one round. |

The largest median gain was **15.1%** with eight 4 MiB bundles,
1 MiB segments and cap 1. Throughput reached 46.019 MiB/s versus
39.965 on Rust CPU and 14.703 on C. The GPU range was 37.679–48.241
MiB/s. The first mission segment arrived at 166.7 ms versus 151.8 ms
on Rust CPU. Combined host consumption was 0.0300 versus 0.0297 CPU
seconds per useful MiB. Higher throughput did not guarantee earlier
first delivery or lower host cost.

The measured break-even condition is that time saved in the two
application stages exceeds any extra mission time. Across all trials
the median combined encode and verify times were 494.2 ms on C,
162.3 ms on Rust CPU and 47.4 ms on GPU. For example, at 2 MiB per
bundle, 64 KiB segments and cap 16, matched live rounds saved a median
120.8 ms in the application and cost 26.3 ms in the mission. Under
interruption the corresponding saving was 121.9 ms and the mission
cost grew to 181.4 ms.

## Reading the measurements

Rates are MiB/s. CPU in these tables means Rust CPU. Each throughput
entry is the median of five transfers. The first two tables select
the highest median GPU rate per row after measurement, which favors
GPU. The percentage compares that median with the Rust CPU median.
Wins compare the chosen cap with CPU within the same round. The
fixed-cap table shows all settings across both payload sizes. Each
round has one shared CPU comparison for the three caps, so the win
counts across caps are dependent.

Codec saving is CPU minus GPU encode and verify time. Mission cost
is GPU minus CPU mission time. Net saving subtracts the cost from
the saving **within each pair**. The three columns show separate
medians, so the displayed values need not add up. The full tables
give the observed ranges and separate mission metrics. Each clock
and host utilization column also has its own median.

### Continuous contact

| Bundle MiB | Segment KiB | C | Rust CPU | GPU 1 | GPU 4 | GPU 16 | Best cap | vs CPU | Wins | Codec saving ms | Mission cost ms | Net saving ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | 2.394 | 8.379 | 8.180 | 8.459 | 8.482 | 16 | +1.2% | 4/5 | 118.8 | +25.3 | +98.0 |
| 2 | 64 | 6.635 | 22.257 | 22.805 | 23.965 | 23.651 | 4 | +7.7% | 4/5 | 120.4 | +40.4 | +78.2 |
| 2 | 256 | 13.272 | 38.650 | 40.973 | 41.698 | 42.077 | 16 | +8.9% | 5/5 | 118.2 | +51.6 | +65.5 |
| 2 | 1024 | 14.867 | 40.455 | 45.028 | 45.655 | 44.811 | 4 | +12.9% | 5/5 | 116.3 | +21.3 | +93.5 |
| 4 | 16 | 2.408 | 8.438 | 8.259 | 8.509 | 8.530 | 16 | +1.1% | 3/5 | 111.8 | +77.1 | +34.7 |
| 4 | 64 | 6.620 | 22.239 | 23.237 | 22.891 | 23.848 | 16 | +7.2% | 5/5 | 113.8 | +30.7 | +83.1 |
| 4 | 256 | 13.402 | 38.350 | 41.970 | 42.068 | 41.647 | 4 | +9.7% | 5/5 | 112.7 | +37.3 | +73.8 |
| 4 | 1024 | 14.703 | 39.965 | 46.019 | 44.860 | 43.951 | 1 | +15.1% | 4/5 | 108.3 | -5.0 | +110.6 |

### Interrupted contact

| Bundle MiB | Segment KiB | C | Rust CPU | GPU 1 | GPU 4 | GPU 16 | Best cap | vs CPU | Wins | Codec saving ms | Mission cost ms | Net saving ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | 1.318 | 2.354 | 2.237 | 2.254 | 2.303 | 16 | -2.2% | 0/5 | 119.6 | +401.5 | -280.9 |
| 2 | 64 | 2.170 | 2.819 | 2.772 | 2.775 | 2.807 | 16 | -0.5% | 1/5 | 121.9 | +181.4 | -58.3 |
| 2 | 256 | 2.351 | 2.959 | 2.945 | 2.971 | 2.974 | 16 | +0.5% | 5/5 | 117.3 | +65.8 | +50.9 |
| 2 | 1024 | 2.649 | 2.960 | 2.965 | 2.965 | 2.962 | 1 | +0.2% | 3/5 | 113.5 | +94.8 | +17.4 |
| 4 | 16 | 1.300 | 2.357 | 2.241 | 2.251 | 2.291 | 16 | -2.8% | 0/5 | 112.3 | +451.3 | -339.5 |
| 4 | 64 | 2.176 | 2.823 | 2.786 | 2.788 | 2.814 | 16 | -0.3% | 0/5 | 112.9 | +155.4 | -41.5 |
| 4 | 256 | 2.340 | 2.964 | 2.948 | 2.968 | 2.970 | 16 | +0.2% | 3/5 | 111.2 | +95.1 | +14.3 |
| 4 | 1024 | 2.454 | 2.961 | 2.960 | 2.962 | 2.963 | 16 | +0.1% | 4/5 | 111.4 | +101.1 | +10.7 |

### GPU wins with a fixed batch cap

| Segment KiB | Cap | Live application | Live mission | Gap application | Gap recovery |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 1 | 3/10 | 0/10 | 0/10 | 0/10 |
| 16 | 4 | 7/10 | 3/10 | 0/10 | 0/10 |
| 16 | 16 | 7/10 | 4/10 | 0/10 | 0/10 |
| 64 | 1 | 8/10 | 1/10 | 0/10 | 0/10 |
| 64 | 4 | 8/10 | 2/10 | 0/10 | 0/10 |
| 64 | 16 | 10/10 | 1/10 | 1/10 | 0/10 |
| 256 | 1 | 10/10 | 1/10 | 0/10 | 0/10 |
| 256 | 4 | 10/10 | 1/10 | 8/10 | 0/10 |
| 256 | 16 | 10/10 | 1/10 | 8/10 | 0/10 |
| 1024 | 1 | 9/10 | 5/10 | 5/10 | 0/10 |
| 1024 | 4 | 10/10 | 3/10 | 5/10 | 0/10 |
| 1024 | 16 | 10/10 | 2/10 | 8/10 | 0/10 |

### All configurations

| MiB | KiB | Mode | Build | App MiB/s | Range | Wins | Encode ms | Check ms | Mission MiB/s | First ms | EOF s | Recovery s | CPU % | CPU s/MiB |
| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | live | C | 2.394 | 2.337–2.420 | 0 | 256.2 | 239.1 | 2.487 | 103.6 | 12.871 | - | 73.3 | 0.3069 |
| 2 | 16 | live | CPU | 8.379 | 7.862–8.498 | - | 95.3 | 71.5 | 8.764 | 37.1 | 3.653 | - | 46.7 | 0.0554 |
| 2 | 16 | live | GPU 1 | 8.180 | 8.059–8.330 | 2 | 36.8 | 10.0 | 8.287 | 41.7 | 3.863 | - | 56.8 | 0.0689 |
| 2 | 16 | live | GPU 4 | 8.459 | 8.104–8.633 | 4 | 36.5 | 10.2 | 8.569 | 37.1 | 3.736 | - | 50.0 | 0.0592 |
| 2 | 16 | live | GPU 16 | 8.482 | 8.189–8.725 | 4 | 36.9 | 10.2 | 8.596 | 41.4 | 3.724 | - | 48.7 | 0.0570 |
| 2 | 16 | gap | C | 1.318 | 1.300–1.319 | 0 | 251.1 | 238.4 | 1.346 | 134.7 | 23.789 | 13.450 | 50.3 | 0.3811 |
| 2 | 16 | gap | CPU | 2.354 | 2.333–2.355 | - | 95.3 | 71.2 | 2.384 | 31.9 | 13.430 | 3.382 | 12.3 | 0.0522 |
| 2 | 16 | gap | GPU 1 | 2.237 | 2.229–2.245 | 0 | 37.2 | 10.1 | 2.246 | 36.5 | 14.253 | 4.205 | 18.8 | 0.0842 |
| 2 | 16 | gap | GPU 4 | 2.254 | 2.238–2.273 | 0 | 36.5 | 10.3 | 2.262 | 36.2 | 14.153 | 4.105 | 16.3 | 0.0720 |
| 2 | 16 | gap | GPU 16 | 2.303 | 2.278–2.315 | 0 | 36.6 | 9.8 | 2.312 | 36.7 | 13.850 | 3.802 | 15.3 | 0.0665 |
| 2 | 64 | live | C | 6.635 | 6.545–6.729 | 0 | 256.1 | 239.3 | 7.407 | 119.0 | 4.329 | - | 104.5 | 0.1575 |
| 2 | 64 | live | CPU | 22.257 | 21.996–22.639 | - | 96.0 | 71.4 | 25.319 | 46.9 | 1.266 | - | 77.9 | 0.0348 |
| 2 | 64 | live | GPU 1 | 22.805 | 22.389–23.521 | 4 | 37.4 | 10.2 | 23.673 | 46.9 | 1.354 | - | 84.6 | 0.0376 |
| 2 | 64 | live | GPU 4 | 23.965 | 22.057–24.232 | 4 | 36.7 | 10.3 | 24.900 | 41.7 | 1.288 | - | 83.8 | 0.0354 |
| 2 | 64 | live | GPU 16 | 23.651 | 22.844–24.090 | 5 | 36.6 | 9.9 | 24.592 | 47.2 | 1.304 | - | 81.0 | 0.0342 |
| 2 | 64 | gap | C | 2.170 | 2.169–2.190 | 0 | 256.2 | 240.5 | 2.251 | 124.1 | 14.241 | 3.882 | 51.8 | 0.2369 |
| 2 | 64 | gap | CPU | 2.819 | 2.804–2.824 | - | 96.6 | 72.0 | 2.867 | 31.2 | 11.182 | 1.139 | 9.5 | 0.0336 |
| 2 | 64 | gap | GPU 1 | 2.772 | 2.764–2.783 | 0 | 38.1 | 9.9 | 2.789 | 41.7 | 11.495 | 1.457 | 12.0 | 0.0432 |
| 2 | 64 | gap | GPU 4 | 2.775 | 2.766–2.799 | 0 | 36.7 | 10.8 | 2.792 | 37.5 | 11.483 | 1.434 | 11.5 | 0.0414 |
| 2 | 64 | gap | GPU 16 | 2.807 | 2.788–2.810 | 1 | 35.8 | 11.1 | 2.824 | 41.9 | 11.352 | 1.304 | 10.4 | 0.0371 |
| 2 | 256 | live | C | 13.272 | 13.037–13.410 | 0 | 254.0 | 237.7 | 16.805 | 124.2 | 1.919 | - | 138.1 | 0.1040 |
| 2 | 256 | live | CPU | 38.650 | 38.064–39.119 | - | 94.4 | 70.1 | 48.687 | 72.7 | 0.662 | - | 114.6 | 0.0294 |
| 2 | 256 | live | GPU 1 | 40.973 | 38.951–42.920 | 5 | 36.9 | 9.9 | 43.891 | 73.1 | 0.735 | - | 126.3 | 0.0307 |
| 2 | 256 | live | GPU 4 | 41.698 | 39.031–42.670 | 5 | 36.8 | 10.0 | 44.743 | 72.7 | 0.721 | - | 127.0 | 0.0301 |
| 2 | 256 | live | GPU 16 | 42.077 | 40.396–43.135 | 5 | 36.2 | 10.5 | 45.172 | 69.3 | 0.714 | - | 124.8 | 0.0301 |
| 2 | 256 | gap | C | 2.351 | 2.330–2.542 | 0 | 253.2 | 237.7 | 2.459 | 144.9 | 13.115 | 2.777 | 43.4 | 0.1846 |
| 2 | 256 | gap | CPU | 2.959 | 2.956–2.965 | - | 93.9 | 70.2 | 3.028 | 41.7 | 10.650 | 0.602 | 8.6 | 0.0291 |
| 2 | 256 | gap | GPU 1 | 2.945 | 2.933–2.946 | 0 | 37.5 | 10.1 | 2.981 | 47.3 | 10.819 | 0.766 | 10.1 | 0.0342 |
| 2 | 256 | gap | GPU 4 | 2.971 | 2.961–2.973 | 5 | 37.0 | 9.8 | 3.007 | 41.6 | 10.726 | 0.679 | 9.0 | 0.0302 |
| 2 | 256 | gap | GPU 16 | 2.974 | 2.967–2.978 | 5 | 35.9 | 10.3 | 3.010 | 41.5 | 10.715 | 0.662 | 9.2 | 0.0310 |
| 2 | 1024 | live | C | 14.867 | 14.606–15.090 | 0 | 251.5 | 232.9 | 19.788 | 191.5 | 1.668 | - | 148.9 | 0.0992 |
| 2 | 1024 | live | CPU | 40.455 | 37.909–40.937 | - | 92.7 | 69.3 | 52.459 | 156.8 | 0.629 | - | 122.4 | 0.0302 |
| 2 | 1024 | live | GPU 1 | 45.028 | 44.359–47.569 | 5 | 36.0 | 9.9 | 49.629 | 167.5 | 0.665 | - | 133.5 | 0.0289 |
| 2 | 1024 | live | GPU 4 | 45.655 | 44.558–47.976 | 5 | 36.0 | 10.1 | 50.388 | 173.0 | 0.655 | - | 133.0 | 0.0295 |
| 2 | 1024 | live | GPU 16 | 44.811 | 44.015–45.705 | 5 | 34.5 | 10.3 | 49.229 | 177.8 | 0.670 | - | 135.1 | 0.0299 |
| 2 | 1024 | gap | C | 2.649 | 2.459–2.655 | 0 | 247.7 | 233.0 | 2.844 | 160.0 | 11.603 | 1.232 | 53.3 | 0.2117 |
| 2 | 1024 | gap | CPU | 2.960 | 2.957–2.967 | - | 92.7 | 68.0 | 3.099 | 62.8 | 10.649 | 0.574 | 9.2 | 0.0312 |
| 2 | 1024 | gap | GPU 1 | 2.965 | 2.950–2.975 | 3 | 37.0 | 9.8 | 3.071 | 62.5 | 10.745 | 0.666 | 9.7 | 0.0326 |
| 2 | 1024 | gap | GPU 4 | 2.965 | 2.951–2.974 | 3 | 36.4 | 9.7 | 3.070 | 67.9 | 10.749 | 0.668 | 9.5 | 0.0319 |
| 2 | 1024 | gap | GPU 16 | 2.962 | 2.844–2.964 | 4 | 35.8 | 9.9 | 3.068 | 67.9 | 10.756 | 0.677 | 9.6 | 0.0323 |
| 4 | 16 | live | C | 2.408 | 2.399–2.440 | 0 | 254.7 | 241.5 | 2.503 | 118.7 | 12.792 | - | 73.7 | 0.3069 |
| 4 | 16 | live | CPU | 8.438 | 8.066–8.647 | - | 88.3 | 72.2 | 8.815 | 36.5 | 3.632 | - | 46.6 | 0.0553 |
| 4 | 16 | live | GPU 1 | 8.259 | 7.635–8.289 | 1 | 36.8 | 9.8 | 8.366 | 42.3 | 3.827 | - | 56.1 | 0.0687 |
| 4 | 16 | live | GPU 4 | 8.509 | 8.121–8.748 | 3 | 37.0 | 11.0 | 8.626 | 41.9 | 3.711 | - | 49.6 | 0.0583 |
| 4 | 16 | live | GPU 16 | 8.530 | 7.936–8.785 | 3 | 37.5 | 10.6 | 8.640 | 36.3 | 3.706 | - | 49.0 | 0.0572 |
| 4 | 16 | gap | C | 1.300 | 1.292–1.392 | 0 | 255.7 | 241.3 | 1.328 | 139.9 | 24.112 | 13.742 | 51.6 | 0.3882 |
| 4 | 16 | gap | CPU | 2.357 | 2.344–2.368 | - | 87.6 | 72.2 | 2.387 | 36.6 | 13.413 | 3.364 | 12.2 | 0.0518 |
| 4 | 16 | gap | GPU 1 | 2.241 | 2.219–2.243 | 0 | 37.3 | 10.2 | 2.250 | 31.6 | 14.232 | 4.189 | 18.8 | 0.0839 |
| 4 | 16 | gap | GPU 4 | 2.251 | 2.235–2.278 | 0 | 37.1 | 10.5 | 2.260 | 41.7 | 14.167 | 4.113 | 17.0 | 0.0759 |
| 4 | 16 | gap | GPU 16 | 2.291 | 2.264–2.321 | 0 | 37.7 | 11.0 | 2.300 | 37.3 | 13.921 | 3.868 | 15.1 | 0.0659 |
| 4 | 64 | live | C | 6.620 | 6.591–6.692 | 0 | 256.8 | 243.4 | 7.400 | 129.2 | 4.333 | - | 104.5 | 0.1579 |
| 4 | 64 | live | CPU | 22.239 | 16.738–23.007 | - | 89.7 | 72.2 | 25.114 | 42.1 | 1.277 | - | 77.0 | 0.0346 |
| 4 | 64 | live | GPU 1 | 23.237 | 22.030–23.684 | 4 | 37.9 | 10.4 | 24.191 | 47.4 | 1.325 | - | 86.6 | 0.0371 |
| 4 | 64 | live | GPU 4 | 22.891 | 22.717–23.610 | 4 | 36.8 | 10.5 | 23.821 | 46.8 | 1.346 | - | 80.9 | 0.0350 |
| 4 | 64 | live | GPU 16 | 23.848 | 22.750–24.411 | 5 | 37.3 | 10.5 | 24.785 | 47.4 | 1.294 | - | 81.2 | 0.0340 |
| 4 | 64 | gap | C | 2.176 | 2.030–2.191 | 0 | 255.4 | 242.1 | 2.257 | 124.3 | 14.206 | 3.842 | 51.7 | 0.2363 |
| 4 | 64 | gap | CPU | 2.823 | 2.815–2.835 | - | 90.0 | 71.7 | 2.870 | 31.3 | 11.172 | 1.129 | 9.3 | 0.0331 |
| 4 | 64 | gap | GPU 1 | 2.786 | 2.780–2.796 | 0 | 37.5 | 10.4 | 2.805 | 36.7 | 11.429 | 1.374 | 12.1 | 0.0434 |
| 4 | 64 | gap | GPU 4 | 2.788 | 2.772–2.797 | 0 | 38.0 | 10.2 | 2.806 | 36.7 | 11.427 | 1.383 | 11.3 | 0.0409 |
| 4 | 64 | gap | GPU 16 | 2.814 | 2.804–2.819 | 0 | 38.9 | 10.9 | 2.832 | 42.2 | 11.323 | 1.269 | 10.4 | 0.0369 |
| 4 | 256 | live | C | 13.402 | 13.302–13.550 | 0 | 254.8 | 239.7 | 16.974 | 129.0 | 1.900 | - | 139.5 | 0.1042 |
| 4 | 256 | live | CPU | 38.350 | 35.180–39.359 | - | 88.5 | 71.5 | 47.969 | 63.5 | 0.672 | - | 118.0 | 0.0304 |
| 4 | 256 | live | GPU 1 | 41.970 | 39.995–42.000 | 5 | 37.6 | 10.3 | 45.045 | 67.9 | 0.716 | - | 126.9 | 0.0302 |
| 4 | 256 | live | GPU 4 | 42.068 | 39.547–43.249 | 5 | 37.1 | 10.4 | 45.178 | 68.4 | 0.714 | - | 126.0 | 0.0297 |
| 4 | 256 | live | GPU 16 | 41.647 | 39.202–42.572 | 5 | 36.5 | 10.7 | 44.734 | 82.9 | 0.721 | - | 123.4 | 0.0299 |
| 4 | 256 | gap | C | 2.340 | 2.315–2.534 | 0 | 254.8 | 239.7 | 2.447 | 123.9 | 13.178 | 2.825 | 43.5 | 0.1763 |
| 4 | 256 | gap | CPU | 2.964 | 2.954–2.970 | - | 88.1 | 72.7 | 3.031 | 41.7 | 10.641 | 0.587 | 8.6 | 0.0290 |
| 4 | 256 | gap | GPU 1 | 2.948 | 2.936–2.953 | 0 | 39.2 | 10.4 | 2.984 | 37.0 | 10.809 | 0.760 | 10.1 | 0.0344 |
| 4 | 256 | gap | GPU 4 | 2.968 | 2.953–2.972 | 3 | 38.2 | 10.5 | 3.005 | 42.0 | 10.732 | 0.678 | 9.1 | 0.0306 |
| 4 | 256 | gap | GPU 16 | 2.970 | 2.961–2.979 | 3 | 37.2 | 11.1 | 3.007 | 46.7 | 10.725 | 0.671 | 9.2 | 0.0309 |
| 4 | 1024 | live | C | 14.703 | 14.489–14.905 | 0 | 248.6 | 236.4 | 19.511 | 191.6 | 1.691 | - | 144.7 | 0.0979 |
| 4 | 1024 | live | CPU | 39.965 | 39.084–41.146 | - | 85.7 | 70.0 | 51.222 | 151.8 | 0.644 | - | 117.1 | 0.0297 |
| 4 | 1024 | live | GPU 1 | 46.019 | 37.679–48.241 | 4 | 38.8 | 10.6 | 51.254 | 166.7 | 0.644 | - | 138.1 | 0.0300 |
| 4 | 1024 | live | GPU 4 | 44.860 | 43.633–47.360 | 5 | 37.4 | 10.1 | 49.664 | 177.9 | 0.664 | - | 130.0 | 0.0290 |
| 4 | 1024 | live | GPU 16 | 43.951 | 42.493–45.274 | 5 | 36.8 | 10.1 | 48.429 | 182.8 | 0.681 | - | 130.1 | 0.0299 |
| 4 | 1024 | gap | C | 2.454 | 2.417–2.610 | 0 | 249.1 | 236.8 | 2.628 | 139.5 | 12.556 | 2.169 | 54.0 | 0.2193 |
| 4 | 1024 | gap | CPU | 2.961 | 2.960–2.965 | - | 87.9 | 70.4 | 3.099 | 63.3 | 10.647 | 0.565 | 9.3 | 0.0313 |
| 4 | 1024 | gap | GPU 1 | 2.960 | 2.927–2.971 | 2 | 37.7 | 10.5 | 3.066 | 67.8 | 10.763 | 0.683 | 9.5 | 0.0322 |
| 4 | 1024 | gap | GPU 4 | 2.962 | 2.951–2.969 | 2 | 36.5 | 10.2 | 3.068 | 63.0 | 10.757 | 0.683 | 9.4 | 0.0318 |
| 4 | 1024 | gap | GPU 16 | 2.963 | 2.958–2.969 | 4 | 36.7 | 10.0 | 3.069 | 62.5 | 10.752 | 0.676 | 9.6 | 0.0325 |

## Workload and clocks

The Ubuntu 22.04.5 WSL2 host used a Core i7-12700, GeForce RTX 3070 Ti,
NVIDIA driver 621.14, Rust 1.96.0 and Clang 14. The [existing encrypted
pipeline](wsl-gpu-pipeline.md#workload-and-reproduction) ran five
loopback processes with four STCP hops, persistent SQLite custody,
pre-provisioned keys, AES-256-GCM and HMAC-SHA-512. No PQ handshake
was used. C verified its 1000 ms retransmission setting in the node
logs. Rust source and relay retry delays remained one second, separate
from the ten-second socket deadline. Both Rust builds used the four-hop
window and grouped publication. GPU endpoints used two configured CUDA
streams. No C or Rust implementation code changed for this experiment.

- Each trial warmed the application codecs with one 4 MiB batch outside
  timing. The measured input was 16 × 2 MiB or 8 × 4 MiB. The framed
  lengths were 33,555,344 and 33,554,888 bytes respectively. Both
  layouts use the same padded size at each mission segment size.
  Padding is confined to the final segment. A separate protected EOF
  follows the data.
- Application throughput divides 32 MiB by the sum of warmed encode,
  mission and verify times. The codecs include local socket I/O.
  Encoding finishes before mission release. Verification uses the
  actual reassembled output without padding. Controller staging,
  reassembly, process startup, warmup and the independent archive
  audit are excluded. These are serial stage measurements.
- Mission throughput counts padded bytes from release through verified
  EOF. First and EOF use that same start. In gap runs relay 4 stopped
  after first publication, relay 3 restarted with custody pending,
  and relay 4 remained offline at least ten seconds. Recovery starts
  at the request to restart relay 4. Six seconds of stable empty
  custody were required outside timing.
- The full table combines the five mission processes, including stopped
  generations, with the two measured codec processes. CPU % divides
  their summed CPU seconds by serial time, with 100% for one logical
  CPU. CPU s/MiB divides by 32. The CSV's `cpu_pct` and `cpu_s_mib`
  describe only the mission, with padded bytes for its cost. The
  controller, GPU execution time as a resource measure and energy
  are excluded from the host CPU totals.
- Trials ran serially. Each of the five builds or cap settings occupied
  each order position once per five rounds. Payload order alternated.
  Segment sizes ran in ascending blocks. All valid measurements from
  the isolated run are included. Five repetitions and a single host
  support comparisons at these tested settings. They cannot locate
  an exact crossover between sizes, separate every GPU operation or
  establish a result for cold starts or real network contacts.

## Qualification and isolation

All 400 transfers passed, including 200 interrupted contacts. The 80
C, 80 Rust CPU and 240 Rust GPU runs delivered 4,800 application bundles
and 12.5 GiB of useful payload. Checks covered both application CRCs,
route, sequence, exact data, matching padded input hashes within each
layout, receipts, SQLite integrity and sustained custody drain.
Interrupted trials also checked retained IDs and blocked forwarding
during the outage. C reported zero custody sequence lookup errors.

Before releasing each Rust trial directory, the independent Python
reference peer verified the archived records against the inputs,
including IV uniqueness per transfer. Across 320 archives it verified
218,240 records, 436,480 GCM tags and 218,240 integrity blocks.
GPU runs recorded 1,920 transmit and 2,880 receive application CRC
launches. The mission protected 327,360 GPU targets and opened 327,408.
Twenty-four authenticated first-record replays after interruptions
accounted for the additional 48 targets. Each ID had one archived copy.

An initial run stopped during setup of transfer 87 when reused file
identifiers collided with retained Linux cFS PSP shared-memory keys.
The driver now uses a new Linux IPC namespace per transfer, shared
across its restarts. This preserves the restart test and releases
shared memory at trial exit. The full 400 ran again from the beginning.
The 86 earlier transfers are excluded. The trusted loopback ACK1,
software keys and GPU driver exposure have the same limits as the
previous lab. This is a performance experiment without FIPS or flight
qualification.

## Reproduce on Ubuntu WSL

Use the [build prerequisites](wsl-gpu-segments.md#reproduce-on-ubuntu-wsl),
initialized submodules, the linked Rust revision and a clean shell
without `BPNODE_*` settings. Linux must permit unprivileged user and
IPC namespaces. Use a trusted Rust checkout for the audit module.

```bash
umask 077
export OUT="$(mktemp -d /tmp/secure-app.XXXXXXXX)"
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
export RUSTUP_TOOLCHAIN=1.96.0 CUDA_CLANG=clang++-14
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
unset CCS_TRACE BPLIB_ORBIT_PROBE
unshare --user --map-current-user --ipc -- true
GPU_GCM=pipeline LARGE_SEGMENTS=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
python3 scripts/compare_application.py --build "$OUT" --rust "$RUST_REPO"
python3 scripts/compare_application.py --csv "$OUT/application.csv"
```

Use `--resume` with the same build to validate the completed prefix
and continue. The driver reserves successive ports in the 23000–27000
range by default. It keeps the CSV and releases private trial files
after each attempt. For manual investigation, `secure_x25.py` without
`--audit-temporary` retains the private tree. Its original 8 × 1 MiB
defaults still work. Keep private runtime directories out of Git.

Recreate the tables and run the offline checks from the integration
repository. The tests cover position balance, frame bounds, the prior
40-row application fixture and rejection of truncated or altered
measurement evidence.

```bash
python3 scripts/compare_application.py --csv docs/wsl-gpu-application.csv
python3 scripts/test_compare_application.py
python3 docs/check_documentation.py
```
