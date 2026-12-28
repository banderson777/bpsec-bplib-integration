# SPDX-License-Identifier: Apache-2.0
"""Require passing C and Rust test names for each bounded standards checkpoint."""
import argparse
import csv
from pathlib import Path
import re


# These IDs cover specific observations, not all conditions in the source text.
# A semicolon separates independently required tests, never alternatives.
GATES = [
    ('primary', 'RFC 9171 4.2.2, 4.3.1', 'CRC encoding and integrity checks',
     'crc_regression;cbor_bounds_regression',
     'accepts_crc16_primary_and_crc32c_payload;primary_crc_matches_fixture_and_rejects_changed_primary_block',
     '6.06092 6.06150 6.06230 6.27300', 'Full rejection reasons and security-block exceptions'),
    ('canonical', 'RFC 9171 4.3.2', 'Canonical block shape and optional CRC',
     'cbor_bounds_regression;crc_regression',
     'legacy_payload_crc_is_optional_and_must_match_its_array_length;payload_crc_matches_fixture_and_rejects_corruption',
     '6.06180 6.06200 6.06210 6.27320 6.27330 6.27370 6.27400', 'Exact disposition for each malformed block'),
    ('extensions', 'RFC 9171 4.4, 5.6', 'Extension actions and bounded reception',
     'bpnode_ingress_regression;cbor_bounds_regression',
     'rejects_duplicate_singletons_at_reception_and_transit;local_delivery_honors_unknown_block_action_and_validates_custody',
     '6.06240 6.06250 6.06260 6.06270 6.06280', 'C singleton tests in components.csv. Verify reason codes end to end'),
    ('identity', 'RFC 9171 4.2.5 and RFC 9758', 'Null identity and IPN normalization',
     'bsl_boundary;endpoint_security_regression',
     'normalizes_ipn_allocator_encodings;bpsec::boundary_tests::null_report_destination_survives_protected_forwarding_without_generating_reports',
     '6.06102 6.27490', 'Full allocator, LocalNode, service and authority assignments'),
    ('lifetime', 'RFC 9171 4.4.2–3, 5.5, 5.10', 'Age, hop and lifetime behavior',
     'storage_error_discard_expired_regression;storage_recovery_regression',
     'checks_lifetime_for_timestamped_and_age_based_bundles;bpsec::tests::plain_forwarding_applies_age_and_hop_limits',
     '5.00197 6.27500 6.27520', 'Clock error, extension order and every deletion path'),
    ('reports', 'RFC 9171 6.1.1 and CCSDS 734.6-O-1', 'Report checks and authenticated archive handling',
     'endpoint_security_regression;bpnode_ingress_regression',
     'verifies_report_source_before_publication;tests::expiration_report_reaches_archive_over_tcpcl',
     '', 'C report generation, storage and complete compressed reporting are open'),
    ('bib', 'RFC 9172 3.6, 3.9 and RFC 9173 3', 'Integrity protection and checking',
     'video_security_regression;endpoint_security_regression',
     'bib::tests::verifies_rfc9173_simple_integrity_bundle;independent_rfc9173_scope_seven_vectors',
     '3.00090 3.00180 5.01105 5.01160 5.01165 5.01170 5.01175', 'Other targets, identities and mission key policy'),
    ('bcb', 'RFC 9172 3.9 and RFC 9173 4', 'Confidentiality, tag handling and combined processing',
     'video_security_regression;bsl_boundary;endpoint_security_regression',
     'gcm_iv_lengths_with_detached_and_appended_tags;combined_gcm_iv_lengths_authenticate_both_targets',
     '3.00080 4.00740 5.01120 5.01130 5.01149', 'Key management, provider qualification and all policy combinations'),
    ('tcp', 'RFC 9174 4–6', 'Session setup, segmentation, cumulative ACK and transfer length',
     'tcp_cla_regression;tcp_queue_regression;tcpclv4_chain_smoke',
     'reassembles_multiple_segments_and_enforces_the_cumulative_limit;segmented_sender_checks_cumulative_acknowledgements;single_segment_checks_ack_id_and_length',
     '6.15291', 'Session termination and all extension error handling'),
    ('size', 'CCSDS 734.20-O-1 3.6', '10 MiB encoded transfer and configured limit plus one',
     'tcp_cla_regression', 'forwards_ten_mib_encoded_bundle_and_rejects_one_extra_byte',
     '3.00060', 'C transport only. Prove full-size decode, storage and forwarding in the selected mission'),
    ('custody', 'CCSDS 734.6-O-1 3–4', 'CCS collections, bounds and disposition handling',
     'custody_regression;storage_ccs_parse_regression;storage_ccs_sender_regression',
     'independent_ccsds_collections;rejects_duplicate_dispositions_and_range_overflow;decodes_accepted_and_refused_ranges_without_expanding_gaps',
     '6.08390 6.08391 6.08393 6.08395 6.08397 6.08401 6.08465 6.26310', 'All BSID allocation policies and non-lab status dispositions'),
    ('durability', 'CCSDS 734.6-O-1 4.3', 'Durable admission, rollback, duplicate handling and replay',
     'demo_delivery_regression;custody_admission_regression;storage_durability_regression;storage_recovery_regression;storage_group_regression',
     'downstream_refusal_preserves_custody_across_restart;storage_failure_does_not_return_a_custody_record;host_custody::tests::release_batch_rolls_back_if_a_member_fails',
     '3.00010 3.00020 4.00250 4.00260 6.08630', 'Power removal and all destination roles including application acceptance'),
    ('ltp', 'RFC 5326 6 and CCSDS 734.1-B-1', 'Red data, loss, checkpoint recovery, credit and cancellation',
     'ltp_regression;ltp_reply_regression',
     'ltp::tests::report_gap_bounds;ltp::tests::overlap_bound_and_cancel;ltp::tests::missing_report_repeats_the_checkpoint;ltp::tests::link_report_cannot_release_a_custody_offer',
     '5.00172 6.15161 6.15201 6.15221 6.15235 6.15241', 'All session indications, simultaneous contact-stop outcomes and resource release'),
    ('epp', 'CCSDS 133.1-B-3 3–4, 734.1 B2 and 734.20 B2.1.6', 'Packet boundaries and correct service selection',
     'epp_regression;epp_custody_regression',
     'epp::tests::boundaries;epp::tests::fixed_headers_idle_and_protocol_selection;epp::tests::vectored_packets_match_reference',
     '5.00173 6.15271', 'Physical link, managed SDLP and flight adapter acceptance'),
]


