# Confined five-node DTN tests on AlmaLinux 10

The tested host was AlmaLinux 10.3 x86-64 on Hyper-V with four virtual CPUs and 8 GiB RAM.
The C source baseline was 8c1c832 with the lab changes in this checkout.
RHEL 9 qualification still requires its own run using [the RHEL procedure](bsl-documents.md).

## Prepare the host

Use a guest booted in FIPS mode with SELinux enforcing. Check that
`cat /proc/sys/crypto/fips_enabled` prints 1 and `getenforce` prints Enforcing.
Use an ordinary account in unconfined_t with a local home directory supporting SELinux labels.
The administrator can install the build dependencies from AlmaLinux repositories with CRB enabled.

```bash
sudo dnf --enablerepo=crb install gcc gcc-c++ make cmake ninja-build git rsync \
  pkgconf-pkg-config openssl-devel sqlite-devel jansson-devel python3 python3-pip \
  selinux-policy-devel policycoreutils policycoreutils-python-utils coreutils
```

Use the complete source tree with recursive submodules or the complete-source release.
Run the commands below at its root, in a path without spaces. The VM used locally extracted
signed CRB packages for Ninja and Jansson headers. The system package installation above
provides the same tools without private include and library paths.

```bash
bash scripts/bootstrap.sh --build-only
.venv/bin/python -m pip install patchelf
mkdir -p build/policy
cp scripts/selinux/bpnode_lab.te build/policy/
make -C build/policy -f /usr/share/selinux/devel/Makefile bpnode_lab.pp
```

Have an administrator review the [module source](../scripts/selinux/bpnode_lab.te)
and install a trusted build with `sudo semodule -i build/policy/bpnode_lab.pp`.
The module transitions unconfined_t through bpnode_exec_t into bpnode_t.
It allows unreserved network ports and grants read access to filesystem sysctls so OSAL
can size its POSIX queues. The IPC transition applies to files created by bpnode_t on
tmpfs_t. The lab user controls the private runtime and its labels. This setup tests
process confinement under a trusted launcher, with broader network permissions than
a production policy limited to a specific set of ports.

## Run as the lab account

```bash
scripts/verify-alma10-confined.sh
```

The optional arguments are the native build directory and Python interpreter.
Reserve loopback ports 26501–26505. Use one lab at a time because cFS shares
`/dev/shm/osal:RAM`. The launcher labels that account-owned directory bpnode_lab_data_t.
It leaves the label in place until reboot or an explicit restorecon. Use a dedicated VM.
The launcher creates a fresh `~/bpnode-run-XXXXXXXX` tree directly under the home directory
so SQLite can inspect the path. Keep it in place while running. Private ELF copies use
absolute library dependencies and link libstdbuf directly because a domain transition
can discard loader environment variables. The original build stays available for ordinary tests.

Exit 77 means an ineligible platform. Require exit zero, the final PASS line in
`qualification.log`, and `native/result.json`. Check all five process types and both
node 4 launches for bpnode_t. The endpoint and OpenSSL checks run in the launcher context.
Only the native cFS nodes transition. Verify that the corrupt record survives the relay
restart and expires after at least 45 seconds, the sink rejects it, the valid segment
matches byte-for-byte, and all five custody lists are empty. Keys are labeled
bpnode_lab_key_t, libraries bpnode_lab_lib_t and storage bpnode_lab_data_t.
Keep the run tree private because it contains test keys. For failures inspect
`native/node*.log` and have the administrator check `sudo ausearch -m AVC -ts recent`.
After stopping all lab processes, an administrator can restore the RAM directory with
`sudo restorecon -v /dev/shm/osal:RAM` and uninstall with `sudo semodule -r bpnode_lab`.
Relabel any retained lab paths with restorecon when retiring the policy.

On December 13, 2026 the repository launcher passed 13 endpoint tests, the native boundary
and provider checks, and all six domain observations. The sink rejected the corrupt record
twice. Custody cleared after 46.534 seconds and the valid segment matched.

## Larger regression sets and STCP throughput

Use the separate rust-rewrite and cfs-rust source trees with their Cargo.lock files.
On the test VM these live in `~/dtn-8c1c832/comparison`. Set RUST_ROOT to their parent.
The archive transferred from the Windows workspace had SHA-256
`d030a3648d92d5e134ff91264f447db1627e492a323ab1bb672e928458ca8818`.
Run from the integration root with Cargo on PATH and the same dependencies as above.

