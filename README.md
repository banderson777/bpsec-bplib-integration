# BPSec and BPLib integration in C

> [!WARNING]
> **Disclaimer for the original work in this project**
>
> Note that this project has been wholly created by AI. AI can make mistakes, come to incorrect conclusions, have hallucinations, be poisoned with bad data, etc., and its results need human validation and verification. This platform is an experiment, and available for entertainment purposes only, and in no way claims to be accurate in its findings, uses, tests, evaluations, or in any other respect. Additionally, it may not be secure, and so should not be used to hold proprietary data. It may, perhaps, serve as a somewhat useful way to explore ideas, can be freely forked to create more useful platforms, etc. under the Apache 2.0 license.

**License and attribution.** The project's original contributions are licensed
under the [Apache License, Version 2.0](LICENSE) (`Apache-2.0`). You may use,
modify and redistribute them under its terms. When redistributing, include a
copy of the license, mark changed files and retain applicable copyright and
attribution notices. See [NOTICE](NOTICE) for credits. The software is provided
"AS IS", without warranties, subject to the license and applicable law.

The AI disclaimer applies to this project's original work. NASA and other
third-party components retain their own authorship, licenses and notices.
See [source provenance and licenses](THIRD_PARTY.md) for details.

## Start with your task

| Goal | Guide |
|---|---|
| Choose an application, install prerequisites, build and run | [Node setup](docs/node-roles.md) |
| Configure source, space relay, ground relay, cloud or destination | [Rust roles](https://github.com/banderson777/bpsec-bplib-rust/blob/main/docs/node-roles.md) · [C roles](docs/node-roles.md) |
| Check a protocol requirement or look up a test | [RFC and CCSDS matrix](docs/rvtm/matrix.md) · [Cases and results](docs/rvtm/README.md) |
| Check variant processing and policy MC/DC | [BSL tests and coverage](docs/assurance/flight-mcdc-98/README.md) · [Rust secure EPP, custody and forwarding](https://github.com/banderson777/bpsec-bplib-rust/tree/main/docs/assurance/native-98) |
| Review flight path MC/DC and remaining work | [BSL results and reproduction](docs/assurance/flight-mcdc-97/README.md) · [Rust configuration and restart tests](https://github.com/banderson777/bpsec-bplib-rust/tree/main/docs/assurance/native-97) |
| Check security policy and cryptographic processing | [BSL tests, coverage and timing](docs/assurance/flight-mcdc-96/README.md) · [Rust receive, custody and forwarding](https://github.com/banderson777/bpsec-bplib-rust/tree/main/docs/assurance/native-96) |
| Compare BSL, storage and custody by configuration | [AlmaLinux results and WSL parity](docs/assurance/flight-mcdc-95/README.md) · [Rust flight interfaces](https://github.com/banderson777/bpsec-bplib-rust/tree/main/docs/assurance/native-95) |
| Inspect condition coverage by native configuration | [C flight and five-node MC/DC](docs/assurance/flight-mcdc-c/README.md) · [Build and test driver](scripts/mcdc/campaign.sh) |
| Review qualification and remaining work | [Class A–D verification and validation](https://github.com/banderson777/bpsec-bplib-rust/blob/main/docs/assurance/README.md) · [Rust MC/DC](https://github.com/banderson777/bpsec-bplib-rust/blob/main/docs/npr7150/README.md) |
| Review code and test documentation | [Comment audit](https://github.com/banderson777/bpsec-bplib-rust/blob/main/docs/assurance/comments.md) |

[C and Rust regression with HDTN and ION](docs/alma-four-peer-regression.md) covers 114 direct cases, protected delivery, custody restart, SPP and mutual TLS.

This project runs a delay-tolerant network (DTN) on a Linux workstation.
NASA BPLib handles bundles, the Bundle Security Library (BSL) protects
payloads, and BPNode runs inside NASA's core Flight System (cFS).
Use the five-node lab to see how data moves from a source through three
relays to a destination when links come and go.

## Choose a lab

**[User guide and setup checklist](docs/user-guide.md)** · [Configure a mission](docs/lunar-scenarios.md) · [Read the Firefox measurements](docs/lunar-firefox.md)

- **First transfer on a new machine** — follow the five-node quick start below.
- **Installed AlmaLinux lab** — open [COSMOS](http://127.0.0.1:2900/) inside the VM, select **Live Video → Agency video → Configure & launch**, then [run the 18-node mission](docs/user-guide.md#run-the-18-node-mission).
- **Without COSMOS** — use the [scenario console](http://127.0.0.1:46882/) and [agency viewer](http://127.0.0.1:46882/video) on the staged guest.

## What the C version supports

- **Protected transfers.** The source protects the payload and the destination
  checks it. The three relays forward bundles without endpoint keys.
- **Store and forward.** Each node runs in its own cFS process. The lab tracks
  custody so you can check when nodes release stored data after handoff.
- **Recovery tests.** Separate scenarios exercise interrupted TCP links, relay
  and endpoint restarts, storage failures and rejection of invalid security data.
- **Video demonstrations.** The standalone Python simulations use their own
  authenticated records and shared keys. Use the native lab to exercise BSL.
- **Transport options.** Use TCP or enable the optional LTP and EPP builds.

## Quick start — run a five-node transfer

Use an Ubuntu 24.04 x86-64 terminal, including Ubuntu under WSL2. Keep the
checkout in the Linux filesystem in a path without spaces. The first build
needs internet access. Run these commands in one terminal.

```bash
sudo apt-get update
sudo apt-get install -y git build-essential cmake ninja-build pkg-config rsync \
  libssl-dev libjansson-dev libsqlite3-dev python3 python3-venv unzip
mkdir -p ~/src
cd ~/src
git clone --recurse-submodules https://github.com/banderson777/bpsec-bplib-integration.git
cd bpsec-bplib-integration
bash scripts/bootstrap.sh --native-test
```

Already cloned? From the repository root, run
`git submodule update --init --recursive` and then the final command above.

The script builds the C components, creates a Python environment, runs the
integration tests and starts all five processes. The baseline checks that the
received files match the originals and that outstanding custody drains to zero.
Look for **Build complete** and **Python environment** at the end. Inspect the
latest `build/runs/baseline.*` directory for run artifacts.

For Windows setup, release ZIPs and troubleshooting, see the
[beginner quick start](docs/quickstart.md). To control each node yourself,
follow the separate-terminal instructions below.

## Further reading

[Unibo-BP to C TCPCLv4 timing fix and full rerun](docs/alma-tcpcl-latency.md)

[TCPCL fixes, 114-case AlmaLinux matrix and per-route metrics](docs/alma-tcpcl-progress.md)

[LTP client services, SPP sequence counts and conformance limits](docs/packet-profile.md) · [AlmaLinux qualification and test results](docs/alma-packet-qualification.md)

[Mixed C and Rust protected LTP tests](docs/ltp-interop.md) · [Lunar LTP timers, segmentation and outage tests](docs/ltp-lunar.md)

[EPP for BP or LTP](docs/epp.md) and [LTP/UDP](docs/ltp.md) are disabled by default.

[Start the COSMOS 4K30 simulation, watch three cameras and track bundles](docs/lunar-wall.md) · [Native TCPCL, BPSec and durable lunar reporting](docs/lunar-secure.md) · [Compare 1–6 relays and direct Earth links](docs/lunar-multipath.md) · [Continuous orbital visibility and playback](docs/lunar-visibility.md) · [Single-relay recovery](docs/lunar-recovery.md) · [Configure and launch lunar missions](docs/lunar-scenarios.md) · [Watch three MOCs and compare selectable bands and CLAs](docs/lunar-flight.md) · [Play three feeds with 5 Mbps receivers](docs/lunar-playback.md)

[Three simultaneous 4K30 feeds across 13 lunar nodes with and without custody](docs/lunar13-triple.md)

[Three-camera playback at 20 and 30 fps on AlmaLinux](docs/lunar13-fps.md)

[Diagnosing lunar playback interruptions and protecting the preview buffer](docs/lunar13-stalls.md)

[Adaptive 4K lunar video and timestamp-based playback](docs/lunar13-adaptive.md) · [Fixed-rate comparison](docs/lunar13-uhd.md)

[Three-camera lunar performance with and without custody](docs/lunar13-comparison.md)

[Moonbase custody timing and 13-node rerun](docs/lunar13-custody.md)

[13-node lunar pass with independent C suit credentials and custody](docs/lunar13.md)

[Live Video with three simultaneous lunar helmet cameras](docs/live-video.md)

[Live RTP video through 11 nodes and the COSMOS player](docs/lunar-live.md)

[11-node lunar video, orbital handovers and the COSMOS player](docs/lunar11.md)

[Five-node SPP flight mission, ION and live COSMOS results](docs/spp-flight.md)
[SPP receive buffering, burst results and resource limits](docs/spp-receive.md)
See the [standalone SPP and ION tests](docs/spp.md) and [live COSMOS mission operations setup](docs/cosmos-moc.md).
See the [protected C and Rust EPP test guide](docs/epp-interop.md) for mixed five-node deployments.
See [LunaNet v5 service coverage and remaining tests](docs/lunanet-v5.md).
The guide covers the C and Rust builds, supported wire profile and live tests.

See the [custody and security profile matrix](docs/standards-profiles.md) for strict defaults, legacy peer configuration, test vectors and verified results.

See the [signed post-quantum transfer qualification](docs/alma10-pq.md) for the five-node C and Rust results, reproduction steps and limits.

The [custody timing tests](docs/custody-send-timing.md) compare active
contact rollover and failed sends with an acknowledged transfer that loses
its custody response.

The [C and Rust custody guide](docs/rust-custody.md) explains the two accepted
CCS encodings, recovery of a lost acceptance and the mixed five-node replay.

For live BPv7/UDP tests with JPL ION, C, Rust and NASA HDTN, see the
[ION build and 69-case interoperability results](docs/ion-interop.md).
See the [HDTN and ION security review](docs/hdtn-ion-security.md) for deployment requirements.
The [C and Rust security review](docs/c-rust-assurance.md) maps implementation controls to CWE categories and records the AlmaLinux checks.

The [mixed 20-node regression](docs/mixed20.md) connects C, Rust, HDTN and
ION over STCP, UDP, TCPCLv3, TCPCLv4 with and without mutual TLS, direct
EPP, LTP over UDP and LTP over EPP.

For direct TCPCLv4 custody with HDTN at node 3 and C or Rust neighbors,
use the [extended HDTN build and tests](docs/hdtn-native.md). This includes
standalone BIB and BCB security source and acceptor tests. See the
[December 15 candidate and tag placement guide](docs/standards-profiles.md)
before enabling appended authentication tags.

The [archived HDTN interoperability runbook](docs/hdtn-ground.md) covers endpoint policy
compatibility and the five-node regression for protected custody bundles with six
extension blocks. It includes the build commands and custody-drain criteria.

For a component-by-component summary and complete diffs, see [Changes to NASA code](THIRD_PARTY.md#changes-to-nasa-code).

See the [December 14 review and regression results](docs/review-2026-12-14.md) for event logging and endpoint formatting fixes, Ubuntu 26.04 test setup, component coverage, verification results and remaining limitations.

## Download and run

The [publication guide](docs/publishing.md) explains how all component changes are
saved to GitHub and how complete-source release archives include their dependencies.

### Verify a fresh clone and the OSAL startup fix

Use an x86-64 Ubuntu 24.04 terminal (native Linux or WSL2). Keep the
checkout in the Linux filesystem at a path without spaces. Start in a
directory where the clone destination does not already exist.

```bash
sudo apt-get update
sudo apt-get install -y git build-essential cmake ninja-build pkg-config rsync \
  libssl-dev libjansson-dev libsqlite3-dev python3 python3-venv unzip ruby valgrind gcovr
mkdir -p ~/src
cd ~/src
git clone --recurse-submodules https://github.com/banderson777/bpsec-bplib-integration.git bpsec-clean
cd bpsec-clean
```

To reproduce the verified source revision, run the following in the clone.
For ongoing development on a newer main, use its recorded submodule pins.

```bash
set -e
git checkout --detach 352175343b802fefa8aec829feb8996fdaa2671b
git submodule update --init --recursive
test "$(git -C cfs-bundle/osal rev-parse HEAD)" = 4558fd324200e3494e8afb032345859e220f1a44
bash scripts/bootstrap.sh --check
BPSEC_BSL_TESTS=ON bash scripts/bootstrap.sh --native-test
```

Then exercise the OSAL task-publication regression and repeated native
BPNode startup from the same checkout:

```bash
cmake -S cfs-bundle/osal -B build/osal-tests -G Ninja \
  -DENABLE_UNIT_TESTS=ON -DOSAL_SYSTEM_BSPTYPE=generic-linux \
  -DOSAL_CONFIG_DEBUG_PERMISSIVE_MODE=TRUE
cmake --build build/osal-tests --target coverage-shared-task-testrunner -j4
ctest --test-dir build/osal-tests -R '^coverage-shared-task$' --no-tests=error --output-on-failure
python3 demo/test_child_startup.py --build-dir build/native \
  --run-dir build/child-startup --rounds 20
```

Twenty rounds launch five native nodes each. All 100 startups must initialize
all 12 BPNode child tasks. Use a new run directory if repeating the startup
test. To return to development afterward, run `git switch main` followed
by `git submodule update --init --recursive`.

### December 10 upstream merge and acceptance results

Integration revision `35217534` promotes the following tested dependency pins.
The cFS merge takes NASA's component revisions for the other updated submodules
and pins the forked cFE and OSAL merges so the native BPNode build retains
its local changes.

| Dependency | Integration branch | NASA dev revision merged | Public fork revision |
| --- | --- | --- | --- |
| OSAL | `native-task-publication` | `0649c747` | [4558fd32](https://github.com/banderson777/osal/commit/4558fd32) |
| cFE | `native-upstream-sync` | `a80ef819` | [724fc6aa](https://github.com/banderson777/cFE/commit/724fc6aa) |
| cFS | `native-upstream-sync` | `91e7833` | [64df8fe6](https://github.com/banderson777/cFS/commit/64df8fe6) |

The OSAL pin includes the earlier task-ID publication fix, `0f99fdf4`.
A fresh recursive clone passed all 16 BSL and 44 C integration targets.
Before promotion, Ubuntu CI passed the OSAL shared-task regression and
registered all 12 workers in each of 100 native BPNode startups. Ten of
the 20 rounds deliberately delayed task-ID publication. The ten-node run
delivered 3,836 of 3,840 bundles during the 120-second offer window and
all 3,840 after drain, with zero outstanding custody on all ten nodes.
[Pre-promotion build and test evidence](https://github.com/banderson777/bpsec-bplib-integration/actions/runs/48568381975).

## Run the ten-node custody acceptance test

Four lunar sources send 3,840 data bundles to four Mission Operations Centers. The Linux
CI job verifies all payload hashes, matches positive custody signals to committed releases,
and requires zero outstanding custody in every node's SQLite store after shutdown.
The [lunar runbook](docs/lunar-four-source.md#require-complete-delivery-and-durable-custody-drain)
includes build and run commands, workload settings, and the audit outputs.

## Run the five-node mode in separate terminal sessions

The optional five-node lab is run as five independent native Linux processes, one
for each node. Use a dedicated terminal for each node and keep them all in the same
WSL2 Linux environment. Keep the checkout in WSL's Linux filesystem (for example,
`$HOME/src/bpsec-bplib-integration`); CMake's many-file mission build can be very
slow from a Windows-mounted OneDrive path such as `/mnt/c/Users/...`.

```bash
set -e

# Set this to the folder where you cloned the project. Use the same path in every terminal.
export BPSEC_WORKSPACE="$HOME/src/bpsec-bplib-integration"
export BPSEC_BUILD="$BPSEC_WORKSPACE/build/native"
export BPSEC_RUN="$BPSEC_WORKSPACE/build/runs/five-node-demo-1"
export BPSEC_SEGMENTS="$HOME/bpsec-video-segments"
cd "$BPSEC_WORKSPACE"
```

Build the mission once and wait for the command to finish successfully before
continuing. Do not interrupt CMake; configuration and compilation can take a while.
If repeating a lab, change the `five-node-demo-1` suffix in `BPSEC_RUN` to an unused
name and use that same path in every terminal.

```bash
set -e
python3 demo/five_node.py build --build-dir "$BPSEC_BUILD"
```

Prepare the video segments and run directory only after the build succeeds. The
`prepare` command creates `BPSEC_RUN`, so do not create that directory yourself.

```bash
set -e
mkdir -p "$BPSEC_SEGMENTS"
ffmpeg -hide_banner -y -f lavfi -i testsrc2=size=320x240:rate=10 \
  -t 12 -an -c:v mpeg2video -g 10 -f segment -segment_time 2 \
  "$BPSEC_SEGMENTS/segment-%06d.ts"
python3 demo/five_node.py prepare \
  --build-dir "$BPSEC_BUILD" \
  --run-dir "$BPSEC_RUN" \
  --segment-dir "$BPSEC_SEGMENTS"
```

Start nodes 5, 4, 3, and 2 in separate terminals. Each node uses its own isolated
runtime directory under `$BPSEC_RUN/nodeN` and the same `--port-base` for the full
lab. In a sixth terminal, start the live viewer after node 5 is running; it waits
for the first authenticated segment. Then start node 1 to begin the transfer. The
viewer opens with `ffplay` and plays each complete segment as node 5 publishes it.

```bash
# Terminal 5: MOC / sink / decrypt
python3 demo/five_node.py node --run-dir "$BPSEC_RUN" --node 5 --port-base 34000

# Terminal 4: relay / cloud node
python3 demo/five_node.py node --run-dir "$BPSEC_RUN" --node 4 --port-base 34000

# Terminal 3: relay / ground node
python3 demo/five_node.py node --run-dir "$BPSEC_RUN" --node 3 --port-base 34000

# Terminal 2: relay / relay node
python3 demo/five_node.py node --run-dir "$BPSEC_RUN" --node 2 --port-base 34000

# Terminal 6: live video viewer (start before node 1)
python3 demo/five_node.py view --run-dir "$BPSEC_RUN"

# Terminal 1: source / encrypt node
python3 demo/five_node.py node --run-dir "$BPSEC_RUN" --node 1 --port-base 34000
```

### Watch a folder for video files

For continuous intake, create a fresh streaming run instead of using `prepare`.
The watcher waits until files stop changing, orders them by oldest modification
time (filename breaks ties), transcodes each to MPEG-TS, and queues its bundles
to node 1. After node 1 accepts all bundles for a file, the watcher renames it
from `name.mp4` to `name.mp4.sent`. See the
[five-node video guide](docs/five-node-video-test.md#watch-a-folder)
for the full seven-terminal startup and shutdown sequence. Node 5 automatically
plays received segments in FIFO order and saves one replayable TS file per video
under `$BPSEC_RUN/node5/output/videos/`; the run manifest maps archive numbers
to input names.

```bash
export BPSEC_RUN="$BPSEC_WORKSPACE/build/runs/five-node-watch-1"
export BPSEC_WATCH="$HOME/incoming-video"
mkdir -p "$BPSEC_WATCH"
python3 demo/five_node.py prepare-stream --build-dir "$BPSEC_BUILD" --run-dir "$BPSEC_RUN"
```

Start nodes 5, 4, 3, and 2, then the viewer in its own terminal. Start node 1,
then run the watcher in a seventh terminal. Keep both long-running commands in
separate terminals:

```bash
# Terminal 6: live playback; waits for node 5 and then plays the growing queue
python3 demo/five_node.py view --run-dir "$BPSEC_RUN" --startup-timeout 0
```

```bash
# Terminal 7: continuously poll for completed MP4 files
python3 demo/five_node.py watch --run-dir "$BPSEC_RUN" \
  --watch-dir "$BPSEC_WATCH" --pattern '*.mp4' \
  --poll-interval 1 --stable-seconds 2 --segment-duration 2
```

The watcher stays active until Ctrl+C. Stop it while it is waiting between files;
it queues the end marker so node 5 can finish and the viewer can close. Use a new
run directory for each streaming session.

If you are running the automated deterministic transfer instead of a video clip,
use the single-controller command below from a normal terminal:

```bash
python3 demo/test_five_node.py --build-dir "$BPSEC_BUILD" --run-dir "$BPSEC_RUN" --timeout 90
```

This command launches the same five node processes internally as a controller,
verifies the transfer byte-for-byte, waits for custody to drain, and preserves
logs and runtime state under the selected run directory. The manual five-terminal
flow is intended when you want to observe each node in its own terminal window.

## Start here

- [Code guide](docs/code-guide.md): architecture, source inventory, ownership,
  failure behavior, demo formats, and documentation maintenance.
- The [DIG requirements index](docs/dig-requirements-trace.md) records source pages, candidate code passages, and review dispositions.
- [Node performance](docs/node-performance.md) covers stage timing, bundle
  residence, and the five-node receive comparison.
- [Build and validation](docs/build-and-test.md): dependency setup, CMake options,
  test coverage, and troubleshooting.
- [Integration guide](integration/README.md): TCP contacts and the optional video sink.
- [Video demos](client-test/README.md): setup, commands, playback, and recovery.
- [Five-node video test](docs/five-node-video-test.md): endpoint-only BPSec,
  hop custody, build steps, five Linux or Windows/WSL terminal sessions, and
  verified transfer, fault-injection, and restart results.
- [Windows host notes](docs/windows-build.md): platform requirements and limits.
- [Prior security validation](docs/security-fixes-validation.md): recorded Linux
  results and their limitations; these are historical results, not a fresh test run.
- [Scalar accounting validation](docs/scalar-accounting-review-2026-11-01.md): reject invalid or oversized query results and preserve outputs on failure.
- [Startup accounting validation](docs/accounting-review-2026-11-01.md): reject invalid persisted accounting and restore counters together.
- [Egress marking retries](docs/egress-retry-review-2026-11-01.md): retain consumed batches until database marking succeeds.
- [Failed egress-selection rollback](docs/selection-review-2026-11-01.md): preserve batch contents and reader position when selection fails.
- [Database-size telemetry](docs/db-size-review-2026-11-01.md): use actual SQLite page sizes and reject failed size queries.
- [SQL loading and maintenance ownership](docs/sql-ownership-review-2026-10-31.md): isolate selection, egress, discard and count statements across instances.
- [Custody SQL ownership and transactions](docs/custody-transactions-review-2026-10-31.md): isolate concurrent instances and roll back failed scheduling updates.
- [Complete SQL bundle writes](docs/storage-completeness-review-2026-10-31.md): reject partial writes and distinguish genuine duplicates from other constraint failures.
- [SQLite blob-binding lifetime](docs/sqlite-bindings-review-2026-10-31.md): release borrowed buffers and preserve binding/step errors.
- [Concurrent SQLite writers](docs/storage-parallel-review-2026-10-30.md): isolate prepared statements between storage instances and verify failure cleanup.
- [Custody admission under pressure](docs/custody-admission-review-2026-10-30.md): preserve duplicate custody, reject wrapped byte counts, and release rejected pending entries.
- [Custody index rollback](docs/custody-index-review-2026-10-30.md): failed insertion cleanup, state preservation, and real-tree regression coverage.
- [File-read error handling](docs/file-read-error-review-2026-10-30.md): reject EOF-probe I/O errors and verify stream cleanup.
- [Completion integrity validation](docs/completion-validation-review-2026-10-30.md): EOF validates output against retained receipts and rejects damaged files.
- [Publication durability on replay](docs/publication-durability-review-2026-10-30.md): directory-sync failure recovery and fault-injection evidence.
- [Custody-signal sender and duplicate recovery](docs/ccs-sender-review-2026-10-30.md): bounded outgoing signals, sequence rollover, and restart evidence.
- [Custody-signal validation](docs/ccs-review-2026-10-30.md): disposition-code checks, bounded sequence processing, and current test evidence.
- [CRC portability fix](docs/crc-review-2026-10-29.md): typed digest callbacks and independent checksum regressions.
- [Storage recovery completion](docs/storage-completion-2026-10-29.md): portable recovery, origin metadata, durable custody updates, and current validation.
- [Storage transaction follow-up](docs/storage-review-2026-10-29.md): cleanup, egress, custody queue retry, and recovery metadata fixes with real SQLite regressions.
- [Deployment validation](docs/deployment-validation-2026-10-29.md): fresh native build, 11 recovery/security scenarios, and deployment fixes.
- [Code review and fixes](docs/review-2026-10-29.md): bounds, transport, SQLite startup, and durable custody fixes with regressions.
- [Follow-up review](docs/review-2026-10-06.md): two findings, reproduction
  evidence, and fixes completed on 2026-10-07.

## Folder map

| Folder | Contents and documentation |
| --- | --- |
| `integration/` | Local C adapter, socket tests, regression tests, and CMake project |
| `client-test/` | Python source/relay/ground simulations and authentication tests |
| `bplib/` | Bundle Protocol library; [README](bplib/README.md), [API guide instructions](bplib/docs/README.md) |
| `bpnode/` | cFS application and mission configuration; [README](bpnode/README.md) |
| `BSL/` | BPSec library and Mock BPA; [README](BSL/README.md) |
| AlmaLinux 10 | [Confined BPNode tests and C/Rust transport measurements](docs/alma10-confined.md) |
| BSL manuals | [Reviewed SRD, SIS and guide baseline](docs/bsl-documents.md) and [upstream manuals](https://nasa-ammos.github.io/BSL-docs/) |
| `cfs-bundle/`, `cfs-buildconfig/` | cFS sources and local mission build configuration |
| `external/` | External implementations used as topology references; see their own READMEs |
| `cfs-build/`, nested build/staging folders | Generated output tied to its original build environment |

Root video files, segment folders, relay spool files, and `bplib-storage.db*`
are runtime artifacts. Preserve recordings and custody state when preparing
another run. Use separate output directories to avoid mixing sessions.

The local guides document integration behavior and local additions to BPLib
and BPNode. Dependency internals retain their upstream documentation. This
workspace is not a certification of every bundled dependency or flight target.
