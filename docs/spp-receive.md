# C SPP burst reception on the five-node flight route

28 December 2026 UTC · [Raw measurements](spp-receive.json) ·
[Baseline and mission setup](spp-flight.md) · [Analysis script](../demo/report_spp_receive.py)

**All nine qualification transfers completed with zero observed drops on
all four links in both directions.** For a 512 KiB file with source batch
32 and window 1024, mean file goodput increased from the prior three-run
1.624 to **4.291 Mbps** (2.64×). Network efficiency rose from 79.03% to
93.39%. Doubling the file to 1 MiB yielded **4.473 Mbps**. These short
runs characterize burst handling on one shared VM. They do not establish
a sustained link rate or guarantee delivery under unlimited overload.

## Why the first hop lost packets

The old C relay handed off up to four packets per scheduled turn. While
BP processing and durable admission ran, arrivals accumulated in the
connected UDP socket. The old-code control sent 221 first-hop packets for
129 records. Exactly 92 sends lacked a matching receive and the receiving
socket's kernel drop counter increased by 92. Custody retries recovered
the file at the cost of extra traffic and a one-second timer wait.

The following diagnostic runs used batch 32 and window 1024 except for
`lean` (4/32). The socket column is the Linux receive allowance in bytes.
These are individual observations separate from the nine repeated trials.

| JSON key | KiB | Handoffs | Slots | Socket | Hop 1 drops | File Mbps |
|---|---:|---:|---:|---:|---:|---:|
| control, old code | 512 | 4 | 0 | 212992 | 92 | 1.645 |
| budget, old code | 512 | 32 | 0 | 212992 | 1 | 2.163 |
| direct | 512 | 8 | 0 | 425984 | 16 | 2.135 |
| pilot | 512 | 8 | 64 | 425984 | 0 | 4.418 |
| larger | 1024 | 8 | 64 | 425984 | 8 | 2.907 |
| deep / deep2 | 1024 | 8 | 128 on contact 0 | 425984 | 0 / 0 | 4.417 / 4.466 |
| lean | 512 | 4 | 0 | 212992 | 0 | 3.200 |

With 32 handoffs the ION-to-Rust socket also dropped two packets. Simply
increasing the BP budget pushed congestion downstream. With eight handoffs,
the larger socket alone still overflowed. The software queue absorbed the
excess while limiting the work passed to BP. The 64-slot development default
still lost eight packets at 1 MiB, which motivated 128 slots. Early diagnostic
JSON records only selected environment overrides. The table includes the
build defaults and contact override used for those probes. The nine final
trials and lean run log effective settings for every C contact.

## Receiver limits

Set decimal environment variables before contact startup. Append a contact
index such as `_0` to override that setting for one contact on the node.

| Variable | Default | Range and meaning |
|---|---:|---|
| `BPNODE_SPP_RX_BUDGET` | 8 | 1–32 BP handoffs per scheduled turn, subject to ingress bit credits |
| `BPNODE_SPP_RX_SLOTS` | 128 | 0–256 queue slots per open SPP contact, zero disables read-ahead |
| `BPNODE_SPP_RCVBUF` | 212992 | 0–16777216 bytes requested via SO_RCVBUF, zero keeps the OS default |

The generic `BPNODE_EPP_RX_BUDGET` supplies a fallback if explicitly set.
Explicit `BPNODE_WORKER_SLEEP_MS` keeps paced operation at one packet per
wake with no read-ahead. Invalid SPP limits or allocation failure fail
contact startup. Linux can cap and double a socket request. This VM reported
425984 bytes for the default request with no host tuning.

Each ready turn reads at most 32 packets ahead, limited by free slots.
The worker immediately recognizes a nonempty queue on the next turn.
A full queue leaves excess packets in the kernel. The FIFO preserves
ordering, including errors, and never overwrites unread records. The SPP
decoder still validates framing, APID, packet type and length. Queuing a
packet grants no custody or security approval. Closing the contact releases
its buffer. There is no additional thread or change to Rust, ION or timers.

