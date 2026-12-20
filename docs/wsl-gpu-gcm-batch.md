# Batched GPU AES-256-GCM over five encrypted DTN nodes

20 December 2026 | Ubuntu WSL | [Standard CSV](wsl-gpu-gcm-batch.csv) | [Nested CSV](wsl-gpu-gcm-batch-x25.csv) | [Scalar control](wsl-gpu-gcm-batch-control.csv) | [Nested control](wsl-gpu-gcm-batch-control-x25.csv)

**Batching helped GPU performance. Rust CPU remains the preferred default
for these 4 KiB mission segments.** With the same last-hop window, grouping
the GPU work raised median throughput by 9.8% live and 12.8% in the outage
test. Median recovery fell from 8.18 to 6.13 seconds. Rust CPU delivered
649.1 KiB/s live and 256.1 KiB/s with an interruption, ahead of the
batched GPU by 17.4 and 2.9 KiB/s respectively.

## What was compared

The [earlier single-target experiment](wsl-gpu-gcm.md) used one
outstanding frame on the last hop. Waiting for each ACK prevented the
sink from grouping independent bundles. This experiment used the same
window of up to 16 outstanding connections on the last hop in **all
Rust runs**. Each STCP connection still carried a single host frame.
The native C build retained its own contact and ACK handling.

The primary comparison comprised 18 standard and six nested transfers.
Eight additional scalar GPU controls used the identical GPU binaries
and last-hop window with batching turned off. Those controls ran
immediately after the main matrix. They share the workstation and are
not interleaved with the primary trials. Compare these controls to
estimate the benefit of grouping. Comparing directly to the earlier
experiment would mix the effects of the transport and crypto changes.

