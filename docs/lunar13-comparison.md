# Three live lunar feeds with and without custody

**Both 180-second runs delivered all 10,800 frames with zero suit-to-rover and zero
Moonbase-to-orbiter repeats.** Three independent C suits, one Rust rover, one C Moonbase,
three C orbiters, four heterogeneous ground stations and one C Houston endpoint ran
concurrently on AlmaLinux 10.3. The same [13-node topology](lunar13.md), live-paced
simulated VP9 feeds, signed per-suit encryption, persistent queues and 45 modeled
handovers were used. [Measurements](lunar13-comparison.json) include the two full
passes, diagnostic trials, scheduling samples and a separate COSMOS browser pass.

**Operational choice.** Keep custody enabled for traffic requiring durable hop-by-hop
acceptance. Consider disabling it for replaceable live pictures when the CPU and storage
savings matter more than recovery from contact loss. The disabled run retains TCPCL
transport acknowledgments and persistent local forwarding queues. It does not provide
BP custody recovery. The clean comparison does not predict reliability on a lossy path.

| Three-minute measurement | Previous custody build | Tuned custody | Tuned without custody |
|---|---:|---:|---:|
| Aggregate node CPU, time weighted | 49.00% | 35.14% | 21.27% |
| Peak CPU sample | 137.34% | 108.01% | 71.84% |
| Peak node RSS, MiB | 332.45 | 335.93 | 321.77 |
| Application goodput, Mbps | 2.2773 | 2.2768 | 2.2777 |
| Delivery completion, s | 181.724 | 181.761 | 181.690 |
| First observed empty queues after completion, s | 183.094 | 183.332 | 181.699 |
| Suit-to-rover media repeats | 1 | 0 | 0 |
| Moonbase-to-orbiter repeats | 0 | 0 | 0 |

The [previous result](lunar13-custody.md) was measured earlier on this shared platform.
Tuned custody used **28.3% less measured CPU** than that observation. Removing custody
saved another **39.5%** relative to tuned custody. The application rate was fixed by
the cameras. A difference of 0.0009 Mbps provides no useful evidence of increased
capacity. These are single passes, not a saturation or statistical equivalence test.

## All seven deployment measurements

1. **CPU** — Aggregate min / mean / max across 13 processes was 0 / 35.13 / 108.01%
   with custody and 0 / 21.27 / 71.84% without, over 1,800 and 1,795 sampling intervals.
   100% represents one vCPU. Short samples use kernel ticks. The table above uses
   elapsed-time weighting. The rover averaged 6.26% versus 5.06%, Moonbase 3.96% versus
   1.48% and Houston 4.91% versus 4.55%. Per-process figures exclude the simulator,
   camera, media adapters, decoders, browser and COSMOS services.
2. **Adjacent latency** — Stage ranges below are link means from switch scheduling to
   arrival at the next queue, including propagation. JSON also includes modeled delays,
   TCPCL confirmation times and one-second BP rates. First positive orbital custody
   reports averaged 156.66 ms and peaked at 314.67 ms, within the one-second local
   budget. Orbiter Earth outducts kept their existing six-second retry. There were
   no BP custody timers in use for noncustodial bundles.
3. **Bandwidth** — Each pass sent 12,545 original records, including three setups and
   three EOFs. Each pass carried 51,729,561 unique bytes
   with identical SHA-256. Goodput divides those bytes by time to delivery. Across five
   forwarding stages BP traffic fell from 280,299,215 to 277,849,587 bytes, a saving
   of 2,449,628 bytes (0.87%). The 18,134 reverse BP transmissions accounted for
   1,217,776 bytes with custody. Without custody, the switch rejected any unexpected
   CTE or control record and recorded zero reverse BP transmissions.

| Stage | Latency ms, on | Latency ms, off | Efficiency on | Efficiency off |
|---|---:|---:|---:|---:|
| Suits → rover | 0.072–0.080 | 0.067–0.076 | 91.34% | 93.11% |
| Rover → Moonbase | 0.761 | 0.821 | 92.63% | 93.11% |
| Moonbase → orbiters | 1.307–1.342 | 1.205–1.221 | 92.61% | 93.11% |
| Orbiters → Earth | 1,258.058–1,261.833 | 1,258.059–1,261.837 | 92.28% | 93.11% |
| Earth → Houston | 8.345–95.577 | 8.281–95.563 | 92.52% | 93.01% |

Stage efficiency divides unique application bytes by all encoded BP bytes in both
directions on that stage. Native links use TCPCLv4. Through the HDTN UDP and µD3TN
MTCP ground bridges, Houston-leg efficiencies were 92.23% and 92.62% with custody
and 92.71% and 93.11% without. Madrid and Canberra measured 92.64% each with custody
and 93.14% and 93.13% without. External stations forwarded data only, with return
reports routed around their data processes. These are BP-level observations. They
exclude transport and lower-layer framing, acknowledgments and physical wire costs.

