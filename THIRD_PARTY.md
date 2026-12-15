# Source provenance and licenses

The root Apache-2.0 LICENSE applies to local integration additions. Each upstream
component retains its own copyright headers, licenses and notices. Retain those
files when redistributing source or binary packages.

## Changes to NASA code

The optional [HDTN patch](patches/hdtn-ccsds.patch) applies to
[NASA HDTN f92cec5](https://github.com/nasa/HDTN/tree/f92cec5cad507cb69a3a05188334ba29ffdbbf5e).
It is distributed separately from the six pinned forks. Retain the
[upstream Apache-2.0 license and notices](https://github.com/nasa/HDTN/blob/f92cec5cad507cb69a3a05188334ba29ffdbbf5e/LICENSE.md).
See the [change description and tests](docs/hdtn-native.md).

The December 15 integration candidate merges [BSL 3f5dbe8](https://github.com/NASA-AMMOS/BSL/commit/3f5dbe836)
and [cFS db65691](https://github.com/nasa/cFS/commit/db65691b9).
See the [candidate results](docs/standards-profiles.md). The comparison
links below record the previous published baseline for those two forks.

This inventory covers the six NASA and NASA-AMMOS forks in the C integration verified in December 2026. Each comparison shows the complete tracked difference from the upstream revision included in the build to the pinned fork revision. The integration repository contains the lab harness, documentation and cross-component acceptance tests.

| Component | Integration branch | Changes in the fork | Complete upstream comparison |
| --- | --- | --- | --- |
| [BPLib](https://github.com/nasa/bplib) | [`native-custody-signal-retry`](https://github.com/banderson777/bplib/tree/native-custody-signal-retry) | Six-extension protected custody ingress, storage and block-write safety, [custody send timing](docs/custody-send-timing.md) and release, [bounded numeric CCS collections](docs/rust-custody.md), duplicate handling, IPN decoding, report collection and egress tracing. | [Diff against c5fb8358](https://github.com/banderson777/bplib/compare/c5fb8358dd99149aa7ba463ed416d76049521a3a...2ff9db7e8cf5f70a33aae6745faeb71618d28c48) |
| [BPNode](https://github.com/nasa/bp) | [`native-idle-poll`](https://github.com/banderson777/bp/tree/native-idle-poll) | Native endpoint security and restart teardown, [TCPCL worker scheduling and send feedback](docs/custody-send-timing.md), custody windows, source pacing, report collection and multi-node mission scenarios. | [Diff against c9cc1dd9](https://github.com/banderson777/bp/compare/c9cc1dd9adfe788fe8df4c63ed6ee6b5d6afb668...34cde810b088a2b94f751e57cd3d05a8d7f0a70a) |
| [BSL](https://github.com/NASA-AMMOS/BSL) | [`native-upstream-sync`](https://github.com/banderson777/BSL/tree/native-upstream-sync) | RFC 9173 authentication checks, allocation-failure recovery, key and buffer contracts, and Jansson compatibility. | [Diff against e8aa0cb1](https://github.com/banderson777/BSL/compare/e8aa0cb1a1cb4c0a413dd007e1a5c336b2ec6261...556f588b37841faa1b9d90ac224d4518dc8ecd34) |
| [cFS bundle](https://github.com/nasa/cFS) | [`native-upstream-sync`](https://github.com/banderson777/cFS/tree/native-upstream-sync) | Mission integration and dependency pins for the tested cFE and OSAL forks. | [Diff against 91e78332](https://github.com/banderson777/cFS/compare/91e78332e3ce88cbd08978deced0f5bb3a01a6bf...64df8fe6ffce897d37d01de8c816a72032ba2346) |
| [cFE](https://github.com/nasa/cFE) | [`native-upstream-sync`](https://github.com/banderson777/cFE/tree/native-upstream-sync) | Per-process RAM mount selection for isolated native nodes and directory creation for generated headers. | [Diff against a80ef819](https://github.com/banderson777/cFE/compare/a80ef81915c076bf3f820f06ec860723adb6cd3f...724fc6aa7becc21bce475ed37aa5c3b8c61019c0) |
| [OSAL](https://github.com/nasa/osal) | [`native-task-publication`](https://github.com/banderson777/osal/tree/native-task-publication) | Task startup waits for ID publication when a child outruns its creator. Includes the task-registration regression test. | [Diff against 0649c747](https://github.com/banderson777/osal/compare/0649c747e5aa739ca99467a89d7957ff7042b02a...4558fd324200e3494e8afb032345859e220f1a44) |

[Verified build, merge pins and acceptance results](README.md#december-10-upstream-merge-and-acceptance-results).

BSL recursively includes QCBOR, m-lib and Unity. The cFS bundle recursively includes
OSAL, PSP, scheduler and other NASA components and tools. Their license/notice
files remain in their respective source directories. DEPENDENCIES.lock.json records
the exact source commits; .gitmodules records clone locations.

The optional unmodified BSL-docs, external topology references and standalone OSAL
working copy are not required for the published native integration. Their original
upstreams and local base commits are retained in the publication inventory.