The [Rust implementation](https://github.com/banderson777/bpsec-bplib-rust/blob/473a0aec5e834dc1303c809ef09ccb903ce298c3/docs/gpu-gcm-batch.md)
packs up to 16 independent bundles and 32 targets into a kernel launch.
Each payload and encrypted integrity block retains its own AES-256-GCM IV,
AAD and tag. The CPU computes and verifies the GCM tags and HMAC-SHA-512.
The receive path verifies all tags before launching any decryption and
requires all restored BIBs to verify. This experimental backend exposes
software keys and plaintext to the GPU and driver. Use a trusted lab host.
No FIPS validation or flight qualification is implied.

The final relay waits once for 4 ms when a nonempty window is short.
The sink drains queued connections up to the limit without waiting for a
full group. Each ACK still follows durable acceptance and publication.
The sender retires only the confirmed prefix of the window. Rust uses
ID-correlated ACK1 replies on trusted links. They are unauthenticated.

## Standard mission

The [existing workload and clocks](wsl-secure.md#workload-clocks-and-custody-checks)
were retained. Four loopback STCP contacts linked five live processes.
Every run used fresh provisioned keys, a fresh session, persistent SQLite
stores and a verified end record. C used 1,000 ms retransmission and
custody signal timers. Rust retried one second after a failed forward
with a separate 10-second I/O deadline. No PQ negotiation was performed.

Each cell gives medians of three 4 MiB transfers (1,024 data records of
4 KiB), with minimum and maximum throughput. Each primary build ran first,
second and third once. Timing covers release through verified EOF.
Gap throughput includes the entire outage. Gap runs took node 4 offline
for at least ten seconds after delivery of the first segment and restarted
node 3 with pending custody. Recovery covers the request to restart node 4
through verified EOF. Drained excludes the six-second quiet confirmation.
CPU % sums five mission processes through EOF, with one logical core at
100%. It excludes initialization, application codecs and the controller.

| Contact | Build | KiB/s | Range | First ms | EOF s | Drained s | CPU % | CPU s/MiB | Recovery s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 656.3 | 654.6-669.1 | 144.4 | 6.241 | 6.528 | 57.5 | 0.897 | - |
| live | Rust CPU | 649.1 | 639.9-664.8 | 47.6 | 6.310 | 6.311 | 19.2 | 0.302 | - |
| live | Rust GPU batch | 631.7 | 613.1-659.3 | 52.1 | 6.484 | 6.485 | 19.9 | 0.320 | - |
| live | Rust GPU scalar | 575.3 | 572.4-598.6 | 52.1 | 7.120 | 7.157 | 31.7 | 0.560 | - |
| gap | C | 257.4 | 249.1-263.1 | 152.2 | 15.913 | 16.220 | 41.5 | 1.688 | 5.531 |
| gap | Rust CPU | 256.1 | 255.4-256.5 | 42.0 | 15.996 | 16.037 | 7.3 | 0.292 | 5.936 |
| gap | Rust GPU batch | 253.2 | 252.4-255.3 | 41.4 | 16.176 | 16.177 | 9.1 | 0.365 | 6.133 |
| gap | Rust GPU scalar | 224.5 | 220.8-225.6 | 47.6 | 18.242 | 18.243 | 21.2 | 0.978 | 8.183 |

The batched GPU used 0.320 CPU seconds per MiB live and 0.365 through
the outage, down from 0.560 and 0.978 in the scalar GPU controls. Rust CPU
still used the least host CPU time in both modes. The live ranges for C,
Rust CPU and batched GPU overlap. The small trial count and variation in
storage and scheduling limit the precision of the rankings. CPU time
does not include GPU execution time or energy.

## Eight checksummed 1 MiB application bundles

Each cell is one observation. The mission still carries 4 KiB segments,
2,049 per transfer after framing and padding. The two GPU modes also use
CUDA for the application CRCs, with two encode and eight verification
launches per transfer. Serial throughput uses the original 8 MiB divided
by the sum of the two warmed application intervals and mission time,
excluding controller staging and reassembly. Mission CPU excludes the
application processes.

| Contact | Build | Mission KiB/s | Encode ms | Check ms | Serial KiB/s | CPU % | Recovery s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 677.4 | 64.03 | 58.47 | 670.2 | 55.9 | - |
| live | Rust CPU | 644.1 | 25.31 | 17.00 | 641.6 | 18.5 | - |
| live | Rust GPU batch | 602.2 | 15.64 | 3.28 | 601.1 | 21.0 | - |
| live | Rust GPU scalar | 487.5 | 11.12 | 4.21 | 486.8 | 38.9 | - |
| gap | C | 398.3 | 68.60 | 59.16 | 395.7 | 43.3 | 10.205 |
| gap | Rust CPU | 372.9 | 25.46 | 17.55 | 372.0 | 10.3 | 11.926 |
| gap | Rust GPU batch | 377.6 | 12.83 | 2.77 | 377.2 | 12.5 | 11.646 |
| gap | Rust GPU scalar | 316.0 | 13.19 | 2.97 | 315.6 | 29.7 | 15.882 |

Compared with the matched scalar GPU control, grouping raised observed
mission throughput by 23.5% live and 19.5% after interruption. The
batched GPU was 6.5% slower than Rust CPU live and 1.3% faster in the
gap trial. With just one observation per cell these differences do not
establish a repeatable advantage. The [warm provider benchmark](https://github.com/banderson777/bpsec-bplib-rust/blob/473a0aec5e834dc1303c809ef09ccb903ce298c3/docs/gpu-gcm-batch.md#warm-provider-cost)
also found CPU encryption and decryption faster at every tested group
size on this host.

## Launch evidence and correctness

The main GPU arm performed **20,500 encryptions in 649 launches** and
**20,502 decryptions in 1,299 launches**, a 95.2% reduction from one
launch per nonempty target for those operations. The counts exclude
application CRCs. The other main arms recorded zero CUDA AES launches.

| Workload | Contact | Source launches per trial | Sink launches per trial |
| --- | --- | --- | --- |
| Standard | Live | 65, 65, 65 | 130, 131, 129 |
| Standard | Gap | 65, 65, 65 | 131, 130, 130 |
| Nested | Live | 129 | 258 |
| Nested | Gap | 130 | 260 |

The nested gap trial flushed segment zero alone before the outage. Its
sink logged a lost ACK for sequence zero at the interruption, rechecked
two extra targets (4,102 total) and stored 2,050 unique records. The
controls used one launch per target. The eight scalar controls recorded 20,500 launches at
each endpoint.

* The main matrix delivered 30,726 segments in 24 transfers. Each passed
  the manifest, authenticated receipts, SQLite quick checks, six-second
  quiet period and final custody drain check. All 163 sampled
  IDs survived the 12 node 3 restarts (5–32 per restart). The 120
  node logs contained no C custody lookup errors or offer-history warnings.
  All expected C launches reported the one-second timer.
* The [independent Python check](../scripts/audit_secure_gcm.py) opened every
  Rust sink archive read-only. It checked both GCM tags and the BIB HMAC,
  looked for repeated IVs within a transfer and matched the original inputs.
  All 24 Rust archives across the primary and control runs
  passed, with 30,750 distinct archived records counted across transfers,
  61,500 GCM tags and 30,750 HMACs. The eight control runs delivered
  another 10,242 segments. All 23 IDs sampled at four control restarts
  survived.
* The first attempt at the third interrupted batched GPU trial finished
  delivery but failed the original exact-count assertion. Node 4 stopped
  after publication of segment zero and the sink logged a broken pipe sending
  its ACK. The sink processed 2,052 targets across 132 launches. The Python
  reader independently verified 1,025 unique records. This extra attempt
  is excluded from the tables. The first 15 accepted results were rechecked
  against their logs. A new run of the interrupted case reported 2,050
  targets in 130 receive launches and passed.
* The controller permits exactly two extra receive transforms only on an
  interrupted GPU trial with one logged lost ACK for sequence zero. The
  CSV records this exception as `ack0_replays`. Unique archive size and
  exact receipt checks still apply. Test copies with missing or mismatched
  log evidence, extra targets, invalid launch counts, mismatched windows
  or C custody lookup errors failed validation. The historical CSV formats
  remain readable by the ordinary reporter.

## Reproduction

The lab ran Ubuntu 22.04.5 on WSL2, kernel 6.18.58.1, with a Core i7-12700,
20 logical CPUs, RTX 3070 Ti, driver 621.14, Clang 14, OpenSSL 3.0.2 and Rust
1.96.0. The integration base was `3f85bbe` with BPLib `35eb816`, BPNode
`fc8cba2`, BSL `6dd7aea` and cFS `38dc973`. Use this revision recursively,
the adjacent [Rust checkout](https://github.com/banderson777/bpsec-bplib-rust/commit/473a0aec5e834dc1303c809ef09ccb903ce298c3),
the [dependency notes](wsl-secure.md#reproduce-on-ubuntu-wsl), a trusted
GPU and a Clang build with the NVPTX target. Reserve the original ports
and 30411–30485 for the controls. Keep the private run tree out of Git.
It contains keys, plaintext and stores. Run one lab at a time.

```bash
set -eu
umask 077
export OUT="$(mktemp -d)"
export RUST_REPO="$(realpath ../bpsec-bplib-rust)"
export RUSTUP_TOOLCHAIN=1.96.0
export QCBOR=/absolute/path/to/qcbor-prefix
export MLIB=/absolute/path/to/mlib
export CUDA_CLANG=clang++-14
unset CCS_TRACE BPLIB_ORBIT_PROBE
GPU_GCM=batch bash scripts/build_secure.sh
bash scripts/run_secure.sh standard
bash scripts/run_secure.sh nested
bash scripts/run_gcm_control.sh
python3 scripts/audit_secure_gcm.py "$RUST_REPO" "$OUT"
```

The archive checker uses the Rust checkout's independent Python peer
with cbor2 and cryptography. The builds use locked release mode with
default features off, `software,stcp` on CPU and `software,stcp,gpu,gpu-gcm`
on GPU. The controller reads the build markers and sets per-process
options. The control driver disables only the batch option. `GPU_GCM=1`
continues to select the earlier one-at-a-time setup, and omitting
`GPU_GCM` keeps AES on the CPU.

Regenerate each set of rows and verify counts with

```bash
python3 scripts/report_secure.py --require-clean-ccs --require-batch docs/wsl-gpu-gcm-batch.csv
python3 scripts/report_secure.py --scalar-control docs/wsl-gpu-gcm-batch-control.csv
python3 scripts/report_secure.py --require-clean-ccs --require-batch --nested docs/wsl-gpu-gcm-batch-x25.csv
python3 scripts/report_secure.py --scalar-control --nested docs/wsl-gpu-gcm-batch-control-x25.csv
```
