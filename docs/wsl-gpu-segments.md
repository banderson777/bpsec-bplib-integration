# When does GPU batching help encrypted five-node delivery?

20 December 2026 · Ubuntu WSL2 · [Standard CSV](wsl-gpu-segments.csv) · [Confirmation CSV](wsl-gpu-segments-confirm.csv) · [Application CSV](wsl-gpu-segments-x25.csv)

**Keep Rust CPU as the default on this host.** We found no repeatable
throughput advantage for GPU AES-256-GCM through 1 MiB segments. The
best apparent GPU lead in the live standard sweep was 3.8% at 256 KiB.
In eight additional pairs at that setting the GPU lost seven times.
The [isolated provider benchmark](https://github.com/banderson777/bpsec-bplib-rust/blob/5426e2709353dc5fc276d93c89db146d681fc021/docs/gpu-gcm-batch.md#isolated-provider-measurements)
also favored CPU for both encryption and decryption at every size.

| Segment | C live MiB/s | Rust CPU live MiB/s | Best GPU live MiB/s | GPU cap | GPU vs Rust CPU | GPU wins out of 3 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 KiB | 2.493 | 2.319 | 2.313 | 4 | −0.3% | 2 |
| 64 KiB | 7.396 | 8.202 | 8.284 | 16 | +1.0% | 1 |
| 256 KiB | 16.514 | 21.834 | 22.663 | 1 | +3.8% | 2 |
| 1 MiB | 18.956 | 39.286 | 35.446 | 4 | −9.8% | 0 |

Each GPU entry selects the fastest of three medians after measurement,
which favors the GPU. The 64 KiB lead was smaller than the observed
run-to-run variation. At 1 MiB Rust CPU led all nine live comparisons,
used 0.0256 CPU seconds per MiB versus 0.0309 for GPU cap 4, and had
lower median first-segment latency (172 vs 215 ms).

With interrupted contacts, Rust CPU beat all GPU settings in all rounds
from 64 KiB through 1 MiB. At 16 KiB GPU cap 16 had a 0.2% higher median
but won only one round. The fixed ten-second gap masks recovery differences.
At 1 MiB median recovery was 0.725 s on Rust CPU, 0.991 s for the fastest
GPU recovery (cap 4) and 2.302 s on C. Compare implementations as complete
systems. Their transport and storage behavior differs.

## Follow-up at 256 KiB

One initial Rust CPU run took 251 ms to publish its first segment
against 86 and 89 ms in the other two runs. We retained all three and
ran a separate eight-pair live check of the leading GPU configuration.
The first build alternated between Rust CPU and GPU cap 1. Each used
the same 32 MiB input and binaries as the primary sweep. The confirmation
median favored CPU, with GPU throughput 5.8% lower. We did not pool these
post hoc trials with the original comparison.

| KiB | Contact | Build | MiB/s | vs CPU | Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 256 | live | Rust CPU | 24.025 | - | - | 22.114–24.618 | 81.1 | 1.332 | 1.353 | 62.7 | 0.0261 | - | - |
| 256 | live | GPU 1 | 22.634 | -5.8% | 1 | 18.962–23.246 | 101.3 | 1.414 | 1.415 | 73.1 | 0.0328 | - | 1.00 |

## Integrity and custody results

All 176 transfers passed, including 80 outages. Every transfer checked
byte-exact outputs and authenticated receipts, custody drain, SQLite
integrity and the absence of payload key files on relays. The 32 C
transfers had zero logged custody sequence lookup errors. The independent
Python peer checked 144 Rust sink archives against their original inputs,
verifying 72,944 records, 145,888 GCM tags and 72,944 integrity blocks.
It also checked IV uniqueness within each transfer.

The GPU endpoints reported 108,384 transmitted targets in 24,348 launches
and 108,402 received targets in 26,687 launches. Nine interrupted GPU
runs reauthenticated sequence zero after relay 4 stopped. Each such run
had an explicit authenticated replay marker, two extra target checks and
one unique stored copy. The initial 1 MiB probe showed that a successful
ACK socket write can precede loss of the ACK at the relay. The driver
checks the replay directly. No probe data enter the published tables.

## Standard transfers

Columns give medians over three runs and the throughput range in MiB/s.
Comparisons use Rust CPU within each size and contact. A GPU number is
the configured bundle cap. RX/group measures actual receive batching.
The [method](#workload-and-interpretation) defines timing boundaries.

| KiB | Contact | Build | MiB/s | vs CPU | Wins | Range | First ms | EOF s | Drain s | CPU % | CPU s/MiB | Recovery s | RX/group |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | live | C | 2.493 | +7.5% | 3 | 2.436–2.516 | 134.4 | 12.838 | 13.248 | 72.0 | 0.2872 | - | - |
| 16 | live | Rust CPU | 2.319 | - | - | 2.238–2.333 | 47.9 | 13.796 | 13.822 | 21.4 | 0.0916 | - | - |
| 16 | live | GPU 1 | 2.187 | -5.7% | 0 | 2.121–2.255 | 51.8 | 14.633 | 14.634 | 31.8 | 0.1466 | - | 1.00 |
| 16 | live | GPU 4 | 2.313 | -0.3% | 2 | 2.268–2.352 | 46.7 | 13.836 | 13.837 | 25.9 | 0.1119 | - | 3.19 |
| 16 | live | GPU 16 | 2.299 | -0.9% | 2 | 2.289–2.373 | 52.3 | 13.921 | 13.978 | 24.6 | 0.1050 | - | 7.94 |
| 16 | gap | C | 1.429 | +0.2% | 1 | 1.331–1.433 | 139.7 | 22.401 | 22.809 | 52.9 | 0.3797 | 12.036 | - |
| 16 | gap | Rust CPU | 1.426 | - | - | 1.418–1.455 | 37.1 | 22.438 | 22.439 | 12.1 | 0.0850 | 12.403 | - |
| 16 | gap | GPU 1 | 1.343 | -5.8% | 0 | 1.326–1.356 | 47.1 | 23.829 | 23.931 | 21.3 | 0.1581 | 13.769 | 1.00 |
| 16 | gap | GPU 4 | 1.420 | -0.4% | 0 | 1.372–1.429 | 41.6 | 22.532 | 22.533 | 16.2 | 0.1134 | 12.468 | 3.20 |
| 16 | gap | GPU 16 | 1.429 | +0.2% | 1 | 1.397–1.439 | 41.6 | 22.390 | 22.391 | 15.7 | 0.1091 | 12.342 | 7.91 |
| 64 | live | C | 7.396 | -9.8% | 0 | 7.324–7.437 | 139.3 | 4.327 | 4.735 | 102.6 | 0.1388 | - | - |
| 64 | live | Rust CPU | 8.202 | - | - | 8.125–8.524 | 51.9 | 3.902 | 3.903 | 33.3 | 0.0406 | - | - |
| 64 | live | GPU 1 | 8.238 | +0.4% | 2 | 8.089–8.440 | 62.8 | 3.884 | 3.885 | 40.4 | 0.0491 | - | 1.00 |
| 64 | live | GPU 4 | 8.238 | +0.4% | 2 | 8.126–8.371 | 68.1 | 3.884 | 3.886 | 38.5 | 0.0462 | - | 3.17 |
| 64 | live | GPU 16 | 8.284 | +1.0% | 1 | 7.954–8.431 | 62.4 | 3.863 | 3.864 | 36.2 | 0.0441 | - | 7.66 |
| 64 | gap | C | 2.112 | -11.1% | 0 | 2.105–2.125 | 139.7 | 15.152 | 15.559 | 51.9 | 0.2459 | 4.809 | - |
| 64 | gap | Rust CPU | 2.375 | - | - | 2.331–2.389 | 41.5 | 13.474 | 13.475 | 9.3 | 0.0400 | 3.420 | - |
| 64 | gap | GPU 1 | 2.282 | -3.9% | 0 | 2.280–2.307 | 41.3 | 14.024 | 14.039 | 14.1 | 0.0619 | 3.971 | 1.00 |
| 64 | gap | GPU 4 | 2.290 | -3.6% | 0 | 2.264–2.316 | 52.4 | 13.974 | 13.975 | 13.4 | 0.0584 | 3.888 | 3.15 |
| 64 | gap | GPU 16 | 2.326 | -2.1% | 0 | 2.267–2.331 | 47.0 | 13.757 | 13.758 | 11.8 | 0.0512 | 3.692 | 7.66 |
| 256 | live | C | 16.514 | -24.4% | 0 | 15.915–16.591 | 155.0 | 1.938 | 2.346 | 144.6 | 0.0891 | - | - |
| 256 | live | Rust CPU | 21.834 | - | - | 19.492–23.864 | 89.0 | 1.466 | 1.467 | 60.7 | 0.0272 | - | - |
| 256 | live | GPU 1 | 22.663 | +3.8% | 2 | 21.331–23.332 | 93.5 | 1.412 | 1.501 | 71.5 | 0.0325 | - | 1.00 |
| 256 | live | GPU 4 | 22.569 | +3.4% | 2 | 21.914–23.600 | 82.9 | 1.418 | 1.419 | 74.5 | 0.0316 | - | 3.07 |
| 256 | live | GPU 16 | 21.909 | +0.3% | 2 | 21.853–23.590 | 88.9 | 1.461 | 1.462 | 72.6 | 0.0319 | - | 6.79 |
| 256 | gap | C | 2.473 | -13.0% | 0 | 2.462–2.480 | 129.4 | 12.941 | 13.310 | 49.0 | 0.1975 | 2.593 | - |
| 256 | gap | Rust CPU | 2.841 | - | - | 2.828–2.845 | 47.7 | 11.262 | 11.263 | 7.2 | 0.0253 | 1.209 | - |
| 256 | gap | GPU 1 | 2.758 | -2.9% | 0 | 2.747–2.778 | 52.2 | 11.604 | 11.650 | 11.5 | 0.0419 | 1.545 | 1.00 |
| 256 | gap | GPU 4 | 2.787 | -1.9% | 0 | 2.760–2.790 | 46.5 | 11.481 | 11.583 | 10.0 | 0.0359 | 1.421 | 3.00 |
| 256 | gap | GPU 16 | 2.778 | -2.2% | 0 | 2.771–2.794 | 52.0 | 11.520 | 11.548 | 10.2 | 0.0369 | 1.456 | 6.19 |
| 1024 | live | C | 18.956 | -51.7% | 0 | 18.523–20.198 | 201.5 | 1.688 | 2.094 | 156.4 | 0.0831 | - | - |
| 1024 | live | Rust CPU | 39.286 | - | - | 38.341–40.595 | 172.4 | 0.815 | 0.919 | 100.7 | 0.0256 | - | - |
| 1024 | live | GPU 1 | 34.686 | -11.7% | 0 | 27.601–35.489 | 246.1 | 0.923 | 0.924 | 106.5 | 0.0306 | - | 1.00 |
| 1024 | live | GPU 4 | 35.446 | -9.8% | 0 | 32.809–36.715 | 214.8 | 0.903 | 0.978 | 108.6 | 0.0309 | - | 2.36 |
| 1024 | live | GPU 16 | 35.047 | -10.8% | 0 | 34.257–35.659 | 208.9 | 0.913 | 0.914 | 117.2 | 0.0334 | - | 4.12 |
| 1024 | gap | C | 2.521 | -14.9% | 0 | 2.514–2.585 | 191.7 | 12.691 | 13.098 | 45.2 | 0.1797 | 2.302 | - |
| 1024 | gap | Rust CPU | 2.961 | - | - | 2.959–2.966 | 67.6 | 10.805 | 10.896 | 7.2 | 0.0244 | 0.725 | - |
| 1024 | gap | GPU 1 | 2.887 | -2.5% | 0 | 2.886–2.891 | 72.7 | 11.082 | 11.176 | 10.5 | 0.0362 | 0.998 | 1.00 |
| 1024 | gap | GPU 4 | 2.849 | -3.8% | 0 | 2.790–2.902 | 78.2 | 11.232 | 11.335 | 9.9 | 0.0344 | 0.991 | 2.54 |
| 1024 | gap | GPU 16 | 2.874 | -2.9% | 0 | 2.854–2.904 | 68.0 | 11.134 | 11.238 | 10.1 | 0.0347 | 1.054 | 4.12 |

## Checksummed application bundles

One observation per setting, 40 transfers in total. The application sent
eight 1 MiB payloads in 8,389,064 bytes of framed BPv7 data. Only the last
mission segment was padded. The four sizes therefore used 513, 129, 33
and 9 data records respectively. At 1 MiB even the source cannot fill
a group of 16. All GPU trials also used two encode and eight receive
CRC launches. The receiver checked the reassembled stream before decoding.

The first throughput column uses 8 MiB divided by mission time plus
both warmed application intervals. Controller staging and reassembly
are excluded. Mission throughput counts the padded bytes and omits the
application intervals. At 1 MiB with cap 4 the GPU trial delivered
24.499 MiB/s versus 23.542 on CPU, even though the **mission** was slower
(28.935 vs 30.327 MiB/s). The codec intervals totaled 15.51 ms on GPU
and 43.06 ms on CPU. This illustrates why an application win alone cannot
establish an AES crossover. The largest live serial lead was 5.1% at
64 KiB with cap 4. These single observations include scheduling noise.

| KiB | Contact | Build | MiB/s | vs CPU | Mission MiB/s | Encode ms | Verify ms | Recovery s |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | live | C | 2.278 | +0.7% | 2.370 | 68.68 | 60.33 | - |
| 16 | live | Rust CPU | 2.263 | - | 2.296 | 26.87 | 17.81 | - |
| 16 | live | GPU 1 | 2.312 | +2.2% | 2.327 | 13.19 | 3.05 | - |
| 16 | live | GPU 4 | 2.208 | -2.4% | 2.222 | 12.11 | 3.09 | - |
| 16 | live | GPU 16 | 2.369 | +4.7% | 2.384 | 11.66 | 2.84 | - |
| 16 | gap | C | 0.590 | -2.2% | 0.597 | 69.06 | 61.13 | 3.063 |
| 16 | gap | Rust CPU | 0.603 | - | 0.606 | 28.83 | 17.26 | 3.163 |
| 16 | gap | GPU 1 | 0.590 | -2.2% | 0.592 | 16.78 | 2.83 | 3.495 |
| 16 | gap | GPU 4 | 0.595 | -1.4% | 0.596 | 11.55 | 3.27 | 3.379 |
| 16 | gap | GPU 16 | 0.598 | -0.8% | 0.600 | 15.22 | 3.48 | 3.309 |
| 64 | live | C | 5.949 | -19.8% | 6.632 | 70.86 | 58.04 | - |
| 64 | live | Rust CPU | 7.420 | - | 7.803 | 27.63 | 17.26 | - |
| 64 | live | GPU 1 | 7.108 | -4.2% | 7.288 | 14.80 | 4.44 | - |
| 64 | live | GPU 4 | 7.801 | +5.1% | 7.979 | 11.87 | 3.22 | - |
| 64 | live | GPU 16 | 7.528 | +1.4% | 7.699 | 12.35 | 3.20 | - |
| 64 | gap | C | 0.632 | -12.3% | 0.643 | 65.71 | 58.00 | 2.169 |
| 64 | gap | Rust CPU | 0.720 | - | 0.729 | 26.35 | 17.52 | 1.003 |
| 64 | gap | GPU 1 | 0.718 | -0.3% | 0.725 | 12.39 | 2.86 | 1.059 |
| 64 | gap | GPU 4 | 0.718 | -0.3% | 0.725 | 12.80 | 3.07 | 1.060 |
| 64 | gap | GPU 16 | 0.725 | +0.6% | 0.731 | 12.04 | 2.98 | 0.973 |
| 256 | live | C | 12.129 | -29.3% | 15.433 | 66.63 | 58.37 | - |
| 256 | live | Rust CPU | 17.166 | - | 19.537 | 26.61 | 17.16 | - |
| 256 | live | GPU 1 | 17.498 | +1.9% | 18.652 | 11.78 | 3.09 | - |
| 256 | live | GPU 4 | 16.476 | -4.0% | 17.587 | 13.80 | 2.66 | - |
| 256 | live | GPU 16 | 17.444 | +1.6% | 18.760 | 15.71 | 3.12 | - |
| 256 | gap | C | 0.708 | -7.1% | 0.739 | 66.70 | 58.06 | 0.785 |
| 256 | gap | Rust CPU | 0.762 | - | 0.789 | 26.34 | 17.38 | 0.386 |
| 256 | gap | GPU 1 | 0.758 | -0.5% | 0.783 | 11.35 | 3.05 | 0.469 |
| 256 | gap | GPU 4 | 0.761 | -0.2% | 0.786 | 11.61 | 2.76 | 0.437 |
| 256 | gap | GPU 16 | 0.759 | -0.4% | 0.784 | 11.81 | 2.80 | 0.464 |
| 1024 | live | C | 12.110 | -48.6% | 16.775 | 66.35 | 57.74 | - |
| 1024 | live | Rust CPU | 23.542 | - | 30.327 | 25.60 | 17.46 | - |
| 1024 | live | GPU 1 | 23.530 | -0.0% | 27.884 | 14.51 | 2.70 | - |
| 1024 | live | GPU 4 | 24.499 | +4.1% | 28.935 | 12.41 | 3.10 | - |
| 1024 | live | GPU 16 | 19.208 | -18.4% | 22.748 | 17.68 | 3.19 | - |
| 1024 | gap | C | 0.710 | -7.3% | 0.808 | 66.20 | 58.05 | 0.773 |
| 1024 | gap | Rust CPU | 0.767 | - | 0.866 | 26.50 | 17.44 | 0.301 |
| 1024 | gap | GPU 1 | 0.764 | -0.3% | 0.861 | 11.83 | 3.24 | 0.356 |
| 1024 | gap | GPU 4 | 0.764 | -0.3% | 0.861 | 12.56 | 2.91 | 0.353 |
| 1024 | gap | GPU 16 | 0.765 | -0.2% | 0.862 | 12.05 | 3.09 | 0.353 |

## Workload and interpretation

We ran five processes over four loopback STCP contacts on Ubuntu 22.04.5
under WSL2 (6.18.58.1, 20 logical CPUs, Core i7-12700, GeForce RTX 3070 Ti,
driver 621.14). Builds used GCC 11.4, CMake 3.31.10, Rust 1.96.0 and
Clang 14 for CUDA. The C dependencies are pinned by this checkout.
See the [Rust endpoint and provider measurements](https://github.com/banderson777/bpsec-bplib-rust/blob/5426e2709353dc5fc276d93c89db146d681fc021/docs/gpu-gcm-batch.md#larger-mission-segments)
and [previous 4 KiB experiment](wsl-gpu-gcm-batch.md). Different transfer
lengths and C memory settings preclude treating the historical numbers as
a matched fifth size.

Each standard transfer carried the same 32 MiB SHAKE-256 fixture in
2,048, 512, 128 or 32 equal segments, one per protected data record,
plus a separate authenticated EOF. Each run had fresh pre-provisioned
keys and a fresh session, with persistent SQLite custody. We used
AES-256-GCM and HMAC-SHA-512 with no post-quantum handshake. Only the
endpoints held payload keys. The experimental CUDA path performs counter
transforms on the device. Tag generation, verification and HMAC remain
on the CPU. The GPU and driver can see software keys and plaintext.
This trusted lab uses unauthenticated Rust ACK1 responses. These runs
establish neither FIPS validation nor flight qualification.

- C used its native contact and ACK implementation, with one-second
  retransmission and custody signal timers. Rust retried failed forwards
  after one second with a separate ten-second I/O timeout.
- All Rust runs used the same source transaction limit and final-hop
  window of 16 records. A GPU cap of 1, 4 or 16 controls **bundles per
  launch** in both directions. Even cap 1 combines the payload and
  integrity block into one launch. The sink drains ready connections
  without waiting for a full batch. RX/group is the median of records
  processed per receive launch, including EOF and any verified replay.
- The runner rotated C, Rust CPU and the three GPU settings across
  successive rounds. All runs were serial. Three rounds per size and
  contact give 120 standard transfers. Wins count rounds faster than
  Rust CPU for the same segment size and contact. Percentages compare
  medians. Small differences across overlapping ranges are inconclusive.
- Live runs used uninterrupted contacts. After first publication in a
  gap run, the controller stopped relay 4 for at least ten seconds,
  released the remaining input and restarted relay 3 with pending
  custody. It checked the retained IDs and the absence of a second
  publication while the link was down.
- The first segment, verified EOF and start of sustained drain are timed
  from release. Throughput includes any outage and ends at EOF. Recovery
  starts at the request to restart relay 4. The six-second confirmation
  of empty custody is outside the timed intervals. CPU is summed Linux
  user and system time across all five mission processes through EOF,
  including stopped generations. One logical CPU is 100%. Application
  codecs, controller work, GPU execution time and energy are excluded.

## Reproduce on Ubuntu WSL

Use private local Linux storage for the build, keys, logs and databases.
Start with initialized submodules, a clean shell without `BPNODE_*`
overrides, the [encrypted mission dependencies](wsl-secure.md), CUDA
driver access, Clang with NVPTX, Python cbor2 and cryptography.
Run from the integration checkout with the linked Rust revision.

```bash
umask 077
export OUT="$(mktemp -d /tmp/secure-segments.XXXXXXXX)"
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
export RUSTUP_TOOLCHAIN=1.96.0 CUDA_CLANG=clang++-14
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
unset CCS_TRACE BPLIB_ORBIT_PROBE
GPU_GCM=batch LARGE_SEGMENTS=1 bash scripts/build_secure.sh
export LD_LIBRARY_PATH="$OUT/src/BSL/build/default/src:$QCBOR/lib:/usr/lib/wsl/lib"
python3 scripts/run_segment_sweep.py "$OUT"
python3 scripts/run_segment_sweep.py --confirm "$OUT"
python3 scripts/audit_secure_gcm.py "$RUST_REPO" "$OUT"
python3 scripts/report_segment_sweep.py "$OUT/sweep.csv"
python3 scripts/report_segment_sweep.py --nested "$OUT/sweep-x25.csv"
python3 scripts/report_segment_sweep.py --confirm "$OUT/confirm.csv"
```

The default ports start at 25010 and advance by ten per transfer.
The separate confirmation starts at 27010.
Use `--port` to change the base. If a run stops, diagnose the failure,
isolate any incomplete run directory from the audit and use `--resume`
only with the same build and a valid CSV prefix. To regenerate the
tables without any keys, substitute the linked CSVs in the last three
commands. Keep only the CSVs for publication.

The opt-in large build resizes a disposable copy of the native mission.
It allows 1,048,576 data bytes plus the 40-byte header, reserves 4 KiB
above the segment for the bundle, increases the pool to 128 MiB and
uses 8 MiB stacks for tasks handling large buffers. A preliminary 1 MiB
transfer exposed a stack overflow in the demo link worker with its
original 32 KiB stack. The build checks for pinned source patterns
before applying the changes. The source submodules and default 4 KiB
profile remain unchanged.