def checks(c_log, rust_log):
    """Read fresh native logs without accepting filtered, partial or failed suites."""
    c_text = c_log.read_text()
    rust_text = rust_log.read_text()
    c = re.findall(r'Test\s+#\d+:\s+(\w+)\s+\.*\s*Passed\b', c_text)
    rust = re.findall(r'^test (\S+) \.\.\. ok$', rust_text, re.M)
    totals = re.findall(r'^test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;', rust_text, re.M)
    if (len(c) < 51 or len(set(c)) != len(c)
            or f'100% tests passed, 0 tests failed out of {len(c)}' not in c_text
            or len(rust) < 327 or len(rust) != sum(int(n) for n, _ in totals)
            or 'FAILED' in rust_text or 'error:' in rust_text):
        raise ValueError('incomplete or failing suite')
    groups = re.split(r'^ +Running (?:unittests )?(\S+) \([^\n]+\)$', rust_text, flags=re.M)
    named = [(target, name) for target, log in zip(groups[1::2], groups[2::2])
             for name in re.findall(r'^test (\S+) \.\.\. ok$', log, re.M)]
    if len(named) != len(rust):
        raise ValueError('missing Cargo binary identity')
    if len(set(named)) < 317:
        raise ValueError('missing Rust tests or unexpected duplicate names')
    return [('integration', name) for name in c], sorted(set(named))


def verify(c, rust):
    """Reject a stale selector or missing behavioral witness in either implementation."""
    for key, _, _, c_names, r_names, _, _ in GATES:
        for side, names, observed in [('C', c_names, c), ('Rust', r_names, rust)]:
            missing = set(names.split(';')) - observed
            if missing:
                raise ValueError(f'{key}: {side} missing {sorted(missing)}')



def components(file):
    """Read the native component report and require both singleton control assertions."""
    text = file.read_text()
    cases = dict(re.findall(r'Test\s+#(\d+):\s+(coverage-[\w-]+)\s+\.*\s*Passed\b', text))
    totals = re.findall(r'(?m)^(\d+): \[  END\]\s+\d+ SUMMARY\s+TOTAL::(\d+)\s+PASS::(\d+)\s+FAIL::0\b', text)
    if len(cases) != 39 or '100% tests passed, 0 tests failed out of 39' not in text:
        raise ValueError('component coverage')
    if not re.search(r'ValidateBundle_CustodySin\w*\s+TOTAL::2\s+PASS::2\s+FAIL::0\b', text):
        raise ValueError('C singleton positive or negative control missing')
    if any(a != b or i not in cases for i, a, b in totals):
        raise ValueError('component totals')
    return [(name, next((a for j, a, _ in totals if i == j), '')) for i, name in cases.items()]


def component_report(output, *profiles):
    """Keep the two profiles separate even when they run the same component."""
    with (output/'components.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['profile','passed component','reported assertions'])
        for profile, path in zip(('default', 'ltp-epp'), profiles, strict=True):
            w.writerows((profile, name, count) for name, count in components(path))


def export(folder, c, rust):
    """Export a replayable named test inventory and constrained crosswalk."""
    verify({name for _, name in c}, {name for _, name in rust})
    folder.mkdir(exist_ok=True, parents=True)
    with (folder/'tests.csv').open('w', newline='') as out:
        writer = csv.writer(out, lineterminator='\n')
        writer.writerow(['implementation', 'target', 'passing test'])
        for side, names in [('C', c), ('Rust', rust)]:
            writer.writerows((side, target, name) for target, name in sorted(names))
    with (folder/'standards.csv').open('w', newline='') as out:
        writer = csv.writer(out, lineterminator='\n')
        writer.writerow(['checkpoint', 'reference', 'bounded behavior', 'C checks', 'Rust checks',
                         'related DIG suffixes', 'still to verify'])
        writer.writerows(GATES)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ('ctest', 'cargo', 'default', 'packet', 'output'):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    export(args.output, *checks(args.ctest, args.cargo))
    component_report(args.output, args.default, args.packet)
