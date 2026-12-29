# Source provenance and licenses

The root Apache-2.0 LICENSE applies to local integration additions. Each upstream
component retains its own copyright headers, licenses and notices. Retain those
files when redistributing source or binary packages.

## Unibo-BP interoperability patch

The [TCPCL progress patch](patches/unibo-tcpcl-progress.patch) is for the
separate [Unibo-BP test peer at 756a2e8e](https://gitlab.com/unibo-dtn/unibo-bp/-/tree/756a2e8eff9b2f1da568e59c02588e9d1ac9f964).
The upstream TCPCLA sources are copyright Alma Mater Studiorum, University
of Bologna. The patch including its ACK helper is provided under
[GPL-3.0-or-later](https://gitlab.com/unibo-dtn/unibo-bp/-/blob/756a2e8eff9b2f1da568e59c02588e9d1ac9f964/LICENSE).
It is applied to a separate test installation and is not linked to BPNode.
See the [qualification and reproduction steps](docs/alma-tcpcl-progress.md).

## Changes to NASA code

The optional [HDTN CCSDS patch](patches/hdtn-ccsds.patch) and
[TCPCLv4 client identity patch](patches/hdtn-mtls.patch) each apply to
[NASA HDTN f92cec5](https://github.com/nasa/HDTN/tree/f92cec5cad507cb69a3a05188334ba29ffdbbf5e).
They are distributed separately from the six pinned forks. Retain the
[upstream Apache-2.0 license and notices](https://github.com/nasa/HDTN/blob/f92cec5cad507cb69a3a05188334ba29ffdbbf5e/LICENSE.md).
See the [CCSDS changes](docs/hdtn-native.md) and the
[mutual TLS changes and tests](docs/alma-hdtn-mtls.md).

The [independent Apache-2.0 HDTN fork](https://github.com/banderson777/HDTN/tree/8656d924f853ebf1f2ff4c9c393f7953e8767ddf)
includes both changes and retains the NASA notices. Use either that
revision or a clean upstream checkout with both patches applied once.

The December 15 integration merges [BSL 3f5dbe8](https://github.com/NASA-AMMOS/BSL/commit/3f5dbe836)
and [cFS db65691](https://github.com/nasa/cFS/commit/db65691b9).
See the [validation results](docs/standards-profiles.md).

This inventory covers the six NASA and NASA-AMMOS forks in the C integration verified in December 2026. Each comparison shows the complete tracked difference from the upstream revision included in the build to the pinned fork revision. The integration repository contains the lab harness, documentation and cross-component acceptance tests.

| Component | Integration branch | Changes in the fork | Complete upstream comparison |
| --- | --- | --- | --- |
| [BPLib](https://github.com/nasa/bplib) | [`native-custody-signal-retry`](https://github.com/banderson777/bplib/tree/native-custody-signal-retry) | Six-extension protected custody ingress, storage and block-write safety, [custody send timing](docs/custody-send-timing.md) and release, [bounded numeric CCS collections](docs/rust-custody.md), duplicate handling, IPN decoding, report collection and egress tracing. | [Diff against c5fb8358](https://github.com/banderson777/bplib/compare/c5fb8358dd99149aa7ba463ed416d76049521a3a...2ff9db7e8cf5f70a33aae6745faeb71618d28c48) |
| [BPNode](https://github.com/nasa/bp) | [`native-idle-poll`](https://github.com/banderson777/bp/tree/native-idle-poll) | Native endpoint security and restart teardown, [TCPCL worker scheduling and send feedback](docs/custody-send-timing.md), custody windows, source pacing, report collection and multi-node mission scenarios. | [Diff against c9cc1dd9](https://github.com/banderson777/bp/compare/c9cc1dd9adfe788fe8df4c63ed6ee6b5d6afb668...34cde810b088a2b94f751e57cd3d05a8d7f0a70a) |
| [BSL](https://github.com/NASA-AMMOS/BSL) | [`native-upstream-sync`](https://github.com/banderson777/BSL/tree/native-upstream-sync) | RFC 9173 authentication checks, allocation-failure recovery, key and buffer contracts, and Jansson compatibility. | [Diff against 3f5dbe83](https://github.com/banderson777/BSL/compare/3f5dbe836dfe2d32091c18d16e90982d82e0b416...360b8ff764f542f5a573af5127a9c17b92b1fa78) |
| [cFS bundle](https://github.com/nasa/cFS) | [`native-upstream-sync`](https://github.com/banderson777/cFS/tree/native-upstream-sync) | Mission integration and dependency pins for the tested cFE and OSAL forks. | [Diff against db65691b](https://github.com/banderson777/cFS/compare/db65691b9d894c6243e383a52db10d03b62e7d41...38dc9735b34a5746c24b6d2cb1127f9450e75f34) |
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
