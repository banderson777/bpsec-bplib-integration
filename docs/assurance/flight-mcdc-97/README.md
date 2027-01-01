<!-- SPDX-License-Identifier: Apache-2.0 -->
# BSL flight path qualification

The 2027-01-01 AlmaLinux run exercised the security decisions involved in
selecting a policy, associating it with bundle blocks and handling COSE
metadata. The ten additional groups demonstrated **319 more conditions**.
The BSL component rose from 1,085 to **1,404 of 11,021 (12.739%)**.
**9,617 remain open**. No production code, cryptographic checks, durable
storage settings or protocol timers changed.

## Reading the result

[Final scores by file and configuration](flight-gains.csv) compare this
run with and without the ten new groups on exactly the same compiled objects.
The [earlier 13 groups](security-gains.csv) and [prior supplement](gains.csv)
were measured again in this run. Each linked profile starts with its own
integration and flight masks and the identical BSL libraries. Counts are
separate per profile. A caller exercising a library directly does not show
that a routed transfer took that same path.

| Scope | Before | After | Open |
|---|---:|---:|---:|
| BSL component | 1,085 | 1,404 | 9,617 |
| Plain | 1,125 | 1,436 | 9,585 |
| Packet, LTP, EPP, SPP and full, each | 1,127 | 1,438 | 9,583 |
| PQ | 1,128 | 1,439 | 9,582 |

Most of the added conditions occur in container code instantiated in headers.
Variant handling gained 75, the provider registry 71, COSE headers 42,
authenticated data scopes 41, bundle reference state 40 and mock host
endpoint matching 39. Another 11 were in the COSE, public interface
and sample policy provider C files. Five of the preliminary 324 gains
were already demonstrated by earlier policy cases. Eight more were
already seen by each integrated profile, giving 311 new conditions per
linked profile.
These are compiler operands. Repeated instantiations and the mock BPA are
included. This denominator cannot be compared directly to Rust source sites.

* The [operand ledger](flight-effects.csv.gz) retains the object, location,
  function, decision ordinal, operand, before and after masks and which groups
  contributed new bits. GCC records the two independent outcomes as separate
  bits. Only mask 3 earns credit. Masks 0, 1 and 2 remain open.
* [Remaining work by function](remaining.csv) separates conditions with no
  independent outcome from those missing one. It preserves counts across
  translation units. There are 3,503 with no outcome and 6,114 with one. No gaps were waived.
* This is test evidence for the measured builds. Neither the instrumentation
  nor the tests establish independent Class A/B acceptance, cryptographic
  module certification or whole-system coverage.

## What the tests check

The [C caller](../../../scripts/mcdc/mission_cases.c) uses the real BSL
libraries, assertions and a mock BPA host. Each group runs in a separate
process. The caller itself earns no coverage.

| Group | Behavior required |
|---|---|
| `op_direction` | Use the decoded RFC 9173 A.1 bundle. Replace a verifier rule while retaining its location, change the location, then clear the rules. Require the correct target, role and drop action. An unmatched direction must select the missing-operation drop reason. |
| `op_registry` | Populate 257 policy IDs in three orders. Reject duplicates and repeat removals. Check all surviving correlation IDs against an independent membership table after every removal. |
| `op_providers` | Exercise registration, deregistration and shutdown. Require exactly one cleanup callback for each registered owner, including when entries survive until teardown. |
| `op_parameters` | Copy security operations, clear and destroy the original. Verify separately keyed options, parameters and results, including absent labels. |
| `op_targets` | Remove a shared target from abstract security blocks. Rebuild the BIB target index and verify bucket membership and unrelated targets after changes. |
| `op_blocks` | Decode a two-target security block with parameters and results, then check the encoded representation against independently ordered expected bytes. |
| `op_critical` | Accept supported or absent COSE critical declarations. Reject an unknown critical label and a declaration of the wrong type. |
| `op_headers`, `op_scopes` | Compare COSE header and additional authenticated data scope re-encoding against ordered reference maps. |
| `op_ranges` | Test both boundaries and gaps in 67 IPN ranges, vary insertion order and reject the wrong service in the mock host. |

## Qualification and provenance

