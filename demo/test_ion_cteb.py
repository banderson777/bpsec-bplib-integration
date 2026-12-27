# SPDX-License-Identifier: Apache-2.0
"""Protect the post-fix acceptance gate and its separate upstream control."""
import json
from pathlib import Path
import unittest

import cbor2
from report_ion_cteb import validate, verify_control
from secure_relays import check_cteb


class CustodyForwarding(unittest.TestCase):
    """Exercise the wire comparison independently of the endpoint's own validation."""

    def test_offer(self):
        """Reject wrong owners, sequence data, duplicates, missing blocks, flags and CRCs."""
        body = cbor2.dumps([17, 71, [2, [10, 0]]])
        block = [13, 2, 1, 2, body, bytes(4)]
        frame = cbor2.dumps([[], block])
        row = {}
        check_cteb(frame, frame, row)
        self.assertEqual(row, {'cteb_checks': 1})
        for change in ([], [block, block], [[13, 2, 0, 2, body, bytes(4)]],
                       [[*block[:5], b'0123']], [[*block[:4], cbor2.dumps([17, 71, [2, [16, 0]]]), bytes(4)]],
                       [[*block[:4], cbor2.dumps([18, 71, [2, [10, 0]]]), bytes(4)]]):
            with self.assertRaisesRegex(ValueError, 'custody transfer block changed'):
                check_cteb(frame, cbor2.dumps([[], *change]), {})
        with self.assertRaisesRegex(AssertionError, 'source custody block'):
            check_cteb(cbor2.dumps([[], block, block]), frame, {})

    def test_grid(self):
        """A wrapped path must never substitute for a missing or failed direct path."""
        root = Path(__file__).resolve().parents[1]/'docs'
        rows = [json.loads(line) for line in (root/'alma-ion-cteb.jsonl').read_text().splitlines()]
        stats, cells = validate(rows)
        self.assertEqual(len(stats), 687)
        self.assertEqual(len(cells), 240)
        self.assertEqual(sum(c['direct_custody'] == 'pass' for c in cells), 85)
        self.assertEqual(sum(c['link_loss_pass'] == 'direct' for c in cells), 80)
        self.assertEqual(sum(c['opaque_control'] == 'pass' for c in cells), 33)
        direct = next(r for r in rows if r['run'] == 'iondirect')
        for change in (dict(opaque=True), dict(cteb_checks=31), dict(changed_cteb=True),
                       dict(wrong_ccs_rejected=False), dict(ion_refusals=[]), dict(error='timeout')):
            with self.assertRaises(AssertionError):
                validate([dict(r, **change) if r is direct else r for r in rows])
        with self.assertRaises(AssertionError):
            validate([r for r in rows if r is not direct])
        control = json.loads((root/'alma-ion-control.json').read_text())
        verify_control(control)
        control[0]['pending'][0] = 0
        with self.assertRaises(AssertionError):
            verify_control(control)


if __name__ == '__main__':
    unittest.main()