```bash
export RUST_ROOT="$HOME/dtn-8c1c832/comparison"
export LD_LIBRARY_PATH="$PWD/BSL/testroot/usr/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
ctest --test-dir build/native/integration -j2 --timeout 120 --output-on-failure
cargo test --release --locked --manifest-path "$RUST_ROOT/cfs-rust/Cargo.toml"
cargo test --release --locked --manifest-path "$RUST_ROOT/rust-rewrite/Cargo.toml"
cargo build --release --locked --manifest-path "$RUST_ROOT/rust-rewrite/Cargo.toml" --example stcp_chain
cmake --build build/native/integration --target stcp_chain_c
python3 scripts/compare_stcp.py build/native/integration/stcp_chain_c \
  "$RUST_ROOT/rust-rewrite/target/release/examples/stcp_chain" > rates.csv
```

All 44 integration tests, 54 Rust DTN tests and 12 Rust cFS tests passed.
The suites exercise different functions. Only the matched STCP workloads below
support a direct timing comparison. GCC 14.4.1 used -O3 and rustc 1.100.1 used Cargo release.
Both ran as the ordinary guest outside bpnode_t. Each process used four connected
loopback TCP links, three relay threads and one sink thread. Each hop checked the
eight-byte sequence number. Timing starts after the first connection and ends at sink
receipt. One warm-up per size and implementation preceded six alternating trials apiece.
Rates count delivered frame bytes once. [Raw measurements](alma10-stcp.csv).

| Frame | Frames per trial | C median MiB/s (range) | Rust median MiB/s (range) | Rust vs C |
|---|---:|---:|---:|---:|
| 1 KiB | 100,000 | 290.34 (275.71–339.77) | 333.94 (316.84–368.56) | +15.0% |
| 8 KiB | 50,000 | 1,836.53 (1,480.15–1,965.87) | 1,929.96 (1,615.13–1,982.37) | +5.1% |
| 64 KiB | 10,000 | 3,412.07 (3,265.74–3,834.38) | 3,058.43 (2,874.22–3,358.77) | −10.4% |

Trial ranges overlap at every size. These results describe the supplied STCP implementations
on this VM. They exclude persistent custody, security processing, cFS scheduling, contact
outages and physical network delays. The 64 KiB case exercises raw framing beyond the
normal 17,000-byte native endpoint limit.

## Interrupted contact recovery

The Linux five-node simulator builds a private copy of the PSP startup source
without the unconditional one-second pause after module initialization. The
mission checks cFE readiness every 5 ms, retaining the original timeouts.
These changes apply only to the native five-node lab. Rebuild the core and
both modules together. The lunar profiles keep the platform startup defaults.

Fresh runtime preparation selects distinct Linux System V keys for each
node's CDS, reset and reserved memory files. Keep those files in place on
restart. This avoids known key collisions with stale simulator segments,
but does not reserve keys against concurrent launches. Use one lab at a time.
Use the confined port range below 32768 on this testbed.

On reconnect, a storage wake can select, queue and mark one bounded batch.
A full queue preserves unread rows. A failed marking transaction keeps the
consumed batch for retry without redelivery. Custody remains durable until
the next hop accepts it.

For the performance comparison, configure the benchmark contacts with
`RetransmitTimeout = 1000` ms and `CSTimeTrigger = 1000` ms. The standard
demo retains its longer retry default. Use 256 deterministic 4096-byte
segments plus EOF, encryption and integrity protection, persistent custody
and reduced per-record logging. After segment zero, stop node 4 for ten
seconds. Restart node 3 once it holds at least four records and verify their
IDs before restoring node 4. Measure recovery from requesting node 4 startup
to verified delivery. Record the first empty custody sample that remains
empty for six seconds and recheck all databases after shutdown.

### AlmaLinux 10.3 results

[Individual trial measurements](alma10-recovery.csv) cover three runs per
stack and contact pattern under enforcing SELinux with FIPS enabled. The
second round reversed execution order. Median times are seconds.

| Stack | Live KiB/s | Live delivery | Interrupted delivery | Recovery | Interrupted drain |
|---|---:|---:|---:|---:|---:|
| Previous C | 626.37 | 1.635 | 14.508 | 3.610 | 15.115 |
| Revised C | 634.57 | 1.614 | 12.993 | 2.045 | 13.617 |
| Rust | 416.66 | 2.458 | 12.413 | 2.310 | 12.414 |

The previous C row is the preceding benchmark baseline. The CSV contains
the revised C and Rust trials. Rust uses a one-second retry after forwarding
failure, while C times outstanding custody. These host measurements include
process startup and stack-specific storage behavior. The faster C recovery
did not eliminate the longer total interrupted delivery time.

### Reconciled five-node comparison on 2026-12-13

The [trial data](alma10-reconciled.csv) use integration base `2704008`,
BPLib `853b0b71`, BPNode `ca0a279` and cFS `64df8fe`. The VM ran
AlmaLinux 10.3 with FIPS enabled and SELinux enforcing. Each node ran in
`bpnode_t`, including the restarted processes.

