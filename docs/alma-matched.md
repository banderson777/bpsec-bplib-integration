# Matched C and Rust reception on AlmaLinux

**Six three-minute runs sustained at least 1 Gbit/s of verified payload
in every complete second.** The tests cover direct BP/EPP and four-session
LTP over UDP and EPP using 16 KiB records. The two endpoints ran inside
one VM on loopback. This establishes a software throughput floor for
these observations. A physical network and a persistent flight workload
need separate qualification.

![Five-second sequential goodput by CLA and record size](alma-matched/alma-uncapped.svg)

## What changed

The earlier [C receiver](alma-readiness.md) could sleep for 50 µs after
a poll returned empty. Even that short delay interfered with a pipeline
of four frames. Both implementations now wait on socket readiness in
the adapter test. Each direct EPP group admits at most four records,
verifies them in place and stops before the next group. Both LTP
receivers inspect at most 32 datagrams before returning or yield after
one admission. LTP protocol deadlines take precedence over a longer
socket wait. One-second retransmission timers stayed in force.

C now provides bounded direct EPP reads, single and paired socket waits,
and an independent readiness descriptor for a scheduled cFS contact.
The [EPP budget](epp.md#linux-receive-scheduling) and [LTP budget](ltp.md)
are independent of transmit concurrency. A busy contact still has an
ingress bit cap. The adapter fixture uses production framing and transport
code with a common Rust driver. It bypasses the cFS dispatch loop.

| C → C at 16 KiB | Prior Mbps | Current Mbps | Prior p95 µs | Current p95 µs |
|---|---:|---:|---:|---:|
| BP/EPP | 18,159 | 62,476 | 236 | 11 |
| LTP/UDP ×1 | 941 | 2,401 | 570 | 221 |
| LTP/UDP ×4 | 2,828 | 5,094 | 187 | 105 |
| LTP/EPP ×1 | 992 | 2,421 | 523 | 215 |
| LTP/EPP ×4 | 2,791 | 5,037 | 191 | 104 |

These are five-second observations from separate runs on a shared host.
Scheduling and the EPP copy path both changed. Treat the ratios as
historical comparisons. Short probes overlapped parts of the longer
serial sweep. The two-CPU allocations below also share host memory and
the VM kernel. The differences cannot be attributed to language alone.

## How to read the results

The timed runs use concurrent pairs with disjoint affinity masks.
The first lane uses CPUs 0 and 1 and the second uses 2 and 3. Their
startups are independent and each batch waits for both to finish.
The [timed summary](alma-matched/timed/summary.csv) covers six 180-second
runs, all 50 standard cases and six wider TCPCL segment cases. The
[one-second data](alma-matched/timed/seconds.csv) retain each interval.
The [sequential sweep](alma-matched/serial.csv) covers the same 56 short
cases and eight 30-second cases without interval instrumentation.
Serial cases provide whole-run resource counts and per-second payload
rates. Timed cases additionally provide the interval resource ranges.

**Minimum / average / maximum** appear in that order. Goodput counts
completed payload bytes in full one-second intervals. The gigabit column
counts seconds reaching 125,000,000 bytes. The first and last windows
span 30 seconds each in the long tests. Averages use every second. The
separate whole-run rate includes final drain. Shorter pauses within
a second can still occur.

| Pair | CLA | Seconds | Payload Mbps | CPU % | VM % | RSS KiB | ≥1 Gbps |
|---|---|---:|---:|---:|---:|---:|---:|
| C → C | BP/EPP | 180 | 52,103.2 / 65,019.7 / 68,281.7 | 154.5 / 165.1 / 168.3 | 38.6 / 41.3 / 42.1 | 8,596.0 / 8,639.6 / 8,652.0 | 180 |
| Rust → Rust | BP/EPP | 180 | 50,890.1 / 64,237.3 / 67,375.9 | 152.6 / 164.9 / 168.2 | 38.2 / 41.2 / 42.1 | 8,532.0 / 8,584.0 / 8,600.0 | 180 |
| C → C | LTP/UDP | 180 | 3,838.1 / 4,394.4 / 4,595.9 | 79.7 / 81.0 / 85.1 | 19.9 / 20.2 / 21.3 | 8,916.0 / 8,941.0 / 8,948.0 | 180 |
| Rust → Rust | LTP/UDP | 180 | 3,907.3 / 4,504.2 / 4,751.6 | 82.8 / 84.0 / 87.2 | 20.7 / 21.0 / 21.8 | 8,720.0 / 8,763.6 / 8,776.0 | 180 |
| C → C | LTP/EPP | 180 | 2,887.9 / 4,407.5 / 4,822.0 | 79.8 / 81.3 / 84.0 | 19.9 / 20.3 / 21.0 | 8,816.0 / 8,839.2 / 8,864.0 | 180 |
| Rust → Rust | LTP/EPP | 180 | 2,929.7 / 4,569.6 / 4,791.7 | 83.0 / 84.0 / 86.3 | 20.7 / 21.0 / 21.6 | 8,668.0 / 8,723.4 / 8,784.0 | 180 |

| Pair | CLA | Delay µs | IP Mbps | Useful % | First window Mbps | Last window Mbps | Δ RSS KiB |
|---|---|---:|---:|---:|---:|---:|---:|
| C → C | BP/EPP | 2.64 / 7.15 / 8,334.72 | 52,379.61 / 65,364.53 / 68,643.84 | 99.47 / 99.47 / 99.47 | 63,897.3 | 62,280.3 | 60 |
| Rust → Rust | BP/EPP | 2.72 / 7.23 / 7,879.48 | 51,161.90 / 64,578.01 / 67,733.10 | 99.47 / 99.47 / 99.47 | 63,367.8 | 61,603.2 | 76 |
| C → C | LTP/UDP | 27.80 / 91.57 / 4,157.47 | 3,890.96 / 4,455.01 / 4,659.40 | 98.63 / 98.64 / 98.65 | 4,420.8 | 4,357.9 | 192 |
| Rust → Rust | LTP/UDP | 28.41 / 90.56 / 4,203.41 | 3,961.32 / 4,566.30 / 4,817.07 | 98.63 / 98.64 / 98.65 | 4,524.8 | 4,460.7 | 184 |
| C → C | LTP/EPP | 27.45 / 91.13 / 18,580.87 | 2,928.82 / 4,470.43 / 4,890.97 | 98.58 / 98.59 / 98.60 | 4,430.3 | 4,402.6 | 212 |
| Rust → Rust | LTP/EPP | 28.16 / 89.06 / 22,075.89 | 2,971.44 / 4,634.80 / 4,860.06 | 98.58 / 98.59 / 98.60 | 4,587.3 | 4,587.9 | 292 |

### Sequential comparison with 4 KiB records

| Profile | Sessions | C → C | C → Rust | Rust → C | Rust → Rust |
|---|---:|---:|---:|---:|---:|
| BP/UDP | — | 25,804.7 | 24,245.8 | 26,066.6 | 25,695.9 |
| STCP | — | 7,712.5 | 7,607.1 | 9,475.7 | 16,404.5 |
| TCPCLv4 | — | 106.9 | 99.0 | 102.7 | 105.6 |
| TCPCLv4 TLS | — | — | — | — | 93.1 |
| BP/EPP | — | 24,773.2 | 23,020.2 | 23,993.5 | 23,630.1 |
| LTP/UDP | 1 | 635.5 | 626.0 | 633.7 | 631.4 |
| LTP/UDP | 4 | 1,456.0 | 1,497.7 | 1,389.3 | 1,391.5 |
| LTP/EPP | 1 | 621.5 | 635.8 | 566.0 | 625.9 |
| LTP/EPP | 4 | 1,468.9 | 1,527.2 | 1,417.6 | 1,453.9 |

### Larger records and longer runs

| Profile | Pair | KiB | Seconds | Goodput | Worst second | Seconds ≥1 Gbit/s | Forward IP | Reverse IP | CPU % | p95 µs |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BP/EPP | C → C | 16 | 5 | 62,476.3 | 61,031.2 | 5 | 62,807.7 | 0.0 | 160.3 | 11 |
| BP/EPP | Rust → Rust | 16 | 5 | 64,095.3 | 62,336.4 | 5 | 64,435.2 | 0.0 | 163.1 | 9 |
| LTP/UDP ×1 | C → C | 16 | 5 | 2,400.8 | 2,363.6 | 5 | 2,424.1 | 9.8 | 52.7 | 221 |
| LTP/UDP ×1 | Rust → Rust | 16 | 5 | 2,391.7 | 2,223.0 | 5 | 2,414.9 | 9.8 | 53.3 | 221 |
| LTP/UDP ×4 | C → C | 16 | 5 | 5,094.1 | 4,995.4 | 5 | 5,143.5 | 20.8 | 77.2 | 105 |
| LTP/UDP ×4 | Rust → Rust | 16 | 5 | 5,007.0 | 4,468.5 | 5 | 5,055.5 | 20.5 | 83.2 | 119 |
| LTP/EPP ×1 | C → C | 16 | 5 | 2,421.3 | 2,355.4 | 5 | 2,445.7 | 10.2 | 52.5 | 215 |
| LTP/EPP ×1 | Rust → Rust | 16 | 5 | 2,302.3 | 2,190.7 | 5 | 2,325.4 | 9.7 | 54.0 | 236 |
| LTP/EPP ×4 | C → C | 16 | 5 | 5,037.1 | 5,015.7 | 5 | 5,087.8 | 21.2 | 77.2 | 104 |
| LTP/EPP ×4 | Rust → Rust | 16 | 5 | 5,208.2 | 5,065.5 | 5 | 5,260.7 | 21.9 | 82.5 | 109 |
| STCP | C → C | 16 | 5 | 26,696.5 | 25,700.2 | 5 | 26,961.9 | 93.9 | 157.7 | 29 |
| STCP | Rust → Rust | 16 | 5 | 42,463.8 | 41,432.9 | 5 | 42,751.2 | 70.3 | 151.9 | 32 |
| TCPCLv4 TLS | Rust → Rust | 16 | 5 | 98.6 | 93.8 | 0 | 132.0 | 28.6 | 48.2 | 5,643 |
| BP/UDP | C → C | 16 | 5 | 68,122.1 | 67,732.2 | 5 | 68,466.8 | 0.0 | 162.5 | 10 |
| BP/UDP | Rust → Rust | 16 | 5 | 66,977.6 | 62,278.1 | 5 | 67,316.5 | 0.0 | 161.1 | 11 |
| TCPCLv4 | C → C | 16 | 5 | 115.0 | 114.4 | 0 | 131.6 | 16.2 | 35.5 | 4,673 |
| TCPCLv4 | Rust → Rust | 16 | 5 | 114.3 | 111.4 | 0 | 142.7 | 28.1 | 35.6 | 4,786 |
| LTP/UDP ×4 | Rust → Rust | 16 | 30 | 5,395.1 | 4,112.9 | 30 | 5,447.4 | 22.1 | 84.3 | 107 |
| STCP | C → C | 16 | 30 | 27,030.1 | 23,753.7 | 30 | 27,298.8 | 94.8 | 158.6 | 28 |
| STCP | Rust → Rust | 16 | 30 | 43,547.2 | 34,511.3 | 30 | 43,842.0 | 72.4 | 153.4 | 31 |

### TCPCLv4 segment sensitivity

| Adapter | KiB | 512 bytes | 17,000 bytes | Worst second at 17,000 |
|---|---:|---:|---:|---:|
| C TCPCLv4 | 4 | 106.9 | 924.2 | 903.2 |
| C TCPCLv4 | 16 | 115.0 | 3,542.8 | 3,460.6 |
| Rust TCPCLv4 TLS | 4 | 93.1 | 823.5 | 800.3 |
| Rust TCPCLv4 TLS | 16 | 98.6 | 2,928.2 | 2,910.5 |
| Rust TCPCLv4 | 4 | 105.6 | 956.0 | 935.2 |
| Rust TCPCLv4 | 16 | 114.3 | 3,766.1 | 3,732.9 |

### Native relay bursts

| Profile | Pair | Payload Mbit/s | Measured Mbit/s | Boundary | Useful % | p95 ms |
|---|---|---:|---:|---|---:|---:|
| udp | HDTN | 372.58 | 406.42 | IPv4 | 97.52 | 1.384 |
| udp | ION | 94.85 | 99.04 | IPv4 | 97.47 | 5.572 |
| stcp | HDTN | 483.35 | 370.10 | IPv4 | 96.51 | 1.763 |
| stcp | ION | 86.56 | 87.68 | IPv4 | 96.23 | 5.972 |
| v4 | HDTN | 512.50 | 606.94 | IPv4 | 95.99 | 0.952 |
| tcp | HDTN | 11.96 | 12.30 | IPv4 | 96.98 | 43.413 |
| tcp | ION | 64.12 | 70.02 | IPv4 | 96.26 | 8.064 |
| ltp | HDTN | 424.79 | 437.75 | IPv4 | 94.38 | 1.131 |
| tls | HDTN | 650.57 | 725.38 | IPv4 | 94.61 | 0.914 |
| epp | ION | 79.24 | 77.34 | IPv4 | 97.37 | 6.689 |
| ipc | HDTN | 592.76 | 659.60 | LTP records | 96.24 | 0.851 |
| encap | HDTN | 715.17 | 574.16 | encap frames | 98.08 | 0.887 |
| ltpencap | HDTN | 557.12 | 538.90 | encap frames | 94.73 | 0.934 |
| dgr | ION | 1.21 | 0.90 | IPv4 | 95.18 | 718.865 |
| spp | ION | 84.45 | 82.37 | FIFO | 97.89 | 6.262 |
| file | ION | 81.18 | 82.96 | archive | 97.84 | 6.288 |
| bibe | ION | 56.84 | 59.20 | IPv4 | 95.46 | 8.996 |

## Findings across the seven measures

1. **CPU.** Combined CPU time divided by wall time gives one-core
   percentages. The earlier 163.78% meant 1.6378 cores or 40.95% of
   four vCPUs. The VM column measures this process's share of total
   guest capacity. Background work is excluded. The current BP/EPP
   pairs averaged about 1.65 cores each. Per-record CPU costs are in
   the summaries.
2. **Adjacent latency.** Each measurement spans four-frame group
   submission to individual byte verification, including queueing.
   The mean weights records. Exact extrema exclude drain. The whole-run
   p50 and p95 use a microsecond histogram including drain. The LTP/EPP
   maximum reached 22.08 ms despite an average below 0.1 ms for Rust.
3. **Bandwidth.** The whole-run useful fraction divides application
   bytes by forward plus return IP bytes measured with nftables.
   Interval IP rates use loopback receive byte deltas in the pair's
   network namespace. The kernel counts both directions. Sampling skew,
   offload and drain can shift the interval fractions. These exclude
   Ethernet, radio coding and space-link overhead.
4. **Memory.** RSS covers both endpoints, prebuilt frames and the
   measurement code. Peaks and starting RSS are distinct from interval
   samples. The six three-minute deltas were +60 to +292 KiB. The
   sampler itself keeps one observation per second. These observations
   cannot rule out a slow leak.
5. **Bottlenecks.** The C receive changes closed most of the historical
   packet gap including mixed links. Rust → C BP/EPP at 4 KiB rose from
   2.46 to 23.99 Gbit/s. With 512-byte TCPCL segments, framing and
   acknowledgement work still limit goodput. Using 17,000-byte segments
   lifted both 16 KiB plaintext self-pairs above 3.5 Gbit/s and Rust TLS
   above 2.9 Gbit/s. STCP still favored Rust. Zero checkpoint repeats
   were observed in the four pipelined LTP endurance runs. First versus
   last 30-second means changed by less than 3% in each run.
6. **Security.** Streams compare 256 repeating CRC32C BPv7 frames
   byte-for-byte in order. Only the TLS rows exercise transport
   authentication. All 546 [separate protected trials](alma-matched/protected.csv)
   passed. Across 182 configurations and three trials each, 8,736
   AES-256-GCM records were verified. Of these, 7,536 also required
   persistent custody and authenticated HMAC-SHA-512 BIB release.
   The common Rust BP and storage harness uses fresh test keys and
   reopens stores after clean close. The [protected rates](alma-matched/authenticated.csv)
   summarize three trials per configuration. Power failure, forced
   link interruption and prolonged encrypted operation are outside this run.
7. **Deployment.** The interval CSV reports thread and open descriptor
   counts and kernel write-byte deltas. Each resource interval spans
   observed timestamps near second boundaries through final drain.
   Incomplete sampling fails validation. A small flight platform can
   reduce the receive budget and transmit window independently. Check
   power, queue limits, storage barriers, contact delays and watchdog
   behavior on the intended hardware. Ground stations and shared cloud
   systems should repeat with the actual NIC, MTU, RTT and competing
   traffic. No power or dedicated idle baseline was measured.

The native HDTN and ION rows include injection, routing through two
process groups and collection. Each has one warm-up and three bursts
of sixteen 4 KiB records. The table gives median payload rates. Link
and resource snapshots span the first two bursts. The difference in
sampling can make measured rates look lower than payload rates.
See [burst ranges and means](alma-matched/bursts.csv) and
[per-endpoint resources](alma-matched/alma-uncapped-relays.csv).
These 17 checks cover native self-pairs without a configured rate.
ION LTP requires a positive scheduled rate. The native timings do
not isolate the adapter. The older [paced lunar test](lunar-four-source.md)
used a two-minute workload. The earlier uncapped comparison stopped at 30 seconds.

The EPP, LTP, LTP reply and BPNode ingress CTest regressions passed
on AlmaLinux with the optional CLAs enabled. The mixed C peer forwarded
five EPP records in order and passed the live four-session checks for
delayed, duplicate and incomplete feedback and cancellation. The native
tests used generated cFS headers and a fresh integration build. This
was not a full mission rebuild. The serial and authenticated sweeps
preceded optional interval instrumentation and the cFS-only readiness
watch. The 62 timed cases ran with the updated fixture.

## How to reproduce

The VM ran AlmaLinux 10.3 x86-64, kernel 6.12.0-264.25.1.el10_3,
with four shared vCPUs, XFS and Rust 1.100.1. All measurements used
local transports inside one VM. FIPS mode was enabled and SELinux was
enforcing. The lab shell ran under `unconfined_t`. This run does not
qualify a confined mission domain or certify a cryptographic module.

Use this integration revision with its pinned bplib and
[Rust f2caf80](https://github.com/banderson777/bpsec-bplib-rust/commit/f2caf80f21a6404eb19619ca21af8f3c9b97ebd3).
Use the [build prerequisites](alma-cla-pairs.md#reproduction) with
Python, nftables, iproute, OpenSSL, cbor2 and private user, network,
IPC and mount namespaces. Start with a fresh private XFS directory
`T`, absolute integration path `C` and Rust path `RUST_REPO`. For native
relay bursts follow [the resource lab setup](alma-cla-resources.md#reproduction)
using HDTN 5fce01b7 and ION 235b8020, including the local byte meters,
ION CLA providers and BIBE. Use the lab-only split-port patch in
`scripts/build_relay_pairs.sh` for ION interoperability. It keeps data
and retries on the data port when the sender listens for reports on
a separate port. To test, include `--split-port` with the
[window regression](alma-session-windows.md#reproduction-and-scope).

```bash
set -euo pipefail
umask 077
cd "$C"
export T C RUST_REPO
export O="$T/measurements"
mkdir "$O"
dir="$T/ready"
mkdir -p "$dir/rust"
git archive HEAD scripts integration | tar xf - -C "$dir"
git -C bplib archive --prefix=bplib/ "$(git rev-parse HEAD:bplib)" | tar xf - -C "$dir"
git -C "$RUST_REPO" archive f2caf80 | tar xf - -C "$dir/rust"
bash "$dir/scripts/build_cla_pairs.sh"
export BIN="$T/ready/pair-build/cla_pair"
isolated=(unshare --user --map-root-user --fork)
stream=("${isolated[@]}" python3 demo/stream_cla.py "$BIN")
"${stream[@]}" "$O/alma-uncapped-streams.jsonl"
"${stream[@]}" "$O/alma-uncapped-long.jsonl" --seconds 30 --select \
    C-C-stcp-1-16384 Rust-Rust-stcp-1-16384 Rust-Rust-ltp-4-16384
"${stream[@]}" "$O/alma-uncapped-wide.jsonl" --wide --select \
    C-C-v4-1-4096 C-C-v4-1-16384 Rust-Rust-v4-1-4096 Rust-Rust-v4-1-16384 \
    Rust-Rust-tls-1-4096 Rust-Rust-tls-1-16384
"${stream[@]}" "$O/extended.jsonl" --seconds 30 --select \
    Rust-Rust-epp-1-16384 Rust-Rust-ltpepp-4-16384 \
    C-C-epp-1-16384 C-C-ltp-4-16384 C-C-ltpepp-4-16384
python3 demo/compare_relays.py --ion-root "$I" --ion-libs "$ION_BSL" --hdtn-root "$H" \
    --c-peer "$T/peers/build/mixed_cla_peer" --rust-peer "$T/peers/rpeer" \
    --port 20500 --out "$T/relays" --resources --uncapped --select \
    udp-HDTN-HDTN stcp-HDTN-HDTN tcp-HDTN-HDTN v4-HDTN-HDTN ltp-HDTN-HDTN \
    tls-HDTN-HDTN ipc-HDTN-HDTN encap-HDTN-HDTN ltpencap-HDTN-HDTN \
    udp-ION-ION stcp-ION-ION tcp-ION-ION epp-ION-ION spp-ION-ION file-ION-ION \
    dgr-ION-ION bibe-ION-ION
cp "$T/relays/results.jsonl" "$O/alma-uncapped-relays.jsonl"
"${isolated[@]}" --net bash -ec 'ip link set lo up; python3 demo/compare_cla.py "$O/protected.csv" --binary "$BIN"'
"${isolated[@]}" python3 demo/matched_duration.py "$BIN" "$O/timed" \
    --seconds 180 --stream-seconds 5 --lanes 0,1 2,3
python3 demo/report_matched.py "$O"
```

For one CLA only, select a supported case and pass a duration in seconds.
This example exercises C to Rust for five minutes.

```bash
"${isolated[@]}" python3 demo/stream_cla.py "$BIN" "$T/custom.jsonl" \
    --intervals --seconds 300 --select C-Rust-ltp-4-4096
python3 demo/report_matched.py --vm-cpus 4 "$T/custom.jsonl"
```

For the full timed matrix, both durations accept 1 to 3,600 seconds.
Choose a fresh output folder. Omit `--lanes` for sequential execution
using inherited affinity. With two lists, select disjoint sets of equal
size. Each pair has a private network namespace. Run
`python3 demo/report_matched.py --timed "$O/timed"` for just that suite.
For offline replay use `python3 demo/report_matched.py docs/alma-matched`,
`python3 demo/test_matched.py`, `python3 demo/test_stream_cla.py` and
`python3 demo/test_compare_cla.py`. No private keys, stores, private paths
or payloads are needed in the [published measurements](alma-matched).

New code, results and documentation are available under Apache-2.0.
Third-party components retain their own licenses.
