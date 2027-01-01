# SPDX-License-Identifier: Apache-2.0
"""Exercise the supplemental evidence checks with copies of the acquired data."""
import copy
from pathlib import Path
import shutil
import tempfile
import unittest

from security_report import collect, controls, deltas

REPORT = Path(__file__).resolve().parents[2]/'docs/assurance/flight-mcdc-96'


class SecurityLedger(unittest.TestCase):
    """Ensure the scorer rejects incomplete, inconsistent or misattributed observations."""

    def setUp(self):
        """Read the actual two inventories for each test without changing the recorded evidence."""
        self.baseline = deltas.read(REPORT/'data/bsl-security.json.gz')
        self.groups = deltas.read(REPORT/'security/bsl.json.gz')

    def test_inventory(self):
        """A missing action case or a failed key import invalidates the whole supplement."""
        collect(self.groups,self.baseline)
        for key in ['rule_actions','jwk','cose']:
            changed = copy.deepcopy(self.groups)
            if key=='rule_actions':
                del changed['tests'][key]
            else:
                changed['tests'][key]['exit'] = 1
            with self.assertRaises(ValueError):
                collect(changed,self.baseline)

    def test_operands(self):
        """Reject duplicate, zero or oversized masks and negative site or object indices."""
        for problem in ['repeat','zero','wide','site','object']:
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                changed = copy.deepcopy(self.groups)
                effects = changed['tests']['gcm256']['effects']
                index = next(i for i in effects if effects[i]['masks'])
                masks = effects[index]['masks']
                site = masks[0][0]
                if problem=='repeat':
                    masks.append(masks[0])
                elif problem=='site':
                    masks[0][0] = -1
                elif problem=='object':
                    effects['-1'] = effects.pop(index)
                elif problem=='zero':
                    masks[0][1] = 0
                else:
                    masks[0][1] = 4**changed['objects'][int(index)]['sites'][site][-1]
                collect(changed,self.baseline)

    def test_host_and_memory(self):
        """Changing a host result or reporting a memory error must block coverage credit."""
        controls(REPORT,self.groups)
        for name in ['wsl.csv','memory.csv']:
            with tempfile.TemporaryDirectory() as tmp:
                sec = Path(tmp)/'security'
                shutil.copytree(REPORT/'security',sec)
                path = sec/name
                lines = path.read_text().splitlines()
                fields = lines[1].split(',')
                fields[lines[0].split(',').index('exit' if name=='wsl.csv' else 'errors')] = '1'
                lines[1] = ','.join(fields)
                path.write_text('\n'.join(lines)+'\n')
                with self.assertRaises(ValueError):
                    controls(Path(tmp),self.groups)


if __name__=='__main__':
    unittest.main()
