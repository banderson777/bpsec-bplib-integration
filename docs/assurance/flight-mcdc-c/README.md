<!-- SPDX-License-Identifier: Apache-2.0 -->
# C BPNode, BPLib and BSL condition coverage

This is the 2027-01-01 AlmaLinux 10.3 x86-64 qualification of the integration tree at
`14e1849e36196f5e08f0e6841c3b144fda5be337`. It adds measurement tools and tests.
Production defaults, security policy, timers and database durability are unchanged.

**100% MC/DC is open.** Every operand stays in the denominator, including constants, unexecuted
objects and repeated header instantiations. We have no approved infeasibility exclusions.
Read the [per-build results](summary.csv), [778 case records](tests.csv), [individual decisions](decisions.csv.gz)
and [corresponding Rust results](https://github.com/banderson777/bpsec-bplib-rust/tree/main/docs/assurance/flight-mcdc-94)
together. C uses GCC condition effects. Rust uses a separate short-circuit path oracle. The
percentages do not rank the languages or reflect the percentage of requirements satisfied.

## Which code actually ran

Six native configurations disable both the autonomous demo and unit-test builds.
Each uses the actual cFE core, BPNode and BPLib shared objects, and mission tables.
A separate test application sends 21 software bus commands per configuration covering
no-op, counter resets, housekeeping, length refusal and unsupported command dispatch.
The test requires operational state, a no-op event, ten length errors and an invalid
command-code event. These command checks do not verify every telemetry field.

Each fraction below counts operands with both independent outcomes. The two right columns
include direct host calls into the **same** non-demo modules. The executable hashes and
object inventories must match before those counters can supplement the cFE tests.

| Native build | BPNode startup → commands | BPLib startup → commands | BPLib with EID tests | Adapters with direct tests |
|---|---:|---:|---:|---:|
| TCP | 24 → 47/295 | 33 → 43/2,058 | 96/2,058 | 87/246 |
| TCP + LTP | 24 → 46/406 | 33 → 43/2,068 | 96/2,068 | 210/758 |
| TCP + EPP | 24 → 46/333 | 33 → 43/2,058 | 96/2,058 | 128/323 |
| TCP + LTP + EPP | 24 → 47/444 | 33 → 43/2,068 | 96/2,068 | 251/838 |
| TCP + EPP + SPP | 24 → 46/355 | 33 → 43/2,058 | 96/2,058 | 160/377 |
| All four | 24 → 47/466 | 33 → 43/2,068 | 96/2,068 | 283/892 |

SPP implies EPP. The table collapses equivalent switch choices. This scope covers the native
Linux transport switches in the repository. A different board, compile-time allocation,
table layout, optimizer or mission requires its own run. In the non-demo build BSL is
absent from the BPNode link. Its measurement comes from the autonomous mission and BSL tests.
The bus tests alone paired zero adapter operands. The direct adapter runs invoke the
existing TCP smoke and regression drivers, LTP and EPP Python tests, and SPP API test
where compiled. They exercise native exports without cFE traffic. Each EID challenge
makes 20,422 assertions on address validity, matching, bounds and null cases.

## Autonomous five-node mission

Each entry shows single-transfer pairs → all five-node pairs / total operands.
These seven builds link the mission security bridge and BSL. The optional BPK1 build
adds the experimental key-package path to the full transport profile.

| Profile | Cases | BPNode | BPLib | BSL | Adapters |
|---|---:|---:|---:|---:|---:|
| plain | 8 | 106 → 137/884 | 282 → 339/2,060 | 233 → 239/11,207 | 26 → 38/432 |
| ltp | 11 | 100 → 176/1,080 | 255 → 343/2,070 | 233 → 263/11,207 | 26 → 139/1,099 |
| epp | 10 | 106 → 166/999 | 284 → 345/2,060 | 233 → 263/11,207 | 26 → 64/664 |
| packet | 14 | 101 → 192/1,127 | 255 → 351/2,070 | 233 → 263/11,207 | 26 → 134/1,179 |
| spp | 11 | 105 → 179/1,037 | 284 → 335/2,060 | 233 → 263/11,207 | 26 → 69/718 |
| full | 15 | 106 → 202/1,165 | 285 → 349/2,070 | 233 → 263/11,207 | 25 → 138/1,233 |
| pq | 16 | 97 → 226/1,258 | 254 → 349/2,070 | 233 → 278/11,207 | 22 → 166/1,233 |

* All 85 five-node trials passed. Cases include exact delivery, an incorrect receiver key,
  altered ciphertext, missing BCB, failed relay persistence, partial receipt restart,
  source restart with IV uniqueness, and loss of a final custody signal. LTP cases add
  20 ms delay and a deliberately dropped segment with verified repair.
* Signed EPP, SPP and LTP contacts use fresh pairwise keys, check custody authentication
  at every hop and require drained custody. The separate BPK1 transfer requires the
  ML-KEM-768 and ML-DSA-65 installation events at the endpoints only. This exercise
  does not make an algorithm certification or a FIPS validation claim.
* Separate contexts passed 273 cFS unit runners, 358 integration cases, 16 BSL runners,
  7 EID challenges, 12 non-demo cFE starts and 27 direct non-demo module tests.
  Unit builds pair 79.279–82.895% of BPNode and 41.183–41.395% of BPLib operands.
  BSL unit drivers pair 901/11,021. Mission results exclude stubbed copies.
  The supplementary BSL column reaches 967–970/11,207 when identical shared
  objects also receive unit and integration evidence. In the full profile 7,769 of
  11,207 BSL operand instances are in headers. Logging, defensive and inline
  expressions remain counted each time the compiler emits them.
* The [separate controls](controls.json) include 52/52 ordinary integration tests,
  358 Unity cases from 16 executables under Valgrind with zero errors and four
  direct mixed C/Rust EPP placements with zero outstanding custody. The first
  ordinary integration invocation missed the client-test fixture in staging.
  The full rerun used the repository copy. No product change was needed.
* The VM ran with kernel FIPS flag 1 and SELinux Enforcing. Tests used private
  IPC namespaces under the test account. There is no per-process `bpnode_t`
  confinement claim. Coverage builds use atomic counters and no optimization.
  Elapsed times in the ledger are instrumentation costs on a shared VM.

## Reproduce

Use a fresh recursive checkout on a Linux filesystem with space for build outputs,
GCC and gcov 14.4.1, Python 3.12, CMake, Ninja, Make, SQLite, QCBOR, zlib, Valgrind,
OpenSSL 3.5 development files and the [native prerequisites](../../../README.md).
Enable user and IPC namespaces. Stage QCBOR in `BSL/testroot/usr`, activate the
project Python environment and keep the full client-test directory. The VM's prior
tree differed from the checked-out inputs so a separate source tree was used.
The [1,089 selected source and build input hashes](sources.sha256) are checked from
the project root. Git also pins submodules BPNode `11e4476`, BPLib `851ac1e`,
BSL `fdfa66c` and cFS `38dc973`.

```bash
sha256sum -c --quiet docs/assurance/flight-mcdc-c/sources.sha256
export QCBOR="$PWD/BSL/testroot/usr"
export LD_LIBRARY_PATH="$PWD/BSL/build/default/src:$QCBOR/lib64:$QCBOR/lib:${LD_LIBRARY_PATH:-}"
cmake -S BSL -B BSL/build/default -G Ninja -DPROJECT_VERSION=0.0.0 \
  -DCMAKE_BUILD_TYPE=Debug -DCMAKE_PREFIX_PATH="$QCBOR" -DCMAKE_INSTALL_PREFIX=/usr \
  -DBUILD_UNITTEST=ON -DTEST_MEMCHECK=ON -DBUILD_DOCS_API=OFF -DBUILD_DOCS_MAN=OFF \
  -DBSL_LOG_PLAINTEXT_ENABLE=OFF
cmake --build BSL/build/default -j2
python3 scripts/check_bsl_memcheck.py BSL/build/default "$HOME/bsl-private.log"
python3 demo/five_node.py build --build-dir "$PWD/build/native" --ltp --epp
cmake -S integration -B build/native/integration -DBSL_BUILD="$PWD/BSL/build/default" \
  -DCFS_BUILD="$PWD/build/native/cfs" -DPython3_EXECUTABLE="$(command -v python3)" \
  -DBPNODE_ENABLE_LTP=ON -DBPNODE_ENABLE_EPP=ON
cmake --build build/native/integration -j2
ctest --test-dir build/native/integration --no-tests=error --timeout 120 --output-on-failure
JOBS=2 bash scripts/mcdc/campaign.sh "$HOME/bpnode-mcdc-new"
```

The [campaign driver](../../../scripts/mcdc/campaign.sh) runs the component steps
sequentially. The recorded run scheduled independent steps concurrently and used
separate result directories before collection. Set `BASE_PORT`, `RECOVERY_PORT`
and `SIGNED_PORT` to idle ranges with room for the delay harness's offset of 100.
Use a fresh private directory on every run. Raw profiles, temporary keys, SQLite
files and process logs remain private. Publish only reviewed derived evidence.

## Audit and remaining work

```bash
python3 -B scripts/mcdc/score.py docs/assurance/flight-mcdc-c
python3 -B scripts/mcdc/test_mcdc.py -v
```

The scorer checks the inventory, IDs, bounds, success records and [manifest](SHA256SUMS).
The compiler controls exercise a two-input AND, remove each necessary path in turn,
reject corrupted data and ensure unrelated objects cannot complete each other's pairs.
The normalized [per-case masks](data) retain GCC's observations and raw input digests.
AlmaLinux and Ubuntu WSL produced identical summary, case and decompressed decision CSV hashes.

Each decision is identified by build, context, object index, source file, function,
line and ordinal. In each hexadecimal mask, bits 2i and 2i+1 record the false and true
independent effects of zero-based operand i. Both are required for one paired operand.
A missing counter earns no credit. Inventory comes from the instrumented ELF registrations
and zero-hit compiler notes. Only production BPNode, BPLib, BSL and integration adapter
paths contribute. The BSL mock BPA is actually linked and counted. cFE, OSAL, external
libraries and test drivers are outside the measurement. GCC outcomes cannot establish
strict unique-cause pairs with all inputs observed. Compiler-elided decisions, macro
expansion, skipped conditions and equivalence to production objects need independent review.

Prioritize bus-driven contact and storage transitions, front-end BSL policy and
provider error paths, then exercise the unpaired adapter error and cancellation
paths in the target builds. Retain every unpaired effect until it has a test or
a reviewed build-specific infeasibility rationale. No waiver or flight approval is assumed.
