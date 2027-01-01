<!-- SPDX-License-Identifier: Apache-2.0 -->
# BSL variant handling and security policy evaluation

On 2027-01-01 the AlmaLinux tests demonstrated **127 additional MC/DC
conditions** in BSL. The component score rose from 1,404 to **1,531 of
11,021 (13.892%)**, leaving **9,490 open**. This campaign changed tests and
evidence tools only. Security checks, custody durability, flight code and
timers are unchanged.

## Coverage by build

| BSL scope | Before | After | Open |
|---|---:|---:|---:|
| Component | 1,404 | 1,531 | 9,490 |
| Plain | 1,436 | 1,562 | 9,459 |
| Packet, LTP, EPP, SPP and full, each | 1,438 | 1,564 | 9,457 |
| PQ | 1,439 | 1,565 | 9,456 |

The new coverage includes 61 operands in `Variant.h`, 17 in `Variant.c` and
49 in the sample policy provider's `PolicyParser.c`. The option-selection
test made the largest contribution. Removing it would lose 77 completed
pairs. Each linked profile gained 126 conditions because it already
demonstrated one of the component gains.

[File and configuration results](variant-gains.csv) compare the same measured
objects before and after adding the eight test groups. The starting point
includes the [supplement](gains.csv), [security](security-gains.csv) and
[flight](flight-gains.csv) cases rerun in this acquisition. Each linked
profile starts with its own flight and integration evidence. Library calls
can demonstrate conditions that no routed bundle has exercised.

The [operand ledger](variant-effects.csv.gz) identifies the object, file,
function, decision and operand. GCC gives credit for both independent
outcomes together, recorded as mask 3. The [remaining work](remaining.csv)
includes 3,225 conditions with no demonstrated outcome and 6,265 with just
one. No gaps were waived. Header instantiations across translation units
and the mock BPA are included. This is a compiler-level count and has a
different denominator from Rust's source conditions. Independent Class A/B
acceptance and cryptographic module certification are outside this evidence.

## What the eight tests verify

The [C test caller](../../../scripts/mcdc/variant_cases.c) uses production BSL
libraries and the mock BPA host. The [driver](../../../scripts/mcdc/variant_cases.py)
keeps assertions enabled and profiles only the libraries. Each group gets its
own process, policy provider state and decoded RFC 9173 Appendix A.1 fixture.

| Test | Expected behavior |
|---|---|
| `variant_ownership` | Compare all 64 pairings of integer limits, text, bytes and raw values. Copy, replace, move and destroy them. Equal bytes with different logical types stay distinct. |
| `variant_types` | Check omitted outputs and wrong-type conversions. Preserve existing output values when a conversion is refused. |
| `variant_wire` | Re-encode nine CBOR values byte for byte, including the signed maximum, negative values and empty bytes. Require a decoding error for the unsigned value 2⁶³. |
| `policy_correlation` | Check 514 rules in three correlation orders. For a shared correlation ID, vary the security context and service separately and together. Reject each incompatible pair. |
| `policy_options` | Request nine COSE options, then remove each option in turn. Verify the other eight after releasing the provider, including binary values with leading zeroes. |
| `policy_replacement` | Replace a rule by ID. The new operation must not inherit the earlier IV or key ID. |
| `policy_rejection` | Refuse eleven invalid security context 3 option sets and leave no selectable rule. |
| `policy_fallback` | Verify the missing-operation drop at application input and no action at convergence-layer output across three event configurations. |

[Case contributions](case-effects.csv) distinguish operands gaining any new
outcome, operands that one group alone would complete and completed pairs lost
if that group were removed. A group can be important for correctness even
when other tests provide every one of its coverage witnesses. Do not add
the individual group counts to infer total coverage.

## Qualification and provenance

* [778 baseline checks](tests.csv), [383 supplement cases](supplement.csv),
  [13 security groups](security/alma.csv), [10 flight groups](mission_cases/alma.csv)
  and [eight new groups](variant_cases/alma.csv)
  passed. This gives **1,192 scored cases** across the BSL build, seven
  demonstration profiles and six mission builds.
