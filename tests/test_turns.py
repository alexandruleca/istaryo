"""When the person speaks and when they are done (ADR 0657): the sound Smart Turn gets, how much quiet ends a turn,
the download behind the setting, and the voice socket that answers while the turn is spoken. Silero is real here, since
it ships with faster-whisper. IMPRINT_SMART_TURN_DIR names a folder with Smart Turn's file to test that too."""
import base64
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import AsyncMock, patch

import httpx
import numpy as np

from imprint import api, config_simple, turns, voice_api as voice
from imprint.config_schema import SETTINGS_BY_KEY, cli_set, set_value
import test_voice  # its cases stay there: a class imported by name would run here again
from test_wake import b64, wav16

FIXTURES = Path(__file__).parent / "fixtures/turns"
EXPECTED = json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))["cases"]
CHUNK = 1280  # 80 ms, as the page sends it


def speech(name):
    import wave
    with wave.open(str(FIXTURES / f"{name}.wav")) as reader:
        return np.frombuffer(reader.readframes(reader.getnframes()), dtype="<i2").astype(np.float32) / 32768


def quiet(seconds):
    return np.zeros(int(seconds * turns.RATE), np.float32)


class FakeSmartTurn(turns.Models):
    """Real Silero, and answers of Smart Turn in turn."""
    def __init__(self, *answers):
        super().__init__()
        self.load(False)
        self.turn, self.answers, self.asked = object(), list(answers), []

    def done(self, audio):
        self.asked.append(len(audio))
        return self.answers.pop(0)


def listen(turn, *sounds):
    audio = np.concatenate(sounds)
    return [turn.feed(audio[i:i + CHUNK]) for i in range(0, len(audio), CHUNK)]


class TurnTests(unittest.TestCase):
    def test_smart_turn_gets_whispers_features_of_the_last_eight_seconds(self):
        for name, expected in EXPECTED.items():
            audio = speech(name)
            features = turns.features(audio)
            self.assertEqual((features.shape, features.dtype), ((1, 80, 800), np.float32))
            for band, frame, value in expected["features"]:
                self.assertAlmostEqual(float(features[0, band, frame]), value, delta=.002)
            self.assertAlmostEqual(float(features.mean()), expected["mean"], delta=.001)
            longer = np.concatenate([np.full(5 * turns.RATE, .3, np.float32), quiet(8 - len(audio) / turns.RATE), audio])
            np.testing.assert_allclose(turns.features(longer), turns.features(longer[-8 * turns.RATE:]))

    def test_silero_says_until_when_somebody_spoke(self):
        turn = turns.Turn(FakeSmartTurn())
        heard = listen(turn, speech("finished"), quiet(.4))
        self.assertEqual(heard[0], {"quiet": 0, "wait": turns.UNSPOKEN_MS, "said": False})
        self.assertEqual(heard[12], {"quiet": 0, "wait": turns.PLAIN_MS, "said": True})
        self.assertTrue(500 <= heard[-1]["quiet"] <= 640, heard[-1])
        self.assertEqual(heard[-1]["wait"], turns.PLAIN_MS)

    def test_silero_goes_on_where_the_turn_before_left_it(self):
        first = turns.Turn(FakeSmartTurn())
        listen(first, speech("finished"))
        second = turns.Turn(FakeSmartTurn(), False, first)
        self.assertTrue(np.any(second.h) and second.h is first.h and second.c is first.c)
        self.assertEqual((second.said, second.quiet, len(second.audio)), (False, 0, 0))

    def test_a_noise_is_not_speech(self):
        knocks = np.random.default_rng(1).standard_normal(turns.RATE).astype(np.float32)
        knocks *= np.exp(-np.arange(turns.RATE) % 4000 / 200)
        self.assertFalse(any(answer["said"] for answer in listen(turns.Turn(FakeSmartTurn(), True), knocks, quiet(.5))))

    def test_smart_turn_is_asked_once_at_each_pause_and_sets_the_wait(self):
        models = FakeSmartTurn(.02, .7, .95)
        turn = turns.Turn(models, unfinished=True)
        self.assertEqual(listen(turn, speech("unfinished"), quiet(.6))[-1]["wait"], 2000)
        self.assertEqual(len(models.asked), 1)
        self.assertEqual(listen(turn, speech("finished"))[8]["quiet"], 0)
        self.assertEqual(listen(turn, quiet(.6))[-1]["wait"], 1000)
        self.assertEqual(listen(turn, speech("finished"), quiet(.6))[-1]["wait"], 400)
        self.assertEqual((len(models.asked), models.asked[-1]), (3, 8 * turns.RATE))

    def test_a_damaged_smart_turn_leaves_silero(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"IMPRINT_DATA_DIR": root}):
            path = turns.model_root(turns.MODEL) / turns.FILE
            path.parent.mkdir(parents=True)
            path.write_bytes(b"damaged")
            models, errors = turns.Models(), io.StringIO()
            with contextlib.redirect_stderr(errors):
                models.load(True)
                models.load(True)
        self.assertEqual(errors.getvalue().count("Smart Turn does not load"), 1)
        self.assertEqual(listen(turns.Turn(models, True), speech("finished"), quiet(.4))[-1]["wait"], turns.PLAIN_MS)

    @unittest.skipUnless(os.environ.get("IMPRINT_SMART_TURN_DIR"), "needs Smart Turn's file")
    def test_the_real_smart_turn_tells_a_finished_sentence(self):
        import onnxruntime
        models = turns.Models()
        models.load(False)
        models.turn = onnxruntime.InferenceSession(str(Path(os.environ["IMPRINT_SMART_TURN_DIR"]) / turns.FILE))
        for name, wait in (("finished", 400), ("unfinished", 2000)):
            self.assertAlmostEqual(models.done(speech(name)), EXPECTED[name]["done"][turns.FILE], delta=.02)
            self.assertEqual(listen(turns.Turn(models, True), speech(name), quiet(.4))[-1]["wait"], wait)


