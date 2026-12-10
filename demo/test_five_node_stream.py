"""Focused tests for streaming ADU encoding and the growing HLS playlist."""
from pathlib import Path
import hashlib
import json
import struct
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen

from five_node import (
    file_completion_record, file_marker, live_playlist, live_segments, segment_records,
    stream_file_segments, verify, view, wait_for_playback, watch_folder,
)


class PlaybackReadiness(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.output = Path(temporary.name)
        self.manifest = self.output / 'manifest.json'
        self.manifest.write_text(json.dumps(dict(segments=[
            dict(segment=i, size=1, sha256=hashlib.sha256(data).hexdigest())
            for i, data in enumerate((b'a', b'b', b'c'))
        ])))

    def test_default_waits_through_out_of_order_delivery(self):
        (self.output / 'ground-000000.ts').write_bytes(b'a')
        (self.output / 'ground-000002.ts').write_bytes(b'c')

        def finish_delivery(_):
            (self.output / 'ground-000001.ts').write_bytes(b'b')
            (self.output / 'complete').touch()

        with patch('five_node.time.sleep', side_effect=finish_delivery) as sleep:
            wait_for_playback(self.manifest, self.output, 0)
        sleep.assert_called_once()

    def test_verified_playback_rejects_corrupted_segment(self):
        for i, data in enumerate((b'a', b'x', b'c')):
            (self.output / f'ground-{i:06d}.ts').write_bytes(data)
        (self.output / 'complete').touch()
        with self.assertRaisesRegex(RuntimeError, 'segment 1 differs from source'):
            wait_for_playback(self.manifest, self.output, 0)

    def test_verified_timeout_reports_progress(self):
        (self.output / 'ground-000000.ts').write_bytes(b'a')
        with patch('five_node.time.monotonic', side_effect=(0, 2)):
            with self.assertRaisesRegex(TimeoutError, '1/3 segments published'):
                wait_for_playback(self.manifest, self.output, 1)

    def test_live_stream_waits_at_gap_then_resumes_without_skipping(self):
        (self.output / 'ground-000000.ts').write_bytes(b'a')
        (self.output / 'ground-000002.ts').write_bytes(b'c')
        stop = threading.Event()
        reported = []

        def waiting(index):
            reported.append(index)
            if index == 1:
                (self.output / 'ground-000001.ts').write_bytes(b'b')
                (self.output / 'complete').touch()

        with patch.object(stop, 'wait') as wait:
            payload = b''.join(path.read_bytes() for path in
                               live_segments(self.manifest, self.output, stop, waiting))
        self.assertEqual(payload, b'abc')
        self.assertEqual(reported, [None, 1, None, None])
        wait.assert_called_once()

    def test_cancel_stops_waiting_without_removing_received_data(self):
        stop = threading.Event()
        later = self.output / 'ground-000002.ts'
        later.write_bytes(b'c')

        def cancel(index):
            self.assertEqual(index, 0)
            stop.set()

        self.assertEqual(list(live_segments(self.manifest, self.output, stop, cancel)), [])
        self.assertEqual(later.read_bytes(), b'c')

    def test_live_stream_sees_segments_added_after_start(self):
        self.manifest.write_text('{"segments":[]}')
        stop = threading.Event()
        segment = self.output / 'ground-000000.ts'

        def publish(_):
            replacement = self.manifest.with_suffix('.tmp')
            replacement.write_text('{"segments":[{"segment":0}]}')
            segment.write_bytes(b'a')
            replacement.replace(self.manifest)
            (self.output / 'complete').touch()

        with patch.object(stop, 'wait', side_effect=publish):
            self.assertEqual(list(live_segments(self.manifest, self.output, stop, lambda _: None)), [segment])

    def test_live_stream_rejects_completion_marker_with_gap(self):
        (self.output / 'complete').touch()
        with self.assertRaisesRegex(RuntimeError, 'complete with missing segments'):
            list(live_segments(self.manifest, self.output, threading.Event(), lambda _: None))

    def test_browser_can_extend_a_wait_and_cancel_live_playback(self):
        from unittest.mock import Mock

        process = Mock()
        process.poll.return_value = None
        output = self.output / 'node5/output'
        output.mkdir(parents=True)

        def exercise_controls(url):
            with urlopen(url, timeout=2) as page:
                self.assertIn(b'Wait for more video', page.read())
            with urlopen(url + 'status', timeout=2) as response:
                self.assertEqual(json.load(response)['segment'], 0)
            with urlopen(Request(url + 'wait', method='POST'), timeout=2) as response:
                self.assertEqual(response.status, 204)
            with urlopen(Request(url + 'cancel', method='POST'), timeout=2) as response:
                self.assertEqual(response.status, 204)

        with patch('five_node.shutil.which', return_value='ffplay'), \
             patch('five_node.subprocess.Popen', return_value=process), \
             patch('five_node.open_playback_controls', side_effect=exercise_controls):
            view(self.output, 'ffplay', 2.0, 0)
        process.terminate.assert_called_once()
        self.assertFalse((output / 'complete').exists())


class StreamingRecords(unittest.TestCase):
    """Check the byte layout shared by the watcher and BPNode receiver."""

    def test_pending_ack_times_out_and_resumes_without_requeue(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inputs = root / 'node1/input'
            inputs.mkdir(parents=True)
            incoming = root / 'incoming'
            claim = incoming / '.bpsec-claim-test/clip.mp4'
            claim.parent.mkdir(parents=True)
            claim.write_bytes(b'original')
            ack = inputs / 'file-ack'
            ack.write_bytes(bytes(4))
            queued = inputs / '00000000.adu'
            queued.write_bytes(b'already queued')
            (root / 'manifest.json').write_text(json.dumps(dict(
                streaming=True, records=1, segments=[], session=bytes(16).hex(),
                files=[dict(file_number=1, queued=True, accepted_by_node1=False,
                            claim='.bpsec-claim-test/clip.mp4', archive='clip.mp4.sent',
                            identity='clip')],
            )))
            args = (root, incoming, '*.mp4', 1, 0, 1, 100)
            with patch('five_node.time.monotonic', side_effect=(0, 2)):
                with self.assertRaisesRegex(RuntimeError, 'did not acknowledge file 1'):
                    watch_folder(*args, ack_timeout=1)
            self.assertTrue(claim.exists())
            ack.write_bytes((1).to_bytes(4, 'big'))
            with patch('five_node.time.sleep', side_effect=KeyboardInterrupt):
                watch_folder(*args)
            self.assertEqual(queued.read_bytes(), b'already queued')
            self.assertEqual((incoming / 'clip.mp4.sent').read_bytes(), b'original')

    def test_replacement_survives_ack_and_recovery(self):
        """Replace a claimed input during ACK and replay its accepted checkpoint."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inputs = root / 'node1/input'
            inputs.mkdir(parents=True)
            incoming = root / 'incoming'
            incoming.mkdir()
            source = incoming / 'clip.mp4'
            source.write_bytes(b'original')
            manifest = root / 'manifest.json'
            manifest.write_text(json.dumps(dict(streaming=True, records=0, segments=[],
                                                session=bytes(16).hex())))
            ack = inputs / 'file-ack'
            ack.write_bytes(bytes(4))

            def advance(delay):
                """Publish the next input during the pending acknowledgement."""
                if delay == 0.1:
                    source.write_bytes(b'replacement')
                    ack.write_bytes((1).to_bytes(4, 'big'))
                elif (incoming / 'clip.mp4.sent').exists():
                    raise KeyboardInterrupt

            args = (root, incoming, '*.mp4', 0.01, 0, 1, 100)
            with patch('five_node.time.sleep', side_effect=advance), patch(
                    'five_node.stream_file_segments', return_value=[(b'encoded', 1)]):
                watch_folder(*args)
            archive = incoming / 'clip.mp4.sent'
            self.assertEqual(archive.read_bytes(), b'original')
            state = json.loads(manifest.read_text())
            claim = incoming / state['files'][0]['claim']
            claim.parent.mkdir()
            archive.rename(claim)
            state['streaming'] = True
            manifest.write_text(json.dumps(state))
            (inputs / 'eof').unlink()
            with patch('five_node.time.sleep', side_effect=KeyboardInterrupt):
                watch_folder(*args)
            self.assertEqual(archive.read_bytes(), b'original')
            self.assertEqual(source.read_bytes(), b'replacement')

    def test_file_marker_carries_session_and_sequence(self):
        """Check the local marker layout used to advance node 1’s acknowledgement."""
        session = bytes(range(16))
        marker = file_marker(session, 12)
        self.assertEqual(marker[:4], b'BPF1')
        self.assertEqual(marker[4:20], session)
        self.assertEqual(struct.unpack('!I', marker[20:]), (12,))

    def test_file_completion_record_carries_archive_range(self):
        """Check the session and archive range that node 5 decodes from BPE2."""
        session = bytes(range(16))
        marker = file_completion_record(session, 3, 8, 5)
        self.assertEqual(marker[:4], b'BPE2')
        self.assertEqual(marker[4:20], session)
        self.assertEqual(struct.unpack('!III', marker[20:]), (3, 8, 5))

    def test_records_carry_unknown_total_and_exact_chunk_metadata(self):
        """Check each streaming part’s index and length, then reconstruct the original bytes."""
        session = bytes(range(16))
        records = list(segment_records(session, 7, b'abcdefghij', 4))

        self.assertEqual(len(records), 3)
        for part, record in enumerate(records):
            self.assertEqual(record[:4], b'BPD1')
            self.assertEqual(record[4:20], session)
            segment, index, count, total, length = struct.unpack('!IIIII', record[20:40])
            self.assertEqual((segment, index, count, total), (7, part, 3, 0))
            self.assertEqual(len(record[40:]), length)
        self.assertEqual(b''.join(record[40:] for record in records), b'abcdefghij')

    def test_empty_segment_still_has_one_record(self):
        """Require an explicit empty part so the receiver can publish a zero-byte segment."""
        records = list(segment_records(bytes(16), 0, b'', 4096))
        self.assertEqual(len(records), 1)
        self.assertEqual(struct.unpack('!IIIII', records[0][20:40]), (0, 0, 1, 0, 0))


class GrowingPlaylist(unittest.TestCase):
    """Check elapsed timing and publication order without a live player."""

    def test_ffmpeg_timestamps_become_segment_durations(self):
        """Verify the FFmpeg CSV end minus start time, including a short final segment."""
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            (output / 'segments.csv').write_text(
                'segment-000000.ts,0.000000,1.250000\n'
                'segment-000001.ts,1.250000,2.000000\n'
            )
            (output / 'segment-000000.ts').write_bytes(b'first')
            (output / 'segment-000001.ts').write_bytes(b'second')
            with patch('five_node.subprocess.run'):
                segments = stream_file_segments(output / 'clip.mp4', output, 1.0)
            self.assertEqual(segments, [(b'first', 1.25), (b'second', 0.75)])

    def test_playlist_exposes_only_published_segments_then_ends(self):
        """Hide unavailable segments and close the playlist only after publication."""
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            entries = [
                dict(segment=0, duration=2.0),
                dict(segment=1, duration=1.3, discontinuity=True),
            ]
            (output / 'ground-000000.ts').write_bytes(b'first')

            partial = live_playlist(output, entries, 2.0, False).decode()
            self.assertIn('ground-000000.ts', partial)
            self.assertNotIn('ground-000001.ts', partial)
            self.assertNotIn('#EXT-X-ENDLIST', partial)

            (output / 'ground-000001.ts').write_bytes(b'second')
            complete = live_playlist(output, entries, 2.0, True).decode()
            self.assertIn('#EXT-X-DISCONTINUITY', complete)
            self.assertIn('#EXTINF:1.300,', complete)
            self.assertIn('#EXT-X-ENDLIST', complete)


class VideoArchives(unittest.TestCase):
    """Check verification of the sink's per-video archive against its segments."""

    def test_verify_checks_archives_against_received_segments(self):
        """Verify a completed archive against the ordered bytes of its constituent segments."""
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            output = run / 'node5/output'
            videos = output / 'videos'
            videos.mkdir(parents=True)
            segments = [b'first-ts-segment', b'second-ts-segment']
            entries = []
            for segment_id, data in enumerate(segments):
                (output / f'ground-{segment_id:06d}.ts').write_bytes(data)
                entries.append(dict(
                    segment=segment_id,
                    size=len(data),
                    sha256=hashlib.sha256(data).hexdigest(),
                ))
            (videos / 'video-000001.ts').write_bytes(b''.join(segments))
            (output / 'complete').write_text('complete')
            (run / 'manifest.json').write_text(json.dumps(dict(
                segments=entries,
                files=[dict(file_number=1, first_segment=0, segment_count=2,
                            source='clip.mp4', accepted_by_node1=True)],
            )))

            verify(run, timeout=0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
