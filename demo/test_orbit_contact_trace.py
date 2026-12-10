"""Regression tests for two-peer attribution, custody identity, wait units and teardown exclusion."""
import csv
import json
import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

from orbit_contact_trace import NS, analyze, percentiles
from test_lunar_load import audit_custody_releases


class OrbitalTraceTest(unittest.TestCase):
    """Use small independent timelines with known socket and custody outcomes."""

    def test_attribution(self):
        """A failed peer lookup on ground still resolves via its unique local listener."""
        with tempfile.TemporaryDirectory() as path:
            run = Path(path)
            state = dict(kernel='test', logical_cpus=1, guest_memory_bytes=4096, tick_hz=100, start_ns=NS,
                         duration_seconds=1, per_source_offers_per_second=8, feed_batch=8)
            result = dict(offered=4, admitted_in_window=4, delivered_in_window=2, delivered_final=3,
                          verified=False, offer_to_delivery_ms={'p95':1}, payload_audit={}, sources={},
                          links={}, nodes={'5':{'final_custody':1},'6':{'final_custody':0}})
            (run/'window.json').write_text(json.dumps(state))
            (run/'result.json').write_text(json.dumps(result))
            (run/'samples.jsonl').write_text(json.dumps({'ns':5*NS}))
            (run/'node5.log').write_text(
                'BPTRACE 1100000000 accept id=33 src=10 created=0 seq=4\n'
                'EVS partial console writeBPTRACE 1500000000 close local=50000 peer=3001 reason=explicit_close\n'
                'EVS PoBPTRACE 3000000000 close local=50001 peer=3005 reason=pending_queue_full\n'
                'BPTRACE 3100000000 db_wait op=store ns=25000 rc=0\n')
            (run/'node6.log').write_text(
                'BPTRACE 2900000000 accept id=33 src=10 created=0 seq=4\n'
                'BPTRACE 3000010000 close local=3005 peer=0 reason=poll_error\n'
                'BPTRACE 4000000000 release id=33 sid=1 seq=2\n'
                'BPTRACE 5100000000 close local=3005 peer=0 reason=explicit_close\n')
            out = run/'reports'
            summary = analyze(run,out,3000)
            self.assertEqual(summary['close_counts'], {'5/pending_queue_full':1,'6/poll_error':1})
            self.assertEqual(summary['first_close']['6']['ns']-summary['first_close']['5']['ns'],10000)
            self.assertEqual(summary['db']['first_close_2s/5/db_wait/combined']['p95_us'],25)
            with (out/'custody-by-id.csv').open() as f:
                bundle, = csv.DictReader(f)
            self.assertEqual(bundle['primary_sequence'],'4')
            self.assertEqual(bundle['n5_release_count'],'0')
            self.assertEqual(bundle['n6_release_first_ns'],'4000000000')
            # Selecting an unrelated listener must not attribute a close to either peer.
            self.assertEqual(analyze(run,out,6000)['first_close'],{'5':None,'6':None})

    def test_post_stop_retention(self):
        """Require actual removal, a matching commit and nonempty forwarding custody evidence."""
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            record = ('BPTRACE 1 accept id=8 src=10 created=0 seq=1\n'
                      'BPTRACE 2 signal_received id=8 sid=3 seq=7 disp=1\n'
                      'BPTRACE 3 release_committed id=8 sid=3 seq=7\n')
            for node in range(1, 11):
                root = run / f'node{node}'
                root.mkdir()
                with closing(sqlite3.connect(root/'bplib-storage.db')) as db:
                    db.execute('CREATE TABLE bundle_data(bundle_id INTEGER,is_custodial INTEGER)')
                (run/f'node{node}.log').write_text(record if node <= 6 else 'BPTRACE 1 db_wait ns=5\n')
            self.assertTrue(audit_custody_releases(run))
            dbfile = run/'node5/bplib-storage.db'
            with closing(sqlite3.connect(dbfile)) as db:
                db.execute('INSERT INTO bundle_data VALUES(8,1)')
                db.commit()
            self.assertFalse(audit_custody_releases(run))
            with closing(sqlite3.connect(dbfile)) as db:
                db.execute('DELETE FROM bundle_data')
                db.commit()
            # A commit for a different custody sequence does not satisfy this signal.
            (run/'node5.log').write_text(record.replace('release_committed id=8 sid=3 seq=7',
                                                         'release_committed id=8 sid=3 seq=8'))
            self.assertFalse(audit_custody_releases(run))

    def test_wait_distribution(self):
        """Return null for unavailable observations and nearest-rank percentiles in microseconds."""
        self.assertIsNone(percentiles([])['max_us'])
        self.assertEqual(percentiles([2000,1000])['p95_us'],2.0)


if __name__=='__main__':
    unittest.main()