4. **Memory** — Aggregate RSS min / mean / max was 270.68 / 327.51 / 335.93 MiB with
   custody and 270.85 / 314.06 / 321.77 MiB without. The image cache trades memory for
   retry correctness. Peak RSS increased 3.48 MiB relative to the previous custody build.
   RSS may count shared pages multiple times.
5. **Bottlenecks** — The space leg still dominates first-picture latency. The scheduling
   and forwarding issues are detailed below. Peak modeled in-flight counts were 199
   and 111. Each suit session renewed once. The switch observed 34 Canberra closes
   in each run and two versus one rover closes. No transfer was left unconfirmed.
6. **Security and reliability** — FIPS flag 1, SELinux Enforcing and container_runtime_t
   for all nodes. These are lab processes under one account with a shared filesystem.
   Each pass verified distinct sessions and traffic keys, signed ML-DSA-65 and ML-KEM-768
   setup, endpoint BPSec checks, source records and frame counts. All 33 C and 45 Rust
   negative checks passed separately for both passes. All checked databases passed
   quick_check and drained, including the Rust handoff queues. The combined profile
   remains experimental. Peer-checked loopback CCS is not independently signed.
7. **Deployment** — SQLite files including sidecars occupied 77,957,944 bytes versus
   44,135,696 bytes, 43.4% less with custody disabled. Allocated pass directory sizes
   were 362,676,224 and 326,979,584 bytes, including binaries and retained camera data.
   Final one-minute host load averages were 2.83 and 1.18. CPU, RSS and queue timing can
   vary with the other projects using this machine. Plan extra room for renewal overlap.
   Storage size does not measure flash wear or power consumption.

| Simulated scene | Frames per run | RTP packets per run | First decoded picture, on | First decoded picture, off |
|---|---:|---:|---:|---:|
| Habitat | 3,600 | 16,461 | 1.610 s | 1.565 s |
| Sampling | 3,600 | 16,373 | 1.582 s | 1.559 s |
| Rover operations | 3,600 | 15,799 | 1.585 s | 1.591 s |

The installed COSMOS channel retains custody by default. A separate signed-in Firefox
test showed all three live panels. First draws were 1.780, 1.633 and 1.657 s after source
release, excluding startup and login. Switching to Astronaut 02 kept the others playing.
The service decoded all 726, 727 and 726 frames and drained by 39.330 s. The test
overlapped verification work. Browser render timing is approximate. The JSON field
"cosmos" refers to the optional housekeeping probe. "browser_pass" records this viewer test.

## Findings and changes

**CPU and scheduling.** All nine C applications had allocated workers for a full channel and contact
table. The lab wakes child tasks on each work notification even when a slot will never run traffic.
In the original configuration four unused groups alone (ADU RX and TX index 1 and CLA RX and TX
index 2) accumulated 69,443 scheduling events and about 655 ms of CPU in 17 seconds. In the tuned
sample they accumulated 6,180 events and about 38 ms. The static crew profile now initializes all
workers, parks unused slots with a 100 ms shutdown check, removes the extra 1 ms sleep after active
C work and uses a configurable 3 ms Rust worker pace. Contact polling, negotiated limits and custody
retransmission timers are unchanged. Only use this parking policy on fixed tables. Dynamic missions
must be able to activate reserved workers.

The [thread sampler](../demo/lunar/crew/threads.py) takes two Linux schedstat snapshots 17 s apart
and matches persistent cFE threads by process, name and TID. Aggregate CPU time fell from 6,695 to
5,710 ms and scheduling counts from 337,412 to 233,395 across 268 threads in each sample.
The counts include preemptions. Whole-node CPU over the two 20 s test passes was 35.39% and 29.31%.
Both used identical RTP bytes. The tuned short pass included accelerated rollover and overlapped
other diagnostics. The old binary already ran below the previous 49.00% full-pass observation.
The profile identifies avoidable work, but it cannot establish how much of the earlier increase
was due to VM load, additional reports or other shared-host activity. The two full passes were
run serially. Each is one observation on a shared four-vCPU platform.

**Suit retransmission.** The original switch could start a transfer as the Rust passive session
hit its 120 s absolute lifetime or 4,096-transfer ceiling. The previous full result contained
one unconfirmed local transfer and one repeat from suit 03. It had no per-peer close trace.
To exercise the race we set the original passive lifetime to 5,230 ms on a private copy and
traced unconfirmed transfers by peer. A transfer to the rover from peer 12 went unconfirmed
at 10.361 s. The receiver had committed the identity. Re-encrypting a retry produced different
wire bytes for that identity. The keyless Rust rover rejected the conflict, correctly refusing
to infer equivalent plaintext. The accelerated original build expired with 70 unconfirmed
transfers and 69 ID conflicts. This reproduces a failure mechanism without claiming a packet
capture of the historical incident.