* [778 baseline checks](tests.csv), [383 supplement cases](supplement.csv),
  [13 security groups](security/alma.csv) and [10 new groups](mission_cases/alma.csv)
  passed. This gives **1,184 scored cases** across the BSL build, seven
  demonstration profiles and six mission builds.
* [52 integration tests and 16 memory checks](controls.csv) passed separately.
  Valgrind reported zero errors across the [13 earlier](security/memory.csv)
  and [10 new groups](mission_cases/memory.csv). In all, 39 memory checks ran.
* The [383 portable checks](parity.csv), [13 earlier groups](security/wsl.csv)
  and [10 new groups](mission_cases/wsl.csv) matched on WSL using a private
  AlmaLinux loader. Only AlmaLinux counter data contribute to these scores.
  [Image hashes](mission_cases/hashes.json) bind the caller, jobs and libraries.
* [AlmaLinux 10.3](platform.txt) reported FIPS enabled and SELinux enforcing.
  This records host settings and does not attest each process's SELinux domain.
  See the [Rust native comparison](https://github.com/banderson777/bpsec-bplib-rust/tree/main/docs/assurance/native-97)
  for the separate timing exceptions.

[Target](alma.txt) and [WSL](wsl.txt) input receipts match the
[source inventory](source.json.gz) of 7,842 tracked inputs and 31 gitlinks
at [44ae031](https://github.com/banderson777/bpsec-bplib-integration/commit/44ae0313648390e6865106eac9da8221a117ac06).
Changes through the pre-run public main [a2708b1](https://github.com/banderson777/bpsec-bplib-integration/commit/a2708b11016a9d522fba6d9bb86ed7ea4fbaa5cf)
are confined to documentation and test tooling. The [acquisition overlay](overlay.sha256),
[caller](mission_cases/mission_cases.c.sha256) and [driver](mission_cases/mission_cases.py.sha256)
are checked separately. The earlier two pilot binaries were consolidated
and all ten groups measured afresh. No pilot counters were added.

## Verify or repeat

From the repository root with Python 3.10 or newer, run the following.
The [verifier](../../../scripts/mcdc/flight_report.py) checks the previous
layers, rejects cross-object masks and reconstructs every published table.

```bash
D=docs/assurance/flight-mcdc-97
sha256sum -c "$D/overlay.sha256"
(cd "$D" && sha256sum -c SHA256SUMS)
python3 -B scripts/mcdc/test_deltas.py
python3 -OB scripts/mcdc/test_security_report.py
python3 -OB scripts/mcdc/test_flight_report.py
python3 -B scripts/mcdc/flight_report.py "$D"
```

For a fresh acquisition, complete the [build and staging procedure](../flight-mcdc-95/README.md#source-identity-and-reproduction)
and [security case procedure](../flight-mcdc-96/README.md#run-the-new-cases)
first. Use the same live libraries, compiler, environment and instrumentation
root. Run from the staged C source root. Set `TOOLS` to the current checkout,
`OUT` to the absolute build directory and `LAB` to your new evidence directory.

```bash
set -eu
cp "$TOOLS"/scripts/mcdc/mission_cases.{c,py} scripts/mcdc/
python3 -B scripts/mcdc/mission_cases.py "$OUT"
python3 -B scripts/mcdc/mission_cases.py "$OUT" "$LAB/mission_cases"
dest="$LAB/portable-mission/bsl"
mkdir -p "$dest"
cp "$OUT/mission_cases/"{mission_cases,jobs.json} "$dest/"
cp -L "$OUT/bsl/src/"libbsl_*.so.0 "$OUT/bsl/test/libbsl_test_utils.so.0" "$dest/"
for name in op_{providers,parameters,critical,headers,scopes,targets,blocks,ranges,registry,direction}
do
  GCOV_PREFIX="$LAB/mem/$name" valgrind --error-exitcode=76 --leak-check=full \
    --errors-for-leak-kinds=definite,indirect "$OUT/mission_cases/mission_cases" "$name"
done
```

Use the same [portable replay commands](../flight-mcdc-96/README.md#run-the-new-cases)
with `portable-mission` in place of `portable-security`. Generate the package
manifest on AlmaLinux before transfer. Save each host's CSV separately.
Keep the new acquisition separate from the committed evidence.

Original contributions are available under [Apache 2.0](../../../LICENSE).
Third-party components retain their licenses.