## Seven deployment measurements

The route is **1 C source → 2 C relay → 3 ION → 4 Rust relay → 5 C MOC**
(ipn nodes 10 through 50 in steps of ten). Hop numbers identify the sending
slot in the forward direction. All links carry SPP over connected loopback
UDP with an ION FIFO adapter. The endpoints use AES-256-GCM, and the four
BPNode custodians use persistent storage and one-second retransmission
timers. ION forwards signed responses between slots 4 and 2.

Each cell gives **minimum / arithmetic mean / maximum across three runs**.
File goodput covers source release through destination completion. Drain
is the additional time to empty custody stores. CPU is process-group CPU
time through drain, with 100% equal to one vCPU. The observer and COSMOS
services are outside these totals. RSS peaks are sampled, and SQLite sizes
are the measured file footprint. ION uses SDR. The JSON also records
interval statistics, thread counts, observer CPU and guest load.

Adjacent latency is the per-run mean time from UDP submission to receive
on one monotonic clock, including scheduling. The JSON has individual
packet extrema. For C, receive now precedes FIFO residence, so lower
first-hop latency (67.80 ms in the control to 12.84 ms at 512 KiB, 32/1024)
includes moving some wait into the relay. SPP Mbps measures forward packet
bytes over each link's active span. Efficiency divides file bytes by all
forward and reverse SPP bytes, including rejected reports. Network efficiency
uses four copies of the file divided by total SPP bytes across four hops.
IP, UDP, FIFO and physical framing are excluded.

| File, batch/window | Goodput Mbps | Network efficiency % | Drain ms | Node CPU seconds |
|---|---:|---:|---:|---:|
| 512 KiB, 4/32 | 3.232 / 3.400 / 3.630 | 93.383 / 93.384 / 93.384 | 275.4 / 276.9 / 279.2 | 0.430 / 0.477 / 0.510 |
| 512 KiB, 32/1024 | 4.084 / 4.291 / 4.623 | 93.385 / 93.390 / 93.396 | 7.3 / 117.2 / 179.1 | 0.440 / 0.460 / 0.470 |
| 1 MiB, 32/1024 | 4.313 / 4.473 / 4.585 | 93.394 / 93.394 / 93.395 | 132.2 / 179.8 / 252.3 | 0.880 / 0.893 / 0.910 |

### 512 KiB, 4/32

| Hop | Forward ms | Reverse ms | SPP efficiency % | SPP Mbps |
|---|---:|---:|---:|---:|
| 1 | 10.091 / 11.771 / 14.314 | 0.036 / 4.358 / 9.975 | 95.158 / 95.158 / 95.159 | 3.562 / 3.716 / 3.918 |
| 2 | 0.043 / 0.045 / 0.049 | 14.209 / 14.695 / 15.268 | 91.160 / 91.161 / 91.163 | 3.578 / 3.736 / 3.922 |
| 3 | 0.493 / 0.634 / 0.726 | 0.042 / 0.043 / 0.044 | 91.937 / 91.939 / 91.940 | 3.581 / 3.740 / 3.928 |
| 4 | 6.412 / 6.719 / 7.166 | 0.036 / 0.078 / 0.151 | 95.428 / 95.431 / 95.432 | 3.545 / 3.721 / 3.901 |

| Node | CPU % | Idle RSS MiB | Peak RSS MiB | SQLite MiB |
|---|---:|---:|---:|---:|
| 1 | 6.36 / 6.62 / 6.98 | 24.46 / 24.60 / 24.73 | 29.48 / 29.63 / 29.78 | 1.26 / 1.26 / 1.26 |
| 2 | 6.36 / 7.30 / 8.38 | 24.73 / 24.82 / 24.86 | 30.67 / 30.78 / 30.89 | 1.11 / 1.11 / 1.12 |
| 3 | 3.18 / 5.54 / 7.16 | 47.80 / 48.04 / 48.41 | 48.04 / 48.21 / 48.53 | SDR |
| 4 | 5.72 / 6.41 / 6.98 | 11.05 / 11.18 / 11.24 | 16.01 / 16.05 / 16.11 | 8.30 / 8.32 / 8.35 |
| 5 | 5.59 / 5.72 / 5.86 | 24.41 / 24.53 / 24.66 | 29.70 / 29.74 / 29.82 | 0.06 / 0.06 / 0.06 |

