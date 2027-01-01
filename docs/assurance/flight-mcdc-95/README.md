<!-- SPDX-License-Identifier: Apache-2.0 -->
# BSL, storage and custody MC/DC on AlmaLinux

On 2027-01-01 the same C flight libraries ran on AlmaLinux 10.3 and Ubuntu WSL.
The new tests use unmodified library objects with GCC condition instrumentation.
The improvement comes from calling more interfaces and checking outcomes.
No flight logic, transaction guarantee, key checks, scheduling setting or timer changed.

## Results

All **778 original checks and 383 supplemental checks passed**. Each of the 13
BPLib profiles gained coverage in both areas. The table reports separate ranges
across builds. Each denominator appears in the build ledger.

| Context | Conditions paired before | Conditions paired after | After |
|---|---:|---:|---:|
| BSL component, 11,021 operands | 901 | 1,012 | 9.18% |
| BSL with demo and integration evidence | 941–944 | 1,052–1,055 | 9.55–9.57% |
| Non-demo storage, 576 or 586 operands | 7 | 206 or 221 | 35.76–37.71% |
| Non-demo custody, 267 operands | 1 | 141 | 52.81% |
| Five-node storage, 576 or 586 operands | 89–96 | 229–245 | 39.76–41.81% |
| Five-node custody, 269 operands | 54–65 | 154–159 | 57.25–59.11% |

For example, in `mission-full`, storage gained 214 paired operands and custody
gained 140. For the five-node `full` build, storage rose from 96 to 245 and
custody from 65 to 159. The 111 additional BSL pairs hold across every demo.

The [build ledger](gains.csv) gives the denominator, original pairs, new pairs and
open operands for every build. The [operand ledger](effects.csv.gz) distinguishes
outcome bits 1 and 2 from a complete pair (3). It records contributing tests.
[Original results](summary.csv) retain the narrower CTest, native cFE and five-node
runs. [Common BSL library results](security.csv) show what the five-node tests
exercised and how much the component cases add in each demo configuration.

* **BSL** uses the entire seven-library inventory. The denominator includes
  condition sites in header code each time the compiler emits them in a different
  object. Unexecuted objects and fixed conditions stay visible. The BSL deployment
  in the demos uses one common library build.
* **Storage** includes production files in `bplib/bpa/stor/`. **Custody**
  includes `bplib/bpa/ct/`. Other functions, including CBOR and generic queue
  logic, remain in the wider BPLib inventory. These percentages apply to the two
  named directories.
* **Before** includes the ordinary five-node or non-demo cFE tests and applicable
  direct module checks on the same objects. **After** adds the new direct tests.
  GCC credits an operand when both independence bits are set for one compiler
  record in one object. Both the instrumented image and the notes must match.
  Results for separate profiles are never added together to claim coverage.
  The PQ setting is a demo configuration. The six `mission-*` builds exclude
  demo support.

### Tests and interpretation

The [baseline case list](tests.csv) and [supplement](supplement.csv) include
per-case record and log hashes. [Native checks](controls.csv) include 52 ordinary
integration passes and 16 BSL runs with zero reported Valgrind errors. Four
[compiler controls](compiler.txt) and three additional negative checks test
accounting behavior.

* Six policy groups cover JSON fields, types, context parameters, locations,
  security roles, 256 pairs of bit settings, and rule-tree sizes through 257.
  The low-level parser can retain a valid prefix when a later rule fails. The
  oracle checks both the error and retained count, then discards the provider.
  Never activate a rejected policy.
* Each of the 13 BPLib profiles runs 29 checks. The caller compiles with that
  profile's ABI flags and loads its exact instrumented shared object. Existing
  SQLite, custody database, aggregate range, recovery, parallelism and refusal
  tests supply external event, allocation, queue, clock or encoding fixtures
  where needed. The shared library supplies the code receiving coverage credit.
  These tests do not establish that every transition occurred in a live network.
* The new [commit-boundary test](../../../scripts/mcdc/commit_boundary.c) forces
  a deferred SQLite constraint violation, requires zero accepted custody, zero
  queued bundles, an empty transaction and released owners, then retries the same
  IDs. It checks both a full group and an early flush. The fixed one-slot build
  commits immediately. LTP builds also exercise a two-slot local limit and reject
  invalid replacements without changing the active limits. The original forced
  allocation failures and fixed two-slot integration suite stay separate.