The benchmark sets the C custody interval to one second on both contacts
and keeps the demo default of 30 seconds in the repository. The new
[send timing](custody-send-timing.md) starts the interval on successful
transport completion. C allows another local attempt after 250 ms on a
failed send. The Rust examples wait one second after forwarding fails.
The two stacks therefore have different failure behavior. The benchmark
suppresses segment logs and limits BSL to errors and higher severity.
A preliminary run with verbose BSL logs was excluded.

Times below are medians of three completed transfers per case. The clock
starts when the source gate opens. Interrupted delivery includes stopping
node 4, ten seconds offline and restarting it. Recovery starts at the
restart request. Each trial verified 1 MiB of payload and all five stores.
The second round ran Rust first.

| Stack | Live KiB/s | Live delivery (s) | Live drain (s) | Interrupted delivery (s) | Recovery (s) | Interrupted drain (s) |
|---|---:|---:|---:|---:|---:|---:|
| C | 563.98 | 1.816 | 2.232 | 12.761 | 1.920 | 13.384 |
| Rust | 413.17 | 2.478 | 2.480 | 12.311 | 2.104 | 12.311 |

All six C attempts completed. Three of four interrupted Rust attempts
completed. In round two the Rust sink exited with `BrokenPipe` after
publishing segment zero as node 4 stopped. The sink sends its acknowledgment
after publishing the file. The replacement run used unchanged settings.
The medians exclude the failed attempt.

C recovered sooner after restart but took longer to deliver the full
interrupted transfer. Its live median fell 11% from 634.57 KiB/s in the
previous run. With three samples and several changed dependencies, this
comparison cannot isolate the cause.

### Bulk forwarding and lost acknowledgments

The five-node C lab now wakes workers every 25 ms on nodes with no feed
delay. Nodes with a positive feed delay and the four-MOC lab keep their
100 ms interval. The other lunar profile keeps 200 ms. Only contact zero
schedules work. Contact checks still use 200 ms of delay per cycle.
The shorter interval increases idle wake frequency. This is a simulator
trade-off and does not change the production custody timeout.

A timed probe of the 100 ms build recorded 257 send completions per
forwarding node. The calls to record the outcome took 251–392 ms in
aggregate per node. These totals overlap across nodes. Gaps between
one completion and the next send reached 124 ms. Reducing the worker
interval to 50 ms and then 25 ms gave live medians of 627 and 677 KiB/s
across three instrumented runs each. This isolates scheduling sensitivity.
It does not attribute the entire historical 11% drop to SQLite.
The fix preserves the send-time deadline, FULL synchronization and durable
custody. The final measurements below exclude instrumentation.

The Rust example sink previously propagated an ACK write error out of its
accept loop. Node 4 could disconnect after segment publication and before
the ACK reached it. The sink now drops that connection and keeps listening.
The sender retains the frame until its ID is acknowledged. The sink checks
the stored digest and existing files again on replay. In the Rust checkout,
build and exercise a forced disconnect with the following Linux commands.

```sh
cargo build --locked --release --example full_endpoint
python3 examples/check_endpoint_ack.py target/release/examples/full_endpoint
```

On the confined lab, use a private copy labeled `bpnode_exec_t` and add
`--confined` to the Python command. The test uses loopback ports 30981
and 30982. It requires a matching replay ACK, one stored record and an
unchanged output inode and payload.

The [12 trials](alma10-throughput-ack.csv) used the same one-second
benchmark settings and outage procedure as the reconciled build. All
completed without reruns. Each payload matched its source and all 60
databases passed integrity and custody checks. The forced ACK test is
separate from these trials. It failed against the original sink and passed
five times against the revised sink.

| Stack | Live KiB/s | Live delivery (s) | Live drain (s) | Interrupted delivery (s) | Recovery (s) | Interrupted drain (s) |
|---|---:|---:|---:|---:|---:|---:|
| C | 668.09 | 1.533 | 1.901 | 11.831 | 1.474 | 12.177 |
| Rust | 420.06 | 2.438 | 2.439 | 12.368 | 2.144 | 12.369 |

The timed Rust runs used the AlmaLinux lab checkout. The
[published endpoint](https://github.com/banderson777/bpsec-bplib-rust/commit/ff561aa34b11d86d5b2382ff699184092baf7a60)
targets the newer public Rust base a71067d and uses its required
report-to field type. The published build passed the confined ACK replay
test and all 23 connection and host custody tests separately. The table
reports the original lab measurements.

See [signed post-quantum key delivery](alma10-pq.md) for the optional BPK1 profile and measurements.
