# Sink publication and GPU recovery on Ubuntu WSL

22 December 2026 UTC · [400 trials](wsl-gpu-publication.csv) · [64 controls](wsl-gpu-publication-pairs.csv) · [Earlier sweep](wsl-gpu-delay.md) · [Rust change and stage measurements](https://github.com/banderson777/bpsec-bplib-rust/blob/c0b9e00f8aad520b1ce5e020f4ec85db5f37c11b/docs/gpu-publication.md)

**All 464 transfers passed with one-second retransmission timers.**
The median GPU recovery delay relative to Rust CPU fell from 82.5
to 58.9 ms across the two full sweeps. GPU recovered first in 28
of 120 comparisons, up from three. CPU still recovered first in 92.
The gap narrowed at three sizes, most at 1 MiB (52.3 to 15.2 ms),
and widened at 256 KiB (56.3 to 79.0 ms). The slower 1 MiB GPU
result in the smaller matched study cautions against attributing
all of the cross-session change to the sink.

**For live throughput**, 2 MiB bundles with 256 KiB segments and
GPU batch cap four reached a median 52.091 MiB/s. Rust CPU delivered
44.746 and C delivered 12.045. GPU used 161.9% host CPU against
149.4% for Rust CPU, yet used fewer CPU seconds per useful MiB
(0.0311 versus 0.0336). GPU won 88 of 120 live application comparisons
and 77 of 120 interrupted ones. Checksumming gains can outweigh
slower mission recovery. With 1 MiB segments GPU won all 60
application comparisons across both contact modes.

**The tradeoff is higher CPU cost for smaller files.** Compared with
the earlier sweep, median live GPU rate improved 9.6% at 16 KiB
but CPU seconds per MiB rose from 0.0655 to 0.0860. At 256 KiB rate
fell 5.4%. No single setting minimized recovery time, CPU cost and
transfer time across all workloads.

## Remaining recovery gap

Publication affects both implementations. Authenticated opening,
including GPU completion, still precedes admission and staging.
In the diagnostic 1 MiB pair using the initial staged design, the
GPU reader took 153 ms against 73 ms on CPU. Directory sync totals
were 8 and 7 ms. In the final interrupted 1 MiB trials, median reader
CPU time was 100 ms on GPU versus 70 ms on CPU while both staging
threads used 30 ms. At 16 KiB the reader used 210 versus 100 ms and
sync workers used 450 versus 430 ms. These thread times span the
mission and overlap. They implicate the receive path as a remaining
source of work but cannot explain an exact fraction of wall delay.
The slowest GPU restart took 4.022 s and the slowest Rust CPU restart
4.040 s, both at 16 KiB.

## What changed at the sink

A diagnostic GPU transfer with 16 KiB segments and batch cap 16
spent 1.367 s writing and syncing temporary files, 413 ms syncing
directories and 33 ms linking names. The original sink serialized
these operations. A separate staging thread now prepares the next
committed group while the publisher finishes directory syncs and
ACKs. In an initial fixed-width probe the same three stages took
869, 709 and 36 ms respectively. Some directory calls became more
expensive as work overlapped. These wall times cover the entire
mission and cannot simply be added to predict recovery.

Both Rust arms use this path. One extra group of up to 16 frames,
plaintexts and sockets can remain live. The publisher still links
in order without replacement, waits for the two directory barriers
before data ACKs and rereads the complete sequence before publishing
EOF. SQLite FULL commits, replay checks, security processing,
retransmission timers and C code are unchanged. The Rust regression
suite exercises a post-commit file error with no ACK, restart and
replay, including the GPU with batch cap one.

### Why the worker limit changes

The [first 64 controls](wsl-gpu-publication-fixed-pairs.csv) used a
fixed maximum of 16 sync workers in the new sink. We stopped the
[preliminary matrix](wsl-gpu-publication-fixed-prefix.csv) after 106
verified rows to investigate sync CPU consumption. In the 2 MiB,
16 KiB live GPU cap 16 run in round two, sync threads used 12.84 of
14.37 sink CPU seconds. A separate eight-worker experiment also had
a spike. The measurements locate the CPU cost within the sink.
They do not identify the underlying storage or kernel event.
One standalone diagnostic failed to start relay 4 for an unconfirmed
reason. None of these experiments contributes to the final totals.

The final build reduces concurrency when Linux thread CPU costs rise.
A group with files larger than 256 KiB plus framing uses at most eight
workers. Other groups with at least eight files count toward windows
of at least 64 syncs. Mean CPU time above 250 µs per file lowers the
limit from 16 to eight. Above 500 µs in a later window lowers it to
four for the rest of the transfer. The Linux measurements include
file close. Each file is still individually synced. The CSV records
the count of reductions as `sync_backoff`. A blank means the staging
worker was absent. `sink_stage_s` and other worker columns record
Linux thread CPU time. Short intervals can round to zero per thread.
These counters omit driver threads and are sampled separately from
the process clock.

In the 320 Rust matrix transfers, 175 kept the initial limit,
109 reduced it once and 36 twice. In the 32 updated controls,
the counts were 16, 13 and three respectively. A lower limit can
slow subsequent groups even after transient load clears.

Across the 30 live 16 KiB GPU trials, the maximum sink CPU time
fell from 14.37 s in the preliminary run to 1.90 s in the final run.
Median application CPU use fell from 138.16% to 131.85%, while CPU
seconds per useful MiB increased from 0.08239 to 0.08601. Those
runs were in separate sessions. The extreme cost did not recur and
the measurements cannot establish that backoff prevented it.

## Matched interrupted transfers

Old is Rust `1a00ff4` and new is `c0b9e00`. Each size has four
rounds of old CPU, old GPU, new CPU and new GPU, rotating through
each position and each ordered pair of consecutive arms within
rounds once. All use sixteen 2 MiB bundles, identical application
codecs, GPU cap 16 when applicable and fresh state. Recovery
measures the time from the request to restore relay 4 through
verified EOF. Saving is the median of old minus new within rounds.
CPU s/MiB in this first table uses padded mission bytes and the
five mission processes. GPU delay is GPU minus CPU within a round.

| KiB | Arm | Prior s | Current s | Saving ms | Faster | Prior sink CPU s | Current sink CPU s | Prior CPU s/MiB | Current CPU s/MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | CPU | 2.586 | 2.432 | +153.2 | 2/4 | 1.195 | 0.995 | 0.0876 | 0.0743 |
| 16 | GPU | 2.488 | 1.600 | +741.8 | 4/4 | 1.110 | 1.040 | 0.0792 | 0.0717 |
| 64 | CPU | 0.695 | 0.761 | -65.1 | 1/4 | 0.390 | 0.505 | 0.0348 | 0.0435 |
| 64 | GPU | 0.773 | 0.834 | -15.2 | 1/4 | 0.420 | 0.565 | 0.0393 | 0.0438 |
| 256 | CPU | 0.427 | 0.435 | -9.0 | 2/4 | 0.250 | 0.280 | 0.0288 | 0.0287 |
| 256 | GPU | 0.541 | 0.457 | +48.2 | 4/4 | 0.340 | 0.320 | 0.0327 | 0.0319 |
| 1024 | CPU | 0.564 | 0.495 | +47.7 | 4/4 | 0.255 | 0.230 | 0.0298 | 0.0264 |
| 1024 | GPU | 0.687 | 0.658 | +82.6 | 3/4 | 0.350 | 0.335 | 0.0368 | 0.0339 |

| KiB | Prior GPU delay ms | Current GPU delay ms | Prior GPU wins | Current GPU wins |
| ---: | ---: | ---: | ---: | ---: |
| 16 | -119.2 | -713.8 | 3/4 | 3/4 |
| 64 | 56.1 | -69.3 | 1/4 | 3/4 |
| 256 | 105.1 | -19.6 | 0/4 | 3/4 |
| 1024 | 82.5 | 151.7 | 1/4 | 0/4 |
| All | 63.4 | -19.6 | 5/16 | 9/16 |

The new GPU recovered sooner than the old GPU in 12 of 16 matched
comparisons. At 16 KiB the median paired saving was 742 ms. At
64 KiB three of four pairs favored the previous GPU. At 1 MiB
both arms improved in median absolute recovery, yet CPU gained more
and the median within-round GPU delay grew to 152 ms. The pooled
delay moved from +63 ms to −20 ms. With four observations per arm
and a single cap these controls are sensitive to run order and
host variation. The full matrix covers a wider range of workloads.

## Comparison with the previous 400 trials

These are separate sessions with matching inputs. Each row in
the first table covers 30 GPU transfers. Lower cost counts trials
using fewer application CPU seconds. Rate and first-publication
changes are medians of paired changes. In the second table, a
positive gap means CPU recovered faster. Each round shares one
CPU result among three GPU caps. Application wins include codec
time. The 120 comparisons per contact mode are correlated.

| KiB | Contact | Previous CPU % | Updated CPU % | Previous CPU s/MiB | Updated CPU s/MiB | Lower cost | Median rate change | Median first change ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | live | 93.5 | 131.9 | 0.0655 | 0.0860 | 0/30 | +9.6% | -2.3 |
| 16 | gap | 16.4 | 20.3 | 0.0627 | 0.0768 | 0/30 | +2.4% | -0.1 |
| 64 | live | 137.3 | 155.1 | 0.0380 | 0.0420 | 2/30 | -1.1% | +2.7 |
| 64 | gap | 10.5 | 11.8 | 0.0358 | 0.0399 | 1/30 | +0.5% | -0.2 |
| 256 | live | 161.5 | 164.9 | 0.0305 | 0.0316 | 4/30 | -5.4% | +10.4 |
| 256 | gap | 9.3 | 10.4 | 0.0307 | 0.0345 | 5/30 | -0.1% | +5.1 |
| 1024 | live | 139.9 | 136.3 | 0.0291 | 0.0289 | 17/30 | -1.8% | +9.9 |
| 1024 | gap | 9.0 | 8.6 | 0.0299 | 0.0286 | 26/30 | +0.3% | +2.4 |

| KiB | Previous gap ms | Updated gap ms | CPU recovery wins | GPU live app wins | GPU gap app wins |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 177.4 | 155.7 | 19/30 | 13/30 | 13/30 |
| 64 | 120.5 | 114.7 | 25/30 | 19/30 | 15/30 |
| 256 | 56.3 | 79.0 | 25/30 | 26/30 | 19/30 |
| 1024 | 52.3 | 15.2 | 23/30 | 30/30 | 30/30 |
| All | 82.5 | 58.9 | 92/120 | 88/120 | 77/120 |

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
| 2 | 16 | 2.276 | 16.651 | 13.705 | 17.036 | 13.383 | 4 | +2.3% | 4/5 | 118.0 | -18.3 | +150.2 |
| 2 | 64 | 6.212 | 36.064 | 36.970 | 37.186 | 23.053 | 4 | +3.1% | 4/5 | 116.0 | +89.2 | +26.8 |
| 2 | 256 | 12.045 | 44.746 | 51.489 | 52.091 | 49.890 | 4 | +16.4% | 5/5 | 117.4 | +9.3 | +107.7 |
| 2 | 1024 | 14.815 | 40.560 | 47.823 | 47.042 | 46.282 | 1 | +17.9% | 5/5 | 116.7 | -2.1 | +116.2 |
| 4 | 16 | 2.278 | 17.490 | 15.699 | 17.970 | 18.027 | 16 | +3.1% | 3/5 | 120.4 | +88.3 | +32.1 |
| 4 | 64 | 5.925 | 30.123 | 33.420 | 35.072 | 34.223 | 4 | +16.4% | 4/5 | 118.9 | +7.0 | +119.3 |
| 4 | 256 | 11.517 | 35.811 | 48.248 | 44.442 | 51.781 | 16 | +44.6% | 4/5 | 112.1 | -163.5 | +275.6 |
| 4 | 1024 | 14.485 | 41.865 | 47.673 | 47.505 | 47.022 | 1 | +13.9% | 5/5 | 110.3 | +36.6 | +73.6 |

### Interrupted contact

| Bundle MiB | Segment KiB | C | Rust CPU | GPU 1 | GPU 4 | GPU 16 | Best cap | vs CPU | Wins | Codec saving ms | Mission cost ms | Net saving ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | 1.290 | 2.711 | 2.685 | 2.736 | 2.726 | 4 | +0.9% | 3/5 | 115.5 | +91.0 | +133.8 |
| 2 | 64 | 2.000 | 2.945 | 2.950 | 2.942 | 2.952 | 16 | +0.2% | 4/5 | 121.8 | +37.9 | +72.5 |
| 2 | 256 | 2.319 | 2.985 | 3.010 | 3.020 | 2.979 | 4 | +1.2% | 4/5 | 114.3 | -32.1 | +146.2 |
| 2 | 1024 | 2.445 | 2.974 | 3.007 | 3.006 | 3.003 | 1 | +1.1% | 5/5 | 115.4 | +5.0 | +112.1 |
| 4 | 16 | 1.289 | 2.741 | 2.559 | 2.634 | 2.577 | 4 | -3.9% | 2/5 | 109.4 | +138.4 | -7.4 |
| 4 | 64 | 1.975 | 2.961 | 2.942 | 2.959 | 2.929 | 4 | -0.1% | 3/5 | 99.5 | +120.7 | +3.0 |
| 4 | 256 | 2.414 | 3.008 | 3.008 | 3.029 | 2.998 | 4 | +0.7% | 5/5 | 110.6 | +31.2 | +81.3 |
| 4 | 1024 | 2.606 | 2.980 | 3.001 | 3.006 | 3.004 | 4 | +0.9% | 5/5 | 110.7 | +18.8 | +92.4 |

### GPU wins with a fixed batch cap

| Segment KiB | Cap | Live application | Live mission | Gap application | Gap recovery |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 1 | 2/10 | 0/10 | 3/10 | 3/10 |
| 16 | 4 | 8/10 | 4/10 | 5/10 | 4/10 |
| 16 | 16 | 3/10 | 0/10 | 5/10 | 4/10 |
| 64 | 1 | 6/10 | 4/10 | 4/10 | 1/10 |
| 64 | 4 | 8/10 | 3/10 | 5/10 | 1/10 |
| 64 | 16 | 5/10 | 1/10 | 6/10 | 3/10 |
| 256 | 1 | 8/10 | 3/10 | 7/10 | 1/10 |
| 256 | 4 | 10/10 | 5/10 | 9/10 | 3/10 |
| 256 | 16 | 8/10 | 3/10 | 3/10 | 1/10 |
| 1024 | 1 | 10/10 | 3/10 | 10/10 | 2/10 |
| 1024 | 4 | 10/10 | 2/10 | 10/10 | 3/10 |
| 1024 | 16 | 10/10 | 1/10 | 10/10 | 2/10 |

### All configurations

| MiB | KiB | Mode | Build | App MiB/s | Range | Wins | Encode ms | Check ms | Mission MiB/s | First ms | EOF s | Recovery s | CPU % | CPU s/MiB |
| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 16 | live | C | 2.276 | 2.050–2.401 | 0 | 263.1 | 253.6 | 2.364 | 113.8 | 13.543 | - | 77.6 | 0.3410 |
| 2 | 16 | live | CPU | 16.651 | 13.501–18.177 | - | 104.3 | 74.0 | 18.554 | 41.7 | 1.726 | - | 126.1 | 0.0747 |
| 2 | 16 | live | GPU 1 | 13.705 | 8.131–17.027 | 1 | 43.1 | 12.0 | 14.043 | 52.2 | 2.280 | - | 131.9 | 0.0912 |
| 2 | 16 | live | GPU 4 | 17.036 | 10.724–18.409 | 4 | 52.3 | 11.6 | 17.635 | 41.6 | 1.815 | - | 132.6 | 0.0819 |
| 2 | 16 | live | GPU 16 | 13.383 | 9.438–17.236 | 0 | 45.6 | 12.4 | 13.691 | 41.9 | 2.339 | - | 113.6 | 0.0868 |
| 2 | 16 | gap | C | 1.290 | 1.143–1.349 | 0 | 274.7 | 249.5 | 1.318 | 134.8 | 24.282 | 13.911 | 53.0 | 0.4035 |
| 2 | 16 | gap | CPU | 2.711 | 2.384–2.757 | - | 101.9 | 71.1 | 2.777 | 31.4 | 11.529 | 1.491 | 19.5 | 0.0758 |
| 2 | 16 | gap | GPU 1 | 2.685 | 2.255–2.707 | 1 | 43.2 | 10.8 | 2.698 | 31.4 | 11.865 | 1.822 | 21.8 | 0.0814 |
| 2 | 16 | gap | GPU 4 | 2.736 | 2.651–2.742 | 3 | 39.9 | 11.9 | 2.749 | 36.8 | 11.645 | 1.596 | 18.7 | 0.0683 |
| 2 | 16 | gap | GPU 16 | 2.726 | 2.523–2.743 | 3 | 51.0 | 11.6 | 2.742 | 31.2 | 11.676 | 1.633 | 18.7 | 0.0682 |
| 2 | 64 | live | C | 6.212 | 5.529–6.648 | 0 | 265.2 | 251.0 | 6.942 | 129.3 | 4.619 | - | 110.2 | 0.1880 |
| 2 | 64 | live | CPU | 36.064 | 22.936–37.825 | - | 99.0 | 73.8 | 45.149 | 57.7 | 0.710 | - | 153.8 | 0.0422 |
| 2 | 64 | live | GPU 1 | 36.970 | 21.662–40.507 | 3 | 43.0 | 12.3 | 39.619 | 62.7 | 0.809 | - | 158.8 | 0.0419 |
| 2 | 64 | live | GPU 4 | 37.186 | 33.145–41.087 | 4 | 46.4 | 11.5 | 39.741 | 57.7 | 0.807 | - | 155.8 | 0.0418 |
| 2 | 64 | live | GPU 16 | 23.053 | 21.912–36.238 | 1 | 42.2 | 11.5 | 23.983 | 79.8 | 1.337 | - | 148.2 | 0.0649 |
| 2 | 64 | gap | C | 2.000 | 1.775–2.141 | 0 | 266.8 | 243.8 | 2.070 | 124.2 | 15.486 | 5.138 | 54.4 | 0.2718 |
| 2 | 64 | gap | CPU | 2.945 | 2.873–2.970 | - | 103.0 | 71.7 | 2.999 | 36.4 | 10.690 | 0.642 | 12.5 | 0.0421 |
| 2 | 64 | gap | GPU 1 | 2.950 | 2.919–2.961 | 3 | 42.8 | 11.5 | 2.975 | 41.5 | 10.777 | 0.732 | 11.6 | 0.0394 |
| 2 | 64 | gap | GPU 4 | 2.942 | 2.881–2.966 | 2 | 44.8 | 11.2 | 2.964 | 36.5 | 10.818 | 0.770 | 11.7 | 0.0395 |
| 2 | 64 | gap | GPU 16 | 2.952 | 2.876–2.990 | 4 | 43.6 | 12.5 | 2.975 | 36.6 | 10.779 | 0.731 | 11.1 | 0.0376 |
| 2 | 256 | live | C | 12.045 | 12.015–13.227 | 0 | 268.0 | 241.0 | 15.160 | 144.6 | 2.127 | - | 146.4 | 0.1215 |
| 2 | 256 | live | CPU | 44.746 | 42.292–45.078 | - | 97.8 | 72.4 | 58.987 | 104.6 | 0.547 | - | 149.4 | 0.0336 |
| 2 | 256 | live | GPU 1 | 51.489 | 41.557–53.161 | 4 | 40.0 | 11.0 | 56.762 | 125.4 | 0.568 | - | 161.9 | 0.0311 |
| 2 | 256 | live | GPU 4 | 52.091 | 51.509–52.798 | 5 | 41.3 | 11.0 | 57.982 | 120.3 | 0.556 | - | 161.9 | 0.0311 |
| 2 | 256 | live | GPU 16 | 49.890 | 37.867–53.723 | 4 | 38.6 | 10.9 | 54.348 | 125.4 | 0.593 | - | 166.8 | 0.0314 |
| 2 | 256 | gap | C | 2.319 | 2.290–2.351 | 0 | 270.1 | 246.5 | 2.434 | 134.7 | 13.252 | 2.882 | 49.7 | 0.2142 |
| 2 | 256 | gap | CPU | 2.985 | 2.966–3.004 | - | 103.9 | 73.9 | 3.064 | 47.1 | 10.525 | 0.466 | 10.3 | 0.0342 |
| 2 | 256 | gap | GPU 1 | 3.010 | 2.944–3.024 | 4 | 48.9 | 12.7 | 3.054 | 46.8 | 10.561 | 0.520 | 10.4 | 0.0346 |
| 2 | 256 | gap | GPU 4 | 3.020 | 2.992–3.036 | 4 | 45.2 | 11.0 | 3.069 | 52.3 | 10.510 | 0.450 | 9.6 | 0.0317 |
| 2 | 256 | gap | GPU 16 | 2.979 | 2.971–3.043 | 2 | 41.8 | 11.5 | 3.025 | 41.5 | 10.662 | 0.613 | 12.7 | 0.0427 |
| 2 | 1024 | live | C | 14.815 | 14.368–14.855 | 0 | 255.1 | 241.5 | 19.800 | 201.8 | 1.667 | - | 146.8 | 0.0995 |
| 2 | 1024 | live | CPU | 40.560 | 38.926–41.855 | - | 96.0 | 72.4 | 53.124 | 265.6 | 0.621 | - | 130.2 | 0.0317 |
| 2 | 1024 | live | GPU 1 | 47.823 | 47.565–48.116 | 5 | 40.8 | 10.8 | 53.666 | 272.5 | 0.615 | - | 136.2 | 0.0284 |
| 2 | 1024 | live | GPU 4 | 47.042 | 42.612–48.439 | 5 | 40.6 | 10.4 | 52.417 | 292.4 | 0.630 | - | 139.5 | 0.0292 |
| 2 | 1024 | live | GPU 16 | 46.282 | 45.937–46.548 | 5 | 41.0 | 10.3 | 51.814 | 293.1 | 0.637 | - | 136.0 | 0.0293 |
| 2 | 1024 | gap | C | 2.445 | 2.404–2.493 | 0 | 257.7 | 238.9 | 2.623 | 155.5 | 12.580 | 2.226 | 43.6 | 0.1781 |
| 2 | 1024 | gap | CPU | 2.974 | 2.969–2.977 | - | 96.1 | 70.6 | 3.115 | 67.8 | 10.594 | 0.518 | 9.5 | 0.0318 |
| 2 | 1024 | gap | GPU 1 | 3.007 | 2.990–3.009 | 5 | 39.9 | 10.7 | 3.117 | 62.1 | 10.588 | 0.514 | 8.5 | 0.0283 |
| 2 | 1024 | gap | GPU 4 | 3.006 | 3.005–3.011 | 5 | 40.0 | 10.4 | 3.117 | 62.4 | 10.589 | 0.513 | 8.5 | 0.0283 |
| 2 | 1024 | gap | GPU 16 | 3.003 | 3.000–3.008 | 5 | 38.8 | 10.8 | 3.111 | 67.3 | 10.607 | 0.528 | 9.0 | 0.0300 |
| 4 | 16 | live | C | 2.278 | 1.496–2.382 | 0 | 276.7 | 251.1 | 2.371 | 128.3 | 13.504 | - | 80.3 | 0.3524 |
| 4 | 16 | live | CPU | 17.490 | 11.332–17.706 | - | 92.0 | 77.9 | 19.364 | 42.5 | 1.653 | - | 134.4 | 0.0781 |
| 4 | 16 | live | GPU 1 | 15.699 | 9.144–17.456 | 1 | 53.9 | 13.1 | 16.495 | 52.1 | 1.941 | - | 140.0 | 0.0987 |
| 4 | 16 | live | GPU 4 | 17.970 | 13.094–18.763 | 4 | 46.6 | 12.0 | 18.896 | 42.6 | 1.694 | - | 136.1 | 0.0792 |
| 4 | 16 | live | GPU 16 | 18.027 | 8.147–18.557 | 3 | 39.8 | 14.4 | 18.564 | 47.5 | 1.725 | - | 128.3 | 0.0728 |
| 4 | 16 | gap | C | 1.289 | 0.902–1.361 | 0 | 273.2 | 254.6 | 1.318 | 156.5 | 24.292 | 13.907 | 55.9 | 0.4338 |
| 4 | 16 | gap | CPU | 2.741 | 2.245–2.758 | - | 94.6 | 73.1 | 2.786 | 21.1 | 11.491 | 1.450 | 19.4 | 0.0709 |
| 4 | 16 | gap | GPU 1 | 2.559 | 2.374–2.667 | 2 | 42.3 | 13.7 | 2.574 | 31.8 | 12.436 | 2.390 | 22.9 | 0.0893 |
| 4 | 16 | gap | GPU 4 | 2.634 | 2.271–2.739 | 2 | 43.8 | 13.0 | 2.650 | 37.0 | 12.080 | 2.030 | 23.2 | 0.0882 |
| 4 | 16 | gap | GPU 16 | 2.577 | 2.457–2.719 | 2 | 44.7 | 12.5 | 2.604 | 37.1 | 12.295 | 2.247 | 20.4 | 0.0832 |
| 4 | 64 | live | C | 5.925 | 4.729–6.388 | 0 | 267.0 | 264.3 | 6.591 | 124.1 | 4.864 | - | 110.9 | 0.1872 |
| 4 | 64 | live | CPU | 30.123 | 24.369–34.977 | - | 102.5 | 73.9 | 37.187 | 52.1 | 0.862 | - | 141.3 | 0.0486 |
| 4 | 64 | live | GPU 1 | 33.420 | 18.631–36.959 | 3 | 42.8 | 11.4 | 35.479 | 67.7 | 0.904 | - | 154.7 | 0.0468 |
| 4 | 64 | live | GPU 4 | 35.072 | 17.515–41.160 | 4 | 41.3 | 12.8 | 37.314 | 62.9 | 0.859 | - | 150.0 | 0.0404 |
| 4 | 64 | live | GPU 16 | 34.223 | 12.522–41.430 | 4 | 41.8 | 11.9 | 36.382 | 62.9 | 0.881 | - | 164.0 | 0.0487 |
| 4 | 64 | gap | C | 1.975 | 1.725–2.172 | 0 | 273.2 | 246.4 | 2.052 | 126.3 | 15.622 | 5.236 | 60.8 | 0.2910 |
| 4 | 64 | gap | CPU | 2.961 | 2.913–2.966 | - | 102.8 | 73.6 | 3.013 | 36.4 | 10.643 | 0.593 | 11.6 | 0.0392 |
| 4 | 64 | gap | GPU 1 | 2.942 | 2.485–2.943 | 1 | 43.0 | 12.3 | 2.963 | 36.7 | 10.822 | 0.776 | 12.8 | 0.0434 |
| 4 | 64 | gap | GPU 4 | 2.959 | 2.436–2.974 | 3 | 41.5 | 13.1 | 2.978 | 41.7 | 10.765 | 0.706 | 12.8 | 0.0431 |
| 4 | 64 | gap | GPU 16 | 2.929 | 2.822–2.981 | 2 | 42.3 | 12.4 | 2.949 | 41.9 | 10.874 | 0.820 | 12.5 | 0.0431 |
| 4 | 256 | live | C | 11.517 | 10.008–12.920 | 0 | 289.1 | 261.1 | 14.482 | 161.3 | 2.227 | - | 154.2 | 0.1339 |
| 4 | 256 | live | CPU | 35.811 | 19.235–45.818 | - | 95.4 | 73.9 | 44.109 | 154.7 | 0.731 | - | 170.9 | 0.0477 |
| 4 | 256 | live | GPU 1 | 48.248 | 10.110–52.829 | 4 | 43.5 | 12.9 | 53.495 | 136.3 | 0.603 | - | 161.0 | 0.0351 |
| 4 | 256 | live | GPU 4 | 44.442 | 28.550–55.177 | 5 | 40.8 | 11.3 | 52.486 | 152.6 | 0.614 | - | 169.1 | 0.0370 |
| 4 | 256 | live | GPU 16 | 51.781 | 39.753–52.218 | 4 | 40.2 | 13.9 | 56.821 | 126.0 | 0.568 | - | 165.7 | 0.0317 |
| 4 | 256 | gap | C | 2.414 | 1.988–2.512 | 0 | 269.9 | 242.9 | 2.528 | 129.4 | 12.758 | 2.404 | 51.3 | 0.2126 |
| 4 | 256 | gap | CPU | 3.008 | 2.978–3.012 | - | 90.2 | 72.0 | 3.078 | 47.4 | 10.479 | 0.425 | 9.9 | 0.0330 |
| 4 | 256 | gap | GPU 1 | 3.008 | 2.969–3.015 | 3 | 42.6 | 11.4 | 3.047 | 42.0 | 10.585 | 0.532 | 9.4 | 0.0311 |
| 4 | 256 | gap | GPU 4 | 3.029 | 2.987–3.035 | 5 | 40.9 | 13.2 | 3.069 | 47.3 | 10.508 | 0.450 | 9.5 | 0.0314 |
| 4 | 256 | gap | GPU 16 | 2.998 | 2.893–3.033 | 1 | 61.9 | 11.3 | 3.041 | 57.1 | 10.606 | 0.538 | 10.5 | 0.0351 |
| 4 | 1024 | live | C | 14.485 | 14.405–14.807 | 0 | 255.7 | 240.9 | 19.275 | 181.2 | 1.712 | - | 144.7 | 0.1001 |
| 4 | 1024 | live | CPU | 41.865 | 41.657–43.046 | - | 90.5 | 72.5 | 55.046 | 262.3 | 0.600 | - | 131.9 | 0.0312 |
| 4 | 1024 | live | GPU 1 | 47.673 | 44.407–48.265 | 5 | 41.0 | 10.9 | 53.282 | 282.2 | 0.619 | - | 136.7 | 0.0283 |
| 4 | 1024 | live | GPU 4 | 47.505 | 46.641–48.429 | 5 | 40.0 | 11.3 | 53.138 | 287.9 | 0.621 | - | 135.7 | 0.0286 |
| 4 | 1024 | live | GPU 16 | 47.022 | 46.579–47.741 | 5 | 39.4 | 11.4 | 52.383 | 288.5 | 0.630 | - | 138.1 | 0.0295 |
| 4 | 1024 | gap | C | 2.606 | 2.406–2.623 | 0 | 256.8 | 241.5 | 2.800 | 155.0 | 11.784 | 1.396 | 43.9 | 0.1702 |
| 4 | 1024 | gap | CPU | 2.980 | 2.977–2.981 | - | 89.9 | 72.5 | 3.120 | 62.9 | 10.578 | 0.502 | 9.2 | 0.0308 |
| 4 | 1024 | gap | GPU 1 | 3.001 | 2.993–3.007 | 5 | 38.7 | 11.5 | 3.109 | 67.8 | 10.613 | 0.533 | 8.4 | 0.0280 |
| 4 | 1024 | gap | GPU 4 | 3.006 | 3.000–3.009 | 5 | 39.1 | 11.7 | 3.116 | 62.4 | 10.591 | 0.518 | 8.5 | 0.0284 |
| 4 | 1024 | gap | GPU 16 | 3.004 | 2.986–3.014 | 5 | 41.7 | 11.4 | 3.114 | 62.5 | 10.598 | 0.524 | 8.9 | 0.0296 |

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

The final set contains 400 matrix trials and 64 controls, including
264 interruptions. Every trial used private state in its own Linux
IPC namespace. Checks included byte-exact output, application CRCs,
route, sequence, receipts, SQLite consistency, custody survival,
blocked forwarding during outages and sustained drain. C recorded
zero custody sequence lookup errors. The driver verified identical
input hashes across corresponding workloads.

An independent reference peer checked 218,240 archived records in
the matrix and 43,648 in the controls. These 384 Rust archives held
261,888 records with 523,776 GCM tags and 261,888 integrity blocks.
The audit also checked IV uniqueness within each transfer.
42 first-record replays account for 84 additional receive
targets. Each ID was archived once. Only timing data, digests,
configuration and counts are published. Private keys, payloads
and databases are excluded.

## Reproduction

Use the [build prerequisites](wsl-gpu-segments.md#reproduce-on-ubuntu-wsl)
and initialized submodules in a clean shell without `BPNODE_*` overrides.
The Rust checkout must include both revisions. The driver uses Linux
user and IPC namespaces. The two builds require separate private paths.
The example builds the previous CPU and GPU controls from a clean source archive
and the updated binaries from a checkout of the linked revision.

```bash
set -euo pipefail
umask 077
lab="$(mktemp -d /tmp/dtn-publication.XXXXXXXX)"
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
test "$(git -C "$RUST_REPO" rev-parse HEAD)" = c0b9e00f8aad520b1ce5e020f4ec85db5f37c11b
export RUSTUP_TOOLCHAIN=1.96.0 CUDA_CLANG=clang++-14
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
unset CCS_TRACE BPLIB_ORBIT_PROBE
unshare --user --map-current-user --ipc -- true
mkdir "$lab/previous-src" "$lab/previous" "$lab/current"
git -C "$RUST_REPO" archive 1a00ff495eae27870724db1298f35cd2c1a0863e | tar -xf - -C "$lab/previous-src"
RUST_REPO="$lab/previous-src" OUT="$lab/previous" GPU_GCM=pipeline LARGE_SEGMENTS=1 bash scripts/build_secure.sh
export OUT="$lab/current"
GPU_GCM=pipeline LARGE_SEGMENTS=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
export DTN_SINK_CPU=1
python3 scripts/compare_recovery.py --publication --previous "$lab/previous" --build "$OUT" --rust "$RUST_REPO"
python3 scripts/compare_application.py --build "$OUT" --rust "$RUST_REPO"
```

Use `--resume` with the same binaries to validate a completed prefix
and continue. The drivers create `publication-pairs.csv` and
`application.csv` under the current build. Each successful Rust trial
is audited before its temporary state is released. The control driver
also retains individual measurement rows in the private build.

Regenerate all tables from the public CSVs and run the offline checks.

```bash
python3 scripts/compare_recovery.py --publication --csv docs/wsl-gpu-publication-pairs.csv --matrices docs/wsl-gpu-delay.csv docs/wsl-gpu-publication.csv
python3 scripts/compare_application.py --csv docs/wsl-gpu-publication.csv
python3 scripts/compare_recovery.py --publication --csv docs/wsl-gpu-publication-fixed-pairs.csv
python3 scripts/test_compare_application.py
python3 docs/check_documentation.py
```
