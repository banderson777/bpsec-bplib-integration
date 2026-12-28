# SPDX-License-Identifier: Apache-2.0
"""Exercise TCPCL renewal boundaries without opening any network ports."""

import asyncio
import struct
import unittest
from unittest.mock import patch

import cbor2

import contact


class Peer:
    """Collect messages written by the active session."""

    def __init__(self):
        """Use a real async queue for exact message order."""
        self.messages = asyncio.Queue()

    def write(self, data):
        """Record a complete write."""
        self.messages.put_nowait(data)

    async def drain(self):
        """Allow the receiver to run."""
        await asyncio.sleep(0)

    async def read(self):
        """Fail promptly if the expected frame is missing."""
        return await asyncio.wait_for(self.messages.get(), 1)


class Renewal(unittest.IsolatedAsyncioTestCase):
    """Verify the last transfer is acknowledged before handing the queue to a new session."""

    async def exercise(self, custody):
        """Wait for a CCS only on a custodial contact and retain the next bundle."""
        switch = contact.Switch(40000, 4, {})
        switch.t0 = contact.clock()
        sock = asyncio.StreamReader()
        peer = Peer()
        eid = b"ipn:20.0"
        hello = b"dtn!\x04\x00"
        sock.feed_data(hello + struct.pack("!BHQQH", 7, 0, 16384, 17000, len(eid)) + eid + bytes(4))
        queue = switch.out[contact.channel(2, True, 10)]
        for data in (b"one", b"two"):
            queue.put_nowait((data, 1, contact.clock()))
        with patch.multiple(contact, INDEPENDENT=True, CUSTODY=custody, ROVER_RENEW_S=0):
            run = asyncio.create_task(switch.session(2, True, 10, sock, peer))
            self.assertEqual(await peer.read(), hello)
            self.assertEqual((await peer.read())[0], 7)
            self.assertTrue((await peer.read()).endswith(b"one"))
            sock.feed_data(struct.pack("!BBQQ", 2, 3, 0, 3))
            if custody:
                await asyncio.sleep(0.01)
                self.assertTrue(peer.messages.empty())
                wire = cbor2.dumps([[7, 2, 0, [2, [10, 0]]], [1, 1, 0, 0, b"reply"]])
                sock.feed_data(struct.pack("!BBQIQ", 1, 3, 8, 0, len(wire)) + wire)
                self.assertEqual((await peer.read())[0], 2)
            self.assertEqual(await peer.read(), bytes([5, 0, 0]))
            sock.feed_data(bytes([5, 1, 0]))
            await asyncio.wait_for(run, 1)
            self.assertEqual(queue.get_nowait()[0], b"two")
            self.assertEqual(switch.events["renewed_10"], 1)
            self.assertFalse(switch.live)

    async def test_custody(self):
        """A transport ACK alone cannot close a duplex custody session."""
        await self.exercise(True)

    async def test_transport_only(self):
        """No reverse BP traffic is required after the transport ACK."""
        await self.exercise(False)

    async def test_profile_mismatch(self):
        """Reject missing or unexpected CTEs even on protected media."""
        switch = contact.Switch(40000, 4, {})
        switch.t0 = contact.clock()
        primary = [7, 0, 0, [2, [50, 1]], [2, [10, 1]]]
        for custody in (True, False):
            wire = cbor2.dumps([primary, [11], [12], *([] if custody else [[13]]), [1, 1, 0, 0, bytes(48)]])
            with patch.multiple(contact, INDEPENDENT=True, CUSTODY=custody):
                with self.assertRaisesRegex(AssertionError, "custody profile mismatch"):
                    switch.route(1, wire)


if __name__ == "__main__":
    unittest.main()