### 512 KiB, 32/1024

| Hop | Forward ms | Reverse ms | SPP efficiency % | SPP Mbps |
|---|---:|---:|---:|---:|
| 1 | 12.522 / 12.838 / 13.066 | 5.230 / 9.790 / 13.046 | 95.219 / 95.219 / 95.219 | 14.563 / 14.891 / 15.511 |
| 2 | 0.042 / 0.045 / 0.049 | 12.198 / 12.486 / 12.784 | 91.135 / 91.139 / 91.141 | 9.137 / 9.616 / 10.078 |
| 3 | 2.625 / 3.520 / 4.614 | 0.043 / 0.047 / 0.053 | 91.912 / 91.916 / 91.918 | 9.144 / 9.596 / 10.005 |
| 4 | 6.106 / 6.476 / 6.751 | 0.033 / 0.073 / 0.139 | 95.434 / 95.444 / 95.463 | 4.592 / 4.827 / 5.253 |

| Node | CPU % | Idle RSS MiB | Peak RSS MiB | SQLite MiB |
|---|---:|---:|---:|---:|
| 1 | 8.53 / 9.53 / 10.93 | 24.47 / 24.51 / 24.57 | 30.07 / 30.14 / 30.23 | 1.61 / 1.62 / 1.63 |
| 2 | 8.53 / 9.16 / 9.84 | 24.67 / 24.77 / 24.87 | 31.01 / 31.10 / 31.16 | 1.36 / 1.37 / 1.37 |
| 3 | 5.80 / 7.69 / 8.75 | 47.60 / 47.89 / 48.19 | 47.86 / 48.15 / 48.57 | SDR |
| 4 | 7.68 / 8.97 / 10.93 | 11.16 / 11.21 / 11.25 | 16.09 / 16.11 / 16.13 | 8.55 / 8.58 / 8.61 |
| 5 | 6.63 / 7.04 / 7.65 | 24.37 / 24.55 / 24.85 | 29.31 / 29.51 / 29.72 | 0.06 / 0.06 / 0.06 |

### 1 MiB, 32/1024

| Hop | Forward ms | Reverse ms | SPP efficiency % | SPP Mbps |
|---|---:|---:|---:|---:|
| 1 | 12.193 / 12.628 / 13.163 | 1.414 / 7.320 / 11.233 | 95.217 / 95.218 / 95.219 | 14.605 / 15.886 / 17.426 |
| 2 | 0.044 / 0.046 / 0.048 | 12.440 / 14.785 / 18.385 | 91.137 / 91.137 / 91.138 | 9.920 / 10.159 / 10.313 |
| 3 | 1.716 / 2.004 / 2.423 | 0.044 / 0.047 / 0.049 | 91.923 / 91.924 / 91.924 | 9.930 / 10.171 / 10.324 |
| 4 | 6.136 / 6.554 / 6.799 | 0.188 / 0.352 / 0.549 | 95.458 / 95.459 / 95.459 | 4.705 / 4.834 / 4.950 |

