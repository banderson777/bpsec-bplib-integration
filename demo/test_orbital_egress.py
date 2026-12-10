"""Regress the orbital queue, worker-occupancy, ground ingress and TCPCL transfer joins."""
import unittest

from orbital_egress import correlate, ground_timing
from saturation_probe import forwarding_backlogs, hop_arrivals


def item(seq, depth, ready=0):
    """Make a trace identity with an intentionally reused local storage ID."""
    return dict(src=10, created=50, seq=seq, id=8, admin=0, depth=depth, ready=ready, thread=4)


def transport(xfer):
    """Return fields emitted by one sender thread for the specified transfer."""
    return dict(thread=4, xfer=xfer)


class OrbitalTimingTest(unittest.TestCase):
    """Check exclusive queue-wait attribution and fail-closed handling of incomplete attempts."""

    def setUp(self):
        """Queue a second primary identity while the first is waiting for an ACK."""
        self.events = [
            (5, 'orb_enqueue', item(1, 1, 3)), (10, 'orb_worker', dict(active=1)),
            (11, 'orb_dequeue', item(1, 0)), (13, 'orb_send', transport(20)),
            (15, 'orb_enqueue', item(2, 1, 14)), (40, 'orb_ack', transport(20)),
            (42, 'orb_dequeue', item(2, 0)), (43, 'orb_send', transport(21)),
            (50, 'orb_ack', transport(21)), (51, 'orb_worker', dict(active=0)),
        ]
        self.ground = [(25, 'ground_worker', dict(active=1)),
                       (30, 'ground_read', dict(xfer=20, duplex=0)),
                       (32, 'ground_worker', dict(active=0)),
                       (45, 'ground_read', dict(xfer=21, duplex=1))]

    def test_sparse_hop_sequences(self):
        """Retries can skip BP sequences or repeat an identity without losing a file."""
        records = [(21, 10, 0, 12, 42), (19, 10, 0, 12, 42), (23, 10, 0, 17, 42),
                   (27, 10, 0, 21, 16), (14, 11, 0, 0, 42)]
        self.assertEqual(sorted(hop_arrivals(records, 10, 2)), [19, 23, 27])
        with self.assertRaises(ValueError):
            hop_arrivals(records, 10, 3)

    def test_forwarding_backlog(self):
        """Attribute a growing shared orbital backlog independently of staged source files."""
        snapshots = {}
        for node in (1, 2, 3):
            snapshots[node] = {t: {'offer': 14*t, 'admit': 10*t, f'{node}->5': 10*t,
                                    '5->6': 8*t, f'6->{node+6}': 8*t, 'deliver': 8*t}
                               for t in (40, 80, 120)}
        snapshots[4] = {t: {'offer': 40*t, 'admit': 10*t, '4->6': 10*t,
                             '6->10': 10*t, 'deliver': 10*t} for t in (40, 80, 120)}
        edges = forwarding_backlogs(snapshots)
        self.assertEqual(edges['5->6']['pending'], {40: 240, 80: 480, 120: 720})
        self.assertEqual(edges['5->6']['input_per_second'], 30)
        self.assertEqual([edge for edge in edges if edges[edge]['sustained']], ['5->6'])

    def test_boundaries(self):
        """Partition a real overlap and preserve separate identities despite the same storage ID."""
        first, second = rows = correlate(self.events)
        self.assertEqual((first['producer_wait'], first['worker_inactive'], first['other_active']), (2, 5, 1))
        self.assertEqual((second['queue'], second['prior_transfer'], second['other_active']), (27, 25, 2))
        ground_timing(rows, self.ground)
        self.assertEqual((first['ground_inactive_before_read'], first['ground_read_to_ack']), (12, 10))
        self.assertEqual((second['duplex'], second['ground_inactive_before_read']), (1, 2))

    def test_unmatched(self):
        """Missing queue events, incomplete transfers and foreign ACKs cannot produce a passing trace."""
        for skipped in (0, 2, 3, 5, 6, 8):
            with self.subTest(skipped=skipped), self.assertRaises(ValueError):
                correlate(self.events[:skipped] + self.events[skipped+1:])
        with self.assertRaises(ValueError):
            correlate(self.events[:5] + [(40, 'orb_ack', transport(99))] + self.events[6:])
        for events in (self.ground[:-1], [e for e in self.ground if e[1] == 'ground_read'],
                       self.ground[:3] + [(45, 'ground_read', dict(xfer=21, duplex=0))],
                       self.ground + [(55, 'ground_read', dict(xfer=21, duplex=1))]):
            with self.assertRaises(ValueError):
                ground_timing(correlate(self.events), events)


if __name__ == '__main__':
    unittest.main()
