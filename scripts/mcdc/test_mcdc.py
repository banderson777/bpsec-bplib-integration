# SPDX-License-Identifier: Apache-2.0
"""Independent compiler controls and scorer rejection cases."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import report
from score import aggregate,tally


class Controls(unittest.TestCase):
    """Qualify the campaign's GCC observations on the host used to collect them."""

    def test_gcc_short_circuit(self):
        """Require all three AND paths and reject each one-path deletion."""
        with tempfile.TemporaryDirectory() as temp:
            work=Path(temp)
            src=work/'bpnode/fsw/src'
            src.mkdir(parents=True)
            code=src/'control.c'
            code.write_text("""/* Independent two-condition challenge with a simple truth oracle. */
int main(int argc,char **argv) {
    if (argv[1][0]=='1' && argv[1][1]=='1') return 1;
    return 0;
}
""")
            subprocess.run(['gcc','-O0','--coverage','-fprofile-abs-path','-fcondition-coverage',
                            '-fprofile-update=atomic','-c',code,'-o','control.o'],cwd=work,check=True)
            subprocess.run(['gcc','--coverage','control.o','-o','control'],cwd=work,check=True)
            note=work/'control.gcno'
            masks=[]
            with patch.object(report,'SRC',work):
                initial=report.read_gcno(note)
                site,=initial
                self.assertEqual((site[-1],initial[site]),(2,0))
                for text in ('01','10','11'):
                    env={k:v for k,v in os.environ.items() if not k.startswith('GCOV_')}
                    result=subprocess.run([work/'control',text],cwd=work,env=env)
                    self.assertEqual(result.returncode,int(text=='11'))
                    counts=work/'control.gcda'
                    masks.append(report.read_gcno(note,counts)[site])
                    counts.rename(work/(text+'.gcda'))
                self.assertEqual(tally(masks[0]|masks[1]|masks[2],2),(2,4))
                for i in range(3):
                    self.assertLess(tally(masks[i]|masks[(i+1)%3],2)[0],2)
                with self.assertRaises((ValueError,subprocess.CalledProcessError)):
                    report.read_gcno(note,code)

    def test_bad_shape(self):
        """Reject contradictory counts, repeated operands and illegal indices."""
        for count,covered,indices in [(3,2,[0]),(4,4,[1]),(4,2,[1,1]),(4,3,[2]),(4,3,[-1])]:
            with self.assertRaises(ValueError):
                report.mask(dict(count=count,covered=covered,not_covered_true=indices,
                                 not_covered_false=[]))

    def test_provenance(self):
        """Never combine complementary single outcomes from different translation units."""
        data=dict(objects=[dict(object='a',sha256='x'),dict(object='b',sha256='x')],
                  tests={'case':dict(effects={'0':dict(masks=[[0,1]]),'1':dict(masks=[[0,2]])})})
        merged=aggregate(data,['case'])
        self.assertEqual([tally(bits,1)[0] for bits in merged.values()],[0,0])

    def test_outcome_index(self):
        """Keep false and true independent even when both terms have one outcome."""
        width,bits=report.mask(dict(count=4,covered=2,not_covered_true=[1],not_covered_false=[0]))
        self.assertEqual((bits,tally(bits,width)),(6,(0,2)))


if __name__=='__main__':
    unittest.main()