| Node | CPU % | Idle RSS MiB | Peak RSS MiB | SQLite MiB |
|---|---:|---:|---:|---:|
| 1 | 8.65 / 9.26 / 9.57 | 24.50 / 24.63 / 24.73 | 30.89 / 31.07 / 31.24 | 2.20 / 2.24 / 2.25 |
| 2 | 8.19 / 9.11 / 9.57 | 24.80 / 24.83 / 24.84 | 31.38 / 31.76 / 32.46 | 1.58 / 1.61 / 1.67 |
| 3 | 6.83 / 7.81 / 8.56 | 47.97 / 48.12 / 48.41 | 47.99 / 48.30 / 48.82 | SDR |
| 4 | 8.65 / 9.26 / 9.57 | 11.08 / 11.16 / 11.28 | 15.95 / 16.20 / 16.37 | 9.40 / 9.45 / 9.49 |
| 5 | 7.74 / 8.12 / 8.56 | 24.38 / 24.44 / 24.53 | 29.88 / 29.96 / 30.08 | 0.06 / 0.06 / 0.06 |

### Remaining bottlenecks and platform sizing

At 1 MiB the source submitted 15.89 Mbps during its burst but the final
hop averaged 4.83 Mbps. The route still depends on downstream forwarding,
durable processing and endpoint publication. The traces cannot assign
the remaining time to individual database or cryptographic calls. Final
custody drain added an average 180 ms beyond file delivery. The one-minute
guest load average ranged from 0.17 to 0.69 during the nine trials.
Other projects share the host, so compare repeated profiles.

Allow 17,004 bytes per slot on this x86-64 build, or 2,176,512 bytes
per default contact, plus socket memory and allocator overhead. Slot 2
has two contacts. Reserved memory can exceed resident pages. For small
flight computers, start with the lean settings and limit the sender's
window. For a larger relay, size each contact for the measured arrival
burst and multiply by simultaneous contacts. Validate again with the
target storage, CPU, link delay and loss. Even the maximum queue will
fill if arrivals consistently exceed service capacity.

### Security and acceptance

On AlmaLinux 10.3 (four vCPUs, FIPS enabled, SELinux enforcing), all nine
files matched SHA-256. Each 4,096-byte chunk and EOF traversed all four
hops exactly once in the forward traces, totaling 6,180 transmissions.
The C relay verified 1,545 signed transit custody responses and rejected
303 unsigned ION reports. All custody stores drained. Authenticated
OpenC3 COSMOS housekeeping was fresh around each transfer and the runner
restored the normal MOC. These checks cover the live mission and guest
settings. They do not establish a dedicated SELinux domain or certify a
cryptographic module.

All 53 AlmaLinux integration CTests passed, including SPP framing, FIFO
wraparound, full queue, wrong APID, pending teardown, per-contact settings,
invalid values and ingress bit credits. The standalone SPP API test also
passed under AddressSanitizer and UndefinedBehaviorSanitizer on Ubuntu.

## Reproduce

Follow the [flight build and environment instructions](spp-flight.md#reproduction)
through the Rust module build, using this revision and pinned submodules.
Use a dedicated idle MOC lab and fresh output directories. The runner
temporarily replaces the live monitor. Start with no inherited worker,
budget or buffer overrides. Run the following in place of the old trial loops.

```bash
set -e
export SPP_REQUIRE_CLEAN=1
for n in 1 2 3
do
  bash demo/moc/run_spp.sh "$B/batch$n" 524288 32 1024
  bash demo/moc/run_spp.sh "$B/small$n" 524288 4 32
  bash demo/moc/run_spp.sh "$B/double$n" 1048576 32 1024
done
python3 demo/report_spp_receive.py "$B"
BPNODE_SPP_RX_SLOTS=0 BPNODE_SPP_RX_BUDGET=4 BPNODE_SPP_RCVBUF=0 \
  bash demo/moc/run_spp.sh "$B/lean" 524288 4 32
python3 demo/report_spp_receive.py docs/spp-receive.json
```

Strict mode fails on unmatched trace sends, socket drop deltas, pending
UDP bytes or missing C settings. The driver checks connected address pairs
and socket inode continuity in the operator network namespace. The report
also checks the forward count, custody accounting, workload, limits and
rates. Keep keys and work directories private. Publish only reviewed
metrics. Code, report and measurements are under [Apache 2.0](../LICENSE).
Third-party implementations retain their own notices.