There is no claim of 100% coverage, independent tool qualification or flight
approval. Preserve the separate evidence for compiler-generated sites, untested
paths and alternate build settings until review.

## Source identity and reproduction

The production input is [44ae031](https://github.com/banderson777/bpsec-bplib-integration/commit/44ae0313648390e6865106eac9da8221a117ac06)
plus the acquisition and verification files listed in
[overlay.sha256](overlay.sha256). The [source manifest](source.json.gz) pins
7,842 tracked entries, modes, blob IDs, SHA-256 values and 31 recursive gitlinks.
The [AlmaLinux](alma.txt) and [WSL](wsl.txt) receipts agree. One checked-out
`sbn_types.h` differed from its Git blob. Staging used the committed bytes.
Build products and generated reports are outside the source identity.

The [platform record](platform.txt) gives compiler and OS versions. The VM had
FIPS enabled and SELinux enforcing. This alone does not show a specific process
domain or validate every algorithm as FIPS approved.

From the current checkout run the following in Bash with Python 3.10 or newer.

```bash
D=docs/assurance/flight-mcdc-95
python3 -B scripts/mcdc/test_mcdc.py
python3 -B scripts/mcdc/test_deltas.py
python3 -B scripts/mcdc/deltas.py "$D"
sha256sum -c "$D/overlay.sha256"
(cd "$D" && sha256sum -c SHA256SUMS)
```

Use GCC 14 and matching gcov for live compiler controls. For a new acquisition
use a separate recursive checkout of the recorded revision. Set `PIN` to that
checkout. The destination must be new. Retain the current harness separately.

```bash
D=$PWD/docs/assurance/flight-mcdc-95
LAB=$(mktemp -d)
python3 -B scripts/mcdc/stage.py "$PIN" "$LAB/source" "$D/source.json.gz"
cut -d' ' -f3 "$D/overlay.sha256" | tar cf - -T - | tar xf - -C "$LAB/source"
cd "$LAB/source"
```

Follow the [native prerequisites and mission setup](../flight-mcdc-c/README.md).
Build BSL dependencies and the ordinary native mission before the following steps.
Place the output on a persistent filesystem with free space for isolated counters.

```bash
OUT="$LAB/build"
bash scripts/mcdc/campaign.sh "$OUT"
export LD_LIBRARY_PATH="$OUT/bsl/src:$PWD/BSL/testroot/usr/lib64:$PWD/BSL/testroot/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
for p in bsl plain ltp epp packet spp full pq mission-{plain,ltp,epp,packet,spp,full}
do
  python3 -B scripts/mcdc/expand.py build "$OUT" "$p" "$OUT/evidence/extra"
  python3 -B scripts/mcdc/expand.py run "$OUT" "$p" "$OUT/evidence/extra"
  python3 -B scripts/mcdc/portable.py pack "$OUT" "$LAB/callers" "$p"
done
```

### Repeat on WSL

Only the test callers need relocatable dependencies. The flight libraries must
match the acquired SHA-256 values. Copy the private caller directory and a
matching private AlmaLinux userspace to each host. Set `RUNTIME` to the directory
containing `lib64/ld-linux-x86-64.so.2` and the required libraries from the build
host, including SQLite, QCBOR, Jansson, OpenSSL and their runtime dependencies.
The replay checks the loader's paths. It makes no system library changes.

```bash
python3 -B scripts/mcdc/portable.py test "$LAB/callers" "$RUNTIME" "$LAB/host.csv"
```

Compare the two host ledgers byte for byte. All 383 invocations matched here.
[AlmaLinux](alma.csv) and [WSL](parity.csv) include the caller and input hashes.
[Portable inventories](portable.json.gz) retain the corresponding file hashes
and arguments. Only AlmaLinux counters enter the MC/DC report. Execution times
are observations on a shared system and are unsuitable as latency guarantees.

See [the corresponding Rust campaign](https://github.com/banderson777/bpsec-bplib-rust/tree/main/docs/assurance/native-95).
Original contributions are available under [Apache 2.0](../../../LICENSE).
Third-party code keeps its original notices and licenses.