class TurnedOnInSettingsTests(unittest.TestCase):
    """Turning the setting on downloads the model, and the choice says how that goes."""
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        env = {k: v for k, v in os.environ.items() if not k.startswith("IMPRINT_") and k != "HF_TOKEN"}
        self.enterContext(patch.dict(os.environ, {**env, "IMPRINT_DATA_DIR": root}, clear=True))
        self.enterContext(patch.multiple(turns, _downloading=False, _state=""))

    def on(self):
        return SETTINGS_BY_KEY[turns.SETTING].options()[1]

    def test_off_downloads_nothing_and_on_downloads_once(self):
        self.assertIn("downloads 31 MiB", self.on().detail)
        with patch.object(turns, "ensure_model") as download:
            turns.install_if_enabled(wait=True)
            download.assert_not_called()

            def files(spec, progress):
                progress("downloading_transcription_model", 8, 32, "bytes")
                turns.install_if_enabled(wait=True)  # a second request joins the first
                self.assertEqual((self.on().unavailable.split(".")[0], self.on().working), ("Downloading Smart Turn (25%)", True))
                path = turns.model_root(spec) / turns.FILE
                path.parent.mkdir(parents=True)
                path.write_bytes(b"x")
            download.side_effect = files
            set_value(turns.SETTING, "true")
            turns.install_if_enabled(wait=True)
            turns.install_if_enabled(wait=True)
        self.assertEqual(download.call_count, 1)
        self.assertEqual((self.on().unavailable, self.on().working), ("", False))
        self.assertIn("on this device", self.on().detail)

    def test_a_failed_download_says_so_and_turning_it_on_tries_again(self):
        out = io.StringIO()
        with patch.object(turns, "ensure_model", side_effect=httpx.ConnectError("offline")), contextlib.redirect_stdout(out):
            cli_set(turns.SETTING, "true")
        self.assertIn("Could not download Smart Turn from Hugging Face.", out.getvalue())
        self.assertRegex(self.on().unavailable, "turn it on again. Until it is here, a pause can end a question.")
        with patch.object(turns, "install_if_enabled") as again:
            api._optional_tool_changed(turns.SETTING, True)
            again.assert_called_once_with()

    def test_the_simple_dashboard_offers_it(self):
        with patch.object(turns, "install_if_enabled"):
            config_simple.apply("echo-finish", on=True)
        self.assertTrue(turns.enabled())


