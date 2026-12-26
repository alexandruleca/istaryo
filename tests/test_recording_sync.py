"""Meeting recordings on paired devices that both turned it on (ADR 0177):
the manifest, pieces of audio that resume, and deletions."""
import contextvars
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import config, recording_sync, recordings, sync_deletions

from wall_clock import next_tick


class RecordingSyncTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.side = contextvars.ContextVar('device', default='a')
        self.dirs = {side: Path(directory.name) / side for side in 'abc'}
        # A recording's memories are deleted through the vector store, which
        # would start (or reach) a real Qdrant: these tests cover the files.
        for patcher in (patch.object(config, 'get_data_dir', side_effect=lambda: self.dirs[self.side.get()]),
                        patch.dict(os.environ, {'IMPRINT_SYNC_RECORDINGS': '1'}),
                        patch.object(recording_sync, 'PIECE', 4),
                        patch('imprint.vectorstore.delete_by_source')):
            patcher.start()
            self.addCleanup(patcher.stop)

    def on(self, side, fn, *args):
        token = self.side.set(side)
        try:
            return fn(*args)
        finally:
            self.side.reset(token)

    def recorded(self, audio=b'0123456789', transcript='# Standup\n\nYou: hello\n'):
        meta = recordings.start('Standup', consent=True)
        recordings.append(meta['id'], audio)
        recordings.stop(meta['id'], duration=3)
        (recordings.root() / meta['id'] / 'transcript.md').write_text(transcript, encoding='utf-8')
        recordings.update(meta['id'], status='ready', transcribed_at=time.time())
        return meta['id']

    def send(self, keys=None, sender='a', receiver='b'):
        """Plan and export from the other device's manifest, as a sync does."""
        remote = self.on(receiver, recording_sync.manifest)
        local = self.on(sender, recording_sync.manifest)
        wanted = keys if keys is not None else [k for k, v in local.items() if k not in remote or v > remote[k]]
        planned = self.on(sender, recording_sync.plan, wanted, remote)
        return planned, list(self.on(sender, lambda: list(recording_sync.export(planned))))

    def test_the_manifest_lists_finished_recordings_their_audio_and_downloads_only_when_on(self):
        rid = self.on('a', self.recorded)
        live = self.on('a', recordings.start, 'Live', 'meetings', True, True)['id']
        listed = self.on('a', recording_sync.manifest)
        self.assertEqual(set(listed), {rid, rid + '#audio'})  # one still recording is not offered
        self.assertEqual(listed[rid + '#audio'], 10.0)
        self.assertNotIn(live, listed)
        with patch.dict(os.environ, {'IMPRINT_SYNC_RECORDINGS': '0'}):
            self.assertEqual(self.on('a', recording_sync.manifest), {})

    def test_a_recording_arrives_whole_in_pieces_and_an_interrupted_download_resumes(self):
        rid = self.on('a', self.recorded)
        planned, records = self.send()
        self.assertEqual(planned, [f'{rid}@0'])
        self.assertEqual([r['offset'] for r in records], [0, 4, 8])
        self.assertEqual([r['final'] for r in records], [False, False, True])
        # The connection drops after two pieces.
        self.assertEqual(self.on('b', recording_sync.import_records, records[:2]), {'completed': 0, 'skipped': 0})
        self.assertEqual(self.on('b', recording_sync.manifest), {rid + '#part': 8.0})
        planned, records = self.send()
        self.assertEqual(planned, [f'{rid}@8'])
        self.assertEqual(self.on('b', recording_sync.import_records, records), {'completed': 1, 'skipped': 0})
        held = self.on('b', recordings.get, rid)
        self.assertEqual((held['status'], held['title'], held['audio_bytes'], held['transcript']), ('ready', 'Standup', 10, True))
        self.assertEqual((self.dirs['b'] / 'recordings' / rid / 'audio.webm').read_bytes(), b'0123456789')
        self.assertEqual(self.on('b', recording_sync.manifest), self.on('a', recording_sync.manifest))

    def test_audio_the_other_device_holds_is_not_sent_again(self):
        rid = self.on('a', self.recorded)
        self.on('b', recording_sync.import_records, self.send()[1])
        self.on('a', lambda: recordings.update(rid, transcribed_at=time.time() + 5))  # transcribed again
        (self.dirs['a'] / 'recordings' / rid / 'transcript.md').write_text('# Standup\n\nYou: hello again\n')
        planned, records = self.send()
        self.assertEqual(planned, [f'{rid}@10'])
        self.assertEqual([(r['data'], r['final']) for r in records], [('', True)])
        self.on('b', recording_sync.import_records, records)
        self.assertIn('hello again', (self.dirs['b'] / 'recordings' / rid / 'transcript.md').read_text())
        self.assertEqual(self.on('b', recordings.get, rid)['audio_bytes'], 10)

    def recorded_with_speakers(self):
        import json
        rid = self.on('a', self.recorded)
        parts = {'model': 'large-v3', 'echoes': 0, 'voices': True,
                 'entries': [{'speaker': 'call-1', 'start': 1.0, 'end': 2.0, 'text': 'hello'}]}
        (self.dirs['a'] / 'recordings' / rid / 'segments.json').write_text(json.dumps(parts), encoding='utf-8')
        self.on('a', lambda: recordings.update(rid, speakers={'mic-1': 'You', 'call-1': 'Speaker 1'}))
        return rid, parts

    def test_speakers_and_their_parts_travel_and_a_rename_reaches_the_other_device(self):
        import json
        rid, parts = self.recorded_with_speakers()
        self.on('b', recording_sync.import_records, self.send()[1])
        self.assertEqual(self.on('b', recordings.get, rid)['speakers'], {'mic-1': 'You', 'call-1': 'Speaker 1'})
        self.assertEqual(json.loads((self.dirs['b'] / 'recordings' / rid / 'segments.json').read_text()), parts)
        # A rename is a newer version: the details come again, not the audio.
        self.on('a', lambda: recordings.update(rid, speakers={'mic-1': 'You', 'call-1': 'Ana'}))
        planned, records = self.send()
        self.assertEqual(planned, [f'{rid}@10'])
        self.on('b', recording_sync.import_records, records)
        self.assertEqual(self.on('b', recordings.get, rid)['speakers']['call-1'], 'Ana')

    def test_speaker_names_and_parts_from_another_device_are_checked(self):
        rid = self.on('a', self.recorded)
        records = self.send()[1]
        odd = {'mic-1': '**Ana**', 'call-2': '  ', '../x': 'Bob', 'call-3': ['not', 'a', 'name']}
        final = [dict(r, meta=dict(r['meta'], speakers=odd), segments='{"entries": [{"speaker": 3}]}')
                 if r['final'] else r for r in records]
        self.on('b', recording_sync.import_records, final)
        self.assertEqual(self.on('b', recordings.get, rid)['speakers'], {'mic-1': 'Ana'})
        self.assertFalse((self.dirs['b'] / 'recordings' / rid / 'segments.json').exists())

    def test_audio_deleted_on_one_device_is_deleted_on_the_other(self):
        rid = self.on('a', self.recorded)
        self.on('b', recording_sync.import_records, self.send()[1])
        self.on('a', recordings.remove_audio, rid)
        planned, records = self.send()
        self.assertEqual([(r['size'], r['final']) for r in records], [(0, True)])
        self.on('b', recording_sync.import_records, records)
        held = self.on('b', recordings.get, rid)
        self.assertEqual((held['audio_bytes'], held['transcript']), (0, True))

    def test_a_deleted_recording_goes_on_the_other_device_and_does_not_come_back(self):
        rid = self.on('a', self.recorded)
        records = self.send()[1]
        self.on('b', recording_sync.import_records, records)
        next_tick()
        self.on('a', recordings.delete, rid)
        asked = self.on('a', sync_deletions.doomed, 'default', {'recordings': self.on('a', recording_sync.manifest)},
                        {'recordings': self.on('b', recording_sync.manifest)})
        self.assertEqual(set(asked['recordings']), {rid})
        gone = self.on('b', sync_deletions.apply, 'default', asked, {'recordings': self.on('b', recording_sync.manifest)})
        self.assertEqual(gone['recordings'], [rid])
        self.assertFalse((self.dirs['b'] / 'recordings' / rid).exists())
        # Sent again by a device that still held it, it is not stored.
        self.assertEqual(self.on('b', recording_sync.import_records, records), {'completed': 0, 'skipped': 3})

    def test_a_recording_deleted_on_a_device_whose_clock_lags_still_goes_and_stays_out(self):
        # ADR 0353: compared by when the recording started, not by the deleting device's clock.
        rid = self.on('a', self.recorded)
        records = self.send()[1]
        self.on('b', recording_sync.import_records, records)
        started = self.on('a', recordings.get, rid)['started_at']
        with patch.object(sync_deletions.time, 'time', return_value=started - 3600):
            self.on('a', recordings.delete, rid)
        self.assertEqual(self.on('a', sync_deletions.deleted_copies, None, 'recordings'), {rid: started})
        asked = self.on('a', sync_deletions.doomed, 'default', {'recordings': self.on('a', recording_sync.manifest)},
                        {'recordings': self.on('b', recording_sync.manifest)})
        copies = self.on('a', sync_deletions.copies_of, 'default', asked)
        gone = self.on('b', sync_deletions.apply, 'default', asked, {'recordings': self.on('b', recording_sync.manifest)},
                       copies)
        self.assertEqual(gone.get('recordings'), [rid])
        self.assertEqual(self.on('a', recording_sync.import_records, records), {'completed': 0, 'skipped': 3})

    def test_a_recording_a_receive_only_device_refuses_stays_out_past_the_retention(self):
        # ADR 0365: kept for the pairing while the sender holds the recording.
        from types import SimpleNamespace
        rid = self.on('a', self.recorded)
        records = self.send()[1]
        self.on('b', recording_sync.import_records, records)
        next_tick()
        self.on('b', recordings.delete, rid)
        theirs = {'recordings': self.on('a', recording_sync.manifest)}
        refused = self.on('b', lambda: sync_deletions.doomed('default', {'recordings': {}}, theirs, refusals=True))
        self.assertEqual(set(refused['recordings']), {rid})
        self.on('b', sync_deletions.refuse, 'default', 'pair', refused)
        later = time.time() + 181 * 86400
        with patch.object(sync_deletions, 'time', SimpleNamespace(time=lambda: later)):
            self.assertEqual(self.on('b', recording_sync.import_records, records), {'completed': 0, 'skipped': 3})

    def test_pieces_travel_as_sync_streams_counted_in_bytes_and_are_stored_on_arrival(self):
        import json
        from imprint import sync_delta, sync_ws
        rid = self.on('a', self.recorded)
        planned = self.send()[0]
        streams = self.on('a', lambda: list(sync_delta.export_chunks('default', {'recordings': planned})))
        self.assertEqual([json.loads(lines[0])['datasets']['recordings'] for lines in streams], [4, 4, 2])
        received = {}
        for lines in streams:
            frames = [json.loads(line) for line in lines]
            self.assertTrue(all(sync_ws._stream_line_ok(frame, at > 0, sync_ws.ALL_DATASETS) for at, frame in enumerate(frames)))
            buffer = Path(tempfile.mkdtemp()) / 'stream.jsonl'
            buffer.write_text('\n'.join(lines))
            stats = self.on('b', sync_ws.process_import_buffer, str(buffer), 'default', None, sync_ws.ALL_DATASETS)
            for key, value in stats.get('recordings', {}).items():
                received[key] = received.get(key, 0) + value
        self.assertEqual(received, {'completed': 1, 'skipped': 0})
        self.assertEqual((self.dirs['b'] / 'recordings' / rid / 'audio.webm').read_bytes(), b'0123456789')

    def test_corrupt_or_unsafe_pieces_are_refused_without_failing_the_sync(self):
        rid = self.on('a', self.recorded)
        records = self.send()[1]
        corrupt = [dict(r, sha256='0' * 64) if r['final'] else r for r in records]
        self.assertEqual(self.on('b', recording_sync.import_records, corrupt), {'completed': 0, 'skipped': 1})
        self.assertFalse((self.dirs['b'] / 'recordings' / rid / recording_sync.PART).exists())
        unsafe = [dict(records[0], id='../../etc'), dict(records[0], meta='not details'), dict(records[1])]
        self.assertEqual(self.on('b', recording_sync.import_records, unsafe), {'completed': 0, 'skipped': 3})
        # Details are checked: a status that cannot arrive becomes "stopped".
        busy = [dict(r, meta=dict(r['meta'], status='transcribing')) for r in records]
        self.assertEqual(self.on('b', recording_sync.import_records, busy), {'completed': 1, 'skipped': 0})
        self.assertEqual(self.on('b', recordings.get, rid)['status'], 'stopped')
        with patch.dict(os.environ, {'IMPRINT_SYNC_RECORDINGS': '0'}):
            self.assertEqual(self.on('b', recording_sync.import_records, records), {'completed': 0, 'skipped': 3})

    def test_audio_from_a_release_before_indexing_is_indexed_on_arrival_and_goes_back(self):
        from test_recordings import CUES, length, tone, webm
        source = Path(tempfile.mkdtemp()) / 'live.webm'
        self.addCleanup(source.unlink, missing_ok=True)
        webm(source, tone(2.0), tone(2.0, 660), live=True)
        # Device a runs a release before ADR 0184: its audio states no length.
        with patch.object(recordings, 'index_audio', return_value=False):
            rid = self.on('a', self.recorded, source.read_bytes())
        with patch.object(recording_sync, 'PIECE', 4096):
            self.assertEqual(self.on('b', recording_sync.import_records, self.send()[1]), {'completed': 1, 'skipped': 0})
        held = self.dirs['b'] / 'recordings' / rid / 'audio.webm'
        self.assertAlmostEqual(length(held), 2.0, delta=0.1)
        self.assertIn(CUES, held.read_bytes())
        # Indexed on b, a newer version: it goes back to a, whole.
        remote, local = self.on('a', recording_sync.manifest), self.on('b', recording_sync.manifest)
        self.assertGreater(local[rid], remote[rid])
        wanted = [k for k, v in local.items() if k not in remote or v > remote[k]]
        planned = self.on('b', recording_sync.plan, wanted, remote)
        self.assertEqual(planned, [f'{rid}@0'])
        with patch.object(recording_sync, 'PIECE', 4096):
            records = self.on('b', lambda: list(recording_sync.export(planned)))
        self.assertEqual(self.on('a', recording_sync.import_records, records), {'completed': 1, 'skipped': 0})
        self.assertEqual((self.dirs['a'] / 'recordings' / rid / 'audio.webm').read_bytes(), held.read_bytes())
        # Both hold the same version now: nothing more travels.
        self.assertEqual(self.on('a', recording_sync.manifest), self.on('b', recording_sync.manifest))

    def test_audio_that_cannot_replace_the_one_held_is_sent_again(self):
        rid = self.on('a', self.recorded)
        records = self.send()[1]
        replace = Path.replace

        def refused(path, target):
            if path.name == recording_sync.PART:
                raise PermissionError(32, 'The process cannot access the file because it is being used by another process')
            return replace(path, target)

        # Windows refuses to replace audio another process has open, say being played.
        with patch.object(Path, 'replace', refused):
            self.assertEqual(self.on('b', recording_sync.import_records, records), {'completed': 0, 'skipped': 1})
        self.assertFalse((self.dirs['b'] / 'recordings' / rid / recording_sync.PART).exists())
        self.assertNotIn(rid, self.on('b', recording_sync.manifest))
        planned, records = self.send()
        self.assertEqual(planned, [f'{rid}@0'])
        self.assertEqual(self.on('b', recording_sync.import_records, records), {'completed': 1, 'skipped': 0})

    def identities(self):
        for side, identity in (('a', 'deviceaaaa'), ('b', 'devicebbbb'), ('c', 'devicecccc')):
            self.dirs[side].mkdir(parents=True, exist_ok=True)
            (self.dirs[side] / 'device_id.txt').write_text(identity + '\n', encoding='utf-8')

    def waiting(self, named):
        meta = recordings.start('Standup', consent=True)
        recordings.append(meta['id'], b'0123456789')
        recordings.stop(meta['id'], duration=3)
        recordings.update(meta['id'], transcribe_on=named)
        return meta['id']

    def test_an_untranscribed_recording_that_names_this_device_is_queued_once(self):
        from imprint import queue as job_queue
        self.identities()
        rid = self.on('a', self.waiting, 'devicebbbb')
        records = self.send()[1]
        with patch.object(job_queue, 'submit', return_value={'job_id': 'j1', 'merged': False}) as submit, \
                patch.object(job_queue, 'list_queue', return_value={'active': None, 'queued': []}):
            self.assertEqual(self.on('b', recording_sync.import_records, records), {'completed': 1, 'skipped': 0})
            submit.assert_called_once_with('transcribe-recording', {'id': rid})
            held = self.on('b', recordings.get, rid)
            self.assertEqual((held['status'], held['transcript'], held['transcribe_on']),
                             ('stopped', False, 'devicebbbb'))
            self.assertTrue(held.get('transcribe_queued_at'))
            # A later sync of the same version, and a restart, queue nothing more.
            self.on('b', recording_sync.import_records, records)
            self.on('b', recordings.queue_named_here)
            self.assertEqual(submit.call_count, 1)

    def mark_running(self, job_id):
        """A running job without a surviving pid at the next boot."""
        from imprint import queue as job_queue
        with job_queue._db_lock, job_queue._connect() as conn:
            conn.execute("UPDATE jobs SET status='running' WHERE id=?", (job_id,))

    def test_a_failed_recording_without_a_transcript_waits_for_the_named_laptop_with_sync_on(self):
        from imprint import queue as job_queue
        self.identities()
        rid = self.waiting('devicebbbb')
        recordings.update(rid, status='failed', transcribe_request='a' * 32, transcribe_attempt=1)
        retry = self.send()[1]
        # The previous worker may still be exiting after writing the failure.
        previous = self.on('b', job_queue.enqueue, 'transcribe-recording', {'id': rid})
        self.on('b', self.mark_running, previous)
        with patch.object(job_queue, 'submit', wraps=job_queue.submit) as submit:
            with patch.dict(os.environ, IMPRINT_SYNC_RECORDINGS='0'):
                self.assertEqual(self.on('b', recording_sync.import_records, retry)['skipped'], len(retry))
            with patch.object(recordings, 'own_fingerprint', return_value='otherdevice'):
                self.on('b', recording_sync.import_records, retry)
            with patch.dict(os.environ, IMPRINT_SYNC_RECORDINGS='0'):
                self.on('b', recordings.after_boot)
            submit.assert_not_called()
            self.on('b', recordings.after_boot)
            self.on('b', recordings.after_boot)
            submit.assert_called_once()

    def test_a_retry_is_queued_once_and_both_results_return_as_newer_versions(self):
        from imprint import queue as job_queue
        self.pair_laptop()
        rid = self.recorded()
        self.on('b', recording_sync.import_records, self.send()[1])
        self.on('b', lambda: recordings.update(rid, transcribe_queued_at=123))
        initial = self.send(sender='b', receiver='a')[1]
        self.on('a', recording_sync.import_records, initial)
        # A request goes with the recording, even though b has its audio, a transcript
        # and a local receipt for the first transcription.
        first = recordings.request_transcription(rid)['transcribe_request']
        self.on('a', recording_sync.import_records, initial)  # a late result cannot erase the request
        planned, retry = self.send()
        self.assertEqual(planned, [f'{rid}@10'])
        self.assertEqual(retry[0]['meta']['transcribe_request'], first)
        with patch.object(job_queue, 'submit', wraps=job_queue.submit) as submit:
            self.on('b', recording_sync.import_records, retry)
            self.on('b', recording_sync.import_records, retry)
            self.on('b', recordings.after_boot)
            self.on('b', recordings.assign_waiting)
            submit.assert_called_once_with('transcribe-recording', {'id': rid, 'workspace': 'default',
                                                                   'transcribe_request': first})
            self.assertEqual(self.on('b', recordings.get, rid)['transcribe_queued_at'], 123)
            job, = self.on('b', job_queue.list_queue)['queued']
            self.assertEqual(self.on('b', recordings.get, rid)['transcribe_request'], first)

            with patch.object(recordings, 'split_channels', side_effect=ValueError('Cannot decode audio')), \
                    self.assertRaisesRegex(ValueError, 'Cannot decode audio'):
                self.on('b', recordings.transcribe, rid)
            self.on('b', lambda: job_queue._finalize(job['id'], status='failed', exit_code=1, error=None))
            # A late copy of the request must not overwrite the error.
            self.on('b', recording_sync.import_records, retry)
            self.on('a', recording_sync.import_records, self.send(sender='b', receiver='a')[1])
            failed = recordings.get(rid)
            self.assertEqual((failed['status'], failed['error']), ('failed', 'Cannot decode audio'))
            self.assertFalse(failed.get('transcribe_request'))
            self.assertTrue(failed['transcript'])
            self.assertEqual(submit.call_count, 1)

            recordings.request_transcription(rid)
            second = self.send()[1]
            self.on('b', recording_sync.import_records, second)
            self.assertEqual(submit.call_count, 2)
            store = self.transcribe_on_laptop(rid)
            self.assertEqual(store.call_args.kwargs['source_key'], 'recording/' + rid)
            self.assertIn('New transcript', store.call_args.args[0])
            self.on('b', recording_sync.import_records, retry)
            self.on('b', recording_sync.import_records, second)
            self.on('b', recordings.after_boot)
            self.assertEqual(submit.call_count, 2)
            planned, answer = self.send(sender='b', receiver='a')
            self.assertEqual(planned, [f'{rid}@10'])
            self.assertNotIn('transcribe_queued_request', answer[0]['meta'])
            self.on('a', recording_sync.import_records, answer)
            done = recordings.get(rid)
            self.assertEqual((done['status'], done['error'], done['speakers']), ('ready', '', {'mic-1': 'You'}))
            self.assertFalse(done.get('transcribe_request'))
            folder = recordings.root() / rid
            self.assertEqual((folder / 'transcript.md').read_text(encoding='utf-8'), store.call_args.args[0])
            self.assertIn('New transcript', (folder / 'segments.json').read_text(encoding='utf-8'))

    def transcribe_on_laptop(self, rid):
        speech = ([{'start': 0.0, 'end': 1.0, 'text': 'New transcript'}], {'transcription_model': 'test'})
        with patch.object(recordings, 'split_channels', return_value=[('You', Path('room.wav'))]), \
                patch.object(recordings, '_turns', return_value=None), \
                patch('imprint.audio_ingest.transcribe', return_value=speech), \
                patch('imprint.ingest_core.store_inline_content', return_value=(2, 'stored')) as store:
            self.on('b', recordings.transcribe, rid)
        return store

    def test_an_interrupted_retry_returns_a_failure_and_allows_a_fresh_request(self):
        from imprint import queue as job_queue
        self.pair_laptop()
        for started in (False, True):
            with self.subTest(started=started):
                rid = self.recorded()
                request = recordings.request_transcription(rid)['transcribe_request']
                retry = self.send()[1]
                self.on('b', recording_sync.import_records, retry)
                job, = self.on('b', job_queue.list_queue)['queued']
                self.assertEqual(job['body']['transcribe_request'], request)

                self.on('b', self.mark_running, job['id'])
                if started:
                    # Leave the worker's real start write in place without
                    # running its Exception handler, as a process kill would.
                    with patch.object(recordings, 'split_channels', side_effect=SystemExit), \
                            self.assertRaises(SystemExit):
                        self.on('b', recordings.transcribe, rid)
                self.on('b', recordings.after_boot)
                self.transfer('b', 'a')
                self.assertEqual(recordings.get(rid)['transcribe_request'], request)
                self.assertEqual(self.on('b', job_queue.list_queue)['active']['id'], job['id'])

                self.on('b', job_queue.recover_on_startup)
                self.on('b', recordings.after_boot)
                self.assertEqual(self.on('b', recordings.get, rid)['status'], 'failed')
                self.on('b', recording_sync.import_records, retry)
                self.assertEqual(self.on('b', job_queue.list_queue)['queued'], [])
                self.transfer('b', 'a')
                failed = recordings.get(rid)
                self.assertEqual(failed['status'], 'failed')
                self.assertIn('interrupted', failed['error'])
                self.assertEqual(failed['transcribe_attempt'], 1)
                self.assertFalse(failed.get('transcribe_request'))
                self.assertTrue(failed['transcript'])
                self.assertEqual(self.on('b', recording_sync.manifest), recording_sync.manifest())
                self.assertEqual(recordings.request_transcription(rid)['transcribe_attempt'], 2)
                self.transfer('a', 'b')
                fresh, = self.on('b', job_queue.list_queue)['queued']
                self.assertNotEqual(fresh['body']['transcribe_request'], request)
                self.on('b', job_queue.cancel, fresh['id'])

    def test_cancelling_a_queued_retry_reaches_the_phone_without_a_restart(self):
        from imprint import queue as job_queue
        self.pair_laptop()
        rid = self.recorded()
        request = recordings.request_transcription(rid)['transcribe_request']
        self.transfer('a', 'b')
        self.transfer('b', 'a')
        self.assertEqual(recordings.get(rid)['transcribe_request'], request)
        job, = self.on('b', job_queue.list_queue)['queued']
        self.assertTrue(self.on('b', job_queue.cancel, job['id'])['ok'])
        self.transfer('b', 'a')
        self.assertEqual(recordings.get(rid)['status'], 'failed')
        self.assertNotEqual(recordings.request_transcription(rid)['transcribe_request'], request)

    def test_a_worker_finishing_during_the_queue_check_keeps_its_answer(self):
        from imprint import queue as job_queue
        self.pair_laptop()
        rid = self.recorded()
        recordings.request_transcription(rid)
        self.transfer('a', 'b')
        job, = self.on('b', job_queue.list_queue)['queued']

        def finish(recording_id):
            self.transcribe_on_laptop(recording_id)
            job_queue._finalize(job['id'], status='done', exit_code=0, error=None)
            return False

        with patch.object(recordings, '_transcription_queued', side_effect=finish) as check:
            self.transfer('b', 'a')
            check.assert_called_once_with(rid)
        self.assertEqual(recordings.get(rid)['status'], 'ready')
        self.assertIn('New transcript', (recordings.root() / rid / 'transcript.md').read_text(encoding='utf-8'))

    def test_a_dead_job_is_not_repeated_if_the_laptop_stopped_before_saving_its_receipt(self):
        from imprint import queue as job_queue
        self.pair_laptop()
        rid = self.recorded()
        self.transfer('a', 'b')
        # An identical waiting desktop job can absorb the phone's request.
        desktop = self.on('b', job_queue.enqueue, 'transcribe-recording', {'id': rid})
        request = recordings.request_transcription(rid)['transcribe_request']
        self.transfer('a', 'b')
        job, = self.on('b', job_queue.list_queue)['queued']
        self.assertEqual(job['id'], desktop)
        self.on('b', lambda: recordings.update(rid, transcribe_queued_request=None))
        self.on('b', lambda: job_queue._finalize(job['id'], status='failed', exit_code=1, error='api_restart'))
        self.on('b', recordings.after_boot)
        self.assertEqual(self.on('b', job_queue.list_queue)['queued'], [])
        self.transfer('b', 'a')
        self.assertEqual(recordings.get(rid)['status'], 'failed')
        self.assertNotEqual(recordings.request_transcription(rid)['transcribe_request'], request)

    def transfer(self, sender, receiver):
        records = self.send(sender=sender, receiver=receiver)[1]
        if records:
            self.on(receiver, recording_sync.import_records, records)

    def rename_at(self, side, rid, version):
        with patch('imprint.ingest_core.store_inline_content', return_value=(1, 'stored')), \
                patch.object(time, 'time', return_value=version):
            self.on(side, recordings.rename_speakers, rid, {'call-1': 'Ana'})

    def test_an_edit_before_the_ask_arrives_keeps_the_ask_and_queues_it_once(self):
        from imprint import queue as job_queue
        self.pair_laptop()
        rid, _ = self.recorded_with_speakers()
        self.transfer('a', 'b')
        asked = recordings.request_transcription(rid)
        self.rename_at('b', rid, recordings.version(asked) + 10)
        with patch.object(job_queue, 'submit', wraps=job_queue.submit) as submit:
            self.transfer('b', 'a')
            self.transfer('a', 'b')
            self.transfer('b', 'a')
            self.on('b', recordings.after_boot)
            submit.assert_called_once_with('transcribe-recording', {
                'id': rid, 'workspace': 'default', 'transcribe_request': asked['transcribe_request']})
        for side in 'ab':
            meta = self.on(side, recordings.get, rid)
            self.assertEqual(meta['transcribe_request'], asked['transcribe_request'])
            self.assertEqual(meta['speakers']['call-1'], 'Ana')
            self.assertIn('Ana', (self.dirs[side] / 'recordings' / rid / 'transcript.md').read_text())

    def test_a_request_still_reaches_a_laptop_whose_edit_has_the_same_timestamp(self):
        from imprint import queue as job_queue
        self.pair_laptop()
        rid, _ = self.recorded_with_speakers()
        self.transfer('a', 'b')
        asked = recordings.request_transcription(rid)
        self.rename_at('b', rid, recordings.version(asked))
        self.assertEqual(recording_sync.manifest()[rid], self.on('b', recording_sync.manifest)[rid])
        with patch.object(job_queue, 'submit', wraps=job_queue.submit) as submit:
            self.transfer('a', 'b')
            self.transfer('b', 'a')
            submit.assert_called_once()
        self.assertEqual(recordings.get(rid)['speakers']['call-1'], 'Ana')
        self.assertEqual(self.on('b', recording_sync.manifest), recording_sync.manifest())

    def test_a_later_edit_on_a_second_laptop_cannot_reopen_an_answered_request(self):
        self.pair_laptop()
        rid, _ = self.recorded_with_speakers()
        asked = recordings.request_transcription(rid)
        with patch('imprint.queue.submit') as submit:
            self.transfer('a', 'c')
            submit.assert_not_called()
            self.transfer('a', 'b')
            self.transcribe_on_laptop(rid)
            answer = self.on('b', recordings.get, rid)
            # C is editing the previous transcript and still sees a pending request.
            self.rename_at('c', rid, recordings.version(answer) + 10)
            for _ in range(3):
                for sender, receiver in ('ca', 'cb', 'ba', 'ab', 'ac', 'bc'):
                    self.transfer(sender, receiver)
            submit.assert_called_once()
        for side in 'abc':
            meta = self.on(side, recordings.get, rid)
            self.assertFalse(meta.get('transcribe_request'))
            self.assertEqual(meta['speakers'], answer['speakers'])
            self.assertIn('New transcript', (self.dirs[side] / 'recordings' / rid / 'transcript.md').read_text())
            self.assertEqual(self.on(side, recording_sync.manifest), recording_sync.manifest())
        self.assertNotEqual(recordings.request_transcription(rid)['transcribe_request'], asked['transcribe_request'])

    def test_a_result_after_the_phone_deleted_the_audio_does_not_restore_it(self):
        self.pair_laptop()
        rid = self.recorded()
        recordings.request_transcription(rid)
        with patch('imprint.queue.submit') as submit:
            self.transfer('a', 'b')
            removed = recordings.remove_audio(rid)
            with patch.object(time, 'time', return_value=recordings.version(removed) + 10):
                self.transcribe_on_laptop(rid)
            self.transfer('b', 'a')
            self.transfer('a', 'b')
            submit.assert_called_once()
        for side in 'ab':
            meta = self.on(side, recordings.get, rid)
            self.assertEqual(meta['audio_bytes'], 0)
            self.assertFalse(meta.get('transcribe_request'))
            self.assertIn('New transcript', (self.dirs[side] / 'recordings' / rid / 'transcript.md').read_text())
        self.assertEqual(self.on('b', recording_sync.manifest), recording_sync.manifest())

    def test_two_retries_in_one_sync_queue_both_recordings_in_the_same_workspace(self):
        from imprint import queue as job_queue
        self.identities()
        ids = [self.recorded(), self.recorded()]
        for rid in ids:
            recordings.update(rid, transcribe_on='devicebbbb', transcribe_request='a' * 32, transcribe_attempt=1)
        with patch.object(job_queue, '_notify_dispatcher'):
            self.on('b', recording_sync.import_records, self.send()[1])
            # A restart after submission but before its local receipt was written
            # finds the job in the durable queue and does not submit it again.
            self.on('b', lambda: recordings.update(ids[0], transcribe_queued_request=None))
            self.on('b', recordings.after_boot)
            jobs = self.on('b', job_queue.list_queue)['queued']
        self.assertCountEqual([job['body']['id'] for job in jobs], ids)
        self.assertFalse(any(job['body'].get('_merged') for job in jobs))

    def pair_laptop(self, *, connected=True):
        import asyncio
        from imprint import sync_delta, sync_pairs
        self.identities()
        pair = {'id': 'pair-b', 'room': 'r', 'secret': 's', 'workspace': 'default', 'remote_workspace': 'default',
                'peer': {'fingerprint': 'devicebbbb', 'hostname': 'desk', 'user': 'u', 'os': 'linux'},
                'relay': 'wss://relay', 'direction': 'both', 'enabled': True, 'state': 'active',
                'created_at': time.time(), 'last_seen': None, 'last_sync': None, 'last_error': ''}
        frames = []

        class Channel:
            async def send(self, frame):
                pass

            async def recv(self, timeout=None):
                return frames.pop(0)

        def handshake(enabled=True):
            frames[:] = [{'pair_id': 'pair-b', 'state': 'active', 'enabled': enabled, 'workspace': 'default', 'ends_one': True},
                         {'digest': 'a' * 64, 'delta': sync_delta.VERSION, 'storing': True, 'recordings': True,
                          'tasks': True}]
            with patch.object(sync_delta, 'manifest', return_value={dataset: {} for dataset in sync_delta.DATASETS}):
                return asyncio.run(sync_pairs.exchange(Channel(), sync_pairs.get('pair-b'), pair['peer'], provider=True))

        self.on('a', sync_pairs.save, pair)
        if connected:
            handshake()
        return handshake

    def stop_on_phone(self):
        meta = recordings.start('Standup', consent=True)
        recordings.append(meta['id'], b'0123456789')
        recordings.stop(meta['id'], duration=3)
        return meta['id']

    def test_a_recording_stopped_before_the_first_handshake_is_named_by_it_and_transcribed_there(self):
        """A stops a recording while its pair has never synced, so no paired device
        was known to take recordings; the first handshake names one, no restart."""
        from imprint import queue as job_queue
        from imprint import sync_pairs
        handshake = self.pair_laptop(connected=False)
        with patch.object(recordings, 'transcribe_here', side_effect=lambda: self.side.get() == 'b'), \
                patch.object(job_queue, 'submit', return_value={'job_id': 'j1', 'merged': False}) as submit, \
                patch.object(job_queue, 'list_queue', return_value={'active': None, 'queued': []}):
            rid = self.on('a', self.stop_on_phone)
            self.assertIsNone(self.on('a', recordings.get, rid).get('transcribe_on'))  # nobody known yet
            self.on('a', handshake)
            self.assertIs(self.on('a', sync_pairs.get, 'pair-b')['peer_recordings'], True)
            self.assertEqual(self.on('a', recordings.get, rid)['transcribe_on'], 'devicebbbb')
            self.on('b', recording_sync.import_records, self.send()[1])
            submit.assert_called_once_with('transcribe-recording', {'id': rid, 'workspace': 'default'})
            with patch.object(recordings, 'assign_waiting') as assign:
                self.on('a', handshake)
            assign.assert_not_called()  # only the handshake that learns it names them

    def test_a_recording_stopped_during_a_pause_is_transcribed_when_the_laptop_resumes(self):
        handshake = self.pair_laptop()
        with patch.object(recordings, 'transcribe_here', side_effect=lambda: self.side.get() == 'b'), \
                patch('imprint.queue.submit') as submit:
            handshake(enabled=False)
            rid = self.stop_on_phone()
            with self.assertRaisesRegex(ValueError, 'No paired laptop'):
                recordings.request_transcription(rid)
            handshake()
            handshake()
            self.assertEqual(recordings.get(rid)['transcribe_on'], 'devicebbbb')
            self.on('b', recording_sync.import_records, self.send()[1])
            submit.assert_called_once_with('transcribe-recording', {'id': rid, 'workspace': 'default'})

    def test_it_is_transcribed_in_the_workspace_its_pair_names_here_when_this_device_has_it(self):
        from imprint import queue as job_queue
        self.identities()
        rid = self.on('a', self.waiting, 'devicebbbb')
        self.on('a', lambda: recordings.update(rid, transcribe_workspace='meetings'))
        records = self.send()[1]
        for known, expected in ((['default'], {'id': rid}), (['default', 'meetings'], {'id': rid, 'workspace': 'meetings'})):
            with self.subTest(known=known), \
                    patch.object(config, 'get_known_workspaces', return_value=known), \
                    patch.object(job_queue, 'submit', return_value={'job_id': 'j1', 'merged': False}) as submit, \
                    patch.object(job_queue, 'list_queue', return_value={'active': None, 'queued': []}):
                self.on('b', recording_sync.import_records, records)
                submit.assert_called_once_with('transcribe-recording', expected)
            # As if it arrived for the first time again.
            self.on('b', lambda: recordings.update(rid, transcribe_queued_at=None))

    def test_a_recording_that_names_another_device_or_already_has_a_transcript_is_left_alone(self):
        from imprint import queue as job_queue
        self.identities()
        rid = self.on('a', self.waiting, 'deviceaaaa')
        with patch.object(job_queue, 'submit') as submit:
            self.on('b', recording_sync.import_records, self.send()[1])
            submit.assert_not_called()
        ready = self.on('a', self.recorded)
        self.on('a', lambda: recordings.update(ready, transcribe_on='devicebbbb'))
        with patch.object(job_queue, 'submit') as submit:
            self.on('b', recording_sync.import_records, self.send()[1])
            submit.assert_not_called()
        self.assertTrue(self.on('b', recordings.get, ready)['transcript'])

    def test_the_transcript_and_speakers_travel_back_as_the_recordings_newer_version(self):
        self.identities()
        rid = self.on('a', self.waiting, 'devicebbbb')
        self.on('b', recording_sync.import_records, self.send()[1])
        (self.dirs['b'] / 'recordings' / rid / 'transcript.md').write_text('# Standup\n\nYou: hello\n', encoding='utf-8')
        self.on('b', lambda: recordings.update(rid, status='ready', transcribed_at=time.time(),
                                               speakers={'mic-1': 'You', 'call-1': 'Ana'}))
        remote, local = self.on('a', recording_sync.manifest), self.on('b', recording_sync.manifest)
        wanted = [k for k, v in local.items() if k not in remote or v > remote[k]]
        planned = self.on('b', recording_sync.plan, wanted, remote)
        records = self.on('b', lambda: list(recording_sync.export(planned)))
        self.assertEqual(self.on('a', recording_sync.import_records, records), {'completed': 1, 'skipped': 0})
        held = self.on('a', recordings.get, rid)
        self.assertEqual((held['status'], held['transcript'], held['speakers']['call-1']), ('ready', True, 'Ana'))
        self.assertIn('hello', (self.dirs['a'] / 'recordings' / rid / 'transcript.md').read_text(encoding='utf-8'))
        # Already transcribed: naming this device does not queue it again.
        from imprint import queue as job_queue
        with patch.object(job_queue, 'submit') as submit:
            self.on('a', recordings.queue_named_here)
            submit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
