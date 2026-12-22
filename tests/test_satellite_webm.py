"""Android MediaRecorder layout, with invented frames or real mono Opus."""
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from imprint import config, recording_sync, recordings, sync_pairs

APP = Path(__file__).resolve().parents[1] / 'android/app/src/main/python'
with patch.object(sys, 'path', [str(APP), *sys.path]):
    import istaryo_satellite as app
    import satellite_webm as webm


def element(tag, body):
    # Exercise non-minimal sizes too. MediaRecorder reserves space to fill in later.
    if isinstance(body, int):
        body = body.to_bytes(max(1, (body.bit_length() + 7) // 8), 'big')
    return bytes.fromhex(tag) + (0x10000000 | len(body)).to_bytes(4, 'big') + body


def fields(data):
    """The output, as (element id, payload, offset relative to parent)."""
    pos = 0
    while pos < len(data):
        start = pos
        pos += 9 - data[pos].bit_length()
        name = data[start:pos].hex()
        width = 9 - data[pos].bit_length()
        assert 1 <= width <= 8
        length = int.from_bytes(data[pos:pos + width], 'big') - (1 << (7 * width))
        pos += width
        assert pos + length <= len(data)
        yield name, data[pos:pos + length], start
        pos += length


def one(data, tag):
    value, = [value for name, value, _ in fields(data) if name == tag]
    return value


def number(data, tag):
    return int.from_bytes(one(data, tag), 'big')


def recording(packets, track=2, scale=1_000_000, split=0):
    """Android writes the wrong CueTrack (1), a long Cluster and spare space."""
    header = element('1a45dfa3', element('4282', b'webm') + element('4287', 4) + element('4285', 2))
    info = element('1549a966', element('2ad7b1', scale) + element('4489', struct.pack('>d', packets[-1][0] + 20.0))
                   + element('4d80', b'fixture') + element('5741', b'fixture'))
    audio = element('e1', element('b5', struct.pack('>d', 48000.0)) + element('9f', 1))
    opus = b'OpusHead' + struct.pack('<BBHIhB', 1, 1, 312, 48000, 0, 0)
    tracks = element('1654ae6b', element('ae', element('d7', track) + element('73c5', 1) + element('83', 2)
                                        + element('86', b'A_OPUS') + element('63a2', opus) + audio))
    cues = element('1c53bb6b', element('bb', element('b3', 0) + element('b7', element('f7', 1) + element('f1', 0))))
    clusters = b''
    for part in (packets[:split], packets[split:]):
        if not part:
            continue
        base = part[0][0]
        blocks = [element('a3', struct.pack('>BhB', 128 + track, stamp - base, 128) + frame) for stamp, frame in part]
        clusters += element('1f43b675', element('e7', base) + b''.join(blocks))
    return header + element('18538067', info + tracks + cues + element('ec', bytes(8192)) + clusters)


def opus_recording():
    """Twelve seconds of real Opus packets for the browser and the laptop."""
    import av
    import numpy as np
    encoder = av.CodecContext.create('libopus', 'w')
    encoder.layout, encoder.sample_rate, encoder.format = 'mono', 48000, 'flt'
    tone = np.sin(np.arange(960) * (2 * np.pi * 500 / 48000))
    packets = []
    for _ in range(600):
        frame = av.AudioFrame.from_ndarray((0.2 * tone).astype(np.float32)[None, :], format='flt', layout='mono')
        frame.sample_rate = 48000
        packets.extend(encoder.encode(frame))
    packets.extend(encoder.encode(None))
    return recording([(i * 20, bytes(packet)) for i, packet in enumerate(packets)])


class PhoneWebMTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for setting in (patch.object(config, 'get_data_dir', return_value=self.root),
                        patch.dict(os.environ, IMPRINT_WORKSPACE='default', IMPRINT_SYNC_SATELLITE='true', IMPRINT_SYNC_RECORDINGS='1',
                                   IMPRINT_AUDIO_DIARIZE='0'), patch.object(sync_pairs, 'request_exchange')):
            setting.start()
            self.addCleanup(setting.stop)

    def test_seek_index_points_to_short_clusters_and_keeps_each_packet_at_its_time(self):
        for track, scale, split in [(2, 1_000_000, 0), (5, 500_000, 88)]:
            with self.subTest(track=track):
                packets = [(n * 20, b'frame' + bytes([n])) for n in range(190)]
                source = recording(packets, track, scale, split)
                path = self.root / 'audio.webm'
                path.write_bytes(source)
                webm.index(path)
                old, new = (one(data, '18538067') for data in (source, path.read_bytes()))
                for tag in ('1549a966', '1654ae6b'):
                    self.assertEqual(one(new, tag), one(old, tag))
                self.assertNotIn('ec', [tag for tag, _, _ in fields(new)])
                cues = one(new, '1c53bb6b')
                positions, expected, actual = [], [], []
                for tag, cue, _ in fields(cues):
                    self.assertEqual(tag, 'bb')
                    pos = one(cue, 'b7')
                    positions.append((number(cue, 'b3'), number(pos, 'f7'), number(pos, 'f1')))
                for tag, cluster, offset in fields(new):
                    if tag != '1f43b675':
                        continue
                    base = number(cluster, 'e7')
                    expected.append((base, track, offset))
                    for kind, body, _ in fields(cluster):
                        if kind == 'a3':
                            tid, rel, flags = struct.unpack('>BhB', body[:4])
                            self.assertEqual((tid, flags), (128 + track, 128))
                            self.assertTrue(0 <= rel * scale < 1_000_000_000)
                            actual.append((base + rel, body[4:]))
                self.assertEqual(actual, packets)
                self.assertEqual(positions, expected)
                self.assertGreater(len(positions), 1)
                self.assertLess(new.index(cues), expected[0][2])

    def test_malformed_or_unwritable_input_keeps_the_original_and_logs_why(self):
        path = self.root / 'audio.webm'
        valid = recording([(0, b'frame')])
        for bad in (b'', b'not webm', valid[:-1], valid.replace(b'\x82\x00\x00\x80frame', b'\x83\x00\x00\x80frame')):
            path.write_bytes(bad)
            with self.assertLogs(webm.__name__, 'WARNING'):
                webm.index(path)
            self.assertEqual(path.read_bytes(), bad)
        path.write_bytes(valid)
        with patch.object(Path, 'replace', side_effect=OSError('read only')), self.assertLogs(webm.__name__, 'WARNING'):
            webm.index(path)
        self.assertEqual(path.read_bytes(), valid)
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_recovering_an_interrupted_rewrite_leaves_no_copy_after_delete_audio(self):
        begun = json.loads(app.begin_recording('Test', True))
        audio = Path(begun['path'])
        audio.write_bytes(opus_recording())
        with patch.object(Path, 'replace', side_effect=SystemExit), self.assertRaises(SystemExit):
            app.end_recording(begun['id'], 12)
        self.assertEqual(recordings.get(begun['id'])['status'], 'recording')
        app.finish_orphans()
        recordings.remove_audio(begun['id'])
        self.assertFalse(audio.exists())
        self.assertEqual(list(audio.parent.glob('*.indexing')), [])

    def test_stop_indexes_before_sync_and_the_laptop_can_transcribe_the_audio(self):
        begun = json.loads(app.begin_recording('Test', True))
        audio = Path(begun['path'])
        original = opus_recording()
        audio.write_bytes(original)
        stop = recordings.stop

        def check_then_stop(*args):
            self.assertEqual(recording_sync.manifest(), {})
            self.assertLess(audio.stat().st_size, len(original))
            return stop(*args)

        with patch.object(recordings, 'stop', side_effect=check_then_stop):
            app.end_recording(begun['id'], 12)
        self.assertEqual(recording_sync.manifest()[begun['id'] + '#audio'], audio.stat().st_size)
        with patch.dict(os.environ, IMPRINT_SYNC_SATELLITE='false'), \
                patch('imprint.audio_ingest.transcribe', return_value=([{'text': 'Test speech', 'start': 0, 'end': 1}],
                      {'transcription_model': 'stub'})) as speech, \
                patch('imprint.ingest_core.store_inline_content', return_value=(1, 'stored')):
            done = recordings.transcribe(begun['id'])
        speech.assert_called_once()
        self.assertEqual(done['status'], 'ready')
        self.assertIn('Test speech', (audio.parent / 'transcript.md').read_text())