* [52 integration tests and 16 memory checks](controls.csv) passed separately.
  Valgrind reported zero errors across the [13 earlier](security/memory.csv),
  [10 flight](mission_cases/memory.csv) and [eight new](variant_cases/memory.csv)
  groups. In all, 47 memory checks ran.
* The [383 portable checks](parity.csv), [13 earlier groups](security/wsl.csv),
  [10 flight groups](mission_cases/wsl.csv) and [eight new groups](variant_cases/wsl.csv)
  matched on WSL using a private
  AlmaLinux loader. Only AlmaLinux counter data contribute to these scores.
  [Image hashes](variant_cases/hashes.json) bind the caller, jobs and libraries.
* [AlmaLinux 10.3](platform.txt) reported FIPS enabled and SELinux enforcing.
  This records host settings and does not attest each process's SELinux domain.
  See the [Rust native comparison](https://github.com/banderson777/bpsec-bplib-rust/tree/main/docs/assurance/native-98)
  for the separate startup and timing observations.

[Target](alma.txt) and [WSL](wsl.txt) input receipts match the
[source inventory](source.json.gz) of 7,842 tracked inputs and 31 gitlinks
at [44ae031](https://github.com/banderson777/bpsec-bplib-integration/commit/44ae0313648390e6865106eac9da8221a117ac06).
Changes through the pre-run public main [999800a](https://github.com/banderson777/bpsec-bplib-integration/commit/999800af99f45595f36d310abbe3c618e24cb210)
are confined to documentation and test tooling. The [acquisition overlay](overlay.sha256),
[caller](variant_cases/variant_cases.c.sha256) and [driver](variant_cases/variant_cases.py.sha256)
are checked separately.

## Verify or repeat

From the repository root with Python 3.10 or newer, run the following.
The [verifier](../../../scripts/mcdc/variant_report.py) checks the previous
layers, rejects cross-object masks and reconstructs every published table.

```bash
D=docs/assurance/flight-mcdc-98
sha256sum -c "$D/overlay.sha256"
(cd "$D" && sha256sum -c SHA256SUMS)
python3 -B scripts/mcdc/test_deltas.py
python3 -OB scripts/mcdc/test_security_report.py
python3 -OB scripts/mcdc/test_flight_report.py
python3 -OB scripts/mcdc/test_variant_report.py
python3 -B scripts/mcdc/variant_report.py "$D"
```

For a fresh acquisition, complete the [build and staging procedure](../flight-mcdc-95/README.md#source-identity-and-reproduction), [security cases](../flight-mcdc-96/README.md#run-the-new-cases)
and [flight cases](../flight-mcdc-97/README.md#verify-or-repeat) first. Use the same live libraries, compiler, environment and instrumentation
root. Run from the staged C source root. Set `TOOLS` to the current checkout,
`OUT` to the absolute build directory and `LAB` to your new evidence directory.

```bash
set -eu
cp "$TOOLS"/scripts/mcdc/variant_cases.{c,py} scripts/mcdc/
python3 -B scripts/mcdc/variant_cases.py "$OUT"
python3 -B scripts/mcdc/variant_cases.py "$OUT" "$LAB/variant_cases"
dest="$LAB/portable-variant/bsl"
mkdir -p "$dest"
cp "$OUT/variant_cases/"{variant_cases,jobs.json} "$dest/"
cp -L "$OUT/bsl/src/"libbsl_*.so.0 "$OUT/bsl/test/libbsl_test_utils.so.0" "$dest/"
for name in variant_{ownership,types,wire} policy_{correlation,options,replacement,rejection,fallback}
do
  GCOV_PREFIX="$LAB/mem/$name" valgrind --error-exitcode=76 --leak-check=full \
    --errors-for-leak-kinds=definite,indirect "$OUT/variant_cases/variant_cases" "$name"
done
```

Use the same [portable replay commands](../flight-mcdc-96/README.md#run-the-new-cases)
with `portable-variant` in place of `portable-security`. Generate the package
manifest on AlmaLinux before transfer. Save each host's CSV separately.
Keep the new acquisition separate from the committed evidence.

Original contributions are available under [Apache 2.0](../../../LICENSE).
Third-party components retain their licenses.
