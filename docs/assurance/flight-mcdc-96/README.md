<!-- SPDX-License-Identifier: Apache-2.0 -->
# BSL security policy and cryptographic processing

On 2027-01-01, 13 new groups demonstrated **73 additional BSL conditions**
on AlmaLinux 10.3. The component result rose from 1,012 to **1,085 of 11,021
(9.845%)**. There are 9,936 open conditions. All 1,174 scored checks passed
in the completed series. One earlier startup failed the lifecycle check.
See [qualification and repeatability](#qualification-and-repeatability).

## Where coverage improved

| BSL source | Before | After | Gain | Eligible |
|---|---:|---:|---:|---:|
| SamplePolicyProvider.c | 71 | 84 | 13 | 539 |
| CryptoInterface.c | 12 | 26 | 14 | 271 |
| KeyLoader.c | 0 | 20 | 20 | 67 |
| Variant.h | 156 | 180 | 24 | 2,545 |
| Mock BPA KeyStore.c | 25 | 27 | 2 | 188 |

The component includes the mock BPA library and repeated header instantiations.
Of the 73 additions, 47 are directly in the three policy, crypto and key-loader
files. [Per-file and profile counts](security-gains.csv) are by compiled
operand. Each of the seven linked demonstrations gained the same 73 conditions
when supplementing that profile's own evidence with the identical BSL objects.
The plain profile reached 1,125, packet, LTP, EPP, SPP and full reached 1,127
each, and PQ reached 1,128. These are separate totals over 11,021 operands.
The new calls do not establish that a five-node transfer traversed every path.

The [component ledger](security-effects.csv.gz) records object, file, line,
function, decision ordinal and operand. GCC records one bit per independent
outcome. Masks 0, 1 or 2 are incomplete. A mask of 3 demonstrates both
outcomes. The last column identifies cases contributing previously missing
bits. The [earlier supplement table](gains.csv) ends at the six policy parser
groups and the [linked comparison](security.csv) also stops there. Use
[security-gains.csv](security-gains.csv) for the final scores. Never merge
masks from different objects, even when line numbers coincide.

## What was exercised

The [native C caller](../../../scripts/mcdc/security_cases.c) runs one group
per process with assertions enabled. It uses the BSL test host and the same
seven instrumented BSL libraries. Test helpers receive no flight credit.

| Groups | Checks |
|---|---|
| `rule_match`, `rule_actions`, `rule_defaults` | Location, source and destination predicates, target and correlation selection, BIB/BCB verifier conflicts in either insertion order, separate targets and roles, unmatched defaults, drop reason and empty result on conflict |
| `gcm128`, `gcm192`, `gcm256` | AES-GCM round trips with a 257-byte payload and sequence AAD. Altered tag and altered AAD must each fail finalization. Negative cases have no output writer. |
| `mac`, `keys` | HMAC sequence and direct-buffer comparisons, invalid sizes and selectors, HKDF with SHA-256 and SHA-512, key wrap and unwrap, rejection of a changed wrapped key and a mismatched cipher key |
| `p256`, `p384`, `p521` | Generated ECDSA keys, separate public and signing handles, sequence signatures and rejection of a different message |
| `jwk`, `cose` | File and format errors, invalid or skipped entries, optional COSE parameters and imported symmetric keys. Compare a BSL tag with an independent call to OpenSSL EVP using the expected bytes. |

The EVP cross-check exercises a different API into the same provider family.
These are functional checks of the BSL integration. They do not qualify a
cryptographic module, certify FIPS operation for individual algorithms or
establish flight acceptance. The [platform record](platform.txt) shows
AlmaLinux 10.3, OpenSSL 3.5.10, GCC/gcov 14.4.1, FIPS enabled and SELinux
enforcing. It does not identify each process's SELinux domain.

## Qualification and repeatability

* [Baseline](tests.csv) covers 778 checks, including seven demonstration
  profiles and six non-demo mission builds. The [previous supplement](supplement.csv)
  contributed 383 cases in this run, including policy, durable storage and
  custody release. The 13 new groups take the total to **1,174**.
* The [52 ordinary integration tests and 16 BSL memory checks](controls.csv)
  passed. Valgrind also reported **zero errors** for all [13 new groups](security/memory.csv).
  These are separate controls, excluded from the MC/DC numerator.
* One [packet mission startup](first-packet.txt) reported two cFE synchronization
  warnings before BPNode initialized. It failed the lifecycle check. The scored
  repeat and ten more [independent starts](packet-repeats.csv) had no warnings
  or application exits. All used the same core and module hashes. The ten
  extra launches have separate counters and add no coverage. This observation
  remains a timing exception, with no cause established by the repeat.
* The [383 existing portable cases](parity.csv) and the 13 additional groups
  passed on both hosts. The [AlmaLinux](security/alma.csv) and [WSL](security/wsl.csv)
  receipts bind group names, input hashes, caller hashes and exit status.
  [Image hashes](security/hashes.json) include the shared libraries. WSL used
  the private AlmaLinux runtime. Only target counters enter the coverage score.

## Source identity

The [source inventory](source.json.gz) covers 7,842 tracked entries and 31
recursive gitlinks at [44ae031](https://github.com/banderson777/bpsec-bplib-integration/commit/44ae0313648390e6865106eac9da8221a117ac06).
The next public revision [a429974](https://github.com/banderson777/bpsec-bplib-integration/commit/a42997421679cd8a9d1dbdd0aeeae87fe75f814d)
added documentation and the [eight acquisition files](overlay.sha256).
Its production sources are identical. The staged header `sbn_types.h` uses
its Git blob. [Target](alma.txt) and [WSL](wsl.txt) input receipts match.
The [new C caller](security/security_cases.c.sha256) and
[driver](security/security_cases.py.sha256) have separate SHA-256 receipts.
No flight source, policy, custody guarantee or timer changed.

## Verify the evidence

Use Python 3.10 or newer from the repository root. The [new scorer](../../../scripts/mcdc/security_report.py)
reconstructs the masks, checks module identity, verifies the startup controls
and calls the original baseline and supplemental checkers.

```bash
D=docs/assurance/flight-mcdc-96
sha256sum -c "$D/overlay.sha256"
(cd "$D" && sha256sum -c SHA256SUMS)
python3 -B scripts/mcdc/test_deltas.py
python3 -OB scripts/mcdc/test_security_report.py
python3 -B scripts/mcdc/security_report.py "$D"
```

The [negative controls](../../../scripts/mcdc/test_security_report.py) reject
missing groups, failed callers, invalid or duplicate masks, altered host results
and memory errors. [Compiler checks](compiler.txt) use live GCC/gcov on AlmaLinux.

## Run the new cases

Follow the [baseline build and staging procedure](../flight-mcdc-95/README.md#source-identity-and-reproduction)
with a fresh scratch directory. Keep the current checkout at `TOOLS` and run
from the staged source root. Use the same GCC, OpenSSL dependencies, library
search path, build directory `OUT` and private loader tree `RUNTIME`. Keep the
groups in a separate evidence directory and use a fresh build for each campaign.

```bash
set -eu
cp "$TOOLS"/scripts/mcdc/security_cases.{c,py} scripts/mcdc/
python3 -B scripts/mcdc/security_cases.py "$OUT"
python3 -B scripts/mcdc/security_cases.py "$OUT" "$LAB/security"
mkdir -p "$LAB/portable-security/bsl"
cp "$OUT/security/"{security,jobs.json} "$LAB/portable-security/bsl/"
cp -L "$OUT/bsl/src/"libbsl_*.so.0 "$OUT/bsl/test/libbsl_test_utils.so.0" "$LAB/portable-security/bsl/"
for name in rule_match rule_actions rule_defaults mac keys gcm128 gcm192 gcm256 p256 p384 p521 jwk cose
do
  GCOV_PREFIX="$LAB/mem/$name" valgrind --error-exitcode=76 --leak-check=full \
    --errors-for-leak-kinds=definite,indirect "$OUT/security/security" "$name"
done
```

Run the following first on AlmaLinux. Transfer the resulting
`portable-security` directory including `hashes.json` to WSL. Repeat there
with an unused output filename and compare both CSV files byte for byte.

```bash
PYTHONPATH=scripts/mcdc python3 -B - "$LAB/portable-security" "$RUNTIME" "$LAB/host.csv" <<'PY'
import json, sys
from pathlib import Path
import portable
folder, runtime, result = map(Path, sys.argv[1:])
work = folder / 'bsl'
manifest = work / 'hashes.json'
if not manifest.exists():
    inputs = {p.name: portable.digest(p) for p in work.iterdir() if p.is_file()}
    manifest.write_text(json.dumps(inputs, sort_keys=True) + '\n')
portable.PROFILES95 = ['bsl']
portable.replay(folder.resolve(), runtime.resolve(), result)
PY
```

Original contributions are available under [Apache 2.0](../../../LICENSE).
Third-party components retain their own licenses.
