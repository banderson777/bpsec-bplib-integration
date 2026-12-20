# CUDA AES-256-GCM on the encrypted five-node route

20 December 2026 | Ubuntu WSL | [4 MiB trials](wsl-gpu-gcm.csv) | [Nested trials](wsl-gpu-gcm-x25.csv) | [Provider timings](https://github.com/banderson777/bpsec-bplib-rust/blob/23f0a56ad8b36a83ea5e4592563a4e81122fda3c/docs/gpu-gcm-cost.csv)

**Keep the CPU provider for this workload.** Across the standard trials,
CUDA reduced median Rust throughput by 6.3% with continuous contact and
13.6% with an outage. C had the highest throughput. Rust CPU used the
least host CPU time per MiB.

## Workload and measurement

The [prior custody comparison](wsl-custody-replay.md) used CUDA only for
application CRCs. Here the GPU endpoints also transformed **both** encrypted
targets in every record, including EOF. The new
[Rust backend](https://github.com/banderson777/bpsec-bplib-rust/blob/23f0a56ad8b36a83ea5e4592563a4e81122fda3c/docs/gpu-gcm.md)
runs the AES counter transform on CUDA. RustCrypto AES and GHASH compute
and check the tag on the host. Each target must pass tag verification
before its receive kernel runs. The endpoint still verifies the HMAC-SHA-512
BIB. Relays hold no payload key. GPU access to software keys and plaintext
makes this a trusted lab configuration with no independent validation.

The host ran Ubuntu 22.04.5 on WSL2 kernel 6.18.58.1, with a Core i7-12700
(20 logical CPUs), RTX 3070 Ti, NVIDIA driver 621.14, OpenSSL 3.0.2,
Rust 1.96.0 and Clang 14.0.0. The integration base was `342dad4` with
BPLib `35eb816`, BPNode `fc8cba2`, BSL `6dd7aea` and cFS `38dc973`.

We reused the [original harness and timing definitions](wsl-secure.md#workload-clocks-and-custody-checks).
Five local processes used four STCP links on loopback and persistent SQLite
stores on ext4. Each trial used fresh pre-provisioned keys and session ID.
C ran with 1,000 ms retransmission and custody signal timers. Rust retried
one second after a failed forward, retaining its separate 10-second socket
deadline. The Rust ACK1 mechanism assumes a trusted hop. These results
cover the experimental combined profile without PQ package negotiation.

* Live runs had continuous contact. Gap runs stopped node 4 after the first
  segment, released the remaining input, restarted node 3 with pending
  custody and brought node 4 back after at least ten seconds offline.
* Throughput includes any outage and measures release to verified EOF.
  First measures time to segment zero. Drained ends at the start of six
  consecutive seconds of empty pending custody. Recovery measures from the
  node 4 restart request to EOF.
* CPU % sums user and system time across the five mission processes to EOF.
  One logical core is 100%. It excludes controller work, application codecs
  and initial startup, including CUDA context creation. It includes device
  dispatch and host waiting recorded as process CPU time. It does not
  measure GPU utilization or energy.

## Standard encrypted transfer

Each cell summarizes three 4 MiB transfers in rotating build order.
Values are medians except for the observed throughput range. Each transfer
carried 1,024 segments of 4,096 bytes plus the authenticated end record.

| Contact | Build | KiB/s | Range | First ms | EOF s | Drained s | CPU % | CPU s/MiB | Recovery s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 651.0 | 644.8-656.4 | 92.8 | 6.292 | 6.544 | 59.0 | 0.927 | - |
| live | Rust CPU | 609.1 | 602.1-632.5 | 42.4 | 6.724 | 6.804 | 19.8 | 0.323 | - |
| live | Rust GPU build | 570.9 | 550.8-572.2 | 46.6 | 7.175 | 7.279 | 31.6 | 0.588 | - |
| gap | C | 256.4 | 255.1-260.0 | 128.9 | 15.975 | 16.381 | 32.6 | 1.285 | 5.624 |
| gap | Rust CPU | 252.7 | 246.9-253.2 | 31.1 | 16.209 | 16.280 | 7.8 | 0.315 | 6.167 |
| gap | Rust GPU build | 218.3 | 217.9-223.8 | 36.4 | 18.766 | 18.795 | 21.5 | 1.012 | 8.718 |

For Rust, offload increased median recovery time by 2.55 s. CPU time per
MiB increased in both contact modes. This is a synchronous operation on
each short target. Each encrypted record requires two launches at the
source and two at the sink, plus host/device copies, buffer clearing and
synchronization. The sender and receiver can overlap with other mission
processes, so per-call costs cannot simply be added to end-to-end time.
The samples describe this machine and execution model. They do not
measure a batched implementation.

## Encrypted carriage of checksummed bundles

One trial per cell carried eight 1 MiB BPv7 payloads as 2,049 padded
segments. This workload changes the total transfer size. Each mission
record still carries at most 4 KiB of application data. The GPU build also
ran two X-25 encode and eight X-25 validation launches per transfer.
Serial throughput uses 8 MiB divided by the sum of warmed application
encode, encrypted transfer and application verification times. Controller
staging and reassembly are excluded.

| Contact | Build | Mission KiB/s | Encode ms | Check ms | Serial KiB/s | CPU % | Recovery s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| live | C | 679.6 | 67.35 | 58.37 | 672.3 | 57.5 | - |
| live | Rust CPU | 621.1 | 26.96 | 17.27 | 618.8 | 20.0 | - |
| live | Rust GPU build | 491.3 | 13.39 | 3.14 | 490.5 | 41.0 | - |
| gap | C | 353.8 | 68.03 | 60.31 | 351.7 | 41.0 | 12.786 |
| gap | Rust CPU | 354.0 | 27.15 | 17.91 | 353.2 | 11.4 | 13.101 |
| gap | Rust GPU build | 312.8 | 13.72 | 3.37 | 312.5 | 29.3 | 16.164 |

The GPU build shortened the warmed live CRC stages from 44.23 ms combined
to 16.53 ms. That saving did not compensate for the longer encrypted
transfer. These single observations cannot establish repeatability.
In a separate [single-target comparison](https://github.com/banderson777/bpsec-bplib-rust/blob/23f0a56ad8b36a83ea5e4592563a4e81122fda3c/docs/gpu-gcm.md#single-target-timing-on-ubuntu-wsl),
4,136-byte targets took 154.16 µs to encrypt and 152.19 µs to decrypt
with CUDA, versus 1.82 and 1.31 µs on OpenSSL. Even a single 1 MiB target
took about eight times longer on this GPU path.

## Validation

* All 24 transfers delivered all 30,726 data segments. All 146 IDs sampled
  over the 12 node 3 restarts survived (5–26 per restart). Each run passed
  authenticated receipt, digest, five SQLite quick checks and final drain.
* All 120 node logs were checked. Every C launch showed the one-second timer.
  No custody signal processing errors or offer history warnings appeared.
* Each GPU standard trial recorded 2,050 completed transforms per endpoint.
  Nested trials recorded 4,100 per endpoint. Across the eight GPU transfers
  that is 20,500 encryptions and 20,500 decryptions on CUDA. These counts
  exclude CRCs. The CPU builds recorded zero CUDA transforms.
* A separate Python reader opened the 16 Rust sink archives in read-only
  mode. It verified all 41,000 GCM tags and 20,500 HMACs, checked IV
  uniqueness within each transfer and compared every recovered record with
  the original input. It also rejected a modified ciphertext in a private
  copy of a separate 32-segment smoke test. No keys or raw stores are published.
* The [Rust regression results](https://github.com/banderson777/bpsec-bplib-rust/blob/23f0a56ad8b36a83ea5e4592563a4e81122fda3c/docs/gpu-gcm.md#verification)
  include GPU and CPU interoperability, a known-answer test, C and Python
  fixtures, malformed input rejection and a check for missing GPU hardware.

The strict report rejected the old CRC-only CSVs and test data with
missing, extra or mismatched GPU counts. The ordinary report still reads
the [historical results](wsl-secure.md).

## Reproduce

Use a recursive checkout of this integration revision and the matching
[Rust checkout](https://github.com/banderson777/bpsec-bplib-rust/commit/23f0a56ad8b36a83ea5e4592563a4e81122fda3c)
in adjacent directories. Follow the [dependency and port notes](wsl-secure.md#reproduce-on-ubuntu-wsl).
Use Clang with NVPTX support and a trusted NVIDIA driver. Keep the run tree
private because it contains keys, plaintext and stores. Run one lab at a time.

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
GPU_GCM=1 bash scripts/build_secure.sh
bash scripts/run_secure.sh standard
bash scripts/run_secure.sh nested
python3 scripts/report_secure.py --require-clean-ccs --require-gpu-gcm "$OUT/standard.csv"
python3 scripts/report_secure.py --require-clean-ccs --require-gpu-gcm --nested "$OUT/nested.csv"
```

The CPU arm uses `software,stcp` and the GPU arm adds `gpu,gpu-gcm`,
both locked release builds without default features. The build helper
writes `gpu/gcm.enabled` only for the selected experiment. The controller
sets `BPNODE_CUDA_GCM=1` for the two GPU endpoints and checks one completed
transform per encrypted target in their logs. Omit `GPU_GCM=1` for the
previous CRC-only build. Use `--require-gpu-gcm` when checking a run that
should have exercised CUDA encryption and decryption.

After both runs, use the [archive checker](../scripts/audit_secure_gcm.py)
with the trusted Rust reference peer, Python, cbor2 and cryptography
(tested with cbor2 6.1.4 and cryptography 50.0.1). Run this before
disposing of the private directory.

```bash
python3 scripts/audit_secure_gcm.py "$RUST_REPO" "$OUT"
```

Regenerate the tables without the private run directories with

```bash
python3 scripts/report_secure.py --require-clean-ccs --require-gpu-gcm docs/wsl-gpu-gcm.csv
python3 scripts/report_secure.py --require-clean-ccs --require-gpu-gcm --nested docs/wsl-gpu-gcm-x25.csv
```