The switch now renews the active suit-to-rover TCPCL session after an acknowledged transfer
at 95 s or 3,500 transfers, whichever comes first. It lets the last duplex custody replies
through before requesting SESS_TERM, validates the termination reply and keeps the next
bundle queued. It attributes incomplete transfers to the node and peer. The three rover
"connection aborted" log messages at renewal come from the Rust peer's normal SESS_TERM
return path. Check the matching renewal events and unconfirmed counters.

A C suit now keeps 128 process-local protected images for its single writer. For a matching
primary timestamp and sequence the immutable input digest must match. Only the current
validated Bundle Age block and CRC replace the older age on retransmission. The source
does not repeat encryption with a reused nonce. The rover keeps its original conflict
checks. The bounded cache uses about 2.1 MiB of address space per C process and touches
the buffered data only on custodial suits. It is an optimization for recent retries.
Replacement or process restart loses cached images. The persistent custody database
remains authoritative. Recovery after eviction or a power cycle was not qualified here.

**Forced loss.** With an eight-second renewal interval and a single deliberately discarded
suit 03 custody reply after rover commit, exactly one retry crossed that link. The rover
sent only 1,404 original bundles onward, both renewals on each suit completed, all three
cameras decoded 400 frames each and all stores drained. This checks that genuine retry
behavior remains available. It does not suppress or deduct repeats from the counters.

**No-custody forwarding.** The first transport-only trial exposed a separate four-record/s
bottleneck. Rust selected the application delivery path, which polled one queued frame per
250 ms. It also closed the egress session after each noncustodial send. Keeping a session
open alone did not resolve the backlog. The new profile checks the same signed setup and
combined encrypted media, peer, source, destination, age and lifetime, and commits the
receipt digest and durable handoff together before acknowledging TCPCL. Replays do not
create new queue entries. The handoff worker is notified immediately, and the rolling
egress session accepts compatible noncustodial frames. An initial deferred SQLite
transaction could encounter a write conflict after reading the receipt. Taking an
immediate transaction before that read resolved the observed lock failures.

These are [lab-only changes](../demo/lunar/crew/independent.patch) to disposable exports.
The original C and Rust implementation branches remain unchanged. The crew comparison
uses the same binaries for both runs. The change in BP custody also changes its associated
storage and scheduling work, so the difference measures the whole custody path.

## Reproduction

Follow the [13-node build and runtime instructions](lunar13.md) with the current crew patch.
The integration base before this work was 560576e. The production C submodules are pinned
by the integration checkout, and the Rust source export is aa7f850. Start with a private
workspace on the AlmaLinux guest, with the same camera fixtures, HDTN, µD3TN and the
single-camera dependencies. After building and staging the kit, run from the integration root.

```bash
set -eu
umask 077
export KIT="$T/kit"
run_crew() {
    mkdir "$T/$1"
    LUNAR_CUSTODY="$2" CREW_SECONDS="$3" LUNAR_ROVER_RENEW_S="$4" LUNAR_DROP_SUIT_CCS="$5" \
        bash "$KIT/crew/pass.sh" "$T/$1" >"$T/$1.log" 2>&1
}
run_crew loss 1 20 8 1
run_crew with_ct 1 180 95 0
run_crew no_ct 0 180 95 0
for mode in with_ct no_ct; do
    cat "$T/$mode/pass/"{metrics,crew}.json
done
PYTHONPATH=demo:scripts python3 -B demo/lunar/test_rollover.py
python3 -B demo/lunar/crew/test_results.py
cp demo/lunar/crew/check_handoff.rs "$T/rust/examples/"
(cd "$T/rust" && CARGO_TARGET_DIR="$T/mission/target" cargo build --locked --release \
    --no-default-features --features software,pq,tcpcl --example check_handoff)
mkdir "$T/empty"
(cd "$T/empty" && "$T/mission/target/release/examples/check_handoff")
```

For the thread profile, launch the sampler from a second shell just before a fresh pass,
using the private run directory as its argument. It waits for release and writes an adjacent
JSON file with milliseconds and scheduling counts by cFE thread group. Run the standard
media and lunar tests with the staged adapter executables available, and the key checks
from the original build guide against both runtime directories. The offline evidence tests
read the committed aggregates. The original and corrected short trials are diagnostic
builds from the investigation. They are separate from the final matched runs.

LUNAR_CUSTODY defaults to 1. Setting it to 0 is valid only for the independent crew lab.
LUNAR_ROVER_RENEW_S accepts 1–105. LUNAR_RUST_PACE_MS defaults to 3. Keep the fault
switches off for measurement. For the installed unit leave custody enabled. The local
[Live Video tool](http://127.0.0.1:2900/tools/staticlivevideo/index.html) now has a
**Start simulation** button. See the [operator guide](lunar-wall.md). Workspaces contain keys and clear imagery. Retain only reviewed
aggregates. New code and documentation are available under [Apache 2.0](../LICENSE).
External footage, software and dependencies retain their own terms.