class VoiceSocketTests(unittest.TestCase):
    """The page's sound is judged beside the conversation."""
    token, ORIGIN = test_voice.VoiceBoundaryTests.token, test_voice.VoiceRunsToCompletionTests.ORIGIN
    connect, open = test_voice.VoiceRunsToCompletionTests.connect, test_voice.VoiceRunsToCompletionTests.open

    def setUp(self):
        test_voice.VoiceRunsToCompletionTests.setUp(self)
        for name in ("start", "stop"):
            self.enterContext(patch.object(voice.sessions.worker, name, new_callable=AsyncMock))

    def sound(self, turn, at, seconds=.08, **extra):
        return {"type": "sound", "turn": turn, "at": at, "audio": b64(wav16(seconds, amplitude=0)), **extra}

    def test_each_sound_gets_an_answer_and_a_new_turn_starts_afresh(self):
        token, socket = self.connect()
        with socket as ws:
            self.assertIs(self.open(ws, token)["judges"], True)
            for turn, at in ((1, 4), (1, 8), (2, 4)):
                ws.send_json(self.sound(turn, at))
                answer = ws.receive_json()
                self.assertEqual([answer[key] for key in ("type", "turn", "at", "wait", "said")], ["hearing", turn, at, turns.UNSPOKEN_MS, False])
                self.assertEqual(answer["quiet"], 64 if at == 4 else 160)

    def test_a_slow_judge_holds_up_nothing_else(self):
        token, socket = self.connect()
        waits = threading.Event()
        self.addCleanup(waits.set)
        with patch.object(turns.Turn, "feed", side_effect=lambda audio: waits.wait(20) and {"quiet": 0, "wait": 480, "said": True}), socket as ws:
            self.open(ws, token)
            for at in range(4, 400, 4):  # more than it keeps waiting
                ws.send_json(self.sound(1, at))
            ws.send_json({"type": "cancel"})
            self.assertEqual(ws.receive_json()["type"], "cancelled")
            waits.set()
            self.assertEqual(ws.receive_json()["type"], "hearing")

    def test_a_judge_that_fails_says_so_once_and_the_conversation_goes_on(self):
        token, socket = self.connect()
        errors = io.StringIO()
        with patch.object(turns.Models, "load", side_effect=ImportError("no faster_whisper")), contextlib.redirect_stderr(errors), socket as ws:
            self.open(ws, token)
            ws.send_json(self.sound(1, 4))
            self.assertEqual(ws.receive_json(), {"type": "hearing", "turn": 1, "at": 4, "off": True})
            ws.send_json(self.sound(1, 8))
            ws.send_json({"type": "cancel"})
            self.assertEqual(ws.receive_json()["type"], "cancelled")
        self.assertIn("goes by loudness alone: ImportError", errors.getvalue())

    def test_sound_outside_its_bounds_ends_the_connection(self):
        for message in (self.sound("1", 4), self.sound(1, None), self.sound(1, 4, audio=None), self.sound(1, 4, seconds=1.1)):
            token, socket = self.connect()
            with socket as ws:
                self.open(ws, token)
                ws.send_json(message)
                self.assertEqual(ws.receive_json(), {"type": "error", "error": "Invalid voice sound."})


if __name__ == "__main__":
    unittest.main()
