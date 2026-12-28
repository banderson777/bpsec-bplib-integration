# NASA DIG requirements traceability

The [current C and Rust requirements review](standards-review.md) checks
the four Release 3 PDFs and identifies changes to these historical leads.
Consult its source exceptions before interpreting the extracted obligations.

See the [custody, security and convergence layer profile matrix](standards-profiles.md) for strict defaults, legacy peer configuration, test vectors and verified results.

Phase 4 evidence HSEC1 includes both RFC 9173 tag placements.
HCT2 includes the six native delivery and drain tests from December 15. Phase 5 evidence HCT1
covers custody wire format. Phase 6 evidence HCT2 covers native retention
and release. The [test runbook](hdtn-native.md) distinguishes archived
HDTN results from tests with the local extension. The 13 linked DIG rows
retain the original obligations and page numbers.

Four additional transport rows link to LTP1 and EPP1 in the current
profile matrix. These replace automated candidate matches with limited
host evidence. See the [packet tests](epp.md) and [LunaNet service assessment](lunanet-v5.md).
LTP session management and cancellation remain separate obligations.

[Requirement matrix](dig-requirements-trace.csv) for the four supplied Preliminary Release 3 DIG documents. Each row identifies a requirement and its physical PDF page. L3–L5 are dated December 12, 2025 and L6 January 28, 2026.

The matrix indexes 964 distinct recommendations. Source text was extracted by identifier and may omit text continuing across page breaks. Consult the original clause for conditions, exceptions, rationale and allocation. The two file columns use paths relative to their respective repository roots. The C baseline is fba13de with its pinned bplib, BPNode and BSL revisions. The Rust baseline is 8812b3b.

Most file references identify 30-line source or test passages selected by shared terminology weighted by rarity. They are inspection leads. A blank means no candidate was selected. Neither a match nor a blank establishes implementation status. Destination custody entries incorporate the role-specific review in the Rust conformance document. Final disposition for each other item requires role allocation, inspection of the actual call path, and test evidence for each applicable implementation.

The 18 Level 3 service rows now have individual review dispositions. Their code columns identify implementation or test evidence where available. A blank on these rows means that this pass identified no direct evidence. Service configuration, management operations and end-user controls can require evidence outside the node executables. Security rows refer to the configured five-node lab profile. Existing evidence is summarized in the Rust conformance document. This pass reviewed sources and existing results without executing new tests.
